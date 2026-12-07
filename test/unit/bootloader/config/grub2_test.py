import io
import os
import re
import logging
from collections import namedtuple
from textwrap import dedent
from unittest.mock import patch, call, MagicMock, Mock
from pytest import raises, fixture

import kiwi

from kiwi.defaults import Defaults
from kiwi.defaults import grub_loader_type
from kiwi.xml_state import XMLState
from kiwi.bootloader.config.grub2 import BootLoaderConfigGrub2
from kiwi.bootloader.template.grub2 import BootLoaderTemplateGrub2
from kiwi.utils.sysconfig import SysConfig
from kiwi.xml_state import DracutT
from kiwi.boot.image.base import boot_names_type
from ...test_helper import load_description

from kiwi.exceptions import (
    KiwiBootLoaderGrubPlatformError,
    KiwiBootLoaderGrubSecureBootError,
    KiwiFileNotFound,
    KiwiTemplateError,
    KiwiBootLoaderGrubDataError,
    KiwiBootLoaderGrubFontError,
    KiwiBootLoaderGrubMenuEntryError,
    KiwiBootLoaderGrubModulesError,
    KiwiDiskGeometryError,
    KiwiCommandNotFound,
)


class TestBootLoaderConfigGrub2:
    @fixture(autouse=True)
    def inject_fixtures(self, caplog):
        self._caplog = caplog

    @patch('kiwi.bootloader.config.grub2.FirmWare')
    @patch('kiwi.bootloader.config.base.BootLoaderConfigBase.get_boot_theme')
    def setup(self, mock_theme, mock_firmware):
        Defaults.set_platform_name('x86_64')
        self.command_type = namedtuple('command_return_type', ['output'])
        self.find_grub = {}
        self.os_exists = {
            'root_dir/boot/grub2/fonts/unicode.pf2': True,
            'root_dir/boot/x86_64/loader/grub2/fonts/unicode.pf2': True,
            'root_dir/boot/grub2/themes/some-theme/background.png': True,
            'root_dir/usr/share/grub2': True,
            'root_dir/usr/share/grub': False,
            'root_dir/boot/grub2/themes': False,
            'root_dir/boot/grub/themes': False,
            'root_dir/boot/grub/fonts/unicode.pf2': False,
            'root_dir/usr/lib/grub2': True,
            'root_dir/usr/lib/grub': False,
            'root_dir/boot/grub2/x86_64-efi': False,
            'root_dir/boot/grub2/i386-pc': False,
            'root_dir/boot/grub2/x86_64-xen': False,
            'root_dir/usr/lib64/efi/shim.efi': True,
            'root_dir/usr/lib64/efi/grub.efi': True,
            'root_dir/usr/lib64/efi/does-not-exist': False,
            'root_dir/boot/efi/': True,
            'root_dir/usr/share/grub2/powerpc-ieee1275': True,
        }
        self.glob_iglob_shim_fallback = [
            # get_mok_manager
            [],
            [],
            [],
            ['root_dir/usr/lib64/efi/MokManager.efi'],
            # get_shim_loader
            [],
            [],
            [],
            [],
            [],
            [],
            [],
            [],
            [],
            [],
            [],
            ['root_dir/usr/lib64/efi/shim.efi'],
            # get_signed_grub_loader(disk)
            [],
            [],
            [],
            [],
            [],
            [],
            [],
            ['root_dir/usr/lib64/efi/grub.efi'],
        ]
        self.glob_iglob_noshim_fallback = [
            # get_mok_manager
            [],
            [],
            [],
            ['root_dir/usr/lib64/efi/MokManager.efi'],
            # get_signed_grub_loader(disk)
            [],
            [],
            [],
            [],
            [],
            [],
            [],
            ['root_dir/usr/lib64/efi/grub.efi'],
        ]
        self.glob_iglob_shim_iso = [
            # get_mok_manager
            [],
            [],
            [],
            ['root_dir/usr/lib64/efi/MokManager.efi'],
            # get_shim_loader
            [],
            [],
            [],
            [],
            [],
            [],
            [],
            [],
            [],
            [],
            [],
            ['root_dir/usr/lib64/efi/shim.efi'],
            # get_signed_grub_loader(iso)
            [],
            [],
            [],
            [],
            [],
            [],
            [],
            [],
            [],
            [],
            ['root_dir/usr/lib64/efi/grub.efi'],
        ]

        mock_theme.return_value = None
        kiwi.bootloader.config.grub2.Path = Mock()
        kiwi.bootloader.config.base.Path = Mock()

        self.firmware = Mock()
        self.firmware.ec2_mode = Mock(return_value=None)
        self.firmware.efi_mode = Mock(return_value='')
        mock_firmware.return_value = self.firmware

        self.mbrid = Mock()
        self.mbrid.get_id = Mock(return_value='0xffffffff')

        self.grub2 = Mock()
        kiwi.bootloader.config.grub2.BootLoaderTemplateGrub2 = Mock(
            return_value=self.grub2
        )

        self.state = XMLState(load_description('../data/example_config.xml'))
        self.state.is_xen_server = Mock(return_value=False)
        self.state.is_xen_guest = Mock(return_value=False)
        self.state.get_build_type_bootloader_serial_line_setup = Mock(
            return_value='serial --speed=38400'
        )
        self.state.get_build_type_bootloader_timeout_style = Mock(
            return_value='countdown'
        )
        self.bootloader = BootLoaderConfigGrub2(
            self.state,
            'root_dir',
            None,
            {
                'grub_directory_name': 'grub2',
                'grub_load_command': 'source',
                'boot_is_crypto': True,
                'crypto_disk': True,
                'targetbase': 'rootdev',
                'config_options': ['--set-trusted-boot'],
            },
        )
        self.bootloader.cmdline = 'some-cmdline root=UUID=foo'
        self.bootloader.cmdline_failsafe = ' '.join(
            [self.bootloader.cmdline, 'failsafe-options']
        )

    @patch('kiwi.bootloader.config.grub2.FirmWare')
    @patch('kiwi.bootloader.config.base.BootLoaderConfigBase.get_boot_theme')
    def setup_method(self, cls, mock_theme, mock_firmware):
        self.setup()

    @patch('kiwi.bootloader.config.grub2.Path.which')
    def test_post_init_grub2_boot_directory(self, mock_which):
        Defaults.set_platform_name('i686')
        xml_state = MagicMock()
        xml_state.build_type.get_firmware = Mock(return_value=None)
        mock_which.return_value = None
        bootloader = BootLoaderConfigGrub2(xml_state, 'root_dir')
        assert bootloader.boot_directory_name == 'grub'

    @patch('kiwi.bootloader.config.grub2.Path.which')
    def test_post_init_grub2_load_command(self, mock_which):
        Defaults.set_platform_name('i686')
        xml_state = MagicMock()
        xml_state.build_type.get_firmware = Mock(return_value=None)
        mock_which.return_value = None
        bootloader = BootLoaderConfigGrub2(xml_state, 'root_dir')
        assert bootloader.grub_load == 'source'

    def test_post_init_invalid_platform(self):
        Defaults.set_platform_name('unsupported-arch')
        with raises(KiwiBootLoaderGrubPlatformError):
            BootLoaderConfigGrub2(Mock(), 'root_dir')

    @patch('kiwi.defaults.Defaults.get_shim_loader')
    @patch('kiwi.defaults.Defaults.get_signed_grub_loader')
    @patch('kiwi.bootloader.config.grub2.Command.run')
    @patch('kiwi.bootloader.config.grub2.DataSync')
    @patch('kiwi.bootloader.config.grub2.Path.which')
    @patch('os.path.exists')
    @patch('shutil.copy2')
    @patch('os.path.isfile')
    def test_setup_install_boot_images_raises_no_efigrub(
        self,
        mock_os_path_isfile,
        mock_shutil_copy2,
        mock_exists,
        mock_Path_which,
        mock_sync,
        mock_command,
        mock_grub,
        mock_shim,
    ):
        # Defaults.set_platform_name('x86_64')
        self.firmware.efi_mode = Mock(return_value='uefi')
        mock_os_path_isfile.return_value = False
        mock_Path_which.return_value = '/path/to/grub2-mkimage'
        mock_shim.return_value = 'shim.efi'
        mock_grub.return_value = None
        self.bootloader.theme = 'some-theme'
        self.os_exists['root_dir/usr/share/grub2/themes/some-theme'] = False
        self.os_exists['root_dir/boot/grub2/themes/some-theme'] = False
        self.os_exists['root_dir/usr/lib/grub2/themes/some-theme'] = True
        self.os_exists['root_dir/usr/lib/grub/themes/some-theme'] = False
        self.os_exists['root_dir/boot/grub2/themes/some-theme'] = False
        self.os_exists['root_dir/usr/share/grub2/i386-pc'] = True
        self.os_exists['/usr/share/grub2/i386-pc'] = True
        self.os_exists['root_dir/usr/share/grub2/x86_64-efi'] = True
        self.os_exists['root_dir/usr/share/grub2/unicode.pf2'] = True

        def os_path_exists(arg):
            return self.os_exists[arg]

        mock_exists.side_effect = os_path_exists
        with patch('builtins.open'):
            with raises(KiwiBootLoaderGrubSecureBootError):
                self.bootloader.setup_install_boot_images(self.mbrid)

    def test_post_init_ix86_platform(self):
        Defaults.set_platform_name('i686')
        xml_state = MagicMock()
        xml_state.get_initrd_system = Mock(return_value='dracut')
        xml_state.build_type.get_firmware = Mock(return_value=None)
        bootloader = BootLoaderConfigGrub2(xml_state, 'root_dir')
        assert bootloader.arch == 'ix86'

    def test_post_init_ppc_platform(self):
        Defaults.set_platform_name('ppc64')
        xml_state = MagicMock()
        xml_state.build_type.get_firmware = Mock(return_value=None)
        bootloader = BootLoaderConfigGrub2(xml_state, 'root_dir')
        assert bootloader.arch == 'ppc64'

    def test_post_init_s390_platform(self):
        Defaults.set_platform_name('s390x')
        xml_state = MagicMock()
        xml_state.build_type.get_firmware = Mock(return_value=None)
        bootloader = BootLoaderConfigGrub2(xml_state, 'root_dir')
        assert bootloader.arch == 's390x'

    def test_post_init_arm64_platform(self):
        Defaults.set_platform_name('arm64')
        xml_state = MagicMock()
        xml_state.build_type.get_firmware = Mock(return_value=None)
        bootloader = BootLoaderConfigGrub2(xml_state, 'root_dir')
        assert bootloader.arch == 'arm64'

    def test_post_init_riscv64_platform(self):
        Defaults.set_platform_name('riscv64')
        xml_state = MagicMock()
        xml_state.build_type.get_firmware = Mock(return_value=None)
        bootloader = BootLoaderConfigGrub2(xml_state, 'root_dir')
        assert bootloader.arch == 'riscv64'

    def test_post_init_loongarch64_platform(self):
        Defaults.set_platform_name('loongarch64')
        xml_state = MagicMock()
        xml_state.build_type.get_firmware = Mock(return_value=None)
        bootloader = BootLoaderConfigGrub2(xml_state, 'root_dir')
        assert bootloader.arch == 'loongarch64'

    @patch('os.path.exists')
    def test_post_init_dom0(self, mock_exists):
        Defaults.set_platform_name('x86_64')
        self.state.is_xen_server = Mock(return_value=True)
        self.state.is_xen_guest = Mock(return_value=False)
        mock_exists.return_value = True
        self.bootloader.post_init(None)
        assert self.bootloader.multiboot is True
        assert self.bootloader.xen_guest is False

    @patch('os.path.exists')
    def test_post_init_domU(self, mock_exists):
        Defaults.set_platform_name('x86_64')
        self.state.is_xen_server = Mock(return_value=False)
        self.state.is_xen_guest = Mock(return_value=True)
        mock_exists.return_value = True
        self.bootloader.post_init(None)
        assert self.bootloader.multiboot is False
        assert self.bootloader.xen_guest is True

    @patch.object(BootLoaderConfigGrub2, '_setup_default_grub')
    def test_write_meta_data(self, mock_setup_default_grub):
        self.bootloader.write_meta_data()
        mock_setup_default_grub.assert_called_once_with()

    @patch.object(BootLoaderConfigGrub2, '_setup_default_grub')
    @patch.object(BootLoaderConfigGrub2, '_setup_zipl2grub_conf')
    def test_write_meta_data_s390(
        self, mock_setup_zipl2grub_conf, mock_setup_default_grub
    ):
        self.bootloader.arch = 's390x'
        self.bootloader.write_meta_data()
        mock_setup_default_grub.assert_called_once_with()
        mock_setup_zipl2grub_conf.assert_called_once_with()

    @patch('os.path.exists')
    @patch.object(BootLoaderConfigGrub2, '_copy_grub_config_to_efi_path')
    def test_write(self, mock_copy_grub_config_to_efi_path, mock_exists):
        mock_exists.return_value = True
        self.bootloader.config = 'some-data'
        self.bootloader.iso_boot = True
        self.firmware.efi_mode = Mock(return_value='uefi')
        with patch('builtins.open', create=True) as mock_open:
            mock_open.return_value = MagicMock(spec=io.IOBase)
            file_handle = mock_open.return_value.__enter__.return_value
            self.bootloader.write()

            mock_open.assert_called_once_with(
                'root_dir/boot/grub2/grub.cfg', 'w'
            )
            file_handle.write.assert_called_once_with('some-data')

    @patch('kiwi.bootloader.config.grub2.DataSync.sync_data')
    @patch('kiwi.bootloader.config.grub2.Temporary.new_dir')
    @patch('kiwi.bootloader.config.grub2.SparseFile.create')
    @patch('kiwi.bootloader.config.grub2.Command.run')
    def test_create_embedded_fat_efi_image(
        self, mock_command, mock_sparse_file_create, mock_tmpdir, mock_syncdata
    ):
        tmpdir = Mock()
        tmpdir.name = 'tmpdir'
        mock_tmpdir.return_value = tmpdir
        self.bootloader._create_embedded_fat_efi_image('tmp-esp-image')
        mock_sparse_file_create.assert_called_once_with('tmp-esp-image', '20M')
        assert mock_command.call_args_list == [
            call(['mkdosfs', '-n', 'BOOT', 'tmp-esp-image']),
            call(
                ['mcopy', '-Do', '-s', '-i', 'tmp-esp-image', 'tmpdir', '::EFI']
            ),
        ]
        mock_command.reset_mock()
        with patch.dict('os.environ', {'SOURCE_DATE_EPOCH': '0'}):
            self.bootloader._create_embedded_fat_efi_image('tmp-esp-image')
        assert mock_command.call_args_list[0] == call(
            [
                'mkdosfs',
                '--invariant',
                '-i',
                'd01ff8e4',
                '-n',
                'BOOT',
                'tmp-esp-image',
            ]
        )

    @patch('glob.iglob')
    @patch('shutil.copy2')
    @patch('kiwi.bootloader.config.grub2.Path.create')
    @patch('kiwi.bootloader.config.grub2.Command.run')
    @patch('kiwi.bootloader.config.grub2.Defaults.get_signed_grub_loader')
    @patch('kiwi.bootloader.config.grub2.Path.which')
    def test_copy_grub_config_to_efi_path(
        self,
        mock_Path_which,
        mock_get_signed_grub_loader,
        mock_Command,
        mock_Path_create,
        mock_shutil_copy2,
        mock_glob,
    ):
        mock_get_signed_grub_loader.return_value = []
        mock_glob.return_value = []

        # 1. run: check strings command not found
        mock_Path_which.return_value = ''
        mock_get_signed_grub_loader.return_value = [
            grub_loader_type(
                'some-loader', 'some-binaryname', 'some-targetname'
            )
        ]
        with raises(KiwiCommandNotFound):
            self.bootloader._copy_grub_config_to_efi_path(
                'root_dir', 'config_file'
            )

        # 2. run: check default handling
        mock_get_signed_grub_loader.return_value = []
        mock_Path_which.return_value = '/usr/bin/strings'
        self.bootloader._copy_grub_config_to_efi_path('root_dir', 'config_file')

        mock_Path_create.assert_called_once_with('root_dir/EFI/BOOT')
        mock_shutil_copy2.assert_called_once_with(
            'config_file', 'root_dir/EFI/BOOT/grub.cfg'
        )

        # 3. run: check with vendor directory read from grub binary
        mock_shutil_copy2.reset_mock()
        mock_Path_create.reset_mock()
        strings_out = Mock()
        strings_out.output = '/EFI/ubuntu'
        mock_get_signed_grub_loader.return_value = [
            grub_loader_type(
                'some-loader', 'some-binaryname', 'some-targetname'
            )
        ]
        mock_Command.return_value = strings_out
        self.bootloader._copy_grub_config_to_efi_path('root_dir', 'config_file')

        mock_Path_create.assert_called_once_with('root_dir/EFI/ubuntu')
        mock_shutil_copy2.assert_called_once_with(
            'config_file', 'root_dir/EFI/ubuntu/grub.cfg'
        )

        # 4. run: check with installed vendor directory
        mock_shutil_copy2.reset_mock()
        mock_Path_create.reset_mock()
        mock_get_signed_grub_loader.return_value = []
        mock_glob.return_value = ['root_dir/EFI/fedora/shim.efi']
        self.bootloader._copy_grub_config_to_efi_path('root_dir', 'config_file')

        mock_Path_create.assert_called_once_with('root_dir/EFI/fedora')
        mock_shutil_copy2.assert_called_once_with(
            'config_file', 'root_dir/EFI/fedora/grub.cfg'
        )

    @patch('shutil.copy2')
    @patch('os.path.exists')
    @patch('kiwi.bootloader.config.grub2.Command.run')
    def test_setup_zipl2grub_conf_512_byte_target(
        self, mock_Command_run, mock_exists, mock_shutil_copy2
    ):
        path_return_values = [True, False]

        def path_exists(arg):
            return path_return_values.pop(0)

        command = Mock()
        command.output = '  2048'
        self.bootloader.target_table_type = 'msdos'
        mock_Command_run.return_value = command
        mock_exists.side_effect = path_exists
        xml_state = MagicMock()
        xml_state.get_build_type_bootloader_targettype = Mock(
            return_value='FBA'
        )
        xml_state.build_type.get_target_blocksize = Mock(return_value=None)
        self.bootloader.xml_state = xml_state
        with open('../data/etc/default/zipl2grub.conf.in') as zipl_grub:
            zipl_config = zipl_grub.read()
        with patch('builtins.open', create=True) as mock_open:
            file_handle = mock_open.return_value.__enter__.return_value
            file_handle.read.return_value = zipl_config
            self.bootloader._setup_zipl2grub_conf()
            assert (
                '    targettype = FBA\n'
                '    targetbase = rootdev\n'
                '    targetblocksize = 512\n'
                '    targetoffset = 2048' in file_handle.write.call_args[0][0]
            )
        mock_shutil_copy2.assert_called_once_with(
            'root_dir/etc/default/zipl2grub.conf.in',
            'root_dir/etc/default/zipl2grub.conf.in.orig',
        )
        path_return_values = [True, True]
        mock_shutil_copy2.reset_mock()
        with patch('builtins.open', create=True) as mock_open:
            file_handle = mock_open.return_value.__enter__.return_value
            file_handle.read.return_value = zipl_config
            self.bootloader._setup_zipl2grub_conf()
        mock_shutil_copy2.assert_called_once_with(
            'root_dir/etc/default/zipl2grub.conf.in.orig',
            'root_dir/etc/default/zipl2grub.conf.in',
        )

    @patch('shutil.copy2')
    @patch('os.path.exists')
    @patch('kiwi.bootloader.config.grub2.Command.run')
    def test_setup_zipl2grub_conf_4096_byte_target(
        self, mock_Command_run, mock_exists, mock_shutil_copy2
    ):
        path_return_values = [True, False]
        command_return_values = [
            self.command_type(output='  blocks per track .....: 12\n'),
            self.command_type(
                output=' /dev/loop01 2 6401 6400 1 Linux native\n'
            ),
            self.command_type(output='  cylinders ............: 10017\n'),
            self.command_type(output='  tracks per cylinder ..: 15\n'),
            self.command_type(output='  blocks per track .....: 12\n'),
        ]

        def path_exists(arg):
            return path_return_values.pop(0)

        def command_run(arg):
            return command_return_values.pop(0)

        self.bootloader.target_table_type = 'dasd'
        mock_Command_run.side_effect = command_run
        mock_exists.side_effect = path_exists
        xml_state = MagicMock()
        xml_state.get_build_type_bootloader_targettype = Mock(
            return_value='CDL'
        )
        xml_state.build_type.get_target_blocksize = Mock(return_value=4096)
        self.bootloader.xml_state = xml_state
        with open('../data/etc/default/zipl2grub.conf.in') as zipl_grub:
            zipl_config = zipl_grub.read()
        with patch('builtins.open', create=True) as mock_open:
            file_handle = mock_open.return_value.__enter__.return_value
            file_handle.read.return_value = zipl_config
            self.bootloader._setup_zipl2grub_conf()
            assert (
                '    targettype = CDL\n'
                '    targetbase = rootdev\n'
                '    targetblocksize = 4096\n'
                '    targetoffset = 24\n'
                '    targetgeometry = 10017,15,12'
                in file_handle.write.call_args[0][0]
            )

        assert mock_Command_run.call_args_list == [
            call(
                ['bash', '-c', 'fdasd -f -p rootdev | grep "blocks per track"']
            ),
            call(
                [
                    'bash',
                    '-c',
                    'fdasd -f -s -p rootdev | grep "^ " | '
                    'head -n 1 | tr -s " "',
                ]
            ),
            call(['bash', '-c', 'fdasd -f -p rootdev | grep "cylinders"']),
            call(
                [
                    'bash',
                    '-c',
                    'fdasd -f -p rootdev | grep "tracks per cylinder"',
                ]
            ),
            call(
                ['bash', '-c', 'fdasd -f -p rootdev | grep "blocks per track"']
            ),
        ]

    @patch('kiwi.bootloader.config.grub2.Command.run')
    @patch.object(BootLoaderConfigGrub2, '_get_dasd_disk_geometry_element')
    def test_get_partition_start_raises(
        self, mock_get_dasd_disk_geometry_element, mock_Command_run
    ):
        self.bootloader.target_table_type = 'dasd'
        mock_Command_run.return_value = self.command_type(output='bogus data')
        with raises(KiwiDiskGeometryError):
            self.bootloader._get_partition_start('/dev/disk')

    @patch('kiwi.bootloader.config.grub2.Command.run')
    def test_get_dasd_disk_geometry_element_raises(self, mock_Command_run):
        self.bootloader.target_table_type = 'dasd'
        mock_Command_run.return_value = self.command_type(output='bogus data')
        with raises(KiwiDiskGeometryError):
            self.bootloader._get_dasd_disk_geometry_element(
                '/dev/disk', 'tracks per cylinder'
            )

    @patch('os.path.exists')
    @patch('kiwi.bootloader.config.grub2.SysConfig')
    @patch('kiwi.bootloader.config.grub2.Command.run')
    def test_setup_default_grub_s390_secure_execution(
        self, mock_Command_run, mock_sysconfig, mock_exists
    ):
        grep_grub_option = Mock()
        grep_grub_option.returncode = 0
        mock_Command_run.return_value = grep_grub_option
        mock_exists.return_value = False
        grub_default = SysConfig('some-file')
        grub_default.write = Mock()
        mock_sysconfig.return_value = grub_default
        mock_exists.return_value = True
        self.bootloader.bls = True
        self.bootloader.terminal_input = 'serial'
        self.bootloader.terminal_output = 'gfxterm'
        self.bootloader.gfxmode = '800x600'
        self.bootloader.theme = 'openSUSE'
        self.bootloader.displayname = 'Bob'
        self.bootloader.arch = 's390x'
        self.bootloader.host_key_certificates = [
            {
                'hkd_cert': ['/path/to/host.crt'],
                'hkd_revocation_list': ['some1.crl', 'some2.crl'],
                'hkd_ca_cert': '/path/to/DigiCertCA.crt',
                'hkd_sign_cert': '/path/to/ibm-z-host-key-signing.crt',
            }
        ]
        self.firmware.efi_mode.return_value = 'efi'

        self.bootloader._setup_default_grub()

        mock_sysconfig.assert_called_once_with('root_dir/etc/default/grub')
        grub_default.write.assert_called_once_with()

        assert grub_default.data_dict == {
            'GRUB_BACKGROUND': '/boot/grub2/themes/openSUSE/background.png',
            'GRUB_CMDLINE_LINUX_DEFAULT': '"some-cmdline"',
            'GRUB_DISTRIBUTOR': '"Bob"',
            'GRUB_ENABLE_BLSCFG': 'true',
            'GRUB_ENABLE_CRYPTODISK': 'y',
            'GRUB_GFXMODE': '800x600',
            'GRUB_SERIAL_COMMAND': '"serial --speed=38400"',
            'GRUB_TERMINAL_INPUT': '"serial"',
            'GRUB_TERMINAL_OUTPUT': '"gfxterm"',
            'GRUB_THEME': '/boot/grub2/themes/openSUSE/theme.txt',
            'GRUB_TIMEOUT': '10',
            'GRUB_TIMEOUT_STYLE': 'countdown',
            'SUSE_BTRFS_SNAPSHOT_BOOTING': 'true',
            'SUSE_S390_SE_CA_CERT': '/path/to/DigiCertCA.crt',
            'SUSE_S390_SE_ENABLE': 'true',
            'SUSE_S390_SE_HOST_KEY': '/path/to/host.crt',
            'SUSE_S390_SE_HOST_KEY_SIGNING_KEY': '/path/to/ibm-z-host-key-signing.crt',
            'SUSE_S390_SE_REVOCATION_LIST': 'some1.crl,some2.crl',
            'GRUB_DEFAULT': 'saved',
        }

    @patch('os.path.exists')
    @patch('kiwi.bootloader.config.grub2.SysConfig')
    @patch('kiwi.bootloader.config.grub2.Command.run')
    def test_setup_default_grub(
        self, mock_Command_run, mock_sysconfig, mock_exists
    ):
        grep_grub_option = Mock()
        grep_grub_option.returncode = 0
        mock_Command_run.return_value = grep_grub_option
        mock_exists.return_value = False
        grub_default = SysConfig('some-file')
        grub_default.write = Mock()
        mock_sysconfig.return_value = grub_default
        mock_exists.return_value = True
        self.bootloader.bls = True
        self.bootloader.terminal_input = 'serial'
        self.bootloader.terminal_output = 'gfxterm'
        self.bootloader.gfxmode = '800x600'
        self.bootloader.theme = 'openSUSE'
        self.bootloader.displayname = 'Bob'
        self.firmware.efi_mode.return_value = 'efi'

        self.bootloader._setup_default_grub()

        mock_sysconfig.assert_called_once_with('root_dir/etc/default/grub')
        grub_default.write.assert_called_once_with()

        assert grub_default.data_dict == {
            'GRUB_BACKGROUND': '/boot/grub2/themes/openSUSE/background.png',
            'GRUB_CMDLINE_LINUX_DEFAULT': '"some-cmdline"',
            'GRUB_DISTRIBUTOR': '"Bob"',
            'GRUB_ENABLE_BLSCFG': 'true',
            'GRUB_ENABLE_CRYPTODISK': 'y',
            'GRUB_GFXMODE': '800x600',
            'GRUB_SERIAL_COMMAND': '"serial --speed=38400"',
            'GRUB_TERMINAL_INPUT': '"serial"',
            'GRUB_TERMINAL_OUTPUT': '"gfxterm"',
            'GRUB_THEME': '/boot/grub2/themes/openSUSE/theme.txt',
            'GRUB_TIMEOUT': '10',
            'GRUB_TIMEOUT_STYLE': 'countdown',
            'SUSE_BTRFS_SNAPSHOT_BOOTING': 'true',
            'GRUB_DEFAULT': 'saved',
        }

    @patch('os.path.exists')
    @patch('kiwi.bootloader.config.grub2.SysConfig')
    @patch('kiwi.bootloader.config.grub2.Command.run')
    def test_setup_default_grub_empty_kernelcmdline(
        self, mock_Command_run, mock_sysconfig, mock_exists
    ):
        grep_grub_option = Mock()
        grep_grub_option.returncode = 0
        mock_Command_run.return_value = grep_grub_option
        grub_default = MagicMock()
        mock_sysconfig.return_value = grub_default
        mock_exists.return_value = True
        self.bootloader.bls = True
        self.bootloader.terminal_input = 'serial'
        self.bootloader.terminal_output = 'serial'
        self.bootloader.gfxmode = '800x600'
        self.bootloader.theme = 'openSUSE'
        self.bootloader.displayname = 'Bob'
        self.bootloader.cmdline = 'root=LABEL=some-label'
        self.bootloader.persistency_type = 'by-label'

        self.bootloader._setup_default_grub()

        # Must not contain GRUB_CMDLINE_LINUX_DEFAULT
        assert grub_default.__setitem__.call_args_list == [
            call(
                'GRUB_BACKGROUND', '/boot/grub2/themes/openSUSE/background.png'
            ),
            call('GRUB_CMDLINE_LINUX', '"root=LABEL=some-label"'),
            call('GRUB_DISABLE_LINUX_UUID', 'true'),
            call('GRUB_DISTRIBUTOR', '"Bob"'),
            call('GRUB_ENABLE_BLSCFG', 'true'),
            call('GRUB_ENABLE_CRYPTODISK', 'y'),
            call('GRUB_ENABLE_LINUX_LABEL', 'true'),
            call('GRUB_GFXMODE', '800x600'),
            call('GRUB_SERIAL_COMMAND', '"serial --speed=38400"'),
            call('GRUB_TERMINAL_INPUT', '"serial"'),
            call('GRUB_TERMINAL_OUTPUT', '"serial"'),
            call('GRUB_THEME', '/boot/grub2/themes/openSUSE/theme.txt'),
            call('GRUB_TIMEOUT', 10),
            call('GRUB_TIMEOUT_STYLE', 'countdown'),
            call('SUSE_BTRFS_SNAPSHOT_BOOTING', 'true'),
            call('SUSE_REMOVE_LINUX_ROOT_PARAM', 'true'),
        ]

    @patch('os.path.exists')
    @patch('kiwi.bootloader.config.grub2.SysConfig')
    @patch('kiwi.bootloader.config.grub2.Command.run')
    def test_setup_default_grub_use_of_by_partuuid(
        self, mock_Command_run, mock_sysconfig, mock_exists
    ):
        grep_grub_option = Mock()
        grep_grub_option.returncode = 0
        mock_Command_run.return_value = grep_grub_option
        grub_default = MagicMock()
        mock_sysconfig.return_value = grub_default
        mock_exists.return_value = True
        self.bootloader.bls = True
        self.bootloader.terminal_input = 'serial'
        self.bootloader.terminal_output = 'serial'
        self.bootloader.gfxmode = '800x600'
        self.bootloader.theme = 'openSUSE'
        self.bootloader.displayname = 'Bob'
        self.bootloader.cmdline = 'root=UUID=foo'
        self.bootloader.persistency_type = 'by-partuuid'

        self.bootloader._setup_default_grub()

        assert grub_default.__setitem__.call_args_list == [
            call(
                'GRUB_BACKGROUND', '/boot/grub2/themes/openSUSE/background.png'
            ),
            call('GRUB_DISABLE_LINUX_PARTUUID', 'false'),
            call('GRUB_DISABLE_LINUX_UUID', 'true'),
            call('GRUB_DISTRIBUTOR', '"Bob"'),
            call('GRUB_ENABLE_BLSCFG', 'true'),
            call('GRUB_ENABLE_CRYPTODISK', 'y'),
            call('GRUB_GFXMODE', '800x600'),
            call('GRUB_SERIAL_COMMAND', '"serial --speed=38400"'),
            call('GRUB_TERMINAL_INPUT', '"serial"'),
            call('GRUB_TERMINAL_OUTPUT', '"serial"'),
            call('GRUB_THEME', '/boot/grub2/themes/openSUSE/theme.txt'),
            call('GRUB_TIMEOUT', 10),
            call('GRUB_TIMEOUT_STYLE', 'countdown'),
            call('SUSE_BTRFS_SNAPSHOT_BOOTING', 'true'),
        ]

    @patch('os.path.exists')
    @patch('kiwi.bootloader.config.grub2.SysConfig')
    @patch('kiwi.bootloader.config.grub2.Command.run')
    def test_setup_default_grub_use_of_by_label(
        self, mock_Command_run, mock_sysconfig, mock_exists
    ):
        grep_grub_option = Mock()
        grep_grub_option.returncode = 0
        mock_Command_run.return_value = grep_grub_option
        grub_default = MagicMock()
        mock_sysconfig.return_value = grub_default
        mock_exists.return_value = True
        self.bootloader.terminal_input = 'serial'
        self.bootloader.terminal_output = 'serial'
        self.bootloader.gfxmode = '800x600'
        self.bootloader.theme = 'openSUSE'
        self.bootloader.displayname = 'Bob'
        self.bootloader.cmdline = 'abcd root=LABEL=foo console=tty0'
        self.bootloader.persistency_type = 'by-label'
        self.bootloader.bls = True

        self.bootloader._setup_default_grub()

        assert grub_default.__setitem__.call_args_list == [
            call(
                'GRUB_BACKGROUND', '/boot/grub2/themes/openSUSE/background.png'
            ),
            call('GRUB_CMDLINE_LINUX', '"root=LABEL=foo"'),
            call('GRUB_CMDLINE_LINUX_DEFAULT', '"abcd console=tty0"'),
            call('GRUB_DISABLE_LINUX_UUID', 'true'),
            call('GRUB_DISTRIBUTOR', '"Bob"'),
            call('GRUB_ENABLE_BLSCFG', 'true'),
            call('GRUB_ENABLE_CRYPTODISK', 'y'),
            call('GRUB_ENABLE_LINUX_LABEL', 'true'),
            call('GRUB_GFXMODE', '800x600'),
            call('GRUB_SERIAL_COMMAND', '"serial --speed=38400"'),
            call('GRUB_TERMINAL_INPUT', '"serial"'),
            call('GRUB_TERMINAL_OUTPUT', '"serial"'),
            call('GRUB_THEME', '/boot/grub2/themes/openSUSE/theme.txt'),
            call('GRUB_TIMEOUT', 10),
            call('GRUB_TIMEOUT_STYLE', 'countdown'),
            call('SUSE_BTRFS_SNAPSHOT_BOOTING', 'true'),
            call('SUSE_REMOVE_LINUX_ROOT_PARAM', 'true'),
        ]

    @patch('os.path.exists')
    @patch('kiwi.bootloader.config.grub2.SysConfig')
    @patch('kiwi.bootloader.config.grub2.Command.run')
    def test_setup_default_grub_use_of_bls(
        self, mock_Command_run, mock_sysconfig, mock_exists
    ):
        grep_grub_option = Mock()
        grep_grub_option.returncode = 0
        mock_Command_run.return_value = grep_grub_option
        mock_exists.return_value = False
        grub_default = SysConfig('some-file')
        grub_default.write = Mock()
        mock_sysconfig.return_value = grub_default
        mock_exists.return_value = True
        self.bootloader.terminal_input = 'serial'
        self.bootloader.terminal_output = 'gfxterm'
        self.bootloader.gfxmode = '800x600'
        self.bootloader.theme = 'openSUSE'
        self.bootloader.displayname = 'Bob'
        self.bootloader.bls = True
        self.firmware.efi_mode.return_value = 'efi'

        self.bootloader._setup_default_grub()

        mock_sysconfig.assert_called_once_with('root_dir/etc/default/grub')
        grub_default.write.assert_called_once_with()

        assert grub_default.data_dict == {
            'GRUB_BACKGROUND': '/boot/grub2/themes/openSUSE/background.png',
            'GRUB_CMDLINE_LINUX_DEFAULT': '"some-cmdline"',
            'GRUB_DISTRIBUTOR': '"Bob"',
            'GRUB_ENABLE_BLSCFG': 'true',
            'GRUB_ENABLE_CRYPTODISK': 'y',
            'GRUB_GFXMODE': '800x600',
            'GRUB_SERIAL_COMMAND': '"serial --speed=38400"',
            'GRUB_TERMINAL_INPUT': '"serial"',
            'GRUB_TERMINAL_OUTPUT': '"gfxterm"',
            'GRUB_THEME': '/boot/grub2/themes/openSUSE/theme.txt',
            'GRUB_TIMEOUT': '10',
            'GRUB_TIMEOUT_STYLE': 'countdown',
            'SUSE_BTRFS_SNAPSHOT_BOOTING': 'true',
            'GRUB_DEFAULT': 'saved',
        }

    @patch('os.path.exists')
    def test_setup_live_image_config_custom_template(self, mock_exists):
        bootloader = Mock()
        bootloader.get_grub_template.return_value = "example.template"
        bootloader.get_kernel_flavor.return_value = None
        self.bootloader.xml_state.build_type.bootloader.append(bootloader)
        mock_exists.return_value = True
        self.bootloader.multiboot = False
        with patch('builtins.open') as mock_open:
            mock_open.return_value = MagicMock(spec=io.IOBase)
            file_handle = mock_open.return_value.__enter__.return_value
            file_handle.read.return_value = "example template contents"
            self.bootloader.setup_live_image_config(self.mbrid)
        assert self.bootloader.config == "example template contents"

    @patch('os.path.exists')
    def test_setup_live_image_config_custom_template_file_does_not_exist(
        self, mock_exists
    ):
        bootloader = Mock()
        bootloader.get_grub_template.return_value = "example.template"
        bootloader.get_kernel_flavor.return_value = None
        self.bootloader.xml_state.build_type.bootloader.append(bootloader)
        mock_exists.return_value = False
        self.bootloader.multiboot = False
        with raises(KiwiFileNotFound):
            self.bootloader.setup_live_image_config(self.mbrid)

    def test_setup_live_image_config_custom_template_not_set(self):
        bootloader = Mock()
        bootloader.get_grub_template.return_value = ""
        bootloader.get_kernel_flavor.return_value = None
        self.bootloader.xml_state.build_type.bootloader.append(bootloader)
        self.bootloader.multiboot = False
        self.bootloader.setup_live_image_config(self.mbrid)
        self.grub2.get_iso_template.assert_called_once()

    @patch('os.path.exists')
    def test_setup_install_image_config_custom_template(self, mock_exists):
        bootloader = Mock()
        bootloader.get_grub_template.return_value = "example.template"
        bootloader.get_kernel_flavor.return_value = None
        self.bootloader.xml_state.build_type.bootloader.append(bootloader)
        mock_exists.return_value = True
        self.bootloader.multiboot = False
        with patch('builtins.open') as mock_open:
            mock_open.return_value = MagicMock(spec=io.IOBase)
            file_handle = mock_open.return_value.__enter__.return_value
            file_handle.read.return_value = "example template contents"
            self.bootloader.setup_install_image_config(self.mbrid)
        assert self.bootloader.config == "example template contents"

    @patch('os.path.exists')
    def test_setup_install_image_config_custom_template_file_does_not_exist(
        self, mock_exists
    ):
        bootloader = Mock()
        bootloader.get_grub_template.return_value = "example.template"
        bootloader.get_kernel_flavor.return_value = None
        self.bootloader.xml_state.build_type.bootloader.append(bootloader)
        mock_exists.return_value = False
        self.bootloader.multiboot = False
        with raises(KiwiFileNotFound):
            self.bootloader.setup_install_image_config(self.mbrid)

    def test_setup_install_image_config_custom_template_not_set(self):
        bootloader = Mock()
        bootloader.get_grub_template.return_value = ""
        bootloader.get_kernel_flavor.return_value = None
        self.bootloader.xml_state.build_type.bootloader.append(bootloader)
        self.bootloader.multiboot = False
        self.bootloader.setup_install_image_config(self.mbrid)
        self.grub2.get_install_template.assert_called_once()

    def test_setup_live_image_config_multiboot(self):
        self.bootloader.multiboot = True
        self.state.build_type.get_btrfs_set_default_volume = Mock(
            return_value=False
        )
        self.state.build_type.get_btrfs_root_is_snapper_snapshot = Mock(
            return_value=False
        )
        self.bootloader.setup_live_image_config(self.mbrid)
        self.grub2.get_multiboot_iso_template.assert_called_once_with(
            True, False, False, None, False, kernel_count=1
        )

    @patch.object(BootLoaderConfigGrub2, '_copy_grub_config_to_efi_path')
    def test_setup_live_image_config_standard(
        self, mock_copy_grub_config_to_efi_path
    ):
        self.firmware.efi_mode = Mock(return_value='uefi')
        self.bootloader.terminal_input = 'serial'
        self.bootloader.terminal_output = 'gfxterm'
        self.bootloader.early_boot_script_efi = 'earlyboot.cfg'
        self.bootloader.multiboot = False
        self.bootloader.setup_live_image_config(self.mbrid)
        self.grub2.get_iso_template.assert_called_once_with(
            True, True, True, None, True, kernel_count=1
        )
        mock_copy_grub_config_to_efi_path.assert_called_once_with(
            'root_dir', 'earlyboot.cfg', 'iso'
        )

    @staticmethod
    def _get_menu_entries(config):
        """
        Titles of the menu entries in the given grub config, each
        along with the names of the kernel and initrd file it loads
        """
        menu_entries = []
        for line in config.splitlines():
            line = line.strip()
            title = re.match(r'(?:menuentry|hiddenentry) "([^"]+)"', line)
            if title:
                menu_entries.append((title.group(1),))
            elif re.match(r'(linux|initrd|module) ', line):
                menu_entries[-1] += (os.path.basename(line.split()[1]),)
        return menu_entries

    @patch.object(BootLoaderConfigGrub2, '_copy_grub_config_to_efi_path')
    def test_setup_live_image_config_with_kernel_flavors(
        self, mock_copy_grub_config_to_efi_path
    ):
        self.bootloader.grub2 = BootLoaderTemplateGrub2()
        self.bootloader.multiboot = False
        self.bootloader.xml_state.get_build_type_bootloader_kernel_flavors = (
            Mock(return_value=['rt', 'default'])
        )
        self.bootloader.setup_live_image_config(self.mbrid)
        # the entry of the first flavor is the default entry, failsafe
        # uses the kernel of the first flavor
        assert 'set default=0' in self.bootloader.config
        assert self._get_menu_entries(self.bootloader.config) == [
            ('If OK, run snapper rollback and reboot.',),
            ('Bob (rt)', 'linux', 'initrd'),
            ('Bob (default)', 'linux-default', 'initrd-default'),
            ('Failsafe -- Bob (rt)', 'linux', 'initrd'),
            ('Boot from Hard Disk',),
        ]

    @patch.object(BootLoaderConfigGrub2, '_copy_grub_config_to_efi_path')
    def test_setup_install_image_config_with_kernel_flavors(
        self, mock_copy_grub_config_to_efi_path
    ):
        self.bootloader.grub2 = BootLoaderTemplateGrub2()
        self.bootloader.multiboot = True
        self.bootloader.xml_state.get_build_type_bootloader_kernel_flavors = (
            Mock(return_value=['rt', 'default'])
        )
        self.bootloader.xml_state.build_type.get_installboot = Mock(
            return_value='failsafe-install'
        )
        self.bootloader.setup_install_image_config(self.mbrid)
        # the failsafe install entry follows the install entries
        assert 'set default=3' in self.bootloader.config
        assert self._get_menu_entries(self.bootloader.config) == [
            ('If OK, run snapper rollback and reboot.',),
            ('Boot from Hard Disk',),
            ('Install -- Bob (rt)', 'linux', 'initrd'),
            ('Install -- Bob (default)', 'linux-default', 'initrd-default'),
            ('Failsafe -- Install Bob (rt)', 'linux', 'initrd'),
        ]

    def test_setup_install_image_config_multiboot(self):
        self.bootloader.terminal_input = 'serial'
        self.bootloader.terminal_output = 'gfxterm'
        self.bootloader.multiboot = True
        self.bootloader.setup_install_image_config(self.mbrid)
        self.grub2.get_multiboot_install_template.assert_called_once_with(
            True, True, True, True, True, kernel_count=1
        )

    grub_config_with_submenu = dedent(
        '''
        }
        set default="${saved_entry}"
        function load_video {
          insmod all_video
        }
        menuentry 'openSUSE' --class opensuse $menuentry_id_option 'gnulinux-simple-UUID' {
        \tload_video
        \tlinux\t/boot/vmlinuz-6.4.0-9-default root=UUID=x
        \tinitrd\t/boot/initrd-6.4.0-9-default
        }
        submenu 'Advanced options for openSUSE' $menuentry_id_option 'gnulinux-advanced-UUID' {
        \tmenuentry 'openSUSE, with Linux 6.4.0-9-default' $menuentry_id_option 'gnulinux-6.4.0-9-default-advanced-UUID' {
        \t\tlinux\t/boot/vmlinuz-6.4.0-9-default root=UUID=x
        \t}
        \tmenuentry 'openSUSE, with Linux 6.4.0-3-rt (recovery mode)' $menuentry_id_option 'gnulinux-6.4.0-3-rt-recovery-UUID' {
        \t\tlinux\t/boot/vmlinuz-6.4.0-3-rt root=UUID=x single
        \t}
        \tmenuentry 'openSUSE, with Linux 6.4.0-3-rt' $menuentry_id_option 'gnulinux-6.4.0-3-rt-advanced-UUID' {
        \t\tlinuxefi\t/vmlinuz-6.4.0-3-rt root=UUID=x
        \t}
        }
        '''
    )

    grub_config_without_submenu = dedent(
        '''
        menuentry 'openSUSE' $menuentry_id_option 'gnulinux-simple-UUID' {
        \tlinux\t/boot/vmlinuz-6.4.0-9-default root=UUID=x
        }
        menuentry 'openSUSE, with Linux 6.4.0-3-rt' $menuentry_id_option 'gnulinux-6.4.0-3-rt-advanced-UUID' {
        \tlinux\t/boot/vmlinuz-6.4.0-3-rt root=UUID=x
        }
        menuentry 'openSUSE, with Linux 6.4.0-1-rt' $menuentry_id_option 'gnulinux-6.4.0-1-rt-advanced-UUID' {
        \tlinux\t/boot/vmlinuz-6.4.0-1-rt root=UUID=x
        }
        '''
    )

    def test_get_menu_entry_id(self, tmp_path):
        config_file = tmp_path / 'grub.cfg'
        config_file.write_text(self.grub_config_with_submenu)
        # the entry of the version in the submenu is preferred over
        # the top level entry and recovery entries are skipped
        assert BootLoaderConfigGrub2._get_menu_entry_id(
            str(config_file), '6.4.0-3-rt'
        ) == ('gnulinux-advanced-UUID>gnulinux-6.4.0-3-rt-advanced-UUID')
        assert BootLoaderConfigGrub2._get_menu_entry_id(
            str(config_file), '6.4.0-9-default'
        ) == ('gnulinux-advanced-UUID>gnulinux-6.4.0-9-default-advanced-UUID')
        # a version which only starts another version does not match
        assert (
            BootLoaderConfigGrub2._get_menu_entry_id(
                str(config_file), '6.4.0-3'
            )
            == ''
        )
        config_file.write_text(self.grub_config_without_submenu)
        assert (
            BootLoaderConfigGrub2._get_menu_entry_id(
                str(config_file), '6.4.0-3-rt'
            )
            == 'gnulinux-6.4.0-3-rt-advanced-UUID'
        )

    @patch('kiwi.bootloader.config.grub2.Command.run')
    def test_fix_grub_env_blsdir(self, mock_Command_run, tmp_path):
        grubenv = tmp_path / 'boot' / 'grub2' / 'grubenv'
        grubenv.parent.mkdir(parents=True)
        grubenv.write_text(
            '# GRUB Environment Block\n'
            'saved_entry=0\n'
            'blsdir=/var/lib/build/root/boot/loader/entries\n'
            '#####\n'
        )
        with self._caplog.at_level(logging.INFO):
            self.bootloader._fix_grub_env_blsdir(str(tmp_path))
        mock_Command_run.assert_called_once_with(
            [
                'chroot',
                str(tmp_path),
                'grub2-editenv',
                '-',
                'unset',
                'blsdir',
            ]
        )
        assert 'Unset blsdir' in self._caplog.text

    @patch('kiwi.bootloader.config.grub2.Command.run')
    def test_fix_grub_env_blsdir_not_set(self, mock_Command_run, tmp_path):
        # without a grub environment there is nothing to fix
        self.bootloader._fix_grub_env_blsdir(str(tmp_path))
        # a grub environment without blsdir is left untouched
        grubenv = tmp_path / 'boot' / 'grub2' / 'grubenv'
        grubenv.parent.mkdir(parents=True)
        grubenv.write_text('# GRUB Environment Block\nsaved_entry=0\n')
        self.bootloader._fix_grub_env_blsdir(str(tmp_path))
        assert not mock_Command_run.called

    def test_fix_grub_etc_kernel_cmdline(self, tmp_path):
        self.bootloader.root_mount = Mock()
        self.bootloader.root_mount.mountpoint = str(tmp_path)
        etc_kernel = tmp_path / 'etc' / 'kernel'
        etc_kernel.mkdir(parents=True)
        cmdline_file = etc_kernel / 'cmdline'
        cmdline_file.write_text('root=/dev/loop0p3 splash=silent\nstale\n')
        with self._caplog.at_level(logging.DEBUG):
            self.bootloader._fix_grub_etc_kernel_cmdline()
        # the existing file is replaced by the image kernel cmdline
        assert cmdline_file.read_text() == (
            'some-cmdline root=UUID=foo' + os.linesep
        )
        assert (
            'Updating etc/kernel/cmdline to: some-cmdline root=UUID=foo'
            in self._caplog.text
        )

    def test_fix_grub_etc_kernel_cmdline_no_cmdline_file(self, tmp_path):
        self.bootloader.root_mount = Mock()
        self.bootloader.root_mount.mountpoint = str(tmp_path)
        with self._caplog.at_level(logging.DEBUG):
            self.bootloader._fix_grub_etc_kernel_cmdline()
        # an image without /etc/kernel/cmdline does not get one
        assert not (tmp_path / 'etc' / 'kernel' / 'cmdline').exists()
        assert 'etc/kernel/cmdline' not in self._caplog.text

    def _setup_kernel_flavor_root(self, root_dir, entries=()):
        for version in ['6.4.0-9-default', '6.4.0-3-rt', '6.4.0-1-rt']:
            modules_dir = root_dir / 'lib' / 'modules' / version
            modules_dir.mkdir(parents=True)
            (modules_dir / 'vmlinuz').touch()
        entries_dir = root_dir / 'boot' / 'loader' / 'entries'
        entries_dir.mkdir(parents=True)
        for entry in entries:
            (entries_dir / entry).touch()
        self.bootloader.root_mount = Mock()
        self.bootloader.root_mount.mountpoint = str(root_dir)
        self.bootloader.xml_state.get_build_type_bootloader_kernel_flavors = (
            Mock(return_value=['rt', 'default'])
        )

    @patch('kiwi.bootloader.config.grub2.Command.run')
    def test_setup_kernel_flavor_default_entry(
        self, mock_Command_run, tmp_path
    ):
        self._setup_kernel_flavor_root(tmp_path)
        config_file = tmp_path / 'grub.cfg'
        config_file.write_text(self.grub_config_with_submenu)
        (tmp_path / 'etc' / 'default').mkdir(parents=True)
        (tmp_path / 'etc' / 'default' / 'grub').write_text(
            'GRUB_DEFAULT=saved\n'
        )
        with self._caplog.at_level(logging.WARNING):
            self.bootloader._setup_kernel_flavor_default_entry(str(config_file))
            assert 'GRUB_DEFAULT' not in self._caplog.text
        mock_Command_run.assert_called_once_with(
            [
                'chroot',
                str(tmp_path),
                'grub2-editenv',
                '-',
                'set',
                'saved_entry=gnulinux-advanced-UUID>'
                'gnulinux-6.4.0-3-rt-advanced-UUID',
            ]
        )
        (tmp_path / 'etc' / 'default' / 'grub').write_text('GRUB_DEFAULT=0\n')
        with self._caplog.at_level(logging.WARNING):
            self.bootloader._setup_kernel_flavor_default_entry(str(config_file))
            assert 'GRUB_DEFAULT=0 is set' in self._caplog.text

    @patch('kiwi.bootloader.config.grub2.Command.run')
    def test_setup_kernel_flavor_default_entry_from_loader_entries(
        self, mock_Command_run, tmp_path
    ):
        # with menu entries according to the boot loader specification
        # the default entry is selected by the name of its file
        self._setup_kernel_flavor_root(
            tmp_path,
            [
                'bc8499a-6.4.0-9-default.conf',
                'bc8499a-6.4.0-1-rt.conf',
                'bc8499a-6.4.0-3-rt.conf',
            ],
        )
        config_file = tmp_path / 'grub.cfg'
        config_file.write_text('blscfg\n')
        self.bootloader._setup_kernel_flavor_default_entry(str(config_file))
        mock_Command_run.assert_called_once_with(
            [
                'chroot',
                str(tmp_path),
                'grub2-editenv',
                '-',
                'set',
                'saved_entry=bc8499a-6.4.0-3-rt',
            ]
        )

    @patch('kiwi.bootloader.config.grub2.Command.run')
    def test_setup_kernel_flavor_default_entry_raises(
        self, mock_Command_run, tmp_path
    ):
        self._setup_kernel_flavor_root(tmp_path, ['bc8499a-6.4.0-1-rt.conf'])
        config_file = tmp_path / 'grub.cfg'
        config_file.write_text('blscfg\n')
        with raises(KiwiBootLoaderGrubMenuEntryError):
            self.bootloader._setup_kernel_flavor_default_entry(str(config_file))
        assert not mock_Command_run.called

    @patch('kiwi.bootloader.config.grub2.Command.run')
    def test_setup_kernel_flavor_default_entry_without_flavors(
        self, mock_Command_run
    ):
        self.bootloader._setup_kernel_flavor_default_entry('grub.cfg')
        assert not mock_Command_run.called

    @patch.object(BootLoaderConfigGrub2, '_mount_system')
    @patch.object(BootLoaderConfigGrub2, '_copy_grub_config_to_efi_path')
    @patch('kiwi.bootloader.config.grub2.Command.run')
    @patch('kiwi.bootloader.config.grub2.Path.which')
    @patch('kiwi.bootloader.config.grub2.Path.create')
    @patch('kiwi.defaults.Defaults.get_vendor_grubenv')
    @patch('glob.iglob')
    def test_setup_disk_image_config(
        self,
        mock_iglob,
        mock_get_vendor_grubenv,
        mock_Path_create,
        mock_Path_which,
        mock_Command_run,
        mock_copy_grub_config_to_efi_path,
        mock_mount_system,
    ):
        self.state.get_dracut_config = Mock(
            return_value=DracutT(uefi=False, modules=[], drivers=[])
        )
        mock_iglob.return_value = ['some_entry.conf']
        mock_get_vendor_grubenv.return_value = 'grubenv'
        mock_Path_which.return_value = '/path/to/grub2-mkconfig'
        self.firmware.efi_mode = Mock(return_value='uefi')
        self.bootloader.root_filesystem_is_overlay = True
        self.bootloader.root_reference = 'root=overlay:UUID=ID'
        self.bootloader.root_mount = Mock()
        self.bootloader.root_mount.mountpoint = 'root_mount_point'
        self.bootloader.efi_mount = Mock()
        self.bootloader.efi_mount.mountpoint = 'efi_mount_point'
        self.bootloader.early_boot_script_efi = 'earlyboot.cfg'
        with patch('builtins.open', create=True) as mock_open:
            mock_open_grub = MagicMock(spec=io.IOBase)
            mock_open_menu = MagicMock(spec=io.IOBase)
            mock_open_grubenv = MagicMock(spec=io.IOBase)
            mock_open_grubenv.return_value.__enter__.return_value = iter(
                [b'# GRUB Environment Block\n', b'blsdir=/build/root\n']
            )

            def open_file(filename, mode=None):
                if filename == 'root_mount_point/boot/grub2/grub.cfg':
                    return mock_open_grub.return_value
                elif filename == 'some_entry.conf':
                    return mock_open_menu.return_value
                elif filename == 'root_mount_point/boot/grub2/grubenv':
                    return mock_open_grubenv.return_value

            mock_open.side_effect = open_file

            file_handle_grub = (
                mock_open_grub.return_value.__enter__.return_value
            )
            file_handle_menu = (
                mock_open_menu.return_value.__enter__.return_value
            )

            file_handle_grub.read.return_value = (
                'root=rootdev nomodeset console=ttyS0 console=tty0\n'
                'root=PARTUUID=xx'
            )
            file_handle_menu.read.return_value = 'options foo\nlinux unexpected/boot/vmlinuz\ninitrd /boot/initrd'
            self.bootloader.xml_state.get_build_type_bootloader_environment_variables = Mock(
                return_value=['menu_auto_hide=1']
            )
            self.bootloader.setup_disk_image_config(
                boot_options={
                    'root_device': 'rootdev',
                    'boot_device': 'bootdev',
                }
            )
            mock_mount_system.assert_called_once_with(
                None, 'rootdev', 'bootdev', None, None, None, None
            )
            os.environ.update({'GRUB_DISABLE_OS_PROBER': 'true'})
            assert mock_Command_run.call_args_list == [
                call(
                    [
                        'chroot',
                        self.bootloader.root_mount.mountpoint,
                        'grub2-editenv',
                        '-',
                        'set',
                        'menu_auto_hide=1',
                    ]
                ),
                call(
                    [
                        'chroot',
                        self.bootloader.root_mount.mountpoint,
                        'grub2-mkconfig',
                        '-o',
                        '/boot/grub2/grub.cfg',
                    ],
                    os.environ,
                ),
                call(
                    [
                        'bash',
                        '-c',
                        'cd root_mount_point/boot && rm -f boot && ln -s . boot',
                    ],
                    raise_on_error=False,
                ),
                call(
                    [
                        'chroot',
                        self.bootloader.root_mount.mountpoint,
                        'grub2-editenv',
                        '-',
                        'set',
                        'root=overlay:UUID=ID',
                    ]
                ),
                call(
                    [
                        'chroot',
                        self.bootloader.root_mount.mountpoint,
                        'grub2-editenv',
                        '-',
                        'unset',
                        'blsdir',
                    ]
                ),
            ]
            mock_copy_grub_config_to_efi_path.assert_called_once_with(
                'efi_mount_point', 'earlyboot.cfg'
            )
            file_handle_grub.write.assert_called_once_with == (
                'root=overlay:UUID=ID nomodeset console=ttyS0 console=tty0'
                '\n'
                'root=overlay:UUID=ID'
            )
            assert (
                'options some-cmdline root=UUID=foo'
                in file_handle_menu.write.call_args_list[0][0][0].split(
                    os.linesep
                )
            )
            assert (
                'linux /boot/vmlinuz'
                in file_handle_menu.write.call_args_list[1][0][0].split(
                    os.linesep
                )
            )
            assert (
                'initrd /boot/initrd'
                in file_handle_menu.write.call_args_list[1][0][0].split(
                    os.linesep
                )
            )

            self.bootloader.bootpartition = True
            file_handle_menu.reset_mock()

            self.bootloader.setup_disk_image_config(
                boot_options={
                    'root_device': 'rootdev',
                    'boot_device': 'bootdev',
                }
            )

            assert 'linux /vmlinuz' in file_handle_menu.write.call_args_list[1][
                0
            ][0].split(os.linesep)
            assert 'initrd /initrd' in file_handle_menu.write.call_args_list[1][
                0
            ][0].split(os.linesep)

            # test UKI setup
            self.state.get_dracut_config.return_value = DracutT(
                uefi=True, modules=[], drivers=[]
            )
            boot_image = Mock()
            self.bootloader.setup_disk_image_config(
                boot_options={
                    'root_device': 'rootdev',
                    'boot_device': 'bootdev',
                    'boot_image': boot_image,
                }
            )
            boot_image.create_uki.assert_called_once_with(
                'some-cmdline root=UUID=foo'
            )

            # test read-only device
            file_handle_grub.write.side_effect = OSError('readonly system')
            file_handle_menu.write.side_effect = OSError('readonly system')

            with self._caplog.at_level(logging.INFO):
                self.bootloader.setup_disk_image_config(
                    boot_options={
                        'root_device': 'rootdev',
                        'boot_device': 'bootdev',
                    }
                )
                assert 'readonly system' in self._caplog.text

    @patch.object(BootLoaderConfigGrub2, '_copy_grub_config_to_efi_path')
    def test_setup_install_image_config_standard(
        self, mock_copy_grub_config_to_efi_path
    ):
        self.firmware.efi_mode = Mock(return_value='uefi')
        self.bootloader.early_boot_script_efi = 'earlyboot.cfg'
        self.bootloader.multiboot = False
        self.bootloader.setup_install_image_config(self.mbrid)
        self.grub2.get_install_template.assert_called_once_with(
            True, False, False, True, True, kernel_count=1
        )
        mock_copy_grub_config_to_efi_path.assert_called_once_with(
            'root_dir', 'earlyboot.cfg', 'iso'
        )

    def test_setup_iso_image_config_substitute_error(self):
        self.bootloader.multiboot = True
        template = Mock()
        template.substitute = Mock()
        template.substitute.side_effect = Exception
        self.grub2.get_multiboot_iso_template = Mock(return_value=template)
        with raises(KiwiTemplateError):
            self.bootloader.setup_live_image_config(self.mbrid)

    def test_setup_install_image_config_substitute_error(self):
        self.bootloader.multiboot = True
        template = Mock()
        template.substitute = Mock()
        template.substitute.side_effect = Exception
        self.grub2.get_multiboot_install_template = Mock(return_value=template)
        with raises(KiwiTemplateError):
            self.bootloader.setup_install_image_config(self.mbrid)

    @patch('kiwi.bootloader.config.grub2.Command.run')
    @patch('kiwi.bootloader.config.base.BootLoaderConfigBase.get_boot_path')
    @patch('os.path.exists')
    def test_no_grub_installation_found(
        self, mock_exists, mock_get_boot_path, mock_command
    ):
        mock_get_boot_path.return_value = '/boot'
        self.os_exists['root_dir/usr/share/grub2/i386-pc'] = False
        self.os_exists['root_dir/usr/lib/grub2/i386-pc'] = False
        self.os_exists['root_dir/usr/share/grub/i386-pc'] = False
        self.os_exists['root_dir/usr/lib/grub/i386-pc'] = False
        self.os_exists['root_dir/usr/share/grub2/unicode.pf2'] = True

        def side_effect(arg):
            return self.os_exists[arg]

        mock_exists.side_effect = side_effect
        with raises(KiwiBootLoaderGrubDataError):
            self.bootloader.setup_disk_boot_images('0815')

    @patch('kiwi.bootloader.config.grub2.Command.run')
    @patch('kiwi.bootloader.config.base.BootLoaderConfigBase.get_boot_path')
    @patch('os.path.exists')
    @patch('kiwi.defaults.Defaults.get_grub_path')
    def test_setup_disk_boot_images_raises_font_does_not_exist(
        self, mock_get_grub_path, mock_exists, mock_get_boot_path, mock_command
    ):
        mock_get_boot_path.return_value = '/boot'
        self.bootloader.theme = 'some-theme'
        self.os_exists['root_dir/boot/grub2/fonts/unicode.pf2'] = False
        self.os_exists['root_dir/usr/share/grub2/unicode.pf2'] = False
        self.os_exists['root_dir/usr/share/grub/unicode.pf2'] = False
        self.os_exists['root_dir/usr/lib/grub2/unicode.pf2'] = False
        self.os_exists['root_dir/usr/lib/grub/unicode.pf2'] = False

        def side_effect(arg):
            return self.os_exists[arg]

        mock_exists.side_effect = side_effect
        mock_command.side_effect = Exception
        with raises(KiwiBootLoaderGrubFontError):
            self.bootloader.setup_disk_boot_images('0815')

    @patch('kiwi.bootloader.config.grub2.Command.run')
    @patch('os.path.exists')
    @patch.object(BootLoaderConfigGrub2, '_copy_theme_data_to_boot_directory')
    def test_setup_disk_boot_images_raises_grub_modules_does_not_exist(
        self, mock_copy_theme_data, mock_exists, mock_command
    ):
        Defaults.set_platform_name('x86_64')
        mock_exists.return_value = True
        self.firmware.efi_mode = Mock(return_value=False)
        mock_command.side_effect = Exception
        with raises(KiwiBootLoaderGrubModulesError):
            self.bootloader.setup_disk_boot_images('0815')

    @patch('kiwi.bootloader.config.grub2.Defaults.get_unsigned_grub_loader')
    @patch('kiwi.bootloader.config.base.BootLoaderConfigBase.get_boot_path')
    @patch('kiwi.bootloader.config.grub2.Command.run')
    @patch('kiwi.bootloader.config.grub2.Path.which')
    @patch('kiwi.bootloader.config.grub2.DataSync')
    @patch('os.path.exists')
    def test_setup_disk_boot_images_xen_guest_efi_image_needs_multiboot(
        self,
        mock_exists,
        mock_sync,
        mock_Path_which,
        mock_command,
        mock_get_boot_path,
        mock_get_unsigned_grub_loader,
    ):
        Defaults.set_platform_name('x86_64')
        mock_Path_which.return_value = '/path/to/grub2-mkimage'
        mock_get_boot_path.return_value = '/boot'
        mock_get_unsigned_grub_loader.return_value = []
        self.firmware.efi_mode = Mock(return_value='efi')
        self.bootloader.xen_guest = True
        self.os_exists['root_dir/boot/grub2/fonts/unicode.pf2'] = False
        self.os_exists['root_dir/usr/share/grub2/unicode.pf2'] = True
        self.os_exists['root_dir/usr/share/grub2/x86_64-efi'] = True
        self.os_exists['root_dir/usr/share/grub2/i386-efi'] = True
        self.os_exists['root_dir/usr/share/grub2/x86_64-xen'] = True
        self.os_exists['root_dir/usr/share/grub2/x86_64-efi/linuxefi.mod'] = (
            True
        )

        def side_effect(arg):
            return self.os_exists[arg]

        mock_exists.side_effect = side_effect

        with patch('builtins.open'):
            self.bootloader.setup_disk_boot_images('0815')

        assert mock_command.call_args_list == [
            call(
                [
                    'chroot',
                    'root_dir',
                    'grub2-mkimage',
                    '-O',
                    'x86_64-efi',
                    '-o',
                    '/boot/efi/EFI/BOOT/bootx64.efi',
                    '-c',
                    '/boot/efi/EFI/BOOT/earlyboot.cfg',
                    '-p',
                    '/boot/grub2',
                    '-d',
                    '/usr/share/grub2/x86_64-efi',
                    'ext2',
                    'iso9660',
                    'linux',
                    'echo',
                    'configfile',
                    'search_label',
                    'search_fs_file',
                    'search',
                    'search_fs_uuid',
                    'ls',
                    'normal',
                    'gzio',
                    'png',
                    'fat',
                    'gettext',
                    'font',
                    'minicmd',
                    'gfxterm',
                    'gfxmenu',
                    'all_video',
                    'xfs',
                    'btrfs',
                    'squash4',
                    'lvm',
                    'luks',
                    'gcry_rijndael',
                    'gcry_sha256',
                    'gcry_sha512',
                    'crypto',
                    'cryptodisk',
                    'test',
                    'true',
                    'loadenv',
                    'regexp',
                    'multiboot',
                    'part_gpt',
                    'part_msdos',
                    'efi_gop',
                    'linuxefi',
                ]
            )
        ]

    @patch('kiwi.bootloader.config.grub2.Defaults.get_unsigned_grub_loader')
    @patch('kiwi.bootloader.config.grub2.Command.run')
    @patch('kiwi.bootloader.config.grub2.Path.which')
    @patch('kiwi.bootloader.config.grub2.DataSync')
    @patch('os.path.exists')
    @patch('kiwi.bootloader.config.base.DiskSetup')
    def test_setup_disk_boot_images_bios_plus_efi(
        self,
        mock_DiskSetup,
        mock_exists,
        mock_sync,
        mock_Path_which,
        mock_command,
        mock_get_unsigned_grub_loader,
    ):
        mock_DiskSetup.return_value.need_boot_partition.return_value = True
        Defaults.set_platform_name('x86_64')
        mock_Path_which.return_value = '/path/to/grub2-mkimage'
        mock_get_unsigned_grub_loader.return_value = []
        data = Mock()
        mock_sync.return_value = data
        self.firmware.efi_mode = Mock(return_value='efi')
        self.os_exists['root_dir/grub2/fonts/unicode.pf2'] = False
        self.os_exists['root_dir/usr/share/grub2/unicode.pf2'] = True
        self.os_exists['root_dir/usr/share/grub2/i386-pc'] = True
        self.os_exists['root_dir/usr/share/grub2/x86_64-efi'] = True
        self.os_exists['root_dir/usr/share/grub2/i386-efi'] = True
        self.os_exists['root_dir/usr/share/grub2/x86_64-efi/linuxefi.mod'] = (
            True
        )

        def side_effect(arg):
            return self.os_exists[arg]

        mock_exists.side_effect = side_effect

        with patch('builtins.open', create=True) as mock_open:
            mock_open.return_value = MagicMock(spec=io.IOBase)
            file_handle = mock_open.return_value.__enter__.return_value
            self.bootloader.setup_disk_boot_images('0815')

            mock_open.assert_called_once_with(
                'root_dir/boot/efi/EFI/BOOT/earlyboot.cfg', 'w'
            )
            assert file_handle.write.call_args_list == [
                call('set btrfs_relative_path="yes"\n'),
                call('insmod cryptodisk\n'),
                call('insmod luks\n'),
                call('cryptomount -u 0815\n'),
                call('set root="cryptouuid/0815"\n'),
                call('search --fs-uuid --set=root 0815\n'),
                call('set prefix=($root)/grub2\n'),
                call('source ($root)/grub2/grub.cfg\n'),
            ]
        assert mock_command.call_args_list == [
            call(
                [
                    'chroot',
                    'root_dir',
                    'grub2-mkimage',
                    '-O',
                    'x86_64-efi',
                    '-o',
                    '/boot/efi/EFI/BOOT/bootx64.efi',
                    '-c',
                    '/boot/efi/EFI/BOOT/earlyboot.cfg',
                    '-p',
                    '/grub2',
                    '-d',
                    '/usr/share/grub2/x86_64-efi',
                    'ext2',
                    'iso9660',
                    'linux',
                    'echo',
                    'configfile',
                    'search_label',
                    'search_fs_file',
                    'search',
                    'search_fs_uuid',
                    'ls',
                    'normal',
                    'gzio',
                    'png',
                    'fat',
                    'gettext',
                    'font',
                    'minicmd',
                    'gfxterm',
                    'gfxmenu',
                    'all_video',
                    'xfs',
                    'btrfs',
                    'squash4',
                    'lvm',
                    'luks',
                    'gcry_rijndael',
                    'gcry_sha256',
                    'gcry_sha512',
                    'crypto',
                    'cryptodisk',
                    'test',
                    'true',
                    'loadenv',
                    'regexp',
                    'part_gpt',
                    'part_msdos',
                    'efi_gop',
                    'linuxefi',
                ]
            )
        ]
        assert mock_sync.call_args_list == [
            call(
                'root_dir/usr/share/grub2/i386-pc/',
                'root_dir/boot/grub2/i386-pc',
            ),
            call(
                'root_dir/usr/share/grub2/x86_64-efi/',
                'root_dir/boot/grub2/x86_64-efi',
            ),
            call(
                'root_dir/usr/share/grub2/i386-efi/',
                'root_dir/boot/grub2/i386-efi',
            ),
        ]
        assert data.sync_data.call_args_list == [
            call(exclude=['*.module'], options=['-a']),
            call(exclude=['*.module'], options=['-a']),
            call(exclude=['*.module'], options=['-a']),
        ]

        mock_get_unsigned_grub_loader.return_value = [
            grub_loader_type(
                'custom_grub_image', 'some-binaryname', 'bootx64.efi'
            )
        ]
        mock_command.reset_mock()

        with patch('builtins.open', create=True) as mock_open:
            mock_open.return_value = MagicMock(spec=io.IOBase)
            file_handle = mock_open.return_value.__enter__.return_value
            self.bootloader.setup_disk_boot_images('0815')

            assert file_handle.write.call_args_list == [
                call('set btrfs_relative_path="yes"\n'),
                call('insmod cryptodisk\n'),
                call('insmod luks\n'),
                call('cryptomount -u 0815\n'),
                call('set root="cryptouuid/0815"\n'),
                call('search --fs-uuid --set=root 0815\n'),
                call('set prefix=($root)/grub2\n'),
                call('source ($root)/grub2/grub.cfg\n'),
            ]
            mock_open.assert_called_once_with(
                'root_dir/boot/efi/EFI/BOOT/grub.cfg', 'w'
            )

        assert mock_command.call_args_list == [
            call(
                [
                    'cp',
                    'custom_grub_image',
                    'root_dir/boot/efi/EFI/BOOT/bootx64.efi',
                ]
            )
        ]

        self.state.get_dracut_config = Mock(
            return_value=DracutT(uefi=True, modules=[], drivers=[])
        )
        with patch('builtins.open', create=True) as mock_open:
            mock_open.return_value = MagicMock(spec=io.IOBase)
            file_handle = mock_open.return_value.__enter__.return_value
            self.bootloader.setup_disk_boot_images('0815', '0815')

            assert file_handle.write.call_args_list == [
                call('search --no-floppy --set=root --fs-uuid 0815\n'),
                call('chainloader ($root)/EFI/Linux/kiwi.efi\n'),
                call('boot\n'),
            ]
            mock_open.assert_called_once_with(
                'root_dir/boot/efi/EFI/BOOT/grub.cfg', 'w'
            )

    @patch('kiwi.bootloader.config.base.BootLoaderConfigBase.get_boot_path')
    @patch('kiwi.bootloader.config.grub2.Command.run')
    @patch('kiwi.bootloader.config.grub2.DataSync')
    @patch('os.path.exists')
    def test_setup_disk_boot_images_xen_guest(
        self, mock_exists, mock_sync, mock_command, mock_get_boot_path
    ):
        Defaults.set_platform_name('x86_64')
        mock_get_boot_path.return_value = '/boot'
        self.firmware.efi_mode = Mock(return_value='')
        self.bootloader.xen_guest = True
        self.os_exists['root_dir/boot/grub2/fonts/unicode.pf2'] = False
        self.os_exists['root_dir/usr/share/grub2/unicode.pf2'] = True
        self.os_exists['root_dir/usr/share/grub2/x86_64-xen'] = True

        def side_effect(arg):
            return self.os_exists[arg]

        mock_exists.side_effect = side_effect

        self.bootloader.setup_disk_boot_images('0815')

        assert not mock_command.called
        mock_sync.assert_called_once_with(
            'root_dir/usr/share/grub2/x86_64-xen/',
            'root_dir/boot/grub2/x86_64-xen',
        )

    @patch('kiwi.bootloader.config.base.BootLoaderConfigBase.get_boot_path')
    @patch('kiwi.bootloader.config.grub2.Command.run')
    @patch('kiwi.bootloader.config.grub2.DataSync')
    @patch('os.path.exists')
    def test_setup_disk_boot_images_ppc(
        self, mock_exists, mock_sync, mock_command, mock_get_boot_path
    ):
        Defaults.set_platform_name('ppc64le')
        mock_get_boot_path.return_value = '/boot'
        self.bootloader.arch = 'ppc64le'
        self.firmware.efi_mode = Mock(return_value='')
        self.bootloader.xen_guest = False
        self.os_exists['root_dir/boot/grub2/fonts/unicode.pf2'] = False
        self.os_exists['root_dir/usr/share/grub2/unicode.pf2'] = True

        def side_effect(arg):
            return self.os_exists[arg]

        mock_exists.side_effect = side_effect

        self.bootloader.setup_disk_boot_images('0815')

        assert not mock_command.called

    @patch('kiwi.bootloader.config.base.BootLoaderConfigBase.get_boot_path')
    @patch('kiwi.bootloader.config.grub2.Command.run')
    @patch('kiwi.bootloader.config.grub2.DataSync')
    @patch('os.path.exists')
    def test_setup_disk_boot_images_s390(
        self, mock_exists, mock_sync, mock_command, mock_get_boot_path
    ):
        Defaults.set_platform_name('s390x')
        mock_get_boot_path.return_value = '/boot'
        self.bootloader.arch = 's390x'
        self.firmware.efi_mode = Mock(return_value='')
        self.bootloader.xen_guest = False
        self.os_exists['root_dir/boot/grub2/fonts/unicode.pf2'] = False
        self.os_exists['root_dir/usr/share/grub2/unicode.pf2'] = True

        def side_effect(arg):
            return self.os_exists[arg]

        mock_exists.side_effect = side_effect

        self.bootloader.setup_disk_boot_images('0815')

        assert not mock_command.called

    @patch('kiwi.bootloader.config.base.BootLoaderConfigBase.get_boot_path')
    @patch('kiwi.bootloader.config.grub2.Command.run')
    @patch('os.path.exists')
    @patch('os.chmod')
    @patch('os.stat')
    def test_setup_disk_boot_images_bios_plus_efi_secure_boot(
        self,
        mock_stat,
        mock_chmod,
        mock_exists,
        mock_command,
        mock_get_boot_path,
    ):
        Defaults.set_platform_name('x86_64')
        mock_get_boot_path.return_value = '/boot'
        self.firmware.efi_mode = Mock(return_value='uefi')
        self.os_exists['root_dir/usr/share/grub2/i386-pc'] = True
        self.os_exists['root_dir/usr/share/grub2/x86_64-efi'] = True
        self.os_exists['root_dir/usr/share/grub2/unicode.pf2'] = True

        def side_effect(arg):
            return self.os_exists[arg]

        mock_exists.side_effect = side_effect
        self.bootloader.setup_disk_boot_images('uuid')
        with self._caplog.at_level(logging.INFO):
            assert mock_command.call_args_list == [
                call(
                    [
                        'rsync',
                        '-a',
                        '--exclude',
                        '/*.module',
                        'root_dir/usr/share/grub2/i386-pc/',
                        'root_dir/boot/grub2/i386-pc',
                    ]
                )
            ]

    @patch.object(BootLoaderConfigGrub2, '_setup_secure_boot_efi_image')
    @patch.object(BootLoaderConfigGrub2, '_get_shim_install')
    @patch.object(BootLoaderConfigGrub2, '_copy_bios_modules_to_boot_directory')
    def test_setup_disk_boot_images_secure_boot_offline(
        self,
        mock_copy_bios_modules_to_boot_directory,
        mock_get_shim_install,
        mock_setup_secure_boot_efi_image,
    ):
        # shim-install requires the disk device, in offline mode
        # the fallback setup is used even if shim-install exists
        mock_get_shim_install.return_value = 'shim-install'
        self.firmware.efi_mode = Mock(return_value='uefi')
        self.bootloader.setup_disk_boot_images('uuid', 'efi-uuid')
        assert not mock_setup_secure_boot_efi_image.called
        assert self.bootloader.boot_uuid == 'uuid'
        self.bootloader.offline = True
        self.bootloader.setup_disk_boot_images('uuid', 'efi-uuid')
        mock_setup_secure_boot_efi_image.assert_called_once_with(
            lookup_path=None, uuid='uuid', efi_uuid='efi-uuid'
        )

    def test_post_init_offline(self):
        assert self.bootloader.offline is False
        bootloader = BootLoaderConfigGrub2(
            self.state, 'root_dir', None, {'offline': True}
        )
        assert bootloader.offline is True

    def test_get_lookup_path(self):
        self.state.build_type.get_btrfs_set_default_volume = Mock(
            return_value=None
        )
        self.state.build_type.get_btrfs_root_is_snapper_snapshot = Mock(
            return_value=None
        )
        bootloader = BootLoaderConfigGrub2(
            self.state,
            'root_dir',
            None,
            {'offline': True, 'btrfs_path': lambda path: f'/@{path}'},
        )
        assert bootloader._get_lookup_path('/boot') == '/@/boot'
        # grub2 looks up paths relative to the default subvolume
        self.state.build_type.get_btrfs_set_default_volume.return_value = True
        assert bootloader._get_lookup_path('/boot') == '/boot'
        # btrfs_path is only used in offline mode
        self.state.build_type.get_btrfs_set_default_volume.return_value = None
        bootloader.offline = False
        assert bootloader._get_lookup_path('/boot') == '/boot'
        # no btrfs_path
        assert self.bootloader.btrfs_path is None
        self.bootloader.offline = True
        assert self.bootloader._get_lookup_path('/boot') == '/boot'

    @patch.object(BootLoaderConfigGrub2, '_has_btrfs_relative_path')
    def test_create_early_boot_script_for_uuid_search_btrfs_path(
        self, mock_has_btrfs_relative_path, tmp_path
    ):
        mock_has_btrfs_relative_path.return_value = False
        self.bootloader.offline = True
        self.bootloader.btrfs_path = lambda path: f'/@{path}'
        early_boot_script = tmp_path / 'grub.cfg'
        self.bootloader._create_early_boot_script_for_uuid_search(
            str(early_boot_script), 'uuid'
        )
        assert early_boot_script.read_text().endswith(
            'search --fs-uuid --set=root uuid\n'
            'set prefix=($root)/@/boot/grub2\n'
            'source ($root)/@/boot/grub2/grub.cfg\n'
        )

    @patch('kiwi.bootloader.config.grub2.BootImageBase')
    @patch('kiwi.bootloader.config.base.BootLoaderConfigBase.get_boot_path')
    @patch.object(BootLoaderConfigGrub2, '_has_btrfs_relative_path')
    @patch.object(BootLoaderConfigGrub2, '_setup_default_grub')
    def test_setup_disk_image_config_on_tree_btrfs_path(
        self,
        mock_setup_default_grub,
        mock_has_btrfs_relative_path,
        mock_get_boot_path,
        mock_BootImageBase,
        tmp_path,
    ):
        root_dir = self._setup_disk_image_config_on_tree(
            tmp_path, mock_BootImageBase
        )
        mock_get_boot_path.return_value = '/boot'
        mock_has_btrfs_relative_path.return_value = False
        self.state.get_build_type_bootloader_environment_variables = Mock(
            return_value=[]
        )
        self.firmware.efi_mode = Mock(return_value='')
        self.bootloader.offline = True
        self.bootloader.btrfs_path = lambda path: f'/@/.snapshots/1{path}'

        self.bootloader.setup_disk_image_config_on_tree(root_dir, 'splash')

        config = (tmp_path / 'boot' / 'grub2' / 'grub.cfg').read_text()
        assert (
            'linux ($root)/@/.snapshots/1/usr/lib/modules/6.12-default/vmlinuz'
        ) in config
        assert 'initrd ($root)/@/.snapshots/1/boot/initrd-6.12-default\n' in (
            config
        )
        assert (
            'set font=($root)/@/.snapshots/1/boot/grub2/fonts/unicode.pf2'
        ) in config

    def _setup_disk_image_config_on_tree(self, tmp_path, mock_BootImageBase):
        root_dir = str(tmp_path)
        (tmp_path / 'boot' / 'grub2').mkdir(parents=True)

        def get_boot_names(flavor):
            name = flavor or 'default'
            return boot_names_type(
                kernel_name=f'vmlinuz-6.12-{name}',
                initrd_name=f'initrd-6.12-{name}',
                kernel_version=f'6.12-{name}',
                kernel_filename=(
                    f'{root_dir}/usr/lib/modules/6.12-{name}/vmlinuz'
                ),
            )

        mock_BootImageBase.return_value.get_boot_names.side_effect = (
            get_boot_names
        )
        self.state.get_dracut_config = Mock(
            return_value=DracutT(uefi=False, modules=[], drivers=[])
        )
        self.bootloader.grub2 = BootLoaderTemplateGrub2()
        self.bootloader.terminal_output = 'gfxterm'
        self.bootloader.failsafe_boot = True
        return root_dir

    @patch('kiwi.bootloader.config.grub2.BootImageBase')
    @patch('kiwi.bootloader.config.base.BootLoaderConfigBase.get_boot_path')
    @patch.object(BootLoaderConfigGrub2, '_setup_default_grub')
    @patch.object(BootLoaderConfigGrub2, '_copy_grub_config_to_efi_path')
    @patch('kiwi.bootloader.config.grub2.Command.run')
    def test_setup_disk_image_config_on_tree(
        self,
        mock_Command_run,
        mock_copy_grub_config_to_efi_path,
        mock_setup_default_grub,
        mock_get_boot_path,
        mock_BootImageBase,
        tmp_path,
    ):
        root_dir = self._setup_disk_image_config_on_tree(
            tmp_path, mock_BootImageBase
        )
        mock_get_boot_path.return_value = '/boot'
        self.state.get_build_type_bootloader_environment_variables = Mock(
            return_value=['some=value']
        )
        self.firmware.efi_mode = Mock(return_value='uefi')
        self.bootloader.early_boot_script_efi = 'efi/EFI/BOOT/grub.cfg'
        self.bootloader.boot_uuid = 'rootfs-uuid'
        # blsdir from the build environment in the root tree
        (tmp_path / 'boot' / 'grub2' / 'grubenv').write_text(
            '# GRUB Environment Block\nblsdir=/build/root\n'
        )

        self.bootloader.setup_disk_image_config_on_tree(
            root_dir, 'splash root=PARTUUID=0816'
        )

        failsafe_cmdline = ' '.join(
            [
                'splash root=PARTUUID=0816',
                Defaults.get_failsafe_kernel_options(),
            ]
        )
        assert self.bootloader.cmdline == 'splash root=PARTUUID=0816'
        assert self.bootloader.cmdline_failsafe == failsafe_cmdline
        mock_setup_default_grub.assert_called_once_with(root_dir)
        assert mock_Command_run.call_args_list == [
            call(
                ['chroot', root_dir, 'grub2-editenv', '-', 'set', 'some=value']
            ),
            call(['chroot', root_dir, 'grub2-editenv', '-', 'unset', 'blsdir']),
        ]
        mock_BootImageBase.assert_called_with(self.state, root_dir, root_dir)
        config = (tmp_path / 'boot' / 'grub2' / 'grub.cfg').read_text()
        assert 'search --no-floppy --fs-uuid --set=root rootfs-uuid\n' in config
        assert (
            'linux ($root)/usr/lib/modules/6.12-default/vmlinuz '
            'splash root=PARTUUID=0816\n'
        ) in config
        assert 'initrd ($root)/boot/initrd-6.12-default\n' in config
        assert f'/vmlinuz {failsafe_cmdline}\n' in config
        mock_copy_grub_config_to_efi_path.assert_called_once_with(
            f'{root_dir}/boot/efi', 'efi/EFI/BOOT/grub.cfg'
        )

    @patch('kiwi.bootloader.config.grub2.BootImageBase')
    @patch('kiwi.bootloader.config.base.BootLoaderConfigBase.get_boot_path')
    @patch.object(BootLoaderConfigGrub2, '_setup_default_grub')
    @patch.object(BootLoaderConfigGrub2, '_copy_grub_config_to_efi_path')
    @patch('kiwi.bootloader.config.grub2.Command.run')
    def test_setup_disk_image_config_on_tree_kernel_flavors(
        self,
        mock_Command_run,
        mock_copy_grub_config_to_efi_path,
        mock_setup_default_grub,
        mock_get_boot_path,
        mock_BootImageBase,
        tmp_path,
    ):
        root_dir = self._setup_disk_image_config_on_tree(
            tmp_path, mock_BootImageBase
        )
        mock_get_boot_path.return_value = '/boot'
        self.state.get_build_type_bootloader_environment_variables = Mock(
            return_value=[]
        )
        self.state.get_build_type_bootloader_kernel_flavors = Mock(
            return_value=['default', 'kvmsmall']
        )
        self.firmware.efi_mode = Mock(return_value='')

        self.bootloader.setup_disk_image_config_on_tree(root_dir, 'splash')

        assert not mock_Command_run.called
        assert not mock_copy_grub_config_to_efi_path.called
        config = (tmp_path / 'boot' / 'grub2' / 'grub.cfg').read_text()
        assert 'search --no-floppy --file --set=root /boot/mbrid\n' in config
        assert 'linux ($root)/usr/lib/modules/6.12-default/vmlinuz' in config
        assert 'linux ($root)/usr/lib/modules/6.12-kvmsmall/vmlinuz' in config
        assert 'initrd ($root)/boot/initrd-6.12-kvmsmall\n' in config
        assert '(kvmsmall)"' in config

    @patch('kiwi.bootloader.config.grub2.BootImageBase')
    @patch('kiwi.bootloader.config.base.BootLoaderConfigBase.get_boot_path')
    @patch.object(BootLoaderConfigGrub2, '_setup_default_grub')
    def test_setup_disk_image_config_on_tree_template_error(
        self,
        mock_setup_default_grub,
        mock_get_boot_path,
        mock_BootImageBase,
        tmp_path,
    ):
        root_dir = self._setup_disk_image_config_on_tree(
            tmp_path, mock_BootImageBase
        )
        mock_get_boot_path.return_value = '/boot'
        self.bootloader.grub2 = Mock()
        self.bootloader.grub2.get_disk_template.return_value.substitute.side_effect = KeyError(
            'title'
        )
        with raises(KiwiTemplateError):
            self.bootloader.setup_disk_image_config_on_tree(root_dir, 'splash')

    @patch.object(BootLoaderConfigGrub2, '_write_disk_config_on_tree')
    @patch.object(BootLoaderConfigGrub2, '_setup_default_grub')
    @patch.object(BootLoaderConfigGrub2, '_copy_grub_config_to_efi_path')
    @patch('kiwi.bootloader.config.grub2.Command.run')
    def test_setup_disk_image_config_on_tree_uki(
        self,
        mock_Command_run,
        mock_copy_grub_config_to_efi_path,
        mock_setup_default_grub,
        mock_write_disk_config_on_tree,
    ):
        self.state.get_dracut_config = Mock(
            return_value=DracutT(uefi=True, modules=[], drivers=[])
        )
        self.state.get_build_type_bootloader_environment_variables = Mock(
            return_value=[]
        )
        self.firmware.efi_mode = Mock(return_value='uefi')
        self.bootloader.early_boot_script_efi = 'efi/EFI/BOOT/grub.cfg'
        boot_image = Mock()
        boot_image.create_uki.return_value = 'kiwi.efi'

        self.bootloader.setup_disk_image_config_on_tree(
            'staging', 'splash', boot_image
        )

        boot_image.create_uki.assert_called_once_with('splash')
        mock_Command_run.assert_called_once_with(
            ['mv', 'kiwi.efi', 'staging/boot/efi/EFI/Linux/']
        )
        assert not mock_write_disk_config_on_tree.called
        mock_copy_grub_config_to_efi_path.assert_called_once_with(
            'staging/boot/efi', 'efi/EFI/BOOT/grub.cfg'
        )

        # without boot image no UKI is created
        mock_Command_run.reset_mock()
        self.bootloader.setup_disk_image_config_on_tree('staging', 'splash')
        assert not mock_Command_run.called

    @patch('kiwi.bootloader.config.base.BootLoaderConfigBase.get_boot_path')
    @patch('kiwi.bootloader.config.grub2.Path.which')
    @patch('kiwi.bootloader.config.grub2.Command.run')
    @patch('os.path.exists')
    @patch('glob.iglob')
    @patch('os.chmod')
    @patch('os.stat')
    @patch('os.path.isfile')
    def test_setup_disk_boot_images_bios_plus_efi_secure_boot_no_shim_install(
        self,
        mock_isfile,
        mock_stat,
        mock_chmod,
        mock_glob,
        mock_exists,
        mock_command,
        mock_which,
        mock_get_boot_path,
    ):
        # we expect the copy of shim.efi and grub.efi from the fallback
        # code if no shim_install was found for building the disk image
        Defaults.set_platform_name('x86_64')
        mock_get_boot_path.return_value = '/boot'
        mock_which.return_value = None
        mock_isfile.return_value = False
        self.firmware.efi_mode = Mock(return_value='uefi')
        self.os_exists['root_dir/usr/share/grub2/i386-pc'] = True
        self.os_exists['root_dir/usr/share/grub2/x86_64-efi'] = True
        self.os_exists['root_dir/usr/share/grub2/unicode.pf2'] = True

        def side_effect(arg):
            return self.os_exists[arg]

        def side_effect_glob(arg):
            return self.glob_iglob_shim_fallback.pop()

        mock_glob.side_effect = side_effect_glob
        mock_exists.side_effect = side_effect
        with self._caplog.at_level(logging.WARNING):
            with patch('builtins.open', create=True) as mock_open:
                mock_open.return_value = MagicMock(spec=io.IOBase)
                file_handle = mock_open.return_value.__enter__.return_value
                self.bootloader.setup_disk_boot_images('uuid')

                assert file_handle.write.call_args_list == [
                    call('set btrfs_relative_path="yes"\n'),
                    call('insmod cryptodisk\n'),
                    call('insmod luks\n'),
                    call('cryptomount -u uuid\n'),
                    call('set root="cryptouuid/uuid"\n'),
                    call('search --fs-uuid --set=root uuid\n'),
                    call('set prefix=($root)/boot/grub2\n'),
                    call('source ($root)/boot/grub2/grub.cfg\n'),
                ]
                mock_open.assert_called_once_with(
                    'root_dir/boot/efi/EFI/BOOT/grub.cfg', 'w'
                )
                assert mock_command.call_args_list == [
                    call(
                        [
                            'rsync',
                            '-a',
                            '--exclude',
                            '/*.module',
                            'root_dir/usr/share/grub2/i386-pc/',
                            'root_dir/boot/grub2/i386-pc',
                        ]
                    ),
                    call(
                        [
                            'cp',
                            'root_dir/usr/lib64/efi/grub.efi',
                            'root_dir/boot/efi/EFI/BOOT/grub.efi',
                        ]
                    ),
                    call(
                        [
                            'cp',
                            'root_dir/usr/lib64/efi/shim.efi',
                            'root_dir/boot/efi/EFI/BOOT/bootx64.efi',
                        ]
                    ),
                    call(
                        [
                            'cp',
                            'root_dir/usr/lib64/efi/MokManager.efi',
                            'root_dir/boot/efi/EFI/BOOT',
                        ]
                    ),
                ]

    @patch('kiwi.bootloader.config.grub2.Defaults.get_shim_loader')
    @patch('kiwi.bootloader.config.base.BootLoaderConfigBase.get_boot_path')
    @patch('kiwi.bootloader.config.grub2.Path.which')
    @patch('kiwi.bootloader.config.grub2.Command.run')
    @patch('os.path.exists')
    @patch('glob.iglob')
    @patch('os.chmod')
    @patch('os.stat')
    @patch('os.path.isfile')
    def test_setup_disk_boot_images_bios_plus_efi_secure_boot_no_shim_at_all(
        self,
        mock_isfile,
        mock_stat,
        mock_chmod,
        mock_glob,
        mock_exists,
        mock_command,
        mock_which,
        mock_get_boot_path,
        mock_get_shim_loader,
    ):
        # we expect the copy of grub.efi from the fallback
        # code if no shim was found at all
        mock_get_shim_loader.return_value = []

        Defaults.set_platform_name('x86_64')
        mock_get_boot_path.return_value = '/boot'
        mock_which.return_value = None
        mock_isfile.return_value = False
        self.firmware.efi_mode = Mock(return_value='uefi')
        self.os_exists['root_dir/usr/share/grub2/i386-pc'] = True
        self.os_exists['root_dir/usr/share/grub2/x86_64-efi'] = True
        self.os_exists['root_dir/usr/share/grub2/unicode.pf2'] = True

        def side_effect(arg):
            return self.os_exists[arg]

        def side_effect_glob(arg):
            return self.glob_iglob_noshim_fallback.pop()

        mock_glob.side_effect = side_effect_glob
        mock_exists.side_effect = side_effect
        with self._caplog.at_level(logging.WARNING):
            with patch('builtins.open', create=True) as mock_open:
                mock_open.return_value = MagicMock(spec=io.IOBase)
                file_handle = mock_open.return_value.__enter__.return_value
                self.bootloader.setup_disk_boot_images('uuid')

                assert file_handle.write.call_args_list == [
                    call('set btrfs_relative_path="yes"\n'),
                    call('insmod cryptodisk\n'),
                    call('insmod luks\n'),
                    call('cryptomount -u uuid\n'),
                    call('set root="cryptouuid/uuid"\n'),
                    call('search --fs-uuid --set=root uuid\n'),
                    call('set prefix=($root)/boot/grub2\n'),
                    call('source ($root)/boot/grub2/grub.cfg\n'),
                ]
                mock_open.assert_called_once_with(
                    'root_dir/boot/efi/EFI/BOOT/grub.cfg', 'w'
                )
                assert mock_command.call_args_list == [
                    call(
                        [
                            'rsync',
                            '-a',
                            '--exclude',
                            '/*.module',
                            'root_dir/usr/share/grub2/i386-pc/',
                            'root_dir/boot/grub2/i386-pc',
                        ]
                    ),
                    call(
                        [
                            'cp',
                            'root_dir/usr/lib64/efi/grub.efi',
                            'root_dir/boot/efi/EFI/BOOT/bootx64.efi',
                        ]
                    ),
                ]

    @patch('kiwi.bootloader.config.base.BootLoaderConfigBase.get_boot_path')
    @patch('kiwi.bootloader.config.grub2.Defaults.get_unsigned_grub_loader')
    @patch(
        'kiwi.bootloader.config.grub2.Defaults.get_grub_platform_core_loader'
    )
    @patch('kiwi.bootloader.config.grub2.Defaults.get_grub_chrp_loader')
    @patch('kiwi.bootloader.config.grub2.Command.run')
    @patch('kiwi.bootloader.config.grub2.Path.which')
    @patch('kiwi.bootloader.config.grub2.Path.create')
    @patch('kiwi.bootloader.config.grub2.DataSync')
    @patch('os.path.exists')
    @patch('shutil.copy2')
    def test_setup_install_boot_images_ppc(
        self,
        mock_shutil_copy2,
        mock_exists,
        mock_sync,
        mock_Path_create,
        mock_Path_which,
        mock_command,
        mock_get_grub_chrp_loader,
        mock_get_grub_platform_core_loader,
        mock_get_unsigned_grub_loader,
        mock_get_boot_path,
    ):
        Defaults.set_platform_name('ppc64le')
        mock_get_grub_chrp_loader.return_value = 'grub.elf'
        mock_get_grub_platform_core_loader.return_value = None
        mock_Path_which.return_value = '/path/to/grub2-mkimage'
        mock_get_boot_path.return_value = '/boot'
        self.bootloader.arch = 'ppc64le'
        data = Mock()
        mock_sync.return_value = data
        self.firmware.efi_mode = Mock(return_value='')

        # simulate alternative boot directory to reach all code paths
        self.bootloader.boot_dir = 'boot_dir'

        self.os_exists['lookup_dir/usr/share/grub2/powerpc-ieee1275'] = True
        self.os_exists['lookup_dir/usr/share/grub2/unicode.pf2'] = True
        self.os_exists['boot_dir/boot/grub2/fonts/unicode.pf2'] = False
        self.os_exists['boot_dir/usr/share/grub2/unicode.pf2'] = True

        def side_effect(arg):
            return self.os_exists[arg]

        mock_exists.side_effect = side_effect

        with open('../data/bootinfo.txt') as chrp:
            grub2_test_chrp_boot = chrp.read()
        with patch('builtins.open', create=True) as mock_open:
            mock_open.return_value = MagicMock(spec=io.IOBase)
            file_handle = mock_open.return_value.__enter__.return_value
            self.bootloader.setup_install_boot_images(
                mbrid=self.mbrid, lookup_path="lookup_dir"
            )

            assert mock_open.call_args_list == [
                call('boot_dir/boot/grub2/earlyboot.cfg', 'w'),
                call('boot_dir/boot/grub2/powerpc-ieee1275/grub.cfg', 'w'),
                call('boot_dir/ppc/bootinfo.txt', 'w'),
                call('boot_dir/boot/grub2/loopback.cfg', 'w'),
            ]

            assert file_handle.write.call_args_list == [
                call('set btrfs_relative_path="yes"\n'),
                call('search --file --set=root /boot/0xffffffff\n'),
                call('set prefix=($root)/boot/grub2\n'),
                call('source ($root)/boot/grub2/grub.cfg\n'),
                call('set btrfs_relative_path="yes"\n'),
                call('search --file --set=root /boot/0xffffffff\n'),
                call('set prefix=($root)/boot/grub2\n'),
                call('source ($root)/boot/grub2/grub.cfg\n'),
                call(grub2_test_chrp_boot),
                call('source /boot/grub2/grub.cfg\n'),
            ]

        assert mock_command.call_args_list == [
            call(
                [
                    'chroot',
                    'root_dir',
                    'grub2-mkimage',
                    '-O',
                    'powerpc-ieee1275',
                    '-o',
                    '/usr/share/grub2/powerpc-ieee1275/grub.elf',
                    '-c',
                    '/boot/grub2/earlyboot.cfg',
                    '-p',
                    '/boot/grub2',
                    '-d',
                    '/usr/share/grub2/powerpc-ieee1275',
                    'ext2',
                    'iso9660',
                    'linux',
                    'echo',
                    'configfile',
                    'search_label',
                    'search_fs_file',
                    'search',
                    'search_fs_uuid',
                    'ls',
                    'normal',
                    'gzio',
                    'png',
                    'fat',
                    'gettext',
                    'font',
                    'minicmd',
                    'gfxterm',
                    'gfxmenu',
                    'all_video',
                    'xfs',
                    'btrfs',
                    'squash4',
                    'lvm',
                    'luks',
                    'gcry_rijndael',
                    'gcry_sha256',
                    'gcry_sha512',
                    'crypto',
                    'cryptodisk',
                    'test',
                    'true',
                    'loadenv',
                    'regexp',
                    'part_gpt',
                    'part_msdos',
                    'boot',
                ]
            )
        ]

    @patch('kiwi.bootloader.config.base.BootLoaderConfigBase.get_boot_path')
    @patch('kiwi.bootloader.config.grub2.Defaults.get_unsigned_grub_loader')
    @patch(
        'kiwi.bootloader.config.grub2.Defaults.get_grub_platform_core_loader'
    )
    @patch('kiwi.bootloader.config.grub2.Command.run')
    @patch('kiwi.bootloader.config.grub2.Path.which')
    @patch('kiwi.bootloader.config.grub2.Path.create')
    @patch('kiwi.bootloader.config.grub2.DataSync')
    @patch('os.path.exists')
    @patch('shutil.copy2')
    def test_setup_install_boot_images_efi(
        self,
        mock_shutil_copy2,
        mock_exists,
        mock_sync,
        mock_Path_create,
        mock_Path_which,
        mock_command,
        mock_get_grub_platform_core_loader,
        mock_get_unsigned_grub_loader,
        mock_get_boot_path,
    ):
        Defaults.set_platform_name('x86_64')
        mock_Path_which.return_value = '/path/to/grub2-mkimage'
        mock_get_boot_path.return_value = '/boot'
        mock_get_unsigned_grub_loader.return_value = []
        mock_get_grub_platform_core_loader.return_value = None
        data = Mock()
        mock_sync.return_value = data
        self.firmware.efi_mode = Mock(return_value='efi')

        # simulate alternative boot directory to reach all code paths
        self.bootloader.boot_dir = 'boot_dir'

        self.os_exists['boot_dir/boot/grub2/fonts/unicode.pf2'] = False
        self.os_exists['boot_dir/usr/share/grub2/unicode.pf2'] = True
        self.os_exists['root_dir/usr/share/grub2/i386-pc'] = True
        self.os_exists['boot_dir/usr/share/grub2/i386-pc'] = True
        self.os_exists['boot_dir/usr/share/grub2/i386-efi'] = True
        self.os_exists['/usr/share/grub2/i386-pc'] = True
        self.os_exists['root_dir/usr/share/grub2/x86_64-efi'] = True
        self.os_exists['root_dir/usr/share/grub2/x86_64-efi/linuxefi.mod'] = (
            True
        )
        self.os_exists['root_dir/boot/efi/'] = False
        self.os_exists['boot_dir/boot/efi/'] = False

        self.os_exists['lookup_dir/usr/share/grub2/x86_64-efi'] = True
        self.os_exists['lookup_dir/usr/share/grub2/i386-efi'] = True
        self.os_exists['lookup_dir/usr/share/grub2/i386-pc'] = True
        self.os_exists['lookup_dir/usr/share/grub2/unicode.pf2'] = True
        self.os_exists['lookup_dir/boot/efi/'] = False

        self.os_exists['boot_dir/usr/share/grub2/x86_64-efi'] = True

        def side_effect(arg):
            return self.os_exists[arg]

        mock_exists.side_effect = side_effect

        with patch('builtins.open', create=True) as mock_open:
            mock_open.return_value = MagicMock(spec=io.IOBase)
            file_handle = mock_open.return_value.__enter__.return_value
            self.bootloader.setup_install_boot_images(
                mbrid=self.mbrid, lookup_path="lookup_dir"
            )

            assert mock_open.call_args_list == [
                call('boot_dir/boot/grub2/earlyboot.cfg', 'w'),
                call('boot_dir/EFI/BOOT/earlyboot.cfg', 'w'),
                call('boot_dir/boot/grub2/loopback.cfg', 'w'),
            ]
            assert file_handle.write.call_args_list == [
                call('set btrfs_relative_path="yes"\n'),
                call('search --file --set=root /boot/0xffffffff\n'),
                call('set prefix=($root)/boot/grub2\n'),
                call('source ($root)/boot/grub2/grub.cfg\n'),
                call('set btrfs_relative_path="yes"\n'),
                call('search --file --set=root /boot/0xffffffff\n'),
                call('set prefix=($root)/boot/grub2\n'),
                call('source ($root)/boot/grub2/grub.cfg\n'),
                call('source /boot/grub2/grub.cfg\n'),
            ]
        assert mock_Path_create.call_args_list == [
            call('boot_dir/boot/grub2'),
            call('boot_dir/boot/grub2/i386-pc'),
            call('root_dir/boot/grub2'),
            call('lookup_dir/usr/share/grub2/i386-pc'),
            call('root_dir/boot/efi/EFI/BOOT/'),
            call('boot_dir/EFI/BOOT'),
            call('boot_dir/boot/grub2/x86_64-efi'),
            call('boot_dir/boot/grub2/i386-efi'),
        ]
        assert mock_command.call_args_list == [
            call(
                [
                    'chroot',
                    'root_dir',
                    'grub2-mkimage',
                    '-O',
                    'i386-pc',
                    '-o',
                    '/usr/share/grub2/i386-pc/core.img',
                    '-c',
                    '/boot/grub2/earlyboot.cfg',
                    '-p',
                    '/boot/grub2',
                    '-d',
                    '/usr/share/grub2/i386-pc',
                    'ext2',
                    'iso9660',
                    'linux',
                    'echo',
                    'configfile',
                    'search_label',
                    'search_fs_file',
                    'search',
                    'search_fs_uuid',
                    'ls',
                    'normal',
                    'gzio',
                    'png',
                    'fat',
                    'gettext',
                    'font',
                    'minicmd',
                    'gfxterm',
                    'gfxmenu',
                    'all_video',
                    'xfs',
                    'btrfs',
                    'squash4',
                    'lvm',
                    'luks',
                    'gcry_rijndael',
                    'gcry_sha256',
                    'gcry_sha512',
                    'crypto',
                    'cryptodisk',
                    'test',
                    'true',
                    'loadenv',
                    'regexp',
                    'part_gpt',
                    'part_msdos',
                    'biosdisk',
                    'vga',
                    'vbe',
                    'chain',
                    'boot',
                ]
            ),
            call(
                [
                    'bash',
                    '-c',
                    'cat lookup_dir/usr/share/grub2/i386-pc/'
                    'cdboot.img lookup_dir/usr/share/grub2/i386-pc/core.img > '
                    'lookup_dir/usr/share/grub2/i386-pc/eltorito.img',
                ]
            ),
            call(
                [
                    'chroot',
                    'root_dir',
                    'grub2-mkimage',
                    '-O',
                    'x86_64-efi',
                    '-o',
                    '/boot/efi/EFI/BOOT/bootx64.efi',
                    '-c',
                    '/boot/efi/EFI/BOOT/earlyboot.cfg',
                    '-p',
                    '/boot/grub2',
                    '-d',
                    '/usr/share/grub2/x86_64-efi',
                    'ext2',
                    'iso9660',
                    'linux',
                    'echo',
                    'configfile',
                    'search_label',
                    'search_fs_file',
                    'search',
                    'search_fs_uuid',
                    'ls',
                    'normal',
                    'gzio',
                    'png',
                    'fat',
                    'gettext',
                    'font',
                    'minicmd',
                    'gfxterm',
                    'gfxmenu',
                    'all_video',
                    'xfs',
                    'btrfs',
                    'squash4',
                    'lvm',
                    'luks',
                    'gcry_rijndael',
                    'gcry_sha256',
                    'gcry_sha512',
                    'crypto',
                    'cryptodisk',
                    'test',
                    'true',
                    'loadenv',
                    'regexp',
                    'part_gpt',
                    'part_msdos',
                    'efi_gop',
                    'linuxefi',
                ]
            ),
        ]
        assert mock_sync.call_args_list == [
            call(
                'lookup_dir/usr/share/grub2/i386-pc/',
                'boot_dir/boot/grub2/i386-pc',
            ),
            call(
                'lookup_dir/usr/share/grub2/x86_64-efi/',
                'boot_dir/boot/grub2/x86_64-efi',
            ),
            call(
                'lookup_dir/usr/share/grub2/i386-efi/',
                'boot_dir/boot/grub2/i386-efi',
            ),
        ]
        assert data.sync_data.call_args_list == [
            call(exclude=['*.module'], options=['-a']),
            call(exclude=['*.module'], options=['-a']),
            call(exclude=['*.module'], options=['-a']),
        ]
        assert mock_shutil_copy2.call_args_list == [
            call(
                'boot_dir/boot/grub2/earlyboot.cfg',
                'root_dir/boot/grub2/earlyboot.cfg',
            ),
            call(
                'root_dir/usr/share/grub2/i386-pc/core.img',
                'lookup_dir/usr/share/grub2/i386-pc/core.img',
            ),
            call(
                'boot_dir/EFI/BOOT/earlyboot.cfg',
                'root_dir/boot/efi/EFI/BOOT/earlyboot.cfg',
            ),
            call(
                'root_dir/boot/efi/EFI/BOOT/bootx64.efi',
                'boot_dir/EFI/BOOT/bootx64.efi',
            ),
        ]
        mock_get_unsigned_grub_loader.return_value = [
            grub_loader_type(
                'custom_grub_image', 'some-binaryname', 'bootx64.efi'
            )
        ]
        mock_get_grub_platform_core_loader.return_value = (
            'custom_bios_grub_image'
        )
        mock_command.reset_mock()

        with patch('builtins.open', create=True) as mock_open:
            mock_open.return_value = MagicMock(spec=io.IOBase)
            file_handle = mock_open.return_value.__enter__.return_value
            self.bootloader.setup_install_boot_images(self.mbrid)

            assert file_handle.write.call_args_list == [
                call('set btrfs_relative_path="yes"\n'),
                call('search --file --set=root /boot/0xffffffff\n'),
                call('set prefix=($root)/boot/grub2\n'),
                call('source ($root)/boot/grub2/grub.cfg\n'),
                call('source /boot/grub2/grub.cfg\n'),
            ]
            assert mock_open.call_args_list == [
                call('boot_dir/EFI/BOOT/grub.cfg', 'w'),
                call('boot_dir/boot/grub2/loopback.cfg', 'w'),
            ]

        assert mock_command.call_args_list == [
            call(
                [
                    'bash',
                    '-c',
                    'cat boot_dir/usr/share/grub2/i386-pc/'
                    'cdboot.img custom_bios_grub_image > '
                    'boot_dir/usr/share/grub2/i386-pc/eltorito.img',
                ]
            ),
            call(['cp', 'custom_grub_image', 'boot_dir/EFI/BOOT/bootx64.efi']),
        ]

        with patch('builtins.open', create=True) as mock_open:
            # Test fallback search for earlyboot if UUID and MBR ID are missing
            mock_open.return_value = MagicMock(spec=io.IOBase)
            file_handle = mock_open.return_value.__enter__.return_value
            self.bootloader._setup_efi_image(uuid=None, mbrid=None)

            assert file_handle.write.call_args_list == [
                call('set btrfs_relative_path="yes"\n'),
                call('search --file --set=root /boot/mbrid\n'),
                call('set prefix=($root)/boot/grub2\n'),
                call('source ($root)/boot/grub2/grub.cfg\n'),
            ]

        mock_get_unsigned_grub_loader.return_value = []
        self.state.get_dracut_config = Mock(
            return_value=DracutT(uefi=True, modules=[], drivers=[])
        )
        with patch('builtins.open', create=True) as mock_open:
            # Test UKI chainloader for earlyboot
            mock_open.return_value = MagicMock(spec=io.IOBase)
            file_handle = mock_open.return_value.__enter__.return_value
            self.bootloader._setup_efi_image(efi_uuid='0815')

            assert file_handle.write.call_args_list == [
                call('search --no-floppy --set=root --fs-uuid 0815\n'),
                call('chainloader ($root)/EFI/Linux/kiwi.efi\n'),
                call('boot\n'),
            ]

    @patch.object(BootLoaderConfigGrub2, '_supports_platform_modules')
    @patch('kiwi.bootloader.config.grub2.Command.run')
    @patch('os.path.exists')
    @patch('glob.iglob')
    @patch('os.chmod')
    @patch('os.stat')
    @patch('os.path.isfile')
    def test_setup_install_boot_images_efi_secure_boot(
        self,
        mock_isfile,
        mock_stat,
        mock_chmod,
        mock_glob,
        mock_exists,
        mock_command,
        mock_supports_platform_modules,
    ):
        Defaults.set_platform_name('x86_64')
        mock_supports_platform_modules.return_value = False
        mock_isfile.return_value = False
        self.os_exists['root_dir'] = True
        self.firmware.efi_mode = Mock(return_value='uefi')
        self.os_exists['root_dir/usr/share/grub2/i386-pc'] = True
        self.os_exists['root_dir/usr/share/grub2/x86_64-efi'] = True
        self.os_exists['root_dir/usr/share/grub2/unicode.pf2'] = True

        def side_effect_exists(arg):
            return self.os_exists[arg]

        def side_effect_glob(arg):
            return self.glob_iglob_shim_iso.pop()

        mock_glob.side_effect = side_effect_glob
        mock_exists.side_effect = side_effect_exists
        with self._caplog.at_level(logging.INFO):
            with patch('builtins.open', create=True) as mock_open:
                mock_open.return_value = MagicMock(spec=io.IOBase)
                file_handle = mock_open.return_value.__enter__.return_value
                self.bootloader.setup_install_boot_images(
                    self.mbrid, 'root_dir'
                )
                assert file_handle.write.call_args_list == [
                    call('set btrfs_relative_path="yes"\n'),
                    call('search --file --set=root /boot/0xffffffff\n'),
                    call('set prefix=($root)/boot/grub2\n'),
                    call('source ($root)/boot/grub2/grub.cfg\n'),
                    call('source /boot/grub2/grub.cfg\n'),
                ]
                assert mock_open.call_args_list == [
                    call('root_dir/EFI/BOOT/grub.cfg', 'w'),
                    call('root_dir/boot/grub2/loopback.cfg', 'w'),
                ]
                assert mock_command.call_args_list == [
                    call(['rsync', '-a', 'root_dir/boot/efi/', 'root_dir']),
                    call(
                        [
                            'cp',
                            'root_dir/usr/lib64/efi/grub.efi',
                            'root_dir/EFI/BOOT/grubx64.efi',
                        ]
                    ),
                    call(
                        [
                            'cp',
                            'root_dir/usr/lib64/efi/shim.efi',
                            'root_dir/EFI/BOOT/bootx64.efi',
                        ]
                    ),
                    call(
                        [
                            'cp',
                            'root_dir/usr/lib64/efi/MokManager.efi',
                            'root_dir/EFI/BOOT',
                        ]
                    ),
                ]

    @patch('kiwi.defaults.Defaults.get_grub_efi_font_directory')
    @patch.object(BootLoaderConfigGrub2, '_supports_platform_modules')
    @patch('kiwi.bootloader.config.grub2.Command.run')
    @patch('kiwi.bootloader.config.grub2.DataSync')
    @patch('os.path.exists')
    @patch('glob.iglob')
    def test_setup_install_boot_images_with_theme_from_usr_share(
        self,
        mock_glob,
        mock_exists,
        mock_sync,
        mock_command,
        mock_supports_platform_modules,
        mock_get_grub_efi_font_directory,
    ):
        Defaults.set_platform_name('x86_64')
        mock_get_grub_efi_font_directory.return_value = (
            'root_dir/boot/efi/EFI/DIST/fonts'
        )
        mock_supports_platform_modules.return_value = False
        mock_glob.return_value = [
            'root_dir/boot/grub2/themes/some-theme/background.png'
        ]
        data = Mock()
        mock_sync.return_value = data
        self.bootloader.theme = 'some-theme'
        self.os_exists['lookup_path/usr/share/grub2'] = True
        self.os_exists['lookup_path/usr/lib/grub2'] = True
        self.os_exists['lookup_path/usr/share/grub2/i386-pc'] = True
        self.os_exists['lookup_path/usr/share/grub2/themes/some-theme'] = True
        self.os_exists['lookup_path/boot/grub2/themes/some-theme'] = True
        self.os_exists['root_dir/boot/grub2/themes/some-theme'] = True
        self.os_exists['lookup_path/usr/share/grub2/unicode.pf2'] = True

        def side_effect(arg):
            return self.os_exists[arg]

        mock_exists.side_effect = side_effect

        with patch('builtins.open'):
            self.bootloader.setup_install_boot_images(
                self.mbrid, lookup_path='lookup_path'
            )

        assert mock_command.call_args_list == [
            call(
                [
                    'cp',
                    'lookup_path/usr/share/grub2/unicode.pf2',
                    'root_dir/boot/efi/EFI/DIST/fonts',
                ]
            ),
            call(
                [
                    'cp',
                    'root_dir/boot/grub2/themes/some-theme/background.png',
                    'root_dir/background.png',
                ]
            ),
            call(
                [
                    'mv',
                    'root_dir/background.png',
                    'root_dir/boot/grub2/themes/some-theme',
                ]
            ),
        ]
        assert mock_sync.call_args_list[0] == call(
            'lookup_path/usr/share/grub2/themes/some-theme',
            'root_dir/boot/grub2/themes',
        )
        assert data.sync_data.call_args_list[0] == call(options=['-a'])

    @patch('kiwi.defaults.Defaults.get_grub_efi_font_directory')
    @patch('kiwi.bootloader.config.grub2.Command.run')
    @patch('kiwi.bootloader.config.grub2.DataSync')
    @patch('os.path.exists')
    @patch('glob.iglob')
    @patch('kiwi.defaults.Defaults.get_grub_path')
    def test_setup_install_boot_images_with_theme_from_boot(
        self,
        mock_get_grub_path,
        mock_glob,
        mock_exists,
        mock_sync,
        mock_command,
        mock_get_grub_efi_font_directory,
    ):
        Defaults.set_platform_name('x86_64')
        mock_get_grub_efi_font_directory.return_value = None
        mock_glob.return_value = [
            'lookup_path/boot/grub2/themes/some-theme/background.png'
        ]
        data = Mock()
        mock_sync.return_value = data
        self.bootloader.theme = 'some-theme'

        self.os_exists['root_dir/boot/grub2/themes/some-theme'] = True
        self.os_exists['some-theme'] = False

        self.find_grub['themes/some-theme'] = 'some-theme'
        self.find_grub['i386-pc'] = 'i386-pc'
        self.find_grub['unicode.pf2'] = True

        def find_grub_data_side_effect(
            root_path, filename, raise_on_error=True
        ):
            return self.find_grub[filename]

        def side_effect(arg):
            return self.os_exists[arg]

        mock_get_grub_path.side_effect = find_grub_data_side_effect
        mock_exists.side_effect = side_effect

        with patch('builtins.open'):
            self.bootloader.setup_install_boot_images(
                self.mbrid, lookup_path='lookup_path'
            )

        assert mock_sync.call_args_list[0] == call(
            'lookup_path/boot/grub2/themes/some-theme',
            'root_dir/boot/grub2/themes',
        )
        assert data.sync_data.call_args_list[0] == call(options=['-a'])

    def _create_fedora_theme_layout(self, root):
        # grub2-breeze-theme on Fedora installs the theme to the boot
        # directory only, without a background.png
        theme = root / 'boot/grub2/themes/breeze'
        theme.mkdir(parents=True)
        (theme / 'theme.txt').write_text('theme')
        (root / 'usr/share/grub2').mkdir(parents=True)
        (root / 'usr/share/grub2/unicode.pf2').write_text('font')

    @patch('kiwi.bootloader.config.grub2.Command.run')
    @patch('kiwi.bootloader.config.grub2.DataSync')
    def test_copy_theme_data_to_boot_directory_from_boot_path(
        self, mock_DataSync, mock_Command_run, tmp_path
    ):
        # a live or install ISO, the theme data of the image root is
        # synced to the boot directory of the ISO
        lookup_path = tmp_path / 'image-root'
        self._create_fedora_theme_layout(lookup_path)
        self.bootloader.boot_dir = str(tmp_path / 'iso')
        self.bootloader.theme = 'breeze'
        self.bootloader.terminal_output = 'gfxterm'
        self.bootloader._copy_theme_data_to_boot_directory(
            str(lookup_path), 'iso'
        )
        mock_DataSync.assert_called_once_with(
            f'{lookup_path}/boot/grub2/themes/breeze',
            f'{tmp_path}/iso/boot/grub2/themes',
        )
        mock_DataSync.return_value.sync_data.assert_called_once_with(
            options=['-a']
        )

    @patch('kiwi.bootloader.config.grub2.Command.run')
    @patch('kiwi.bootloader.config.grub2.DataSync')
    def test_copy_theme_data_to_boot_directory_in_boot_path(
        self, mock_DataSync, mock_Command_run, tmp_path
    ):
        # a disk, the theme data is in place already
        self._create_fedora_theme_layout(tmp_path)
        self.bootloader.boot_dir = str(tmp_path)
        self.bootloader.theme = 'breeze'
        self.bootloader.terminal_output = 'gfxterm'
        self.bootloader._copy_theme_data_to_boot_directory(None, 'disk')
        assert not mock_DataSync.called
        assert self.bootloader.terminal_output == 'gfxterm'

    @patch('kiwi.bootloader.config.grub2.Command.run')
    @patch('kiwi.bootloader.config.grub2.Path.which')
    @patch('kiwi.bootloader.config.grub2.DataSync')
    @patch('os.path.exists')
    @patch('kiwi.defaults.Defaults.get_grub_path')
    @patch('shutil.copy2')
    @patch('os.path.isfile')
    def test_setup_install_boot_images_with_theme_not_existing(
        self,
        mock_os_path_isfile,
        mock_shutil_copy2,
        mock_get_grub_path,
        mock_exists,
        mock_sync,
        mock_Path_which,
        mock_command,
    ):
        Defaults.set_platform_name('x86_64')
        mock_os_path_isfile.return_value = False
        mock_Path_which.return_value = '/path/to/grub2-mkimage'
        self.bootloader.theme = 'some-theme'

        mock_get_grub_path.return_value = 'theme-dir'

        self.os_exists['theme-dir'] = False
        self.os_exists['root_dir/boot/grub2/themes/some-theme'] = False

        def os_path_exists(arg):
            return bool(self.os_exists.get(arg))

        mock_exists.side_effect = os_path_exists

        with patch('builtins.open'):
            with self._caplog.at_level(logging.WARNING):
                self.bootloader.setup_install_boot_images(self.mbrid)
                assert self.bootloader.terminal_input == 'console'
                assert self.bootloader.terminal_output == 'console'

    @patch.object(BootLoaderConfigGrub2, 'setup_install_boot_images')
    def test_setup_live_boot_images(self, mock_setup_install_boot_images):
        self.bootloader.setup_live_boot_images(self.mbrid)
        mock_setup_install_boot_images.assert_called_once_with(self.mbrid, None)

    def test_efi_file_exists(self, tmp_path):
        efi_boot = tmp_path / 'EFI' / 'BOOT'
        efi_boot.mkdir(parents=True)
        (efi_boot / 'BOOTX64.EFI').write_text('shim')
        assert self.bootloader._efi_file_exists(str(efi_boot / 'BOOTX64.EFI'))
        assert self.bootloader._efi_file_exists(str(efi_boot / 'bootx64.efi'))
        assert not self.bootloader._efi_file_exists(
            str(efi_boot / 'bootia32.efi')
        )
        assert not self.bootloader._efi_file_exists(
            str(tmp_path / 'does-not-exist' / 'bootx64.efi')
        )
