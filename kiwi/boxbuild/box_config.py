# Copyright (c) 2020 SUSE Software Solutions Germany GmbH.  All rights reserved.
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
import platform
from typing import List, Dict

# project
from kiwi.boxbuild.boxes_config import BoxesConfig

from kiwi.exceptions import KiwiBoxNameError, KiwiBoxArchNotFoundError


class BoxConfig:
    """
    **Implements reading of box configuration:**

    :param str boxname: name of the box from kiwi_boxconfig.yml
    :param str arch: arch name for box
    :param str config_file: path to the boxes config file
    """

    def __init__(
        self, boxname: str, arch: str = '', config_file: str = ''
    ) -> None:
        self.arch = arch or platform.machine()

        boxes_config = BoxesConfig(config_file)

        self.box_config = self._get_box_config(
            boxes_config.get_config(), boxname
        )
        if not self.box_config:
            raise KiwiBoxNameError('Box: {0} not found'.format(boxname))
        self.box_arch_config = self._get_box_arch_config(
            self.box_config, self.arch
        )

    def get_box_arch(self) -> str:
        return self.arch

    def get_box_memory_mbytes(self) -> str:
        return self.box_config.get('mem_mb') or ''

    def get_box_processors(self) -> str:
        return self.box_config.get('processors') or ''

    def get_box_console(self) -> str:
        return self.box_config.get('console') or ''

    def get_box_kernel_cmdline(self) -> str:
        return ' '.join(self.box_arch_config.get('cmdline') or '')

    def get_box_source(self) -> str:
        return self.box_arch_config.get('source') or ''

    def get_box_container(self) -> str:
        return self.box_arch_config.get('container') or ''

    def get_box_packages_file(self) -> str:
        return self.box_arch_config.get('packages_file') or ''

    def get_box_packages_shasum_file(self) -> str:
        packages_file = self.box_arch_config.get('packages_file') or ''
        if packages_file:
            packages_file += '.sha256'
        return packages_file

    def get_box_files(self) -> List[str]:
        return list(self.box_arch_config.get('boxfiles') or [])

    def get_box_checksum_files(self) -> List[str]:
        return list(self.box_arch_config.get('boxchecksums') or [])

    def get_box_signing_key(self) -> str:
        """
        Optional key file to verify the signatures of the box
        checksum files with, instead of the box keyring. The
        absolute path is returned, such that the key is clearly
        identified in the log
        """
        signing_key = self.box_arch_config.get('signing_key') or ''
        if signing_key:
            signing_key = os.path.abspath(os.path.expanduser(signing_key))
        return signing_key

    def use_initrd(self) -> bool:
        return bool(self.box_arch_config.get('use_initrd'))

    def _get_box_config(self, boxes_config: List[Dict], name: str) -> Dict:
        for box in boxes_config:
            if box.get('name') == name:
                return box
        return {}

    def _get_box_arch_config(self, box_config: Dict, arch: str) -> Dict:
        for box_arch in box_config.get('arch') or []:
            if box_arch.get('name') == arch:
                return box_arch
        raise KiwiBoxArchNotFoundError(
            f'No box configuration found for architecture: {arch}'
        )
