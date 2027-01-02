from unittest.mock import patch

import unittest.mock as mock

from kiwi.defaults import Defaults
from kiwi.filesystem.erofs import FileSystemEroFs


class TestFileSystemEroFs:
    @patch('os.path.exists')
    def setup(self, mock_exists):
        mock_exists.return_value = True
        self.erofs = FileSystemEroFs(
            mock.Mock(),
            'root_dir',
            custom_args={'compression': 'zstd,level=21'},
        )

    @patch('os.path.exists')
    def setup_method(self, cls, mock_exists):
        self.setup()

    @patch('kiwi.filesystem.erofs.Command.run')
    def test_create_on_file(self, mock_command):
        Defaults.set_platform_name('x86_64')
        self.erofs.create_on_file('myimage', 'label')
        mock_command.assert_called_once_with(
            [
                'mkfs.erofs',
                '-z',
                'zstd,level=21',
                '-L',
                'label',
                'myimage',
                'root_dir',
            ]
        )

    @patch('kiwi.filesystem.erofs.Command.run')
    def test_create_on_file_exclude_data(self, mock_command):
        Defaults.set_platform_name('x86_64')
        self.erofs.create_on_file('myimage', 'label', ['foo'])
        mock_command.assert_called_once_with(
            [
                'mkfs.erofs',
                '-z',
                'zstd,level=21',
                '-L',
                'label',
                '--exclude-regex=^foo$',
                'myimage',
                'root_dir',
            ]
        )

    @patch('kiwi.filesystem.erofs.Command.run')
    def test_create_on_file_reproducible(self, mock_command):
        Defaults.set_platform_name('x86_64')
        with patch.dict('os.environ', {'SOURCE_DATE_EPOCH': '0'}):
            self.erofs.create_on_file('myimage', 'label')
        mock_command.assert_called_once_with(
            [
                'mkfs.erofs',
                '-z',
                'zstd,level=21',
                '-L',
                'label',
                '-U',
                '2453562e-7073-2098-d091-fd7a04dc5434',
                'myimage',
                'root_dir',
            ]
        )
        mock_command.reset_mock()
        with patch.dict('os.environ', {'SOURCE_DATE_EPOCH': '0'}):
            self.erofs.create_on_file('myimage')
        mock_command.assert_called_once_with(
            [
                'mkfs.erofs',
                '-z',
                'zstd,level=21',
                '-U',
                'e3e70682-c209-4cac-629f-6fbed82c07cd',
                'myimage',
                'root_dir',
            ]
        )
