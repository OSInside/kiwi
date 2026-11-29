import logging
import os
from unittest.mock import patch
from pytest import fixture, raises

from kiwi.system.shared_journal import SharedJournal

real_isdir = os.path.isdir

PACKAGE_TIMES = (1000000000123456789, 1000000000987654321)


def isdir_on_host_with_journal(path):
    # only the host journal is faked, pathlib.Path.is_dir() calls
    # os.path.isdir() since Python 3.14 and must see the real paths
    return path == '/run/systemd/journal' or real_isdir(path)


def times(path):
    path_stat = os.stat(path)
    return (path_stat.st_atime_ns, path_stat.st_mtime_ns)


class TestSharedJournal:
    @fixture(autouse=True)
    def inject_fixtures(self, caplog, tmp_path):
        self._caplog = caplog
        self.root = tmp_path
        # the image has /run but not /run/systemd, with the times
        # of the package that provides it
        (tmp_path / 'run').mkdir()
        os.utime(tmp_path / 'run', ns=PACKAGE_TIMES)
        self.mountpoint = tmp_path / 'run/systemd/journal'

    def setup_method(self, cls):
        self.isdir = patch('os.path.isdir', isdir_on_host_with_journal)
        self.isdir.start()
        self.mount_manager = patch(
            'kiwi.system.shared_journal.MountManager'
        ).start()
        self.journal_mount = self.mount_manager.return_value
        self.journal_mount.is_mounted.return_value = False
        self.journal_mount.umount.return_value = True

        def create_mountpoint(device, mountpoint):
            # MountManager creates the mount point directory
            os.makedirs(mountpoint, exist_ok=True)
            return self.journal_mount

        self.mount_manager.side_effect = create_mountpoint

    def teardown_method(self, cls):
        patch.stopall()

    def test_share_journal(self):
        with SharedJournal(str(self.root)) as journal:
            self.mount_manager.assert_called_once_with(
                device='/run/systemd/journal',
                mountpoint=f'{self.root}/run/systemd/journal',
            )
            self.journal_mount.bind_mount.assert_called_once_with()
            assert self.mountpoint.is_dir()
            assert not self.journal_mount.umount.called
            # mounting again does nothing
            journal.mount()
            assert self.mount_manager.call_count == 1
        # the journal is unmounted, then the directories created for
        # its mount point are deleted, the ones of the image are kept
        self.journal_mount.umount.assert_called_once_with(raise_on_busy=False)
        assert not (self.root / 'run/systemd').exists()
        assert (self.root / 'run').is_dir()
        # the times of /run are restored, the image root stays the
        # same for reproducible builds
        assert times(self.root / 'run') == PACKAGE_TIMES
        # unmounting again does nothing
        journal.umount()
        assert self.journal_mount.umount.call_count == 1

    def test_share_journal_parent_changed(self):
        # a package changes /run while the journal is shared, e.g
        # in the prepare phase, the times of the package are kept
        journal = SharedJournal(str(self.root))
        journal.mount()
        os.utime(self.root / 'run', ns=(5, 6))
        journal.umount()
        assert not (self.root / 'run/systemd').exists()
        assert times(self.root / 'run') == (5, 6)

    def test_share_journal_mount_dir_changed(self):
        # a package provides /run/systemd while the journal is shared,
        # it is kept with the times of the package
        journal = SharedJournal(str(self.root))
        journal.mount()
        run_times = times(self.root / 'run')
        os.utime(self.root / 'run/systemd', ns=(7, 8))
        with self._caplog.at_level(logging.DEBUG):
            journal.umount()
        assert f'Keeping {self.root}/run/systemd' in self._caplog.text
        assert not self.mountpoint.exists()
        assert times(self.root / 'run/systemd') == (7, 8)
        assert times(self.root / 'run') == run_times

    def test_share_journal_mountpoint_changed(self):
        # nothing is deleted if the mount point itself changed
        journal = SharedJournal(str(self.root))
        journal.mount()
        os.chmod(self.mountpoint, 0o700)
        systemd_times = times(self.root / 'run/systemd')
        with patch('os.utime') as mock_utime:
            journal.umount()
        assert self.mountpoint.is_dir()
        assert times(self.root / 'run/systemd') == systemd_times
        assert not mock_utime.called

    def test_share_journal_delete_fails(self):
        journal = SharedJournal(str(self.root))
        journal.mount()
        real_rmdir = os.rmdir

        def rmdir(path):
            if path.endswith('/run/systemd'):
                raise OSError('busy')
            real_rmdir(path)

        systemd_times = times(self.root / 'run/systemd')
        with self._caplog.at_level(logging.WARNING):
            with patch('os.rmdir', rmdir):
                journal.umount()
        assert f'Failed to delete {self.root}/run/systemd' in self._caplog.text
        assert not self.mountpoint.exists()
        # deleting the mount point changed /run/systemd, it gets the
        # times from before
        assert times(self.root / 'run/systemd') == systemd_times

    def test_share_journal_umount_busy(self):
        self.journal_mount.umount.return_value = False
        journal = SharedJournal(str(self.root))
        journal.mount()
        journal.umount()
        # the mount point of a busy journal is kept
        assert self.mountpoint.is_dir()

    def test_share_journal_bind_mount_fails(self):
        self.journal_mount.bind_mount.side_effect = Exception('mount')
        journal = SharedJournal(str(self.root))
        with raises(Exception):
            journal.mount()
        assert not (self.root / 'run/systemd').exists()
        assert times(self.root / 'run') == PACKAGE_TIMES
        journal.umount()
        assert not self.journal_mount.umount.called

    def test_share_journal_existing_mountpoint(self):
        # a mount point which exists in the image is kept
        self.mountpoint.mkdir(parents=True)
        os.utime(self.mountpoint, ns=(1, 2))
        with SharedJournal(str(self.root)):
            self.journal_mount.bind_mount.assert_called_once_with()
        self.journal_mount.umount.assert_called_once_with(raise_on_busy=False)
        assert self.mountpoint.is_dir()
        assert times(self.mountpoint) == (1, 2)

    def test_share_journal_without_mountpoint_creation(self):
        # e.g a delta root, where the mount point would be part
        # of the delta
        journal = SharedJournal(str(self.root))
        journal.mount(create_mountpoint=False)
        assert not self.mount_manager.called
        assert not (self.root / 'run/systemd').exists()
        # an existing mount point is used
        self.mountpoint.mkdir(parents=True)
        journal.mount(create_mountpoint=False)
        self.journal_mount.bind_mount.assert_called_once_with()

    def test_share_journal_already_mounted(self):
        # a journal mounted in the image root by someone else is
        # left as it is
        self.mountpoint.mkdir(parents=True)
        self.journal_mount.is_mounted.return_value = True
        with SharedJournal(str(self.root)):
            assert not self.journal_mount.bind_mount.called
        assert not self.journal_mount.umount.called

    def test_share_journal_without_journal(self):
        # a host without systemd journal
        with patch('os.path.isdir', lambda path: False):
            with SharedJournal(str(self.root)):
                pass
        assert not self.mount_manager.called
