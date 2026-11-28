from unittest.mock import patch
from pytest import raises

from kiwi.boxbuild.box_config import BoxConfig
from kiwi.exceptions import (
    KiwiBoxConfigError,
    KiwiBoxNameError,
    KiwiBoxArchNotFoundError,
)


class TestBoxConfig:
    @patch('kiwi.boxbuild.defaults.BoxBuildDefaults.get_box_config_file')
    @patch('platform.machine')
    def setup(self, mock_platform_machine, mock_get_box_config_file):
        mock_platform_machine.return_value = 'x86_64'
        mock_get_box_config_file.return_value = (
            '../data/boxbuild/kiwi_boxconfig.yml'
        )
        self.box_config = BoxConfig('suse')

    @patch('kiwi.boxbuild.defaults.BoxBuildDefaults.get_box_config_file')
    @patch('platform.machine')
    def setup_method(
        self, cls, mock_platform_machine, mock_get_box_config_file
    ):
        self.setup()

    @patch('yaml.safe_load')
    @patch('kiwi.boxbuild.defaults.BoxBuildDefaults.get_box_config_file')
    def test_setup_raises_on_load_config(
        self, mock_get_box_config_file, mock_yaml_safe_load
    ):
        mock_get_box_config_file.return_value = (
            '../data/boxbuild/kiwi_boxconfig.yml'
        )
        mock_yaml_safe_load.side_effect = Exception
        with raises(KiwiBoxConfigError):
            BoxConfig('suse')

    @patch('kiwi.boxbuild.defaults.BoxBuildDefaults.get_box_config_file')
    def test_setup_raises_on_unsupported_arch(self, mock_get_box_config_file):
        mock_get_box_config_file.return_value = (
            '../data/boxbuild/kiwi_boxconfig.yml'
        )
        with raises(KiwiBoxArchNotFoundError):
            BoxConfig('suse', 'artificial_arch')

    @patch('kiwi.boxbuild.box_config.BoxesConfig')
    def test_setup_custom_config_file(self, mock_BoxesConfig):
        mock_BoxesConfig.return_value.get_config.return_value = [
            {'name': 'mybox', 'arch': [{'name': 'x86_64'}]}
        ]
        BoxConfig('mybox', 'x86_64', 'my_boxes.yml')
        mock_BoxesConfig.assert_called_once_with('my_boxes.yml')

    @patch('kiwi.boxbuild.defaults.BoxBuildDefaults.get_box_config_file')
    def test_setup_raises_box_not_found(self, mock_get_box_config_file):
        mock_get_box_config_file.return_value = (
            '../data/boxbuild/kiwi_boxconfig.yml'
        )
        with raises(KiwiBoxNameError):
            self.box_config = BoxConfig('foo', 'x86_64')

    def test_get_box_arch(self):
        assert self.box_config.get_box_arch() == 'x86_64'

    def test_get_box_memory_mbytes(self):
        assert self.box_config.get_box_memory_mbytes() == '8096M'

    def test_get_box_console(self):
        assert self.box_config.get_box_console() == 'hvc0'

    def test_get_box_kernel_cmdline(self):
        assert (
            self.box_config.get_box_kernel_cmdline()
            == 'root=/dev/vda1 rd.plymouth=0'
        )

    def test_get_box_source(self):
        assert (
            self.box_config.get_box_source()
            == 'obs://Virtualization:Appliances:SelfContained:suse/images'
        )

    def test_get_box_packages_file(self):
        assert (
            self.box_config.get_box_packages_file()
            == 'SUSE-Box.x86_64-1.42.1-System-BuildBox.report'
        )

    def test_get_box_packages_shasum_file(self):
        assert (
            self.box_config.get_box_packages_shasum_file()
            == 'SUSE-Box.x86_64-1.42.1-System-BuildBox.report.sha256'
        )

    def test_get_box_files(self):
        assert self.box_config.get_box_files() == [
            'SUSE-Box.x86_64-1.42.1-Kernel-BuildBox.tar.xz',
            'SUSE-Box.x86_64-1.42.1-System-BuildBox.qcow2',
        ]

    def test_get_box_checksum_files(self):
        assert self.box_config.get_box_checksum_files() == [
            'SUSE-Box.x86_64-1.42.1-Kernel-BuildBox.tar.xz.sha256',
            'SUSE-Box.x86_64-1.42.1-System-BuildBox.qcow2.sha256',
        ]

    def test_get_box_signing_key_not_set(self):
        assert self.box_config.get_box_signing_key() == ''

    @patch('kiwi.boxbuild.defaults.BoxBuildDefaults.get_box_config_file')
    def test_get_box_signing_key(self, mock_get_box_config_file):
        mock_get_box_config_file.return_value = (
            '../data/boxbuild/kiwi_boxconfig.yml'
        )
        box_config = BoxConfig('universal', 'aarch64')
        assert box_config.get_box_signing_key() == '/etc/kiwi/universal_box.gpg'
        box_config.box_arch_config['signing_key'] = '~/box.gpg'
        with patch.dict('os.environ', {'HOME': '/home/zoidberg'}):
            assert box_config.get_box_signing_key() == '/home/zoidberg/box.gpg'
