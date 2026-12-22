from unittest.mock import patch, Mock, call
from pytest import raises

from kiwi.boxbuild.box_container_build import BoxContainerBuild
from kiwi.exceptions import KiwiBoxBuildError
from kiwi.utils.temporary import Temporary


class TestBoxContainerBuild:
    @patch('kiwi.boxbuild.box_container_build.BoxDownload')
    def setup(self, mock_BoxDownload):
        self.box = Mock()
        self.box.fetch_container.return_value = 'some'
        mock_BoxDownload.return_value = self.box
        self.build = BoxContainerBuild(boxname='suse')

    @patch('kiwi.boxbuild.box_container_build.BoxDownload')
    def setup_method(self, cls, mock_BoxDownload):
        self.setup()

    @patch('kiwi.boxbuild.box_container_build.BoxDownload')
    def test_custom_config_file(self, mock_BoxDownload):
        BoxContainerBuild(boxname='suse', config_file='my_boxes.yml')
        mock_BoxDownload.assert_called_once_with(
            'suse', config_file='my_boxes.yml'
        )

    @patch('os.path.exists')
    @patch('os.environ')
    @patch('os.system')
    @patch('kiwi.boxbuild.box_build.BoxBuildDefaults.create_build_target_dir')
    def test_run_shared_path_does_not_exist(
        self,
        mock_create_build_target_dir,
        mock_os_system,
        mock_os_environ,
        mock_os_path_exists,
    ):
        def exists(path):
            if path.endswith('/var/tmp/repos'):
                return False
            return True

        mock_os_path_exists.side_effect = exists
        target = Temporary().new_dir()
        with raises(KiwiBoxBuildError):
            self.build.run(
                [
                    '--debug',
                    '--type',
                    'oem',
                    'system',
                    'build',
                    '--description',
                    'desc',
                    '--target-dir',
                    target.name,
                ],
                keep_open=True,
                kiwi_version='9.22.1',
                custom_shared_path='/var/tmp/repos',
            )

    @patch('os.path.exists')
    @patch('os.environ')
    @patch('os.system')
    @patch('kiwi.boxbuild.box_build.BoxBuildDefaults.create_build_target_dir')
    def test_run_image_description_does_not_exist(
        self,
        mock_create_build_target_dir,
        mock_os_system,
        mock_os_environ,
        mock_os_path_exists,
    ):
        def exists(path):
            if path.endswith('desc'):
                return False
            return True

        mock_os_path_exists.side_effect = exists
        target = Temporary().new_dir()
        with raises(KiwiBoxBuildError):
            self.build.run(
                [
                    '--debug',
                    '--type',
                    'oem',
                    'system',
                    'build',
                    '--description',
                    'desc',
                    '--target-dir',
                    target.name,
                ],
                keep_open=True,
                kiwi_version='9.22.1',
                custom_shared_path='/var/tmp/repos',
            )

    @patch('os.path.isdir')
    @patch('os.path.exists')
    @patch('os.environ')
    @patch('os.system')
    @patch('kiwi.boxbuild.box_build.BoxBuildDefaults.create_build_target_dir')
    @patch('kiwi.boxbuild.box_container_build.NamedTemporaryFile')
    def test_run_build_failed(
        self,
        mock_NamedTemporaryFile,
        mock_create_build_target_dir,
        mock_os_system,
        mock_os_environ,
        mock_os_path_exists,
        mock_os_path_isdir,
    ):
        def exists(path):
            if path.endswith('/result.code'):
                return True
            if path.endswith('/var/tmp/repos'):
                return True
            if path.endswith('desc'):
                return True
            return False

        mock_os_path_isdir.return_value = True
        mock_os_path_exists.side_effect = exists
        tmpfile = Mock()
        tmpfile.name = 'tmpfile'
        mock_NamedTemporaryFile.return_value = tmpfile
        with patch('builtins.open', create=True) as mock_open:
            file_handle = mock_open.return_value.__enter__.return_value
            file_handle.readline.return_value = '1'
            target = Temporary().new_dir()
            with raises(KiwiBoxBuildError):
                self.build.run(
                    [
                        '--debug',
                        '--type',
                        'oem',
                        'system',
                        'build',
                        '--description',
                        'desc',
                        '--target-dir',
                        target.name,
                    ],
                    keep_open=True,
                    kiwi_version='9.22.1',
                    custom_shared_path='/var/tmp/repos',
                )

    @patch('os.path.isdir')
    @patch('os.path.exists')
    @patch('os.environ')
    @patch('os.system')
    @patch('kiwi.boxbuild.box_build.BoxBuildDefaults.create_build_target_dir')
    @patch('kiwi.boxbuild.box_container_build.NamedTemporaryFile')
    def test_run_build_result_missing(
        self,
        mock_NamedTemporaryFile,
        mock_create_build_target_dir,
        mock_os_system,
        mock_os_environ,
        mock_os_path_exists,
        mock_os_path_isdir,
    ):
        # the box did not write a build result, e.g. the box
        # container failed to start
        mock_os_path_isdir.return_value = True
        mock_os_path_exists.side_effect = lambda path: path.endswith('desc')
        tmpfile = Mock()
        tmpfile.name = 'tmpfile'
        mock_NamedTemporaryFile.return_value = tmpfile
        with patch('builtins.open', create=True):
            with raises(KiwiBoxBuildError, match='Box build did not run'):
                self.build.run(
                    [
                        'system',
                        'build',
                        '--description',
                        'desc',
                        '--target-dir',
                        'target',
                    ]
                )
        assert self.build.kiwi_exit == 1

    @patch('os.path.isdir')
    @patch('os.path.abspath')
    @patch('os.path.exists')
    @patch('os.environ')
    @patch('os.system')
    @patch('kiwi.boxbuild.box_container_build.NamedTemporaryFile')
    @patch('kiwi.boxbuild.box_container_build.Command.run')
    @patch('pathlib.Path')
    def test_run(
        self,
        mock_Path,
        mock_Command_run,
        mock_NamedTemporaryFile,
        mock_os_system,
        mock_os_environ,
        mock_os_path_exists,
        mock_os_abspath,
        mock_os_path_isdir,
    ):
        def abspath(path):
            return path

        def exists(path):
            if path == 'target/result.code':
                return True
            if path == '/var/tmp/repos':
                return True
            if path == 'desc':
                return True
            return False

        mock_os_path_isdir.return_value = False
        mock_os_abspath.side_effect = abspath
        mock_os_path_exists.side_effect = exists
        tmpfile = Mock()
        tmpfile.name = 'tmpfile'
        mock_NamedTemporaryFile.return_value = tmpfile
        with patch('builtins.open', create=True) as mock_open:
            file_handle = mock_open.return_value.__enter__.return_value
            file_handle.readline.return_value = '0'
            self.build.run(
                [
                    '--debug',
                    '--type',
                    'oem',
                    'system',
                    'build',
                    '--description',
                    'desc',
                    '--target-dir',
                    'target',
                ],
                keep_open=True,
                kiwi_version='9.22.1',
                custom_shared_path='/var/tmp/repos',
            )
        mock_Command_run.assert_called_once_with(
            ['sudo', 'mkdir', '-p', '/var/cache/kiwi']
        )
        mock_os_system.assert_called_once_with(
            'sudo podman run --rm -ti '
            '--privileged '
            '--net host '
            '--cap-add AUDIT_WRITE '
            '--cap-add AUDIT_CONTROL '
            '--cap-add CAP_MKNOD '
            '--cap-add CAP_SYS_ADMIN '
            '--volume /var/cache/kiwi:/var/cache/kiwi '
            '--volume tmpfile:/container.cmdline '
            '--volume target:/bundle '
            '--volume desc:/description '
            '--volume /dev:/dev '
            '--volume /var/tmp/repos:/var/tmp/repos '
            'some'
        )

    @patch('os.path.isdir')
    @patch('os.path.abspath')
    @patch('os.path.exists')
    @patch('os.environ')
    @patch('os.system')
    @patch('kiwi.boxbuild.box_container_build.NamedTemporaryFile')
    @patch('kiwi.boxbuild.box_container_build.Command.run')
    @patch('pathlib.Path')
    def test_run_with_kiwi_git(
        self,
        mock_Path,
        mock_Command_run,
        mock_NamedTemporaryFile,
        mock_os_system,
        mock_os_environ,
        mock_os_path_exists,
        mock_os_abspath,
        mock_os_path_isdir,
    ):
        mock_os_path_isdir.return_value = True
        mock_os_abspath.side_effect = lambda path: path
        mock_os_path_exists.side_effect = lambda path: path in (
            'desc',
            'target/result.code',
        )
        tmpfile = Mock()
        tmpfile.name = 'tmpfile'
        mock_NamedTemporaryFile.return_value = tmpfile
        with patch('builtins.open', create=True) as mock_open:
            file_handle = mock_open.return_value.__enter__.return_value
            file_handle.readline.return_value = '0'
            self.build.run(
                [
                    '--type',
                    'oem',
                    'system',
                    'build',
                    '--description',
                    'desc',
                    '--target-dir',
                    'target',
                ],
                kiwi_git='https://github.com/OSInside/kiwi/tree/some_branch',
            )
            assert file_handle.write.call_args_list[0] == call(
                'kiwi="--type oem system build"'
                ' kiwi_git_repo=_https://github.com/OSInside/kiwi_'
                ' kiwi_git_branch=_some_branch_'
            )
