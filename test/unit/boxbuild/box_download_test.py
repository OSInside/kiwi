from pytest import raises
from unittest.mock import patch, Mock, call

from kiwi.exceptions import (
    KiwiBoxChecksumError,
    KiwiBoxDownloadError,
    KiwiBoxSignatureError,
)
from kiwi.boxbuild.box_download import BoxDownload, vm_setup_type


class TestBoxDownload:
    @patch('kiwi.boxbuild.defaults.BoxBuildDefaults.get_box_config_file')
    @patch('kiwi.boxbuild.box_download.Path')
    @patch('kiwi.boxbuild.box_download.DirFiles')
    def setup(self, mock_DirFiles, mock_Path, mock_get_box_config_file):
        self.box_stage = Mock()
        self.box_stage.register.return_value = 'register_file'
        mock_DirFiles.return_value = self.box_stage
        mock_get_box_config_file.return_value = (
            '../data/boxbuild/kiwi_boxconfig.yml'
        )
        with patch.dict('os.environ', {'HOME': 'HOME'}):
            self.box = BoxDownload('suse', 'x86_64')
        mock_Path.create.assert_called_once_with('HOME/.kiwi_boxes/suse')
        self.result = vm_setup_type(
            system='HOME/.kiwi_boxes/suse/'
            'SUSE-Box.x86_64-1.42.1-System-BuildBox.qcow2',
            kernel='HOME/.kiwi_boxes/suse/kernel.x86_64',
            initrd='HOME/.kiwi_boxes/suse/initrd.x86_64',
            append='console=hvc0 root=/dev/vda1 rd.plymouth=0',
            console='hvc0',
            ram='8096M',
            smp=4,
        )

    @patch('kiwi.boxbuild.defaults.BoxBuildDefaults.get_box_config_file')
    @patch('kiwi.boxbuild.box_download.Path')
    @patch('kiwi.boxbuild.box_download.DirFiles')
    def setup_method(
        self, cls, mock_DirFiles, mock_Path, mock_get_box_config_file
    ):
        self.setup()

    @patch('kiwi.boxbuild.defaults.BoxBuildDefaults.get_box_config_file')
    @patch('kiwi.boxbuild.box_download.Path')
    @patch('kiwi.boxbuild.box_download.DirFiles')
    @patch('os.path.isdir')
    def test_custom_box_cache_dir(
        self,
        mock_os_path_isdir,
        mock_DirFiles,
        mock_Path,
        mock_get_box_config_file,
    ):
        mock_os_path_isdir.return_value = True
        mock_DirFiles.return_value = Mock().register.return_value = (
            'register_file'
        )
        mock_get_box_config_file.return_value = (
            '../data/boxbuild/kiwi_boxconfig.yml'
        )
        with patch.dict(
            'os.environ', {'KIWI_BOXED_CACHE_DIR': '/some/custom/dir'}
        ):
            BoxDownload('suse', 'x86_64')
        mock_Path.create.assert_called_once_with('/some/custom/dir/suse')

    @patch('kiwi.boxbuild.box_download.BoxConfig')
    @patch('kiwi.boxbuild.box_download.Path')
    @patch('kiwi.boxbuild.box_download.DirFiles')
    def test_custom_config_file(self, mock_DirFiles, mock_Path, mock_BoxConfig):
        box = BoxDownload('suse', 'x86_64', 'my_boxes.yml')
        mock_BoxConfig.assert_called_once_with('suse', 'x86_64', 'my_boxes.yml')
        assert box.config_file == 'my_boxes.yml'

    BOX_DIR = 'HOME/.kiwi_boxes/suse'
    KERNEL = 'SUSE-Box.x86_64-1.42.1-Kernel-BuildBox.tar.xz'
    SYSTEM = 'SUSE-Box.x86_64-1.42.1-System-BuildBox.qcow2'
    PACKAGES = 'SUSE-Box.x86_64-1.42.1-System-BuildBox.report'
    CHECKSUM_FILES = [f'{KERNEL}.sha256', f'{SYSTEM}.sha256']
    DOWNLOAD_FILES = [
        KERNEL,
        SYSTEM,
        f'{KERNEL}.sha256',
        f'{SYSTEM}.sha256',
        f'{KERNEL}.sha256.asc',
        f'{SYSTEM}.sha256.asc',
    ]

    def _fetch(
        self,
        update_check=True,
        snapshot=True,
        files_exist=True,
        packages_changed=False,
        verify_error=None,
    ):
        """
        Run fetch with all external operations mocked. The box files
        exist in the cache if files_exist is set, the packages file
        of the box changed if packages_changed is set. Staged files
        are named after the file in the cache with a .tmp suffix
        """
        self.box_stage.register.side_effect = lambda name: f'{name}.tmp'
        checksum = Mock()
        checksum.sha256.return_value = 'sum'
        checksum.matches.return_value = not packages_changed
        repo = Mock()
        repo._get_mime_typed_uri.return_value = 'uri://'
        self.fetcher = Mock()
        self.verified_checksums = {'some': 'sum'}
        with patch(
            'kiwi.boxbuild.box_download.FetchFiles',
            return_value=self.fetcher,
        ), patch(
            'kiwi.boxbuild.box_download.SolverRepository.new',
            return_value=repo,
        ), patch(
            'kiwi.boxbuild.box_download.Uri'
        ), patch(
            'kiwi.boxbuild.box_download.Checksum', return_value=checksum
        ), patch(
            'os.path.exists', return_value=files_exist
        ), patch(
            'os.unlink'
        ) as self.mock_unlink, patch(
            'kiwi.boxbuild.box_download.Command.run'
        ) as self.mock_Command_run, patch.object(
            BoxDownload,
            '_get_verified_checksums',
            return_value=self.verified_checksums,
        ) as self.mock_get_verified_checksums, patch.object(
            BoxDownload, '_verify_checksum', side_effect=verify_error
        ) as self.mock_verify_checksum, patch(
            'builtins.open', create=True
        ):
            with patch.dict('os.environ', {'HOME': 'HOME'}):
                return self.box.fetch(
                    update_check=update_check, snapshot=snapshot
                )

    def _verified_box_files(self):
        return [
            verify_call.args[0]
            for verify_call in self.mock_verify_checksum.call_args_list
        ]

    def test_fetch_download(self):
        assert self._fetch(packages_changed=True) == self.result
        # box files, checksum files and their signatures are downloaded
        assert self.fetcher.wget.call_args_list == [
            call(
                url=f'uri:///{name}',
                filename=f'{self.BOX_DIR}/{name}.tmp',
            )
            for name in self.DOWNLOAD_FILES
        ]
        # the downloaded files are verified before they are committed
        local_files = {
            name: f'{self.BOX_DIR}/{name}.tmp' for name in self.DOWNLOAD_FILES
        }
        self.mock_get_verified_checksums.assert_called_once_with(
            self.CHECKSUM_FILES, local_files
        )
        assert self.mock_verify_checksum.call_args_list == [
            call(name, f'{self.BOX_DIR}/{name}.tmp', self.verified_checksums)
            for name in (self.KERNEL, self.SYSTEM)
        ]
        self.box_stage.commit.assert_called_once_with()
        # the kernel and initrd are extracted from the cache
        assert [
            run_call.args[0][-2]
            for run_call in self.mock_Command_run.call_args_list
        ] == [f'{self.BOX_DIR}/{self.KERNEL}', f'{self.BOX_DIR}/{self.KERNEL}']

    def test_fetch_download_missing_files_without_update_check(self):
        # files missing in the cache are downloaded and verified
        # also if no update check is requested
        assert self._fetch(update_check=False, files_exist=False) == (
            self.result
        )
        assert len(self.fetcher.wget.call_args_list) == 6
        assert self._verified_box_files() == [self.KERNEL, self.SYSTEM]
        self.box_stage.commit.assert_called_once_with()

    def test_fetch_download_without_snapshot(self):
        # a downloaded system image is verified, also if it is not
        # used in snapshot mode
        self._fetch(snapshot=False, packages_changed=True)
        assert self._verified_box_files() == [self.KERNEL, self.SYSTEM]

    def test_fetch_download_verification_failed(self):
        with raises(KiwiBoxChecksumError):
            self._fetch(
                packages_changed=True,
                verify_error=KiwiBoxChecksumError('Checksum failed'),
            )
        # the box files in the cache are not replaced and the
        # downloaded files are deleted
        assert not self.box_stage.commit.called
        assert sorted(
            unlink_call.args[0]
            for unlink_call in self.mock_unlink.call_args_list
        ) == sorted(
            f'{self.BOX_DIR}/{name}.tmp' for name in self.DOWNLOAD_FILES
        )

    def test_fetch_cached(self):
        assert self._fetch() == self.result
        assert not self.fetcher.wget.called
        assert not self.box_stage.commit.called
        # the box files from the cache are verified
        local_files = {
            name: f'{self.BOX_DIR}/{name}' for name in self.DOWNLOAD_FILES
        }
        self.mock_get_verified_checksums.assert_called_once_with(
            self.CHECKSUM_FILES, local_files
        )
        assert self.mock_verify_checksum.call_args_list == [
            call(name, f'{self.BOX_DIR}/{name}', self.verified_checksums)
            for name in (self.KERNEL, self.SYSTEM)
        ]

    def test_fetch_cached_without_snapshot(self):
        # the system image changes when it is not used in snapshot
        # mode, it can't be verified from the cache
        self._fetch(snapshot=False)
        assert self._verified_box_files() == [self.KERNEL]

    def test_fetch_cached_update_check_disabled(self):
        assert self._fetch(update_check=False) == self.result
        assert not self.fetcher.wget.called
        assert not self.mock_get_verified_checksums.called
        assert not self.mock_verify_checksum.called

    @patch('os.path.isfile', lambda f: f == '/etc/kiwi_boxconfig.gpg')
    @patch('kiwi.boxbuild.box_download.BoxBuildDefaults.get_box_keyring_file')
    @patch('kiwi.boxbuild.box_download.Command.run')
    def test_get_verified_checksums(
        self, mock_Command_run, mock_get_box_keyring_file, tmp_path
    ):
        mock_get_box_keyring_file.return_value = '/etc/kiwi_boxconfig.gpg'
        mock_Command_run.return_value = Mock(returncode=0)
        kernel_sums = tmp_path / 'kernel.sha256'
        kernel_sums.write_text(f'aaa  {self.KERNEL}\n')
        # a checksum file of a manual build, created by sha256sum for
        # more than one file, in binary mode and with a path
        system_sums = tmp_path / 'system.sha256'
        system_sums.write_text(f'bbb *build/{self.SYSTEM}\nccc  other.file\n\n')
        local_files = {
            f'{self.KERNEL}.sha256': str(kernel_sums),
            f'{self.KERNEL}.sha256.asc': 'kernel.asc',
            f'{self.SYSTEM}.sha256': str(system_sums),
            f'{self.SYSTEM}.sha256.asc': 'system.asc',
        }
        assert self.box._get_verified_checksums(
            self.CHECKSUM_FILES, local_files
        ) == {self.KERNEL: 'aaa', self.SYSTEM: 'bbb', 'other.file': 'ccc'}
        # the keyring of the boxes config file in use
        mock_get_box_keyring_file.assert_called_once_with('')
        assert mock_Command_run.call_args_list == [
            call(
                [
                    'sqv',
                    '--keyring',
                    '/etc/kiwi_boxconfig.gpg',
                    'kernel.asc',
                    str(kernel_sums),
                ],
                raise_on_error=False,
            ),
            call(
                [
                    'sqv',
                    '--keyring',
                    '/etc/kiwi_boxconfig.gpg',
                    'system.asc',
                    str(system_sums),
                ],
                raise_on_error=False,
            ),
        ]

    @patch('os.path.isfile')
    @patch('kiwi.boxbuild.box_download.BoxBuildDefaults.get_box_keyring_file')
    @patch('kiwi.boxbuild.box_download.Command.run')
    def test_get_verified_checksums_with_signing_key(
        self,
        mock_Command_run,
        mock_get_box_keyring_file,
        mock_os_path_isfile,
        tmp_path,
    ):
        mock_os_path_isfile.return_value = True
        mock_Command_run.return_value = Mock(returncode=0)
        box_sums = tmp_path / 'box.sha256'
        box_sums.write_text(f'aaa  {self.KERNEL}\n')
        with patch.object(
            self.box.box_config,
            'get_box_signing_key',
            return_value='/etc/kiwi/box.gpg',
        ):
            assert self.box._get_verified_checksums(
                ['box.sha256'],
                {'box.sha256': str(box_sums), 'box.sha256.asc': 'box.asc'},
            ) == {self.KERNEL: 'aaa'}
        # the signing key of the box replaces the keyring
        assert not mock_get_box_keyring_file.called
        mock_os_path_isfile.assert_called_once_with('/etc/kiwi/box.gpg')
        mock_Command_run.assert_called_once_with(
            [
                'sqv',
                '--keyring',
                '/etc/kiwi/box.gpg',
                'box.asc',
                str(box_sums),
            ],
            raise_on_error=False,
        )

    @patch('kiwi.boxbuild.box_download.Command.run')
    def test_get_verified_checksums_signing_key_not_found(
        self, mock_Command_run
    ):
        with patch.object(
            self.box.box_config,
            'get_box_signing_key',
            return_value='/does/not/exist.gpg',
        ):
            with raises(KiwiBoxSignatureError) as issue:
                self.box._get_verified_checksums(
                    ['box.sha256'],
                    {'box.sha256': 'box.sha256', 'box.sha256.asc': 'box.asc'},
                )
        assert format(issue.value) == (
            'Key file to verify the box checksum files not found: '
            '/does/not/exist.gpg'
        )
        assert not mock_Command_run.called

    @patch('kiwi.boxbuild.box_download.Command.run')
    def test_get_verified_checksums_keyring_not_found(self, mock_Command_run):
        # a custom config file comes without its keyring
        self.box.config_file = '/does/not/my_boxes.yml'
        with raises(KiwiBoxSignatureError) as issue:
            self.box._get_verified_checksums(
                ['box.sha256'],
                {'box.sha256': 'box.sha256', 'box.sha256.asc': 'box.asc'},
            )
        assert format(issue.value) == (
            'Key file to verify the box checksum files not found: '
            '/does/not/my_boxes.gpg'
        )
        assert not mock_Command_run.called

    @patch('kiwi.boxbuild.box_download.Command.run')
    def test_get_verified_checksums_bad_signature(self, mock_Command_run):
        mock_Command_run.return_value = Mock(
            returncode=1, error='Message has been manipulated'
        )
        with raises(KiwiBoxSignatureError) as issue:
            self.box._get_verified_checksums(
                ['box.sha256'],
                {'box.sha256': 'box.sha256', 'box.sha256.asc': 'box.asc'},
            )
        assert format(issue.value) == (
            'Signature verification failed for box.sha256: '
            'Message has been manipulated'
        )

    @patch('kiwi.boxbuild.box_download.Checksum')
    def test_verify_checksum(self, mock_Checksum):
        mock_Checksum.return_value.sha256.return_value = 'aaa'
        self.box._verify_checksum('box.qcow2', 'local', {'box.qcow2': 'aaa'})
        mock_Checksum.assert_called_once_with('local')
        with raises(KiwiBoxChecksumError) as issue:
            self.box._verify_checksum('box.qcow2', 'local', {'box.qcow2': 'b'})
        assert format(issue.value) == 'Checksum failed for box.qcow2'
        with raises(KiwiBoxChecksumError) as issue:
            self.box._verify_checksum('box.qcow2', 'local', {'other': 'aaa'})
        assert format(issue.value) == (
            'No checksum for box.qcow2 found in the box checksum files'
        )

    @patch('os.system')
    def test_fetch_container(self, mock_os_system):
        mock_os_system.return_value = 0
        assert self.box.fetch_container() == 'some'
        mock_os_system.assert_called_once_with('sudo podman pull some')

    @patch('os.system')
    def test_fetch_container_pull_failed(self, mock_os_system):
        mock_os_system.return_value = 256
        # a failed pull is ignored by default, e.g for an offline build
        assert self.box.fetch_container() == 'some'
        with raises(KiwiBoxDownloadError):
            self.box.fetch_container(raise_on_error=True)

    def _podman(self, loaded='Loaded image: localhost/box:latest', exists=0):
        """
        Mock of the podman calls to load the container archive and
        to check if the loaded container image exists
        """

        def run(command, raise_on_error=True):
            if command[2] == 'load':
                return Mock(output=loaded, error='load error', returncode=0)
            return Mock(returncode=exists)

        return run

    def _local_container_box(self, tmp_path, source='file://'):
        archive = tmp_path / 'Box.x86_64-1.1.1.docker.tar'
        archive.write_text('container')
        self.box.box_dir = str(tmp_path)
        self.box.box_config = Mock()
        self.box.box_config.get_box_container.return_value = (
            f'{source}{archive}' if source else str(archive)
        )
        return archive

    def _loads(self, mock_Command_run):
        return [
            run_call.args[0]
            for run_call in mock_Command_run.call_args_list
            if run_call.args[0][2] == 'load'
        ]

    @patch('kiwi.boxbuild.box_download.Command.run')
    @patch('os.system')
    def test_fetch_container_local_archive(
        self, mock_os_system, mock_Command_run, tmp_path
    ):
        archive = self._local_container_box(tmp_path)
        mock_Command_run.side_effect = self._podman()
        assert self.box.fetch_container() == 'localhost/box:latest'
        assert self._loads(mock_Command_run) == [
            ['sudo', 'podman', 'load', '-i', str(archive)]
        ]
        # no pull from a registry
        assert not mock_os_system.called

        # an unchanged container archive is not loaded again
        mock_Command_run.reset_mock()
        assert self.box.fetch_container() == 'localhost/box:latest'
        assert self._loads(mock_Command_run) == []
        mock_Command_run.assert_called_once_with(
            ['sudo', 'podman', 'image', 'exists', 'localhost/box:latest'],
            raise_on_error=False,
        )

        # a removed container image is loaded again
        mock_Command_run.reset_mock()
        mock_Command_run.side_effect = self._podman(exists=1)
        self.box.fetch_container()
        assert len(self._loads(mock_Command_run)) == 1

        # a changed container archive is loaded again
        mock_Command_run.reset_mock()
        mock_Command_run.side_effect = self._podman(
            loaded='Loaded image: localhost/box:new'
        )
        archive.write_text('new container')
        assert self.box.fetch_container() == 'localhost/box:new'
        assert len(self._loads(mock_Command_run)) == 1

        # without the container archive the loaded image is used
        mock_Command_run.reset_mock()
        archive.unlink()
        assert self.box.fetch_container() == 'localhost/box:new'
        assert self._loads(mock_Command_run) == []

    @patch('kiwi.boxbuild.box_download.Command.run')
    def test_fetch_container_local_archive_path(
        self, mock_Command_run, tmp_path
    ):
        archive = self._local_container_box(tmp_path, source='')
        mock_Command_run.side_effect = self._podman(
            loaded='Loaded image(s): localhost/box:latest,localhost/box:1'
        )
        assert self.box.fetch_container() == 'localhost/box:latest'
        assert self._loads(mock_Command_run) == [
            ['sudo', 'podman', 'load', '-i', str(archive)]
        ]

    @patch('kiwi.boxbuild.box_download.Command.run')
    def test_fetch_container_local_archive_load_failed(
        self, mock_Command_run, tmp_path
    ):
        self._local_container_box(tmp_path)
        mock_Command_run.side_effect = self._podman(loaded='')
        with raises(KiwiBoxDownloadError):
            self.box.fetch_container()
        assert not (tmp_path / 'container_source.state').exists()
