from unittest.mock import patch, Mock, call
from pytest import raises

from kiwi.package_manager.supermin import PackageManagerSupermin

from kiwi.exceptions import KiwiRequestError


class TestPackageManagerSupermin:
    def setup(self):
        repository = Mock()
        repository.root_dir = '/root-dir'
        repository.runtime_config = Mock(
            return_value={'command_env': {'LANG': 'C'}}
        )
        self.manager = PackageManagerSupermin(repository)

    def setup_method(self, cls):
        self.setup()

    def test_request_package(self):
        self.manager.request_package('name')
        assert self.manager.package_requests == ['name']

    def test_request_collection(self):
        with raises(KiwiRequestError):
            self.manager.request_collection('name')

    def test_request_product(self):
        with raises(KiwiRequestError):
            self.manager.request_product('name')

    def test_request_package_exclusion(self):
        with raises(KiwiRequestError):
            self.manager.request_package_exclusion('name')

    def test_setup_repository_modules(self):
        self.manager.setup_repository_modules({})

    @patch('kiwi.command.Command.run')
    def test_process_install_requests_bootstrap_package_not_installed(
        self, mock_run
    ):
        mock_run.return_value = Mock(
            output='bash-5.2-1.1.x86_64\n'
            'no package provides lvm2\n'
            'glibc-2.40-1.1.x86_64\n'
            'no package provides no-such-package\n'
        )
        self.manager.request_package('bash')
        self.manager.request_package('lvm2')
        self.manager.request_package('libc.so.6()(64bit)')
        self.manager.request_package('no-such-package')
        with raises(KiwiRequestError) as issue:
            self.manager.process_install_requests_bootstrap()
        assert 'lvm2, no-such-package' in str(issue.value)
        mock_run.assert_called_once_with(
            [
                'rpm',
                '-q',
                '--whatprovides',
                'bash',
                'lvm2',
                'libc.so.6()(64bit)',
                'no-such-package',
            ],
            {'LANG': 'C'},
            raise_on_error=False,
        )

    @patch('kiwi.package_manager.supermin.Rpm')
    @patch('kiwi.command.Command.run')
    @patch('kiwi.package_manager.supermin.Temporary')
    @patch('kiwi.command.Command.call')
    def test_process_install_requests_bootstrap(
        self, mock_call, mock_Temporary, mock_run, mock_Rpm
    ):
        mock_run.return_value = Mock(output='vim-9.2-1.1.x86_64\n')
        mock_Rpm.return_value.expand_query.return_value = (
            '/usr/lib/sysimage/rpm'
        )
        prepare_dir = Mock()
        prepare_dir.name = '/var/tmp/prepare'
        build_dir = Mock()
        build_dir.name = '/build-root'
        mock_Temporary.return_value.new_dir.side_effect = [
            prepare_dir,
            build_dir,
        ]
        self.manager.request_package('vim')
        self.manager.request_package('bash')
        self.manager.process_install_requests_bootstrap()
        assert mock_Temporary.call_args_list == [
            call(prefix='kiwi_supermin.'),
            call(path='/', prefix='kiwi_supermin_root.'),
        ]
        mock_call.assert_called_once_with(
            [
                'bash',
                '-c',
                'supermin --prepare --use-installed '
                '-o /var/tmp/prepare vim bash && '
                'supermin --build --include-packagelist -f chroot '
                '-o /build-root /var/tmp/prepare && '
                'rsync --archive --hard-links --acls --xattrs '
                '--keep-dirlinks --exclude /packagelist '
                # the rpm database of the build host is not synced
                "--exclude '/usr/lib/sysimage/rpm/*' "
                '/build-root/ /root-dir/',
            ],
            {'LANG': 'C'},
        )
        # the rpm database location is queried on the build host
        mock_Rpm.assert_called_once_with()
        mock_Rpm.return_value.expand_query.assert_called_once_with('%_dbpath')
        assert self.manager.package_requests == []

    @patch.object(PackageManagerSupermin, '_create_rpm_database')
    def test_post_process_install_requests_bootstrap(
        self, mock_create_rpm_database, tmp_path
    ):
        (tmp_path / 'packagelist').write_text('bash-5.2-1.1.x86_64\n')
        prepare_dir = Mock()
        build_dir = Mock()
        build_dir.name = str(tmp_path)
        self.manager.prepare_dir = prepare_dir
        self.manager.build_dir = build_dir
        self.manager.post_process_install_requests_bootstrap()
        assert self.manager.supermin_packages == ['bash-5.2-1.1.x86_64']
        mock_create_rpm_database.assert_called_once_with()
        prepare_dir.cleanup.assert_called_once_with()
        build_dir.cleanup.assert_called_once_with()
        assert self.manager.prepare_dir is None
        assert self.manager.build_dir is None

    @patch('kiwi.package_manager.supermin.Temporary')
    @patch('kiwi.command.Command.run')
    def test_create_rpm_database(self, mock_run, mock_Temporary):
        rpmdb_dir = Mock()
        rpmdb_dir.name = '/var/tmp/rpmdb'
        mock_Temporary.return_value.new_dir.return_value = rpmdb_dir
        self.manager.supermin_packages = [
            'bash-5.2-1.1.x86_64',
            'glibc-2.40-1.1.x86_64',
            'vim-1:9.2-1.1.x86_64',
        ]
        query_format = (
            '%{NAME}-%{EPOCHNUM}:%{VERSION}-%{RELEASE}'
            '%|ARCH?{.%{ARCH}}:{}|\\n'
        )

        def rpm(command, custom_env=None):
            if command[-3:] == ['-qa', '--qf', query_format]:
                if command[1:3] == ['--root', '/root-dir']:
                    # e.g. from a derived container image
                    return Mock(
                        output='bash-0:5.2-1.1.x86_64\n'
                        'glibc-0:2.38-1.1.x86_64\n'
                        'base-0:1.0-1.1.noarch\n'
                    )
                return Mock(
                    output='bash-0:5.2-1.1.x86_64\n'
                    'glibc-0:2.40-1.1.x86_64\n'
                    'vim-1:9.2-1.1.x86_64\n'
                    'gpg-pubkey-0:29b700a4-6a17fa38\n'
                    'zypper-0:1.14-1.1.x86_64\n'
                )
            return Mock(output='')

        mock_run.side_effect = rpm
        self.manager._create_rpm_database()
        rpm_erase = [
            '-e',
            '--justdb',
            '--nodeps',
            '--noscripts',
            '--notriggers',
        ]
        assert mock_run.call_args_list == [
            call(['rpm', '--root', '/root-dir', '-qa', '--qf', query_format]),
            # glibc was replaced by supermin
            call(
                ['rpm', '--root', '/root-dir']
                + rpm_erase
                + ['glibc-2.38-1.1.x86_64']
            ),
            call(
                [
                    'bash',
                    '-c',
                    'set -o pipefail; rpmdb --exportdb | '
                    'rpmdb --dbpath /var/tmp/rpmdb --importdb',
                ]
            ),
            call(
                ['rpm', '--dbpath', '/var/tmp/rpmdb', '-qa', '--qf']
                + [query_format]
            ),
            # only glibc and vim are new in the root tree
            call(
                ['rpm', '--dbpath', '/var/tmp/rpmdb']
                + rpm_erase
                + [
                    'bash-5.2-1.1.x86_64',
                    'gpg-pubkey-29b700a4-6a17fa38',
                    'zypper-1.14-1.1.x86_64',
                ]
            ),
            call(
                [
                    'bash',
                    '-c',
                    'set -o pipefail; '
                    'rpmdb --dbpath /var/tmp/rpmdb --exportdb | '
                    'rpmdb --root /root-dir --importdb',
                ]
            ),
        ]
        rpmdb_dir.cleanup.assert_called_once_with()

    @patch('kiwi.command.Command.run')
    def test_create_rpm_database_nothing_new(self, mock_run):
        self.manager.supermin_packages = ['bash-5.2-1.1.x86_64']
        mock_run.return_value = Mock(output='bash-0:5.2-1.1.x86_64\n')
        self.manager._create_rpm_database()
        assert mock_run.call_count == 1

    def _setup_root(self, tmp_path, rpmlua=True):
        root_dir = tmp_path / 'root'
        (root_dir / 'usr' / 'bin').mkdir(parents=True)
        if rpmlua:
            (root_dir / 'usr' / 'bin' / 'rpmlua').touch()
        self.manager.supermin_packages = [
            'glibc-2.40-1.1.x86_64',
            'libacl1-2.4.0-1.1.x86_64',
            'shadow-4.17.2-1.1.x86_64',
            'vim-1:9.2-1.1.x86_64',
        ]
        shared_dir = tmp_path / 'shared'
        shared_dir.mkdir()
        self.manager.root_dir = str(root_dir)
        self.manager.repository.shared_location = str(shared_dir)
        return root_dir

    @staticmethod
    def _rpm_output(packages):
        output = ''
        for name, scriptlets in packages:
            output += f'@@kiwi-package@@{name}\n'
            for tag in ('PRETRANS', 'PREIN', 'POSTIN', 'POSTTRANS'):
                program, body = scriptlets.get(tag, ([], ''))
                output += '@@kiwi-scriptlet@@{0}\n{1}\n{2}\n'.format(
                    tag, ''.join(f'{p}\t' for p in program), body
                )
        return output

    @patch('kiwi.command.Command.call')
    @patch('kiwi.command.Command.run')
    def test_process_install_requests(self, mock_run, mock_call, tmp_path):
        root_dir = self._setup_root(tmp_path)
        mock_run.return_value = Mock(
            output=self._rpm_output(
                [
                    ('glibc', {'POSTIN': (['<lua>'], 'posix.mkdir("/x")')}),
                    ('libacl1', {'POSTIN': (['/sbin/ldconfig'], '')}),
                    ('vim', {}),
                    (
                        'shadow',
                        {
                            'PREIN': (['/bin/sh', '-e'], 'echo pre\n'),
                            'POSTIN': ([], 'echo post'),
                            'POSTTRANS': (['/bin/sh'], 'echo posttrans'),
                            'PRETRANS': (['/bin/sh'], 'echo pretrans'),
                        },
                    ),
                ]
            )
        )
        self.manager.request_package('vim')
        self.manager.request_package('shadow')
        self.manager.request_package('not-a-package-name')
        self.manager.process_install_requests()

        # scriptlets from the root tree rpm database, dependencies
        # first, then requested packages in request order
        assert mock_run.call_args[0][0][:3] == ['rpm', '--root', str(root_dir)]
        assert mock_run.call_args[0][0][-4:] == [
            'glibc-2.40-1.1.x86_64',
            'libacl1-2.4.0-1.1.x86_64',
            'vim-1:9.2-1.1.x86_64',
            'shadow-4.17.2-1.1.x86_64',
        ]
        scriptlet_dir = self.manager.scriptlet_dir.name
        runner = f'{scriptlet_dir}/kiwi_supermin_scriptlets.sh'
        mock_call.assert_called_once_with(
            ['chroot', str(root_dir), 'bash', runner], {'LANG': 'C'}
        )
        with open(runner) as script:
            assert script.read().splitlines() == [
                '#!/bin/bash',
                "echo 'Running %pretrans(shadow)'",
                f'/bin/sh {scriptlet_dir}/00001-shadow.pretrans 1 || '
                'echo "warning: %pretrans(shadow) scriptlet failed, '
                'exit status $?"',
                "echo 'Running %post(glibc)'",
                f'rpmlua {scriptlet_dir}/00002-glibc.post 1 || '
                'echo "warning: %post(glibc) scriptlet failed, '
                'exit status $?"',
                "echo 'Running %post(libacl1)'",
                '/sbin/ldconfig || '
                'echo "warning: %post(libacl1) scriptlet failed, '
                'exit status $?"',
                "echo 'Running %pre(shadow)'",
                f'/bin/sh -e {scriptlet_dir}/00004-shadow.pre 1 || '
                'echo "warning: %pre(shadow) scriptlet failed, '
                'exit status $?"',
                "echo 'Running %post(shadow)'",
                f'/bin/sh {scriptlet_dir}/00005-shadow.post 1 || '
                'echo "warning: %post(shadow) scriptlet failed, '
                'exit status $?"',
                "echo 'Running %posttrans(shadow)'",
                f'/bin/sh {scriptlet_dir}/00006-shadow.posttrans 1 || '
                'echo "warning: %posttrans(shadow) scriptlet failed, '
                'exit status $?"',
            ]
        with open(f'{scriptlet_dir}/00004-shadow.pre') as scriptlet:
            assert scriptlet.read() == 'echo pre\n'
        with open(f'{scriptlet_dir}/00002-glibc.post') as scriptlet:
            assert scriptlet.read() == 'posix.mkdir("/x")'
        assert self.manager.package_requests == []

        # supermin can not install into an existing root tree
        self.manager.request_package('vim')
        with raises(KiwiRequestError):
            self.manager.process_install_requests()

    @patch('kiwi.command.Command.run')
    def test_process_install_requests_lua_without_rpmlua(
        self, mock_run, tmp_path
    ):
        self._setup_root(tmp_path, rpmlua=False)
        mock_run.return_value = Mock(
            output=self._rpm_output(
                [('glibc', {'POSTIN': (['<lua>'], 'print("post")')})]
            )
        )
        with raises(KiwiRequestError) as issue:
            self.manager.process_install_requests()
        assert 'glibc' in str(issue.value)

    def test_process_install_requests_no_root_tree(self):
        with raises(KiwiRequestError):
            self.manager.process_install_requests()

    def test_get_scriptlets_no_packages(self):
        assert self.manager._get_scriptlets([]) == []

    def test_process_delete_requests(self):
        self.manager.request_package('vim')
        with raises(KiwiRequestError):
            self.manager.process_delete_requests()

    def test_update(self):
        with raises(KiwiRequestError):
            self.manager.update()

    def test_process_only_required(self):
        self.manager.process_only_required()

    def test_process_plus_recommended(self):
        self.manager.process_plus_recommended()
