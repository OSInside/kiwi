// Copyright (c) 2026 SUSE Software Solutions Germany GmbH.  All rights reserved.
//
// This file is part of kiwi.
//
// kiwi is free software: you can redistribute it and/or modify
// it under the terms of the GNU General Public License as published by
// the Free Software Foundation, either version 3 of the License, or
// (at your option) any later version.
//
// kiwi is distributed in the hope that it will be useful,
// but WITHOUT ANY WARRANTY; without even the implied warranty of
// MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
// GNU General Public License for more details.
//
// You should have received a copy of the GNU General Public License
// along with kiwi.  If not, see <http://www.gnu.org/licenses/>
//
use std::collections::HashMap;
use std::fs;
use std::path::{Path, PathBuf};
use std::sync::atomic::{AtomicUsize, Ordering};

use serde_norway::Value;

use crate::defaults;

static STAGE_COUNTER: AtomicUsize = AtomicUsize::new(0);

/// A boxes configuration file staged for the runtime, along with
/// its keyring and the signing keys of its boxes. The staging
/// directory is deleted when dropped
#[derive(Debug)]
pub struct StagedBoxesConfig {
    dir: PathBuf,
    /// The staged boxes configuration file
    pub config: PathBuf,
    /// The directory of the staged signing keys
    pub signing_keys: PathBuf,
}

impl Drop for StagedBoxesConfig {
    fn drop(&mut self) {
        if let Err(error) = fs::remove_dir_all(&self.dir) {
            warn!("Failed to delete {}: {error}", self.dir.display());
        }
    }
}

pub fn stage(
    boxes_config: &Path, runtime_keys_dir: impl Fn(&Path) -> Option<String>
) -> Result<Option<StagedBoxesConfig>, String> {
    /*!
    Stage the given boxes configuration file for the runtime, if
    a box of it sets a signing_key, see stage_in()

    A signing_key path is resolved like kiwi resolves it, on the
    host: a leading ~ is the home directory and a relative path
    is relative to the current directory
    !*/
    let home = ["HOME", "USERPROFILE"].iter()
        .filter_map(|variable| std::env::var(variable).ok())
        .find(|home| ! home.is_empty())
        .map(PathBuf::from);
    let cwd = std::env::current_dir().map_err(|error| {
        format!("Failed to read the current directory: {error}")
    })?;
    stage_in(
        &std::env::temp_dir(), boxes_config, home.as_deref(), &cwd,
        runtime_keys_dir
    )
}

pub fn stage_in(
    temp_dir: &Path, boxes_config: &Path, home: Option<&Path>, cwd: &Path,
    runtime_keys_dir: impl Fn(&Path) -> Option<String>
) -> Result<Option<StagedBoxesConfig>, String> {
    /*!
    Stage the given boxes configuration file in a new directory
    below temp_dir, if a box of it sets a signing_key

    The signing keys are host paths, which do not exist in the
    runtime. They are copied to the signing_keys directory of the
    staging directory, and the signing_key settings are replaced
    by their location in the runtime, below the location
    runtime_keys_dir provides for the signing_keys directory.
    kiwi expects the keyring of a boxes configuration file next to
    it with the .gpg suffix, it is copied along if it exists.
    Without a signing_key, nothing is staged
    !*/
    let config_data = fs::read_to_string(boxes_config).map_err(|error| {
        format!("Failed to read {}: {error}", boxes_config.display())
    })?;
    let mut config: Value = serde_norway::from_str(&config_data)
        .map_err(|error| {
            format!("Failed to read {}: {error}", boxes_config.display())
        })?;
    if signing_keys(&mut config).is_empty() {
        return Ok(None)
    }

    let dir = temp_dir.join(format!(
        "kiwi-boxbuild-{}-{}",
        std::process::id(), STAGE_COUNTER.fetch_add(1, Ordering::SeqCst)
    ));
    // An existing directory is not reused, it could be prepared
    // by someone else
    fs::create_dir(&dir).map_err(|error| {
        format!("Failed to create {}: {error}", dir.display())
    })?;
    let staged = StagedBoxesConfig {
        config: dir.join(defaults::KIWI_BOXES_CONFIG_NAME),
        signing_keys: dir.join(defaults::KIWI_BOXES_SIGNING_KEYS_NAME),
        dir,
    };
    fs::create_dir(&staged.signing_keys).map_err(|error| {
        format!("Failed to create {}: {error}", staged.signing_keys.display())
    })?;
    let keys_target = runtime_keys_dir(&staged.signing_keys).ok_or_else(|| {
        format!(
            "Failed to locate {} in the runtime",
            staged.signing_keys.display()
        )
    })?;

    // The same key can be set for more than one box, it is
    // staged once
    let mut staged_keys: HashMap<PathBuf, String> = HashMap::new();
    for signing_key in signing_keys(&mut config) {
        let Value::String(key) = signing_key else {
            // not a path, kiwi rejects the configuration
            continue
        };
        let host_key = resolve(key, home, cwd);
        let target = match staged_keys.get(&host_key) {
            Some(target) => target.clone(),
            None => {
                let name = format!(
                    "{}-{}", staged_keys.len(),
                    host_key.file_name().unwrap_or_default().to_string_lossy()
                );
                fs::copy(&host_key, staged.signing_keys.join(&name))
                    .map_err(|error| {
                        format!(
                            "Failed to copy signing key {}: {error}",
                            host_key.display()
                        )
                    })?;
                let target = format!("{keys_target}/{name}");
                debug!(
                    "Signing key {} is staged as {target}", host_key.display()
                );
                staged_keys.insert(host_key, target.clone());
                target
            }
        };
        *signing_key = Value::String(target);
    }

    let keyring = boxes_config.with_extension("gpg");
    if keyring.is_file() {
        fs::copy(&keyring, staged.config.with_extension("gpg"))
            .map_err(|error| {
                format!("Failed to copy {}: {error}", keyring.display())
            })?;
    }
    let config_data = serde_norway::to_string(&config).map_err(|error| {
        format!("Failed to write {}: {error}", staged.config.display())
    })?;
    fs::write(&staged.config, config_data).map_err(|error| {
        format!("Failed to write {}: {error}", staged.config.display())
    })?;
    Ok(Some(staged))
}

