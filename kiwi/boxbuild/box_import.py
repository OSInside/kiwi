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
import re
import glob
import yaml
import logging
import platform
from tempfile import TemporaryDirectory
from typing import Dict, List

# project
from kiwi.command import Command
from kiwi.path import Path
from kiwi.system.kernel import Kernel
from kiwi.utils.block import BlockID
from kiwi.boxbuild.boxes_config import BoxesConfig
from kiwi.boxbuild.defaults import BoxBuildDefaults

from kiwi.exceptions import KiwiBoxDownloadError

log = logging.getLogger('kiwi')


class BoxImport:
    """
    **Implements import of box file(s)**

    Imports a box which is not listed in the boxes config file
    into the local box cache, and adds the box to the boxes config
    file, such that it can be used for a build like a box which
    was downloaded

    :param string boxname: name of the imported box
    :param string arch: arch name of the imported box
    :param string config_file: path to the boxes config file which
        gets the box entry, created if it does not exist
    """

    root_label = 'ROOT'
    box_defaults = {'mem_mb': '8096M', 'processors': 4, 'console': 'hvc0'}

    def __init__(self, boxname: str, arch: str, config_file: str) -> None:
        self.boxname = boxname
        self.arch = arch or platform.machine()
        self.config_file = config_file
        self.box_dir = os.sep.join(
            [BoxBuildDefaults.get_local_box_cache_dir(), boxname]
        )
        self.box_stage_dir = f'{self.box_dir}.import'

    def import_container(self, container_file: str) -> str:
        """
        Import container box from an OCI archive file by podman

        The box is added to the boxes config file, without a source,
        which marks it as imported box, and with the name of the
        loaded image as box container. The box container of a box
        of the same name and arch, which was imported before, is
        replaced

        :param str container_file: path to the OCI archive file

        :raises KiwiBoxDownloadError:
            if the box is configured for download in the config file,
            if podman failed to load the file, or if the file does
            not contain exactly one image

        :return: name of the loaded image

        :rtype: str
        """
        config_data = self._get_config_data(check_box_dir=False)
        container_load = Command.run(
            ['sudo', 'podman', 'load', '-i', container_file],
            raise_on_error=False,
        )
        if container_load.returncode != 0:
            raise KiwiBoxDownloadError(
                'Failed to load box container from {0}: {1}'.format(
                    container_file, container_load.error
                )
            )
        # podman reports: Loaded image: name, or with older versions
        # Loaded image(s): name,name
        images = [
            image.strip()
            for line in container_load.output.splitlines()
            if line.startswith('Loaded image')
            for image in line.split(':', 1)[1].split(',')
        ]
        if len(images) != 1:
            raise KiwiBoxDownloadError(
                'Expected one image in {0}, podman loaded: {1}'.format(
                    container_file, images
                )
            )
        log.info(f'Loaded image: {images[0]}')
        self._add_config_entry(config_data, {'container': images[0]})
        return images[0]

    def import_system(self, system_file: str) -> None:
        """
        Import box from a box system image file in qcow2 format

        The system image is stored in the local box cache, and the
        kernel and initrd are extracted from it, like it happens on
        download of a box. The root partition of the system image
        is the partition with the filesystem label ROOT. The kernel
        command line of the box is taken from the grub config on
        the root partition, see _get_kernel_cmdline. The box is
        added to the boxes config file, without a source, which
        marks it as imported box. The system image of a box of the
        same name and arch, which was imported before, is replaced

        :param str system_file: path to the qcow2 system image file

        :raises KiwiBoxDownloadError:
            if the box is configured for download in the config file,
            or if its box cache directory belongs to another box
        """
        config_data = self._get_config_data()
        system_name = os.path.basename(system_file)
        if not system_name.endswith('.qcow2'):
            system_name += '.qcow2'
        Path.wipe(self.box_stage_dir)
        Path.create(self.box_stage_dir)
        try:
            log.info(f'Copying {system_file} to the box cache')
            Command.run(
                [
                    'cp',
                    '--reflink=auto',
                    '--sparse=always',
                    system_file,
                    os.sep.join([self.box_stage_dir, system_name]),
                ]
            )
            cmdline = self._extract_kernel_and_initrd(
                os.sep.join([self.box_stage_dir, system_name])
            )
        except Exception:
            Path.wipe(self.box_stage_dir)
            raise
        Path.wipe(self.box_dir)
        Command.run(['mv', self.box_stage_dir, self.box_dir])
        self._add_config_entry(
            config_data,
            {
                'cmdline': cmdline,
                'boxfiles': [system_name],
                'use_initrd': True,
            },
        )

    def _get_config_data(self, check_box_dir: bool = True) -> Dict:
        """
        Read the boxes config file, if it exists, and check that the
        box can be imported. The box entry for the arch must not
        belong to a box for download. With check_box_dir, the box
        cache directory must not belong to another box"""
        config_data: Dict = {'box': []}
        imported = False
        if os.path.exists(self.config_file):
            config_data = BoxesConfig(self.config_file).config_data
            for box in config_data.get('box') or []:
                if box['name'] != self.boxname:
                    continue
                for arch in box.get('arch') or []:
                    if arch['name'] != self.arch:
                        continue
                    if arch.get('source'):
                        raise KiwiBoxDownloadError(
                            'Box {0} for {1} is configured for download in '
                            '{2}, choose another box name'.format(
                                self.boxname, self.arch, self.config_file
                            )
                        )
                    imported = True
        if check_box_dir and os.path.exists(self.box_dir) and not imported:
            raise KiwiBoxDownloadError(
                'Box cache directory {0} belongs to another box, choose '
                'another box name or delete the directory'.format(self.box_dir)
            )
        return config_data

    def _add_config_entry(self, config_data: Dict, settings: Dict) -> None:
        """
        Add the imported box to the boxes config file. The given
        settings are added to the arch entry of a box which was
        imported before, such that a box can be imported as virtual
        machine and as container under the same name
        """
        arch_entry = {
            'name': self.arch,
            'cmdline': [],
            'boxfiles': [],
            'use_initrd': False,
        }
        boxes = config_data.setdefault('box', [])
        box = next((box for box in boxes if box['name'] == self.boxname), None)
        if not box:
            box = dict(name=self.boxname, **self.box_defaults, arch=[])
            boxes.append(box)
        archs = box.setdefault('arch', [])
        for arch in archs:
            if arch['name'] == self.arch:
                arch_entry = arch
                break
        else:
            archs.append(arch_entry)
        arch_entry.update(settings)
        log.info(f'Adding box {self.boxname} to {self.config_file}')
        with open(self.config_file, 'w') as config:
            yaml.safe_dump(
                config_data, config, default_flow_style=False, sort_keys=False
            )

    def _extract_kernel_and_initrd(self, system_image: str) -> List[str]:
        """
        Extract kernel and initrd from the /boot directory of the
        root partition of the qcow2 system image into the box stage
        directory, and the kernel command line from the grub config.
        The qcow2 image is connected read-only to a network block
        device by qemu-nbd

        :return: kernel command line options of the box

        :rtype: list
        """
        Command.run(['sudo', 'modprobe', 'nbd'])
        nbd_device = self._get_free_nbd_device()
        Command.run(
            [
                'sudo',
                'qemu-nbd',
                '--read-only',
                '--format=qcow2',
                f'--connect={nbd_device}',
                system_image,
            ]
        )
        try:
            # partitions of the connected image are not
            # reliably known to the kernel without a re-read
            Command.run(['sudo', 'blockdev', '--rereadpt', nbd_device])
            Command.run(['sudo', 'udevadm', 'settle'])
            root_partition = self._get_root_partition(nbd_device)
            with TemporaryDirectory(prefix='kiwi_box_import.') as root_dir:
                Command.run(
                    [
                        'sudo',
                        'mount',
                        '-o',
                        'ro',
                        f'{nbd_device}p{root_partition}',
                        root_dir,
                    ]
                )
                try:
                    kernel_version = self._copy_kernel_and_initrd(root_dir)
                    cmdline = self._get_kernel_cmdline(
                        root_dir, kernel_version, root_partition
                    )
                finally:
                    Command.run(['sudo', 'umount', root_dir])
        finally:
            Command.run(['sudo', 'qemu-nbd', '--disconnect', nbd_device])
        return cmdline

    def _get_root_partition(self, nbd_device: str) -> str:
        partition_prefix = f'{nbd_device}p'
        for partition in sorted(
            glob.glob(f'{partition_prefix}*'),
            key=lambda name: int(name.replace(partition_prefix, '')),
        ):
            if BlockID(partition, sudo=True).get_label() == self.root_label:
                return partition.replace(partition_prefix, '')
        raise KiwiBoxDownloadError(
            f'No partition with filesystem label {self.root_label} '
            'found in the box'
        )

    def _copy_kernel_and_initrd(self, root_dir: str) -> str:
        kernel = Kernel(root_dir).get_kernel()
        if not kernel:
            raise KiwiBoxDownloadError('No kernel found in the box')
        box_files = {
            f'kernel.{self.arch}': kernel.filename,
            f'initrd.{self.arch}': self._get_initrd_file(
                root_dir, kernel.version
            ),
        }
        for box_file, source_file in box_files.items():
            log.info(f'Extracting {box_file}')
            target_file = os.sep.join([self.box_stage_dir, box_file])
            Command.run(['sudo', 'cp', '-L', source_file, target_file])
            Command.run(
                ['sudo', 'chown', f'{os.getuid()}:{os.getgid()}', target_file]
            )
        return kernel.version

    def _get_kernel_cmdline(
        self, root_dir: str, kernel_version: str, root_partition: str
    ) -> List[str]:
        """
        Construct the kernel command line of the box from the kernel
        options in the grub config of the box. Boxes are built with
        grub and without a boot partition, the grub config is on the
        root partition. The console options are not taken over, the
        box console is set by boxbuild. Options which use a grub
        variable are not taken over, the variable is unknown outside
        of grub. Without a root option, the root partition is set
        as root device

        :return: kernel command line options

        :rtype: list
        """
        cmdline = []
        for option in self._get_grub_kernel_options(root_dir, kernel_version):
            if option.startswith('console='):
                continue
            if '$' in option:
                log.warning(
                    f'Kernel option {option} of the grub config not taken '
                    'over to the box, it uses a grub variable'
                )
                continue
            cmdline.append(option)
        if not any(option.startswith('root=') for option in cmdline):
            cmdline.insert(0, f'root=/dev/vda{root_partition}')
        log.info(f'Kernel command line: {" ".join(cmdline)}')
        return cmdline

    def _get_grub_kernel_options(
        self, root_dir: str, kernel_version: str
    ) -> List[str]:
        """
        Read the kernel options for the given kernel version from the
        grub config. These are the options of the linux command of the
        menu entry for the kernel, the first menu entry if there is no
        entry for the kernel. With the boot loader spec (blscfg), they
        are the options of the loader entry for the kernel
        """
        grub_config = ''
        for grub_dir in ['grub2', 'grub']:
            grub_config = self._read_root_owned_file(
                os.sep.join([root_dir, 'boot', grub_dir, 'grub.cfg'])
            )
            if grub_config:
                break
        else:
            raise KiwiBoxDownloadError('No grub config found in the box')
        linux_options = [
            (linux.group(1), linux.group(2).split())
            for linux in re.finditer(
                r'^\s*linux(?:efi|16)?\s+(\S+)(.*)$', grub_config, re.M
            )
        ]
        for kernel_file, options in linux_options:
            if kernel_file.endswith(kernel_version):
                return options
        if linux_options:
            return linux_options[0][1]
        if re.search(r'^\s*blscfg\b', grub_config, re.M):
            entries_dir = os.sep.join([root_dir, 'boot', 'loader', 'entries'])
            entries = Command.run(
                ['sudo', 'ls', '-1', entries_dir], raise_on_error=False
            )
            for entry in sorted(entries.output.splitlines()):
                if entry.endswith(f'{kernel_version}.conf'):
                    bls_options = re.search(
                        r'^\s*options\s+(.*)$',
                        self._read_root_owned_file(
                            os.sep.join([entries_dir, entry])
                        ),
                        re.M,
                    )
                    if bls_options:
                        return bls_options.group(1).split()
        raise KiwiBoxDownloadError(
            f'No kernel options for kernel {kernel_version} found in the '
            'grub config of the box'
        )

    def _read_root_owned_file(self, filename: str) -> str:
        # the grub config is readable for root only
        file_read = Command.run(['sudo', 'cat', filename], raise_on_error=False)
        return file_read.output if file_read.returncode == 0 else ''

    def _get_initrd_file(self, root_dir: str, kernel_version: str) -> str:
        for initrd_name in [
            f'initrd-{kernel_version}',
            f'initramfs-{kernel_version}.img',
        ]:
            initrd_file = os.sep.join([root_dir, 'boot', initrd_name])
            if os.path.exists(initrd_file):
                return initrd_file
        raise KiwiBoxDownloadError(
            f'No initrd for kernel {kernel_version} found in the box'
        )

    def _get_free_nbd_device(self) -> str:
        # the pid file exists only for a connected device
        for nbd_device in sorted(
            glob.glob('/sys/block/nbd*'),
            key=lambda name: int(name.replace('/sys/block/nbd', '')),
        ):
            if not os.path.exists(os.sep.join([nbd_device, 'pid'])):
                return os.sep.join(['/dev', os.path.basename(nbd_device)])
        raise KiwiBoxDownloadError('No free network block device found')
