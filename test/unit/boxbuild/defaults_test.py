import os
from unittest.mock import patch, call
from pytest import raises

from kiwi.boxbuild.defaults import BoxBuildDefaults
from kiwi.defaults import Defaults

from kiwi.exceptions import (
    KiwiBoxTargetPathError,
    KiwiBoxBuildError,
)


class TestBoxBuildDefaults:
    @patch('os.path.exists', lambda f: True)
    def test_get_box_config_file(self):
        # config files on the system are not looked up, only the
        # config file coming with kiwi is the default
        assert BoxBuildDefaults.get_box_config_file() == Defaults.project_file(
            'config/kiwi_boxconfig.yml'
        )

    @patch('os.path.exists', lambda f: True)
    def test_get_box_keyring_file(self):
        # keyring files on the system are not looked up, only the
        # keyring coming with kiwi is the default
        keyring = BoxBuildDefaults.get_box_keyring_file()
        assert keyring == Defaults.project_file('config/kiwi_boxconfig.gpg')
        assert os.path.isabs(keyring)

    def test_get_box_keyring_file_for_config_file(self):
        # the keyring of a config file has its name with .gpg suffix
        assert (
            BoxBuildDefaults.get_box_keyring_file('/work/my_boxes.yml')
            == '/work/my_boxes.gpg'
        )
        assert (
            BoxBuildDefaults.get_box_keyring_file('/work/my.boxes.yaml')
            == '/work/my.boxes.gpg'
        )
        assert (
            BoxBuildDefaults.get_box_keyring_file('/work/boxes')
            == '/work/boxes.gpg'
        )
        # and is reported with its absolute path
        with patch('os.path.abspath', lambda f: os.path.join('/cwd', f)):
            assert (
                BoxBuildDefaults.get_box_keyring_file('my_boxes.yml')
                == '/cwd/my_boxes.gpg'
            )

    @patch('os.path.isdir')
    def test_get_local_box_cache_dir(self, mock_os_path_isdir):
        mock_os_path_isdir.return_value = True
        with patch.dict(os.environ, {'KIWI_BOXED_CACHE_DIR': '/var/cache'}):
            assert BoxBuildDefaults.get_local_box_cache_dir() == '/var/cache'
        with patch.dict(os.environ, {'HOME': '/home/zoidberg'}, clear=True):
            assert (
                BoxBuildDefaults.get_local_box_cache_dir()
                == '/home/zoidberg/.kiwi_boxes'
            )

    @patch('pathlib.Path')
    def test_create_build_target_dir(self, mock_Path):
        BoxBuildDefaults.create_build_target_dir('some')
        assert mock_Path.call_args_list == [
            call('some'),
            call('some/result.log'),
        ]
        mock_Path.side_effect = Exception('some error')
        with raises(KiwiBoxTargetPathError):
            BoxBuildDefaults.create_build_target_dir('some')

    def test_is_box_kernel_tarball(self):
        for name in [
            'Box.x86_64-Kernel.tar.xz',
            'Box.x86_64-Kernel.tar.gz',
            'Box.x86_64-Kernel.tar',
        ]:
            assert BoxBuildDefaults.is_box_kernel_tarball(name) is True
        for name in [
            'Box.x86_64-System.qcow2',
            'Box.x86_64-Kernel.tar.xz.sha256',
            'Box.x86_64.tarball',
            'Box.x86_64-1.1.1.docker.tar',
            'Box.x86_64-1.1.1.oci.tar.xz',
        ]:
            assert BoxBuildDefaults.is_box_kernel_tarball(name) is False

    def test_is_box_container_archive(self):
        for name in [
            'Box.x86_64-1.1.1.docker.tar',
            'Box.x86_64-1.1.1.docker.tar.xz',
            'Box.x86_64-1.1.1.oci.tar',
        ]:
            assert BoxBuildDefaults.is_box_container_archive(name) is True
        for name in ['Box.x86_64-Kernel.tar.xz', 'Box.x86_64-System.qcow2']:
            assert BoxBuildDefaults.is_box_container_archive(name) is False

    def test_get_kiwi_git_box_args(self):
        assert BoxBuildDefaults.get_kiwi_git_box_args(
            'https://github.com/OSInside/kiwi/tree/some_branch'
        ) == [
            'kiwi_git_repo=_https://github.com/OSInside/kiwi_',
            'kiwi_git_branch=_some_branch_',
        ]
        assert BoxBuildDefaults.get_kiwi_git_box_args(
            'https://github.com/OSInside/kiwi/tree/feature/some-branch/'
        ) == [
            'kiwi_git_repo=_https://github.com/OSInside/kiwi_',
            'kiwi_git_branch=_feature/some-branch_',
        ]
        assert BoxBuildDefaults.get_kiwi_git_box_args(
            'https://gitlab.com/some/kiwi/-/tree/some_branch'
        ) == [
            'kiwi_git_repo=_https://gitlab.com/some/kiwi_',
            'kiwi_git_branch=_some_branch_',
        ]
        assert BoxBuildDefaults.get_kiwi_git_box_args(
            'https://github.com/OSInside/kiwi.git'
        ) == ['kiwi_git_repo=_https://github.com/OSInside/kiwi.git_']

    def test_get_kiwi_git_box_args_invalid(self):
        for kiwi_git in [
            '',
            'https://github.com/OSInside/kiwi/tree/',
            '/tree/some_branch',
            'https://github.com/OSInside/kiwi/tree/x;reboot',
            'https://github.com/OSInside/kiwi/tree/$(reboot)',
            'https://github.com/OSInside/kiwi/tree/a b',
            'https://github.com/OSInside/kiwi/tree/a"b',
        ]:
            with raises(KiwiBoxBuildError):
                BoxBuildDefaults.get_kiwi_git_box_args(kiwi_git)

    def test_get_setenv_box_args(self):
        assert BoxBuildDefaults.get_setenv_box_args(None) == []
        assert BoxBuildDefaults.get_setenv_box_args([]) == []
        assert BoxBuildDefaults.get_setenv_box_args(
            [
                'SOURCE_DATE_EPOCH=0',
                'EMPTY=',
                '_foo2=a=b,c:d/e@f+g%h-i.j_k',
            ]
        ) == [
            'SOURCE_DATE_EPOCH=_0_',
            'EMPTY=__',
            '_foo2=_a=b,c:d/e@f+g%h-i.j_k_',
        ]

    def test_get_setenv_box_args_invalid(self):
        for setenv in [
            '',
            'FOO',
            '=bar',
            '2FOO=bar',
            'FOO-BAR=baz',
            'FOO=a b',
            'FOO=a;reboot',
            'FOO=$(reboot)',
            'FOO=`reboot`',
            'FOO=a"b',
            "FOO=a'b",
            'FOO=~',
            'kiwi_version=1.0',
            'sharing_backend=sshfs',
        ]:
            with raises(KiwiBoxBuildError):
                BoxBuildDefaults.get_setenv_box_args([setenv])
