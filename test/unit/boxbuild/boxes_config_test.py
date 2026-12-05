import yaml
from unittest.mock import patch
from pytest import raises

from kiwi.boxbuild.boxes_config import BoxesConfig
from kiwi.exceptions import KiwiBoxConfigError


class TestBoxesConfig:
    @patch('kiwi.boxbuild.defaults.BoxBuildDefaults.get_box_config_file')
    def setup(self, mock_get_box_config_file):
        mock_get_box_config_file.return_value = (
            '../data/boxbuild/kiwi_boxconfig.yml'
        )
        self.plugin_config = BoxesConfig()

    @patch('kiwi.boxbuild.defaults.BoxBuildDefaults.get_box_config_file')
    def setup_method(self, cls, mock_get_box_config_file):
        self.setup()

    @patch('kiwi.boxbuild.defaults.BoxBuildDefaults.get_box_config_file')
    def test_invalid_config(self, mock_get_box_config_file):
        mock_get_box_config_file.return_value = (
            '../data/boxbuild/kiwi_boxconfig_invalid.yml'
        )
        with raises(KiwiBoxConfigError):
            BoxesConfig()

    def test_get_config(self):
        assert self.plugin_config.get_config() == [
            {
                'name': 'suse',
                'mem_mb': '8096M',
                'processors': 4,
                'console': 'hvc0',
                'arch': [
                    {
                        'name': 'x86_64',
                        'cmdline': ['root=/dev/vda1', 'rd.plymouth=0'],
                        'source': 'obs://Virtualization:Appliances:SelfContained:'
                        'suse/images',
                        'packages_file': 'SUSE-Box.x86_64-1.42.1-System-BuildBox.report',
                        'boxfiles': [
                            'SUSE-Box.x86_64-1.42.1-Kernel-BuildBox.tar.xz',
                            'SUSE-Box.x86_64-1.42.1-System-BuildBox.qcow2',
                        ],
                        'boxchecksums': [
                            'SUSE-Box.x86_64-1.42.1-Kernel-BuildBox.tar.xz.sha256',
                            'SUSE-Box.x86_64-1.42.1-System-BuildBox.qcow2.sha256',
                        ],
                        'container': 'some',
                        'use_initrd': True,
                    }
                ],
            },
            {
                'name': 'universal',
                'mem_mb': '8096M',
                'processors': 4,
                'console': 'hvc0',
                'arch': [
                    {
                        'name': 'x86_64',
                        'cmdline': [
                            'root=/dev/vda3',
                            'rd.plymouth=0',
                            'selinux=0',
                        ],
                        'source': 'obs://Virtualization:Appliances:SelfContained:'
                        'universal/images',
                        'packages_file': 'Universal-Box.x86_64-1.1.2-System-BuildBox.report',
                        'boxfiles': [
                            'Universal-Box.x86_64-1.1.2-Kernel-BuildBox.tar.xz',
                            'Universal-Box.x86_64-1.1.2-System-BuildBox.qcow2',
                        ],
                        'boxchecksums': [
                            'Universal-Box.x86_64-1.1.2-Kernel-BuildBox.tar.xz.sha256',
                            'Universal-Box.x86_64-1.1.2-System-BuildBox.qcow2.sha256',
                        ],
                        'container': 'some',
                        'use_initrd': True,
                    },
                    {
                        'name': 'aarch64',
                        'cmdline': [
                            'root=/dev/vda2',
                            'rd.plymouth=0',
                            'selinux=0',
                        ],
                        'source': 'obs://Virtualization:Appliances:SelfContained:'
                        'universal/images',
                        'packages_file': 'Universal-Box.'
                        'aarch64-1.1.2-System-BuildBox.report',
                        'boxfiles': [
                            'Universal-Box.aarch64-1.1.2-'
                            'Kernel-BuildBox.tar.xz',
                            'Universal-Box.aarch64-1.1.2-'
                            'System-BuildBox.qcow2',
                        ],
                        'boxchecksums': [
                            'Universal-Box.aarch64-1.1.2-'
                            'Kernel-BuildBox.tar.xz.sha256',
                            'Universal-Box.aarch64-1.1.2-'
                            'System-BuildBox.qcow2.sha256',
                        ],
                        'signing_key': '/etc/kiwi/universal_box.gpg',
                        'container': 'some',
                        'use_initrd': True,
                    },
                ],
            },
        ]

    @patch('kiwi.boxbuild.defaults.BoxBuildDefaults.get_box_config_file')
    def test_custom_config_file(self, mock_get_box_config_file):
        # the given config file is used instead of the default lookup
        with raises(KiwiBoxConfigError):
            BoxesConfig('../data/boxbuild/kiwi_boxconfig_invalid.yml')
        assert not mock_get_box_config_file.called

    def test_imported_box_config(self):
        # an imported box has no download related settings
        config = BoxesConfig('../data/boxbuild/kiwi_boxconfig_imported.yml')
        assert config.get_config()[0]['arch'][0]['boxfiles'] == [
            'My-Box.x86_64-System.qcow2'
        ]

    def test_dump_config(self):
        assert self.plugin_config.dump_config() == yaml.dump(
            self.plugin_config.get_config()
        )

    @patch('yaml.safe_load')
    def test_setup_raises(self, mock_yaml_safe_load):
        mock_yaml_safe_load.side_effect = Exception
        with raises(KiwiBoxConfigError):
            BoxesConfig()
