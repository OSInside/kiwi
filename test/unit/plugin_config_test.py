import os

from pytest import fixture, raises

from kiwi.exceptions import KiwiPluginConfigFormatError
from kiwi.plugin_config import PluginConfig

# the test fixtures replace PluginConfig._home_path
HOME_PATH = PluginConfig._home_path


def write(path, content):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w') as config_file:
        config_file.write(content)


class TestPluginConfig:
    @fixture(autouse=True)
    def config_dirs(self, tmp_path, monkeypatch):
        self.usr_dir = str(tmp_path / 'usr')
        self.etc_dir = str(tmp_path / 'etc')
        self.home_dir = str(tmp_path / 'home')
        monkeypatch.setattr('kiwi.defaults.USR_PLUGIN_CONFIG_DIR', self.usr_dir)
        monkeypatch.setattr('kiwi.defaults.ETC_PLUGIN_CONFIG_DIR', self.etc_dir)
        monkeypatch.setattr(
            'kiwi.plugin_config.PluginConfig._home_path',
            lambda plugin_config: self.home_dir,
        )
        self.home_config_dir = os.sep.join(
            [self.home_dir, '.config', 'kiwi', 'plugins']
        )

    def test_read_and_merge(self):
        write(
            f'{self.usr_dir}/plugin.yml',
            'url: usr\npublic: true\nnested:\n  a: usr\n  b: usr\n',
        )
        write(f'{self.usr_dir}/plugin.yml.d/20-b.yml', 'url: usr-drop-in-b\n')
        write(f'{self.usr_dir}/plugin.yml.d/10-a.yml', 'url: usr-drop-in-a\n')
        write(f'{self.usr_dir}/plugin.yml.d/README', 'not a config file')
        write(f'{self.etc_dir}/plugin.yml', 'nested:\n  b: etc\n')
        write(f'{self.etc_dir}/plugin.yml.d/10-local.yml', 'public: false\n')
        write(f'{self.home_config_dir}/plugin.yml', 'url: home\n')
        # the config files of other plugins are not read
        write(f'{self.etc_dir}/other.yml', 'url: other\n')

        plugin_config = PluginConfig('plugin', reread=True)
        assert plugin_config.get_config_files() == [
            f'{self.usr_dir}/plugin.yml',
            f'{self.usr_dir}/plugin.yml.d/10-a.yml',
            f'{self.usr_dir}/plugin.yml.d/20-b.yml',
            f'{self.etc_dir}/plugin.yml',
            f'{self.etc_dir}/plugin.yml.d/10-local.yml',
            f'{self.home_config_dir}/plugin.yml',
        ]
        # later files take precedence, mappings are merged key by key
        assert plugin_config.get('url') == 'home'
        assert plugin_config.get('public') is False
        assert plugin_config.get('nested') == {'a': 'usr', 'b': 'etc'}
        assert plugin_config.get('unknown') is None
        assert plugin_config.get('unknown', 'default') == 'default'
        assert PluginConfig('other', reread=True).get('url') == 'other'

    def test_read_once(self):
        write(f'{self.etc_dir}/plugin.yml', 'url: first\n')
        assert PluginConfig('plugin').get('url') == 'first'
        write(f'{self.etc_dir}/plugin.yml', 'url: second\n')
        # the plugin config is read once per process
        assert PluginConfig('plugin').get('url') == 'first'
        assert PluginConfig('plugin', reread=True).get('url') == 'second'

    def test_no_config_files(self, monkeypatch):
        monkeypatch.setattr('kiwi.defaults.USR_PLUGIN_CONFIG_DIR', '')
        monkeypatch.setattr(
            'kiwi.plugin_config.PluginConfig._home_path',
            lambda plugin_config: '',
        )
        plugin_config = PluginConfig('plugin', reread=True)
        assert plugin_config.get_config_files() == []
        assert plugin_config.get('url', 'default') == 'default'

    def test_empty_config_file(self):
        write(f'{self.etc_dir}/plugin.yml', '')
        assert PluginConfig('plugin', reread=True).get('url') is None

    def test_invalid_name(self):
        for name in ['', 'path/to/plugin']:
            with raises(KiwiPluginConfigFormatError):
                PluginConfig(name)

    def test_invalid_config_files(self):
        for content in ['url: [unclosed', '- a list\n- of values\n', 'text']:
            write(f'{self.etc_dir}/plugin.yml', content)
            with raises(KiwiPluginConfigFormatError) as exception_info:
                PluginConfig('plugin', reread=True)
            assert f'{self.etc_dir}/plugin.yml' in f'{exception_info.value}'

    def test_home_path(self, monkeypatch):
        monkeypatch.setenv('HOME', '/home/user')
        assert HOME_PATH(None) == '/home/user'
        monkeypatch.delenv('HOME')
        assert HOME_PATH(None) == ''
