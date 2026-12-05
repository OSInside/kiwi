import yaml
from pytest import raises
from unittest.mock import patch, Mock, MagicMock

from kiwi.exceptions import KiwiBoxDownloadError
from kiwi.boxbuild.box_import import BoxImport
from kiwi.system.kernel import kernel_type

BOX_DIR = 'HOME/.kiwi_boxes/mybox'
STAGE_DIR = f'{BOX_DIR}.import'
ROOT_DIR = '/tmp/kiwi_box_import.xxx'
SYSTEM = 'My-Box.x86_64-System.qcow2'
GRUB_CONFIG = f'{ROOT_DIR}/boot/grub2/grub.cfg'
GRUB_CONFIG_DATA = '''
insmod linux
menuentry 'My Box' {
\tsearch --no-floppy --fs-uuid --set=root abc
\tlinux\t/boot/vmlinuz-6.4.0-default root=UUID=abc console=ttyS0 quiet
\tinitrd\t/boot/initrd-6.4.0-default
}
'''


class TestBoxImport:
    def setup(self):
        with patch.dict('os.environ', {'HOME': 'HOME'}):
            self.box = BoxImport('mybox', 'x86_64', 'my_boxes.yml')

    def setup_method(self, cls):
        self.setup()

    @patch('platform.machine', return_value='aarch64')
    def test_host_arch(self, mock_machine):
        assert BoxImport('mybox', '', 'my_boxes.yml').arch == 'aarch64'

    def _import_container(self, output='', returncode=0, config_data=None):
        """
        Run import_container with podman load mocked to report the
        given output. The config file exists and contains config_data,
        if set. The box cache dir always exists, it is not checked
        """
        existing = {BOX_DIR}
        if config_data is not None:
            existing.add('my_boxes.yml')
        self.config_file = MagicMock()
        with patch(
            'os.path.exists', side_effect=lambda name: name in existing
        ), patch(
            'kiwi.boxbuild.box_import.BoxesConfig',
            return_value=Mock(config_data=config_data),
        ), patch(
            'kiwi.boxbuild.box_import.Command.run',
            return_value=Mock(
                returncode=returncode, output=output, error='issue'
            ),
        ) as self.mock_Command_run, patch(
            'builtins.open', return_value=self.config_file
        ) as self.mock_open:
            return self.box.import_container('box.oci.tar')

    def test_import_container(self):
        assert self._import_container(
            output='Getting image source signatures\nLoaded image: some:1\n'
        ) == ('some:1')
        self.mock_Command_run.assert_called_once_with(
            ['sudo', 'podman', 'load', '-i', 'box.oci.tar'],
            raise_on_error=False,
        )
        assert self._written_config() == {
            'box': [
                {
                    'name': 'mybox',
                    'mem_mb': '8096M',
                    'processors': 4,
                    'console': 'hvc0',
                    'arch': [
                        {
                            'name': 'x86_64',
                            'cmdline': [],
                            'boxfiles': [],
                            'use_initrd': False,
                            'container': 'some:1',
                        }
                    ],
                }
            ]
        }

    def test_import_container_into_imported_vm_box(self):
        # the container is added to the box imported as VM before
        mybox = {'name': 'mybox', 'arch': [self._arch_entry()]}
        self._import_container(
            output='Loaded image(s): some:1\n', config_data={'box': [mybox]}
        )
        assert self._written_config() == {
            'box': [
                {
                    'name': 'mybox',
                    'arch': [dict(self._arch_entry(), container='some:1')],
                }
            ]
        }

    def test_import_container_configured_for_download(self):
        arch = dict(self._arch_entry(), source='obs://some')
        with raises(KiwiBoxDownloadError) as issue:
            self._import_container(
                config_data={'box': [{'name': 'mybox', 'arch': [arch]}]}
            )
        assert 'is configured for download' in format(issue.value)
        assert not self.mock_Command_run.called

    def test_import_container_load_failed(self):
        with raises(KiwiBoxDownloadError) as issue:
            self._import_container(returncode=125)
        assert format(issue.value) == (
            'Failed to load box container from box.oci.tar: issue'
        )
        assert not self.mock_open.called

    def test_import_container_not_one_image(self):
        for output in ['', 'Loaded image(s): some:1,other:2\n']:
            with raises(KiwiBoxDownloadError) as issue:
                self._import_container(output=output)
            assert 'Expected one image in box.oci.tar' in format(issue.value)
            assert not self.mock_open.called

    def _import_system(
        self,
        system_file=f'/path/to/{SYSTEM}',
        config_data=None,
        box_dir_exists=False,
        labels=None,
        kernel=True,
    ):
        """
        Run import_system with all external operations mocked.
        The config file exists and contains config_data, if set.
        The partitions of the system image have the given labels,
        the root partition contains a kernel, if kernel is set,
        an initrd in the SUSE naming scheme and a grub config
        """
        existing = {f'{ROOT_DIR}/boot/initrd-6.4.0-default'}
        if config_data is not None:
            existing.add('my_boxes.yml')
        if box_dir_exists:
            existing.add(BOX_DIR)
        labels = labels or {'1': '', '2': 'EFI', '3': 'ROOT'}
        temp_dir = MagicMock()
        temp_dir.__enter__.return_value = ROOT_DIR
        kernel_lookup = Mock()
        kernel_lookup.get_kernel.return_value = (
            kernel_type(
                name='vmlinuz-6.4.0-default',
                filename=f'{ROOT_DIR}/boot/vmlinuz-6.4.0-default',
                version='6.4.0-default',
            )
            if kernel
            else None
        )
        self.block_ids = []

        def block_id(device, sudo=False):
            self.block_ids.append((device, sudo))
            return Mock(get_label=Mock(return_value=labels[device[-1]]))

        self.config_file = MagicMock()
        with patch(
            'os.path.exists', side_effect=lambda name: name in existing
        ), patch('os.getuid', return_value=1000), patch(
            'os.getgid', return_value=100
        ), patch(
            'glob.glob',
            return_value=[f'/dev/nbd1p{number}' for number in labels],
        ), patch(
            'kiwi.boxbuild.box_import.BoxesConfig',
            return_value=Mock(config_data=config_data),
        ), patch(
            'kiwi.boxbuild.box_import.BlockID', side_effect=block_id
        ), patch(
            'kiwi.boxbuild.box_import.TemporaryDirectory',
            return_value=temp_dir,
        ), patch(
            'kiwi.boxbuild.box_import.Kernel', return_value=kernel_lookup
        ) as self.mock_Kernel, patch.object(
            BoxImport, '_get_free_nbd_device', return_value='/dev/nbd1'
        ), patch(
            'kiwi.boxbuild.box_import.Path'
        ) as self.mock_Path, patch(
            'kiwi.boxbuild.box_import.Command.run',
            side_effect=self._command_run({GRUB_CONFIG: GRUB_CONFIG_DATA}),
        ) as self.mock_Command_run, patch(
            'builtins.open', return_value=self.config_file
        ) as self.mock_open:
            self.box.import_system(system_file)

    def _command_run(self, root_files):
        """
        Command.run side effect for the given root owned files,
        read by sudo cat and listed by sudo ls
        """

        def command_run(command, raise_on_error=True):
            if command[:2] == ['sudo', 'cat']:
                return Mock(
                    returncode=0 if command[2] in root_files else 1,
                    output=root_files.get(command[2], ''),
                )
            if command[:2] == ['sudo', 'ls']:
                return Mock(
                    returncode=0,
                    output='\n'.join(
                        name.replace(f'{command[3]}/', '')
                        for name in root_files
                        if name.startswith(f'{command[3]}/')
                    ),
                )
            return Mock(returncode=0, output='')

        return command_run

    def _commands(self):
        return [
            run_call.args[0]
            for run_call in self.mock_Command_run.call_args_list
        ]

    def _written_config(self):
        self.mock_open.assert_called_once_with('my_boxes.yml', 'w')
        handle = self.config_file.__enter__.return_value
        return yaml.safe_load(
            ''.join(
                write_call.args[0] for write_call in handle.write.call_args_list
            )
        )

    def _arch_entry(self, arch='x86_64', cmdline=None):
        return {
            'name': arch,
            'cmdline': cmdline or ['root=UUID=abc', 'quiet'],
            'boxfiles': [SYSTEM],
            'use_initrd': True,
        }

    def test_import_system(self):
        self._import_system()
        assert self._commands() == [
            [
                'cp',
                '--reflink=auto',
                '--sparse=always',
                f'/path/to/{SYSTEM}',
                f'{STAGE_DIR}/{SYSTEM}',
            ],
            ['sudo', 'modprobe', 'nbd'],
            [
                'sudo',
                'qemu-nbd',
                '--read-only',
                '--format=qcow2',
                '--connect=/dev/nbd1',
                f'{STAGE_DIR}/{SYSTEM}',
            ],
            ['sudo', 'blockdev', '--rereadpt', '/dev/nbd1'],
            ['sudo', 'udevadm', 'settle'],
            # the root partition is the partition labeled ROOT
            ['sudo', 'mount', '-o', 'ro', '/dev/nbd1p3', ROOT_DIR],
            [
                'sudo',
                'cp',
                '-L',
                f'{ROOT_DIR}/boot/vmlinuz-6.4.0-default',
                f'{STAGE_DIR}/kernel.x86_64',
            ],
            ['sudo', 'chown', '1000:100', f'{STAGE_DIR}/kernel.x86_64'],
            [
                'sudo',
                'cp',
                '-L',
                f'{ROOT_DIR}/boot/initrd-6.4.0-default',
                f'{STAGE_DIR}/initrd.x86_64',
            ],
            ['sudo', 'chown', '1000:100', f'{STAGE_DIR}/initrd.x86_64'],
            # the kernel command line is read from the grub config
            ['sudo', 'cat', GRUB_CONFIG],
            ['sudo', 'umount', ROOT_DIR],
            ['sudo', 'qemu-nbd', '--disconnect', '/dev/nbd1'],
            # the staged box replaces the box in the cache
            ['mv', STAGE_DIR, BOX_DIR],
        ]
        assert self.block_ids == [
            ('/dev/nbd1p1', True),
            ('/dev/nbd1p2', True),
            ('/dev/nbd1p3', True),
        ]
        self.mock_Kernel.assert_called_once_with(ROOT_DIR)
        self.mock_Path.wipe.assert_any_call(BOX_DIR)
        # a new config file is created with the box entry, the
        # console option of the grub config is not taken over
        assert self._written_config() == {
            'box': [
                {
                    'name': 'mybox',
                    'mem_mb': '8096M',
                    'processors': 4,
                    'console': 'hvc0',
                    'arch': [self._arch_entry()],
                }
            ]
        }

    def test_import_system_partitions_in_numeric_order(self):
        self._import_system(labels={'10': 'ROOT', '2': 'ROOT', '1': ''})
        assert [device for device, sudo in self.block_ids] == [
            '/dev/nbd1p1',
            '/dev/nbd1p2',
        ]
        assert ['sudo', 'mount', '-o', 'ro', '/dev/nbd1p2', ROOT_DIR] in (
            self._commands()
        )

    def test_import_system_without_qcow2_suffix(self):
        self._import_system(system_file='/path/to/My-Box.x86_64-System')
        assert self._commands()[0][-1] == f'{STAGE_DIR}/{SYSTEM}'

    def test_import_system_into_config(self):
        other = {
            'name': 'other',
            'mem_mb': '4096M',
            'console': 'hvc0',
            'arch': [self._arch_entry()],
        }
        mybox = {
            'name': 'mybox',
            'mem_mb': '2048M',
            'console': 'ttyS0',
            'arch': [
                self._arch_entry(arch='aarch64'),
                dict(
                    self._arch_entry(cmdline=['root=/dev/vda1']),
                    container='some:1',
                ),
            ],
        }
        # the system image of a box imported before is replaced for
        # its arch, its container, other arch entries and the box
        # settings are kept
        self._import_system(
            config_data={'box': [other, mybox]}, box_dir_exists=True
        )
        assert self._written_config() == {
            'box': [
                other,
                {
                    'name': 'mybox',
                    'mem_mb': '2048M',
                    'console': 'ttyS0',
                    'arch': [
                        self._arch_entry(arch='aarch64'),
                        dict(self._arch_entry(), container='some:1'),
                    ],
                },
            ]
        }

    def test_import_system_configured_for_download(self):
        arch = dict(self._arch_entry(), source='obs://some')
        with raises(KiwiBoxDownloadError) as issue:
            self._import_system(
                config_data={'box': [{'name': 'mybox', 'arch': [arch]}]}
            )
        assert 'is configured for download' in format(issue.value)
        assert not self.mock_Command_run.called
        assert not self.mock_open.called

    def test_import_system_box_dir_of_other_box(self):
        # the box cache dir exists, but the box was not imported
        with raises(KiwiBoxDownloadError) as issue:
            self._import_system(config_data={'box': []}, box_dir_exists=True)
        assert 'belongs to another box' in format(issue.value)
        assert not self.mock_Command_run.called

    def test_import_system_no_root_partition(self):
        with raises(KiwiBoxDownloadError) as issue:
            self._import_system(labels={'1': 'EFI', '2': ''})
        assert format(issue.value) == (
            'No partition with filesystem label ROOT found in the box'
        )
        # the image is disconnected and the stage dir deleted on error
        assert self._commands()[-1] == [
            'sudo',
            'qemu-nbd',
            '--disconnect',
            '/dev/nbd1',
        ]
        assert self.mock_Path.wipe.call_args_list[-1].args == (STAGE_DIR,)
        assert not self.mock_open.called

    def test_import_system_kernel_not_found(self):
        with raises(KiwiBoxDownloadError) as issue:
            self._import_system(kernel=False)
        assert format(issue.value) == 'No kernel found in the box'
        assert self._commands()[-2:] == [
            ['sudo', 'umount', ROOT_DIR],
            ['sudo', 'qemu-nbd', '--disconnect', '/dev/nbd1'],
        ]
        assert ['mv', STAGE_DIR, BOX_DIR] not in self._commands()

    def _grub_kernel_options(self, root_files, kernel_version='6.4.0-default'):
        with patch(
            'kiwi.boxbuild.box_import.Command.run',
            side_effect=self._command_run(root_files),
        ):
            return self.box._get_grub_kernel_options(ROOT_DIR, kernel_version)

    def test_get_grub_kernel_options_of_kernel(self):
        # the menu entry of the kernel is taken, not the first one
        grub_config = '''
menuentry 'old' {
  linux /boot/vmlinuz-6.3.0-default root=UUID=abc old
}
menuentry 'new' {
  linuxefi /boot/vmlinuz-6.4.0-default root=UUID=abc new
}
'''
        assert self._grub_kernel_options({GRUB_CONFIG: grub_config}) == [
            'root=UUID=abc',
            'new',
        ]

    def test_get_grub_kernel_options_first_entry(self):
        grub_config = '''
menuentry 'box' {
  linux /vmlinuz root=UUID=abc first
}
menuentry 'other' {
  linux /vmlinuz root=UUID=abc second
}
'''
        # grub data in boot/grub, e.g on Debian based distributions
        assert self._grub_kernel_options(
            {f'{ROOT_DIR}/boot/grub/grub.cfg': grub_config}
        ) == ['root=UUID=abc', 'first']

    def test_get_grub_kernel_options_bls(self):
        entries = f'{ROOT_DIR}/boot/loader/entries'
        assert self._grub_kernel_options(
            {
                GRUB_CONFIG: 'insmod blscfg\nblscfg\n',
                f'{entries}/id-6.3.0-default.conf': 'options old\n',
                f'{entries}/id-6.4.0-default.conf': (
                    'title Box\n'
                    'linux /vmlinuz-6.4.0-default\n'
                    'options root=UUID=abc ro\n'
                ),
            }
        ) == ['root=UUID=abc', 'ro']

    def test_get_grub_kernel_options_not_found(self):
        entries = f'{ROOT_DIR}/boot/loader/entries'
        for root_files in [
            {GRUB_CONFIG: 'set timeout=10\n'},
            {GRUB_CONFIG: 'blscfg\n'},
            {
                GRUB_CONFIG: 'blscfg\n',
                f'{entries}/id-6.4.0-default.conf': 'title Box\n',
            },
        ]:
            with raises(KiwiBoxDownloadError) as issue:
                self._grub_kernel_options(root_files)
            assert format(issue.value) == (
                'No kernel options for kernel 6.4.0-default found '
                'in the grub config of the box'
            )

    def test_get_grub_kernel_options_no_grub_config(self):
        with raises(KiwiBoxDownloadError) as issue:
            self._grub_kernel_options({})
        assert format(issue.value) == 'No grub config found in the box'

    def test_get_kernel_cmdline(self):
        with patch.object(
            BoxImport,
            '_get_grub_kernel_options',
            return_value=['console=hvc0', 'ro', '$kernelopts', 'quiet'],
        ) as mock_get_grub_kernel_options:
            # without a root option, the root partition is set
            assert self.box._get_kernel_cmdline(
                ROOT_DIR, '6.4.0-default', '3'
            ) == ['root=/dev/vda3', 'ro', 'quiet']
        mock_get_grub_kernel_options.assert_called_once_with(
            ROOT_DIR, '6.4.0-default'
        )

    def test_get_initrd_file_initramfs(self):
        with patch(
            'os.path.exists',
            lambda name: name == f'{ROOT_DIR}/boot/initramfs-6.4.img',
        ):
            assert self.box._get_initrd_file(ROOT_DIR, '6.4') == (
                f'{ROOT_DIR}/boot/initramfs-6.4.img'
            )

    def test_get_initrd_file_not_found(self):
        with patch('os.path.exists', return_value=False):
            with raises(KiwiBoxDownloadError) as issue:
                self.box._get_initrd_file(ROOT_DIR, '6.4')
        assert (
            format(issue.value) == 'No initrd for kernel 6.4 found in the box'
        )

    @patch('glob.glob')
    def test_get_free_nbd_device(self, mock_glob):
        mock_glob.return_value = [
            '/sys/block/nbd10',
            '/sys/block/nbd2',
            '/sys/block/nbd0',
        ]
        with patch(
            'os.path.exists', lambda name: name == '/sys/block/nbd0/pid'
        ):
            assert self.box._get_free_nbd_device() == '/dev/nbd2'
        with patch('os.path.exists', return_value=True):
            with raises(KiwiBoxDownloadError):
                self.box._get_free_nbd_device()