fn signing_keys(config: &mut Value) -> Vec<&mut Value> {
    /*!
    Provide the signing_key settings of all boxes and their
    architectures. Settings at other places are not used by kiwi
    and are ignored
    !*/
    let mut keys = Vec::new();
    let boxes = config.get_mut("box").and_then(Value::as_sequence_mut);
    for box_config in boxes.into_iter().flatten() {
        let archs = box_config.get_mut("arch").and_then(Value::as_sequence_mut);
        for arch in archs.into_iter().flatten() {
            if let Some(key) = arch.get_mut("signing_key") {
                keys.push(key);
            }
        }
    }
    keys
}

fn resolve(key: &str, home: Option<&Path>, cwd: &Path) -> PathBuf {
    /*!
    Resolve the given signing_key path on the host, see stage()
    !*/
    let key = match (key.strip_prefix('~'), home) {
        (Some(""), Some(home)) => home.to_path_buf(),
        (Some(rest), Some(home)) if rest.starts_with(['/', '\\']) => {
            home.join(&rest[1..])
        },
        _ => PathBuf::from(key)
    };
    cwd.join(key)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::test_helper::TestDir;

    const CONFIG: &str = "\
box:
  - name: one
    arch:
      - name: x86_64
        signing_key: /keys/abs.gpg
      - name: aarch64
        signing_key: ~/home.gpg
  - name: two
    arch:
      - name: x86_64
        signing_key: rel/rel.gpg
      - name: aarch64
        signing_key: /keys/abs.gpg
      - name: s390x
  - name: three
";

    fn keys_dir(_: &Path) -> Option<String> {
        Some("/runtime/keys".to_string())
    }

    fn signing_key(config: &Value, box_index: usize, arch_index: usize) -> &Value {
        &config["box"][box_index]["arch"][arch_index]["signing_key"]
    }

    #[test]
    fn test_stage() {
        let tmp_dir = TestDir::new();
        let root = tmp_dir.path();
        // the host paths of the signing keys, below root
        let config_text = CONFIG.replace("/keys/", &format!("{}/keys/", root.display()));
        for dir in ["keys", "home", "cwd/rel", "temp", "config"] {
            fs::create_dir_all(root.join(dir)).unwrap();
        }
        fs::write(root.join("keys/abs.gpg"), "abs").unwrap();
        fs::write(root.join("home/home.gpg"), "home").unwrap();
        fs::write(root.join("cwd/rel/rel.gpg"), "rel").unwrap();
        let boxes_config = root.join("config/my_boxes.yml");
        fs::write(&boxes_config, &config_text).unwrap();
        fs::write(root.join("config/my_boxes.gpg"), "keyring").unwrap();

        let staged = stage_in(
            &root.join("temp"), &boxes_config, Some(&root.join("home")),
            &root.join("cwd"), keys_dir
        ).unwrap().unwrap();
        let dir = staged.config.parent().unwrap().to_path_buf();
        assert_eq!(dir.parent().unwrap(), root.join("temp"));
        assert_eq!(staged.config, dir.join("kiwi_boxconfig.yml"));
        assert_eq!(staged.signing_keys, dir.join("signing_keys"));

        // the signing keys are replaced by their runtime location,
        // the same key is staged once
        let config: Value = serde_norway::from_str(
            &fs::read_to_string(&staged.config).unwrap()
        ).unwrap();
        assert_eq!(signing_key(&config, 0, 0), "/runtime/keys/0-abs.gpg");
        assert_eq!(signing_key(&config, 0, 1), "/runtime/keys/1-home.gpg");
        assert_eq!(signing_key(&config, 1, 0), "/runtime/keys/2-rel.gpg");
        assert_eq!(signing_key(&config, 1, 1), "/runtime/keys/0-abs.gpg");
        // all other settings stay as they are
        assert_eq!(config["box"][1]["arch"][2]["name"], "s390x");
        assert!(config["box"][1]["arch"][2].get("signing_key").is_none());
        assert_eq!(config["box"][2]["name"], "three");

        let mut keys: Vec<String> = fs::read_dir(&staged.signing_keys).unwrap()
            .map(|entry| entry.unwrap().file_name().to_string_lossy().into_owned())
            .collect();
        keys.sort();
        assert_eq!(keys, ["0-abs.gpg", "1-home.gpg", "2-rel.gpg"]);
        assert_eq!(
            fs::read_to_string(staged.signing_keys.join("1-home.gpg")).unwrap(),
            "home"
        );
        // the keyring is staged next to the config
        assert_eq!(
            fs::read_to_string(dir.join("kiwi_boxconfig.gpg")).unwrap(),
            "keyring"
        );

        // the staging directory is deleted when dropped
        drop(staged);
        assert!(! dir.exists());
    }

    #[test]
    fn test_stage_without_signing_key() {
        let tmp_dir = TestDir::new();
        let boxes_config = tmp_dir.path().join("my_boxes.yml");
        for config in ["box:\n  - name: one\n    arch:\n      - name: x86_64\n", "", "box: 1\n"] {
            fs::write(&boxes_config, config).unwrap();
            assert!(stage_in(
                tmp_dir.path(), &boxes_config, None, tmp_dir.path(), keys_dir
            ).unwrap().is_none());
        }
        // nothing is staged
        assert_eq!(fs::read_dir(tmp_dir.path()).unwrap().count(), 1);
    }

    #[test]
    fn test_stage_without_keyring() {
        let tmp_dir = TestDir::new();
        let boxes_config = tmp_dir.path().join("my_boxes.yml");
        fs::write(tmp_dir.path().join("box.gpg"), "key").unwrap();
        fs::write(
            &boxes_config,
            "box:\n  - name: one\n    arch:\n      - name: x86_64\n        signing_key: box.gpg\n"
        ).unwrap();
        let staged = stage_in(
            tmp_dir.path(), &boxes_config, None, tmp_dir.path(), keys_dir
        ).unwrap().unwrap();
        assert!(staged.config.is_file());
        assert!(! staged.config.with_extension("gpg").exists());
    }

    #[test]
    fn test_stage_errors() {
        let tmp_dir = TestDir::new();
        let boxes_config = tmp_dir.path().join("my_boxes.yml");
        let temp = tmp_dir.path().join("temp");
        fs::create_dir(&temp).unwrap();

        // a config which cannot be read
        let error = stage_in(
            &temp, &boxes_config, None, tmp_dir.path(), keys_dir
        ).unwrap_err();
        assert!(error.starts_with("Failed to read"), "{error}");
        fs::write(&boxes_config, "box: [").unwrap();
        let error = stage_in(
            &temp, &boxes_config, None, tmp_dir.path(), keys_dir
        ).unwrap_err();
        assert!(error.starts_with("Failed to read"), "{error}");

        // a signing key which does not exist
        fs::write(
            &boxes_config,
            "box:\n  - name: one\n    arch:\n      - name: x86_64\n        signing_key: missing.gpg\n"
        ).unwrap();
        let error = stage_in(
            &temp, &boxes_config, None, tmp_dir.path(), keys_dir
        ).unwrap_err();
        assert!(error.starts_with("Failed to copy signing key"), "{error}");
        assert!(error.contains("missing.gpg"), "{error}");

        // a staging directory which cannot be located in the runtime
        let error = stage_in(
            &temp, &boxes_config, None, tmp_dir.path(), |_| None
        ).unwrap_err();
        assert!(error.contains("in the runtime"), "{error}");

        // the staging directories of failed attempts are deleted
        assert_eq!(fs::read_dir(&temp).unwrap().count(), 0);
    }

    #[test]
    fn test_resolve() {
        let home = Path::new("/home/me");
        let cwd = Path::new("/work");
        assert_eq!(resolve("/keys/a.gpg", Some(home), cwd), Path::new("/keys/a.gpg"));
        assert_eq!(resolve("keys/a.gpg", Some(home), cwd), Path::new("/work/keys/a.gpg"));
        assert_eq!(resolve("~/a.gpg", Some(home), cwd), Path::new("/home/me/a.gpg"));
        assert_eq!(resolve("~", Some(home), cwd), Path::new("/home/me"));
        // only the home directory of the user is expanded, as
        // well as without a home directory nothing is expanded
        assert_eq!(resolve("~other/a.gpg", Some(home), cwd), Path::new("/work/~other/a.gpg"));
        assert_eq!(resolve("~/a.gpg", None, cwd), Path::new("/work/~/a.gpg"));
    }
}
