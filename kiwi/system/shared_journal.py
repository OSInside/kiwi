# Copyright (c) 2026 SUSE LLC.  All rights reserved.
#
# This file is part of kiwi.
#
# kiwi is free software: you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation, either version 3 of the License, or
# (at your option) any later version.
#
# kiwi is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU General Public License for more details.
#
# You should have received a copy of the GNU General Public License
# along with kiwi.  If not, see <http://www.gnu.org/licenses/>
#
import os
import logging
from types import TracebackType
from typing import Dict, List, Optional, Type

# project
from kiwi.mount_manager import MountManager

log = logging.getLogger('kiwi')

# Journal of systemd based hosts, providing the /dev/log socket
JOURNAL_DIR = '/run/systemd/journal'


class SharedJournal:
    """
    **Share the journal of the host with an image root directory**

    Tools called in the image root log to syslog, e.g dracut if
    the distribution configures it with sysloglvl, or the logger
    tool. The /dev/log socket of the image root comes with /dev of
    the host, where it refers to the journal socket below
    /run/systemd/journal on systemd based hosts. Without the
    journal in the image root, there is no syslog, and e.g dracut
    logs to /dev/kmsg instead, which shows up in the kernel log
    of the host.

    The directories created for the mount point are deleted when
    the journal is unmounted. The image root stays the same as
    without the journal, which matters for reproducible builds with
    filesystems that keep the modification times:

    * A directory created for the mount point is only deleted if
      it is unchanged since the mount and empty. Such a directory
      could be provided by a package installed in the meantime, and
      is kept along with the directories above it.

    * The times of the directory kept above the deleted ones are
      restored. If it is unchanged since the mount, it gets the
      times from before the mount, otherwise the times it had
      before the directories below it were deleted.

    The class can be used as a context manager, which unmounts the
    journal once the with block is left.

    :param str root_dir: image root directory
    """

    def __init__(self, root_dir: str) -> None:
        self.root_dir = root_dir
        self.journal_mount: Optional[MountManager] = None
        # directories created for the mount point, deepest first
        self.mount_dirs: List[str] = []
        # existing directory the first mount point directory is in
        self.parent_dir = ''
        self.parent_stat: Optional[os.stat_result] = None
        # status of parent_dir and mount_dirs after their creation
        self.created_stats: Dict[str, os.stat_result] = {}

    def __enter__(self) -> 'SharedJournal':
        self.mount()
        return self

    def __exit__(
        self,
        exc_type: Optional[Type[BaseException]],
        exc_value: Optional[BaseException],
        traceback: Optional[TracebackType],
    ) -> None:
        self.umount()

    def mount(self, create_mountpoint: bool = True) -> None:
        """
        Bind mount the journal of the host into the image root

        Nothing is mounted on a host without systemd journal, or if
        the journal is already mounted in the image root, e.g by
        the caller of kiwi

        :param bool create_mountpoint:
            create the mount point if it does not exist in the image
            root, otherwise the journal is only mounted to an existing
            mount point
        """
        if self.journal_mount or not os.path.isdir(JOURNAL_DIR):
            return
        mountpoint = self.root_dir + JOURNAL_DIR
        mount_dirs = []
        path = JOURNAL_DIR
        while not os.path.exists(self.root_dir + path):
            mount_dirs.append(self.root_dir + path)
            path = os.path.dirname(path)
        if mount_dirs and not create_mountpoint:
            return
        parent_dir = self.root_dir + path
        parent_stat = os.stat(parent_dir)
        # MountManager creates the mount point directories
        journal_mount = MountManager(device=JOURNAL_DIR, mountpoint=mountpoint)
        if journal_mount.is_mounted():
            return
        self.mount_dirs = mount_dirs
        self.parent_dir = parent_dir
        self.parent_stat = parent_stat
        self.created_stats = {
            path: os.stat(path) for path in [parent_dir] + mount_dirs
        }
        try:
            journal_mount.bind_mount()
        except Exception:
            self._delete_mount_dirs()
            raise
        self.journal_mount = journal_mount

    def umount(self) -> None:
        """
        Umount the journal from the image root and delete the
        directories created for its mount point
        """
        if not self.journal_mount:
            return
        journal_mount = self.journal_mount
        self.journal_mount = None
        if journal_mount.umount(raise_on_busy=False):
            self._delete_mount_dirs()

    def _delete_mount_dirs(self) -> None:
        """
        Delete the directories created for the mount point, deepest
        first, as long as they are unchanged since the mount and
        empty, and restore the times of the directory kept above them
        """
        if not self.mount_dirs:
            return
        # status before any directory is deleted, deleting a directory
        # changes the modification time of the one it is in
        stats = {path: os.stat(path) for path in self.created_stats}
        kept_dir = self.parent_dir
        for mount_dir in self.mount_dirs:
            if self._changed(stats[mount_dir], self.created_stats[mount_dir]):
                log.debug(f'Keeping {mount_dir}, changed since the mount')
                kept_dir = mount_dir
                break
            try:
                os.rmdir(mount_dir)
            except OSError as issue:
                log.warning(f'Failed to delete {mount_dir}: {issue}')
                kept_dir = mount_dir
                break
        if kept_dir == self.mount_dirs[0]:
            # nothing deleted
            return
        times = stats[kept_dir]
        if (
            kept_dir == self.parent_dir
            and self.parent_stat
            and not self._changed(times, self.created_stats[kept_dir])
        ):
            times = self.parent_stat
        os.utime(kept_dir, ns=(times.st_atime_ns, times.st_mtime_ns))

    @staticmethod
    def _changed(stat: os.stat_result, created_stat: os.stat_result) -> bool:
        """
        Check if a directory changed since its status was taken

        The access time is not compared, reading a directory
        changes it

        :param stat_result stat: current status
        :param stat_result created_stat: status taken before

        :return: True if changed

        :rtype: bool
        """
        return (
            stat.st_ino,
            stat.st_mode,
            stat.st_uid,
            stat.st_gid,
            stat.st_mtime_ns,
        ) != (
            created_stat.st_ino,
            created_stat.st_mode,
            created_stat.st_uid,
            created_stat.st_gid,
            created_stat.st_mtime_ns,
        )
