# Copyright (c) 2026 SUSE Software Solutions Germany GmbH.  All rights reserved.
#
# This file is part of kiwi.
#
# kiwi is free software: you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation, either version 3 of the License, or
# (at your option) any later version.
#
# kiwi is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU General Public License for more details.
#
# You should have received a copy of the GNU General Public License
# along with kiwi.  If not, see <http://www.gnu.org/licenses/>
#
import os
import logging
from typing import Any, Dict, List
import yaml

# project
import kiwi.defaults as defaults

from kiwi.runtime_config import RuntimeConfig
from kiwi.exceptions import KiwiPluginConfigFormatError

log: Any = logging.getLogger('kiwi')

# The plugin config is read once per process and plugin,
# indexed by the plugin name
PLUGIN_CONFIG: Dict[str, Dict[str, Any]] = {}


class PluginConfig:
    """
    **Implements reading of plugin specific configuration files:**

    1. vendor: /usr/share/kiwi/plugins/NAME.yml
       + /usr/share/kiwi/plugins/NAME.yml.d/*.yml
    2. admin: /etc/kiwi/plugins/NAME.yml
       + /etc/kiwi/plugins/NAME.yml.d/*.yml
    3. ~/.config/kiwi/plugins/NAME.yml

    NAME is the name of the plugin, e.g the name of its python
    project. The plugin config file is a yaml formatted file
    containing a mapping of the plugin settings. All existing
    files are read in the given order and merged in the same way
    as the files of the kiwi runtime configuration, later files
    take precedence.

    :param str name: plugin name
    :param bool reread: reread plugin config
    """

    def __init__(self, name: str, reread: bool = False) -> None:
        if not name or os.sep in name:
            raise KiwiPluginConfigFormatError(
                f'Invalid plugin config name {name!r}'
            )
        self.name = name
        if name not in PLUGIN_CONFIG or reread:
            config_files = self.get_config_files()
            plugin_config: Dict[str, Any] = {}
            if config_files:
                with log.step(f'Reading {name} plugin config files'):
                    for config_file in config_files:
                        log.info(config_file)
                        plugin_config = RuntimeConfig._merge(
                            plugin_config, self._read(config_file)
                        )
            PLUGIN_CONFIG[name] = plugin_config

    def get(self, key: str, default: Any = None) -> Any:
        """
        Value of the given plugin setting

        :param str key: name of the setting
        :param Any default: value if the setting does not exist

        :return: value of the setting

        :rtype: Any
        """
        return PLUGIN_CONFIG[self.name].get(key, default)

    def get_config_files(self) -> List[str]:
        """
        Existing plugin config files in the order they are read

        :return: list of file paths

        :rtype: list
        """
        config_files = []
        for config_dir in [
            defaults.USR_PLUGIN_CONFIG_DIR,
            defaults.ETC_PLUGIN_CONFIG_DIR,
        ]:
            if not config_dir:
                continue
            config_file = os.sep.join([config_dir, f'{self.name}.yml'])
            if os.path.isfile(config_file):
                config_files.append(config_file)
            drop_ins_dir = f'{config_file}.d'
            if os.path.isdir(drop_ins_dir):
                for drop_in in sorted(os.listdir(drop_ins_dir)):
                    if drop_in.endswith('.yml'):
                        config_files.append(
                            os.sep.join([drop_ins_dir, drop_in])
                        )
        home_path = self._home_path()
        if home_path:
            config_file = os.sep.join(
                [home_path, '.config', 'kiwi', 'plugins', f'{self.name}.yml']
            )
            if os.path.isfile(config_file):
                config_files.append(config_file)
        return config_files

    def _read(self, config_file: str) -> Dict[str, Any]:
        try:
            with open(config_file, 'r') as config:
                config_data = yaml.safe_load(config) or {}
        except Exception as issue:
            raise KiwiPluginConfigFormatError(
                f'Failed to read {config_file}: {issue}'
            )
        if not isinstance(config_data, dict):
            raise KiwiPluginConfigFormatError(
                f'{config_file}: expected a mapping of settings, '
                f'got {type(config_data).__name__}'
            )
        return config_data

    def _home_path(self) -> str:
        return os.environ.get('HOME') or ''
