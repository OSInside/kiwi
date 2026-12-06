# Copyright (c) 2026 SUSE Software Solutions Germany GmbH.  All rights reserved.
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
import platform
from typing import Callable, Dict, List, Optional

import yaml
from cerberus import Validator

# project
from kiwi.boxbuild.boxes_config import BoxesConfig
from kiwi.boxbuild.boxes_config_schema import schema
from kiwi.boxbuild.defaults import BoxBuildDefaults

from kiwi.exceptions import KiwiBoxImportError

log = logging.getLogger('kiwi')


class BoxImport:
    """
    **Implements import of a box from the results of a kiwi build**

    The results of the kiwi image build of a box are the box
    files of the box. The box files of a VM box are the system
    image of the box as .qcow2 file and the tarball providing
    the kernel and initrd of the box as .tar* file. The box file
    of a container box is the container archive as .docker.tar*
    or .oci.tar* file. The box configuration created from this
    information uses the results directory as local box source
    and the container archive as local container, such that the
    box can be fetched and used like any other box

    :param str boxname: name of the box to create
    :param str import_dir: path to the kiwi build results of the box
    :param str arch: arch name for box, defaults to the host arch
    :param bool container:
        import requires the container archive instead of the
        VM box files True|False. The box files of the other box
        type are imported if present
    """

    default_memory = '4G'
    default_processors = 1
    default_console = 'hvc0'
    default_cmdline = ['root=LABEL=ROOT']

    def __init__(
        self,
        boxname: str,
        import_dir: str,
        arch: str = '',
        container: bool = False,
    ) -> None:
        if not os.path.isdir(import_dir):
            raise KiwiBoxImportError(
                f'Box import directory not found: {import_dir}'
            )
        self.boxname = boxname
        self.import_dir = os.path.abspath(import_dir)
        self.arch = arch or platform.machine()
        self.system = self._lookup_box_file(
            'system image (.qcow2)',
            lambda name: name.endswith('.qcow2'),
            required=not container,
        )
        self.kernel = self._lookup_box_file(
            'kernel/initrd tarball (.tar*)',
            BoxBuildDefaults.is_box_kernel_tarball,
            required=not container,
        )
        if bool(self.system) != bool(self.kernel):
            log.warning(
                'Incomplete VM box files in {0}, only importing '
                'the container'.format(self.import_dir)
            )
            self.system = self.kernel = ''
        self.container = self._lookup_box_file(
            'container archive (.docker.tar*, .oci.tar*)',
            BoxBuildDefaults.is_box_container_archive,
            required=container,
        )

    def write_config(
        self,
        config_file: str,
        ram: Optional[str] = None,
        smp: Optional[str] = None,
        console: Optional[str] = None,
    ) -> None:
        """
        Write the box configuration of the imported box

        If the config file exists, the imported box is added to
        the boxes in this file. For a box of the same name, the
        imported box files replace the box files of the same box
        type for the architecture. The box files of the other box
        type, the configuration of other architectures and the
        kernel command line are kept

        :param str config_file: path to the boxes config file
        :param str ram: main memory of the box, default: 4G
        :param str smp: number of CPUs of the box, default: 1
        :param str console: console name of the box kernel, default: hvc0
        """
        boxes: List[Dict] = []
        if os.path.exists(config_file):
            boxes = BoxesConfig(config_file).get_config()
        try:
            processors = int(smp) if smp else self.default_processors
        except ValueError:
            raise KiwiBoxImportError(f'Invalid number of CPUs: {smp}')
        box_config: Dict = {}
        for box in boxes:
            if box.get('name') == self.boxname:
                box_config = box
                break
        else:
            boxes.append(box_config)
        box_arch_list: List[Dict] = box_config.get('arch') or []
        box_arch_config: Dict = {}
        for box_arch in box_arch_list:
            if box_arch.get('name') == self.arch:
                box_arch_config = box_arch
                break
        else:
            box_arch_list.append(box_arch_config)
            box_arch_config.update(
                {
                    'name': self.arch,
                    'cmdline': list(self.default_cmdline),
                    'source': f'dir://{self.import_dir}',
                    'boxfiles': [],
                    'boxchecksums': [],
                    'container': '',
                    'use_initrd': True,
                }
            )
        if self.system:
            # the update check of a local box source does not
            # use a packages file
            box_arch_config.pop('packages_file', None)
            box_arch_config.update(
                {
                    'source': f'dir://{self.import_dir}',
                    'boxfiles': [self.kernel, self.system],
                    'boxchecksums': [],
                    'use_initrd': True,
                }
            )
        if self.container:
            box_arch_config['container'] = 'file://{0}'.format(
                os.sep.join([self.import_dir, self.container])
            )
        box_config.update(
            {
                'name': self.boxname,
                'mem_mb': ram or self.default_memory,
                'processors': processors,
                'console': console or self.default_console,
                'arch': box_arch_list,
            }
        )
        config_data = {'box': boxes}
        validator = Validator(schema)
        if not validator.validate(config_data):
            raise KiwiBoxImportError(
                f'Invalid box configuration: {validator.errors}'
            )
        log.info(f'Writing box config file: {config_file}')
        with open(config_file, 'w') as config:
            yaml.safe_dump(
                config_data, config, sort_keys=False, default_flow_style=False
            )

    def _lookup_box_file(
        self, description: str, match: Callable, required: bool = True
    ) -> str:
        box_files = sorted(
            name
            for name in os.listdir(self.import_dir)
            if match(name)
            and os.path.isfile(os.sep.join([self.import_dir, name]))
        )
        if len(box_files) > 1 or (required and not box_files):
            raise KiwiBoxImportError(
                'Expected one {0} in {1}, found: {2}'.format(
                    description, self.import_dir, box_files or 'none'
                )
            )
        return box_files[0] if box_files else ''
