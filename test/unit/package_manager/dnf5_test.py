from unittest.mock import patch, call
from pytest import raises
import unittest.mock as mock

from kiwi.package_manager.dnf5 import PackageManagerDnf5

from kiwi.exceptions import KiwiRequestError
from kiwi.utils.install_progress import PackageManagerEventT


class TestPackageManagerDnf5:
    def setup(self):
        repository = mock.Mock()
        repository.root_dir = '/root-dir'

        repository.runtime_config = mock.Mock(
            return_value={
                'dnf_args': ['--config', '/root-dir/dnf.conf', '-y'],
                'command_env': ['env'],
            }
        )
        self.manager = PackageManagerDnf5(repository)

    def setup_method(self, cls):
        self.setup()

    def test_request_package(self):
        self.manager.request_package('name')
        assert self.manager.package_requests == ['name']

    def test_request_collection(self):
        self.manager.request_collection('name')
        assert self.manager.collection_requests == ['@name']

    def test_request_product(self):
        self.manager.request_product('name')
        assert self.manager.product_requests == []

    def test_request_package_exclusion(self):
        self.manager.request_package_exclusion('name')
        assert self.manager.exclude_requests == ['name']

    @patch('kiwi.command.Command.run')
    def test_setup_repository_modules(self, mock_run):
        self.manager.setup_repository_modules(
            {'disable': ['mod_c'], 'enable': ['mod_a:stream', 'mod_b']}
        )
        dnf_call_args = [
            'dnf5',
            '--config',
            '/root-dir/dnf.conf',
            '-y',
            '--installroot',
            '/root-dir',
            '--releasever=0',
        ]
        assert mock_run.call_args_list == [
            call(dnf_call_args + ['module', 'disable', 'mod_c'], ['env']),
            call(dnf_call_args + ['module', 'reset', 'mod_a'], ['env']),
            call(dnf_call_args + ['module', 'enable', 'mod_a:stream'], ['env']),
            call(dnf_call_args + ['module', 'reset', 'mod_b'], ['env']),
            call(dnf_call_args + ['module', 'enable', 'mod_b'], ['env']),
        ]

    @patch('kiwi.command.Command.call')
    @patch('kiwi.command.Command.run')
    def test_process_install_requests_bootstrap(self, mock_run, mock_call):
        self.manager.request_package('vim')
        self.manager.request_collection('collection')
        self.manager.request_package_exclusion('skipme')
        self.manager.process_install_requests_bootstrap()
        mock_run.assert_called_once_with(
            [
                'dnf5',
                '--config',
                '/root-dir/dnf.conf',
                '-y',
                '--releasever=0',
                'makecache',
            ],
            ['env'],
        )
        mock_call.assert_called_once_with(
            [
                'dnf5',
                '--config',
                '/root-dir/dnf.conf',
                '-y',
                '--installroot',
                '/root-dir',
                '--releasever=0',
                '--exclude=skipme',
                'install',
                'vim',
                '@collection',
            ],
            ['env'],
        )

    @patch('kiwi.command.Command.call')
    def test_process_install_requests(self, mock_call):
        self.manager.request_package('vim')
        self.manager.request_collection('collection')
        self.manager.request_package_exclusion('skipme')
        self.manager.process_install_requests()
        mock_call.assert_called_once_with(
            [
                'chroot',
                '/root-dir',
                'dnf5',
                '--config',
                '/dnf.conf',
                '-y',
                '--releasever=0',
                '--exclude=skipme',
                'install',
                'vim',
                '@collection',
            ],
            ['env'],
        )

    @patch('kiwi.command.Command.call')
    @patch('kiwi.command.Command.run')
    def test_process_delete_requests_force(self, mock_run, mock_call):
        self.manager.request_package('vim')
        self.manager.process_delete_requests(True)
        mock_call.assert_called_once_with(
            [
                'chroot',
                '/root-dir',
                'rpm',
                '-e',
                '--nodeps',
                '--allmatches',
                '--noscripts',
                'vim',
            ],
            ['env'],
        )

    @patch('kiwi.command.Command.call')
    @patch('kiwi.command.Command.run')
    def test_process_delete_requests_no_force(self, mock_run, mock_call):
        self.manager.request_package('vim')
        self.manager.process_delete_requests()
        mock_call.assert_called_once_with(
            [
                'chroot',
                '/root-dir',
                'dnf5',
                '--config',
                '/dnf.conf',
                '-y',
                '--releasever=0',
                '--setopt=clean_requirements_on_remove=true',
                'remove',
                'vim',
            ],
            ['env'],
        )

    @patch('kiwi.command.Command.run')
    @patch('kiwi.command.Command.call')
    def test_process_delete_requests_package_missing(self, mock_call, mock_run):
        mock_run.side_effect = Exception
        self.manager.request_package('vim')
        with raises(KiwiRequestError):
            self.manager.process_delete_requests(force=True)
        mock_run.assert_called_once_with(
            ['chroot', '/root-dir', 'rpm', '-q', 'vim']
        )

    @patch('kiwi.command.Command.call')
    def test_update(self, mock_call):
        self.manager.update()
        mock_call.assert_called_once_with(
            [
                'chroot',
                '/root-dir',
                'dnf5',
                '--config',
                '/dnf.conf',
                '-y',
                '--releasever=0',
                'upgrade',
            ],
            ['env'],
        )

    def test_process_only_required(self):
        self.manager.process_only_required()
        assert self.manager.custom_args == [
            '--setopt=install_weak_deps=False',
            '--setopt=group_package_types=mandatory',
        ]

    def test_process_plus_recommended(self):
        self.manager.process_only_required()
        self.manager.process_plus_recommended()
        assert self.manager.custom_args == [
            '--setopt=install_weak_deps=True',
            '--setopt=group_package_types=default,mandatory,conditional',
        ]
        self.manager.process_only_required()
        assert self.manager.custom_args == [
            '--setopt=install_weak_deps=False',
            '--setopt=group_package_types=mandatory',
        ]

    def test_get_progress_event(self):
        event = self.manager.get_progress_event
        assert event(
            '[  2/148] dnf5-0:5.2.18.0-7.fc43.x86_64 100% | 126.8 MiB/s'
        ) == PackageManagerEventT(
            'download', 'Downloading dnf5-0:5.2.18.0-7.fc43.x86_64', 2, 148
        )
        assert event(
            '[  1/150] Verify package files          100% | 415.0   B/s'
        ) == PackageManagerEventT('install', 'Verify package files', 1, 150)
        assert event(
            '[  3/150] Installing libgcc-0:15.3.1-1. 100% |  43.7 MiB/s'
        ) == PackageManagerEventT(
            'install',
            'Installing libgcc-0:15.3.1-1',
            3,
            150,
            '3:libgcc-0:15.3.1-1',
        )
        assert event('[ 4/9] Removing vim-2:9.1-1.fc43.x86_64 100%') == (
            PackageManagerEventT(
                'install',
                'Removing vim-2:9.1-1.fc43.x86_64',
                4,
                9,
                '4:vim-2:9.1-1.fc43.x86_64',
                True,
            )
        )
        # older dnf5 versions report a removal as Erasing
        assert event('[ 5/9] Erasing vim-2:9.1-1.fc43.x86_64 100%') == (
            PackageManagerEventT(
                'install',
                'Erasing vim-2:9.1-1.fc43.x86_64',
                5,
                9,
                '5:vim-2:9.1-1.fc43.x86_64',
                True,
            )
        )
        assert event(
            '>>> Running %post scriptlet: systemd-udev-0:258.11-1.fc43.x86_64'
        ) == PackageManagerEventT(
            'script',
            'Running %post scriptlet systemd-udev-0:258.11-1.fc43.x86_64',
            package='%post(systemd-udev-0:258.11-1.fc43.x86_64)',
        )
        assert event('>>> Finished %post scriptlet: systemd-udev') is None

    def test_split_output_line(self):
        split = self.manager.split_output_line
        bar_1 = (
            '[  1/108] dracut-kiwi-live-0:9.25.16-1. 100% | 28.4 KiB | 00m00s'
        )
        bar_2 = (
            '[  2/108] dhcp-client-12:4.4.3-9.P1.fc3 100% | 82.7 KiB | 00m01s'
        )
        # records of dnf5 >= 5.1.17 are on their own lines, a progress
        # record is complete with the elapsed time
        assert split(bar_1) == [bar_1, '']
        assert split('Transaction Summary:') == ['Transaction Summary:']
        # records of older dnf5 versions follow each other
        assert split(bar_1 + bar_2) == [bar_1, bar_2, '']
        assert split(
            '>>> Stop post-install scriptlet: lvm2-0:2.03.22-1.fc39.x86_64'
            + bar_2
        ) == [
            '>>> Stop post-install scriptlet: lvm2-0:2.03.22-1.fc39.x86_64',
            bar_2,
            '',
        ]
        assert split(
            ' Fedora 39 openh264 (From Cisco) 100% |   6.6 KiB |  00m01s'
            ' Fedora 39 - x86_64              100% |  20.8 MiB |  00m03s'
        ) == [
            ' Fedora 39 openh264 (From Cisco) 100% |   6.6 KiB |  00m01s',
            ' Fedora 39 - x86_64              100% |  20.8 MiB |  00m03s',
            '',
        ]
        # the rest of output read so far is not complete
        assert split(bar_1 + bar_2[:20]) == [bar_1, bar_2[:20]]
        assert split(bar_1[:-1]) == [bar_1[:-1]]

    @patch('kiwi.package_manager.dnf5.RpmDataBase')
    def test_post_process_install_requests_bootstrap(self, mock_RpmDataBase):
        rpmdb = mock.Mock()
        rpmdb.has_rpm.return_value = True
        mock_RpmDataBase.return_value = rpmdb
        self.manager.post_process_install_requests_bootstrap()
        rpmdb.rebuild_database.assert_called_once_with()
        rpmdb.set_database_to_image_path.assert_called_once_with()

    @patch('kiwi.package_manager.dnf5.Rpm')
    def test_clean_leftovers(self, mock_rpm):
        mock_rpm.return_value = mock.Mock()
        self.manager.clean_leftovers()
        mock_rpm.assert_called_once_with(
            '/root-dir', 'macros.kiwi-image-config'
        )
        mock_rpm.return_value.wipe_config.assert_called_once_with()
