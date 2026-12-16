# Copyright (c) 2015 SUSE Linux GmbH.  All rights reserved.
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
import logging
from typing import List, Optional

# project
from kiwi.command import Command
from kiwi.utils.command_capabilities import CommandCapabilities
from kiwi.utils.reproducible import Reproducible

log = logging.getLogger('kiwi')


class ArchiveCpio:
    """
    **Extraction/Creation of cpio archives**

    :param string filename: filename to use for archive extraction or creation
    """

    def __init__(self, filename: str) -> None:
        self.filename = filename

    def create(
        self, source_dir: str, exclude: Optional[List[str]] = None
    ) -> None:
        """
        Create cpio archive

        :param string source_dir: data source directory
        :param list exclude: list of excluded items
        """
        find_excludes: List[str] = []
        find_command = ['cd', source_dir, '&&', 'find', '.']
        cpio_command = [
            'cpio',
            '--quiet',
            '-o',
            '-H',
            'newc',
            '>',
            self.filename,
        ]
        if exclude:
            for path in exclude:
                if find_excludes:
                    find_excludes.append('-or')
                find_excludes.append('-path')
                find_excludes.append('./' + path.lstrip('/'))
                find_excludes.append('-prune')
            find_excludes.append('-o')
            find_excludes.append('-print')
            find_command += find_excludes

        sort_command = []
        if Reproducible.get_source_date_epoch() is not None:
            if CommandCapabilities.check_version(
                'cpio', (2, 12), raise_on_error=False
            ):
                # sort archive members and do not store
                # host specific device and inode numbers
                sort_command = ['|', 'LC_ALL=C', 'sort']
                cpio_command.insert(1, '--reproducible')
            else:
                log.warning(
                    'cpio >= 2.12 required for reproducible archives: skipped'
                )
        bash_command = find_command + sort_command + ['|'] + cpio_command
        Command.run(['bash', '-c', ' '.join(bash_command)])

    def extract(self, dest_dir: str) -> None:
        """
        Extract cpio archive contents

        :param string dest_dir: target data directory
        """
        bash_command = [
            'cd',
            dest_dir,
            '&&',
            'cat',
            self.filename,
            '|',
            'cpio',
            '-i',
            '--make-directories',
        ]
        Command.run(['bash', '-c', ' '.join(bash_command)])
