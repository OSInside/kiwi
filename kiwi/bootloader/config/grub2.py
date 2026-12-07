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
from string import Template
from textwrap import dedent
import re
import sys
import os
import logging
import glob
import shutil
from collections import OrderedDict
from typing import Callable, Dict, List, Optional, Union

# project
from kiwi.xml_state import HostKeyCertificateT
from kiwi.bootloader.config.base import BootLoaderConfigBase
from kiwi.bootloader.template.grub2 import BootLoaderTemplateGrub2
from kiwi.boot.image.base import BootImageBase
from kiwi.command import Command
from kiwi.defaults import Defaults
from kiwi.exceptions import KiwiFileNotFound
from kiwi.firmware import FirmWare
from kiwi.path import Path
from kiwi.system.identifier import SystemIdentifier
from kiwi.system.kernel import Kernel
from kiwi.utils.reproducible import Reproducible
from kiwi.utils.sparse import SparseFile
from kiwi.utils.sync import DataSync
from kiwi.utils.sysconfig import SysConfig
from kiwi.utils.temporary import Temporary

from kiwi.exceptions import (
    KiwiTemplateError,
    KiwiBootLoaderGrubPlatformError,
    KiwiBootLoaderGrubModulesError,
    KiwiBootLoaderGrubSecureBootError,
    KiwiBootLoaderGrubFontError,
    KiwiBootLoaderGrubMenuEntryError,
    KiwiDiskGeometryError,
    KiwiCommandNotFound,
)

import kiwi.defaults as defaults

log = logging.getLogger('kiwi')


def func_name() -> str:
    """
    helper method to return name of caller
    """
    return sys._getframe(1).f_code.co_name


class BootLoaderConfigGrub2(BootLoaderConfigBase):
    """
    **grub2 bootloader configuration.**
    """

    def post_init(self, custom_args: Dict) -> None:
        """
        grub2 post initialization method

        :param dict custom_args:
            Contains grub config arguments

            .. code:: python

                {
                    'grub_directory_name': 'grub|grub2',
                    'offline': True|False,
                    'btrfs_path': Callable[[str], str]
                }

            With offline set to True the boot setup does not access
            the disk devices, see setup_disk_image_config_on_tree.
            btrfs_path returns the location of a path of the root
            tree in a btrfs root filesystem with subvolumes, e.g
            /@/boot for /boot, see _get_lookup_path
        """
        self.host_key_certificates: List[HostKeyCertificateT] = (
            self.xml_state.get_host_key_certificates()
        )
        self.efi_csm = (
            True
            if self.xml_state.build_type.get_eficsm() is None
            else self.xml_state.build_type.get_eficsm()
        )
        self.custom_args = custom_args
        self.config_options: List[str] = []
        arch = Defaults.get_platform_name()
        if arch == 'x86_64':
            # grub2 support for bios and efi systems
            self.arch = arch
        elif arch == 'loongarch64':
            # grub2 support for efi systems
            self.arch = arch
        elif arch.startswith('ppc64'):
            # grub2 support for ofw and opal systems
            self.arch = arch
        elif arch == 'ix86':
            # grub2 support for bios systems
            self.arch = arch
        elif arch == 'aarch64' or arch.startswith('arm'):
            # grub2 support for efi systems
            self.arch = arch
        elif arch.startswith('s390'):
            # grub2 support for s390x systems
            self.arch = arch
        elif arch == 'riscv64':
            # grub2 support for efi systems
            self.arch = arch
        else:
            raise KiwiBootLoaderGrubPlatformError(
                f'host architecture {arch} not supported for grub2 setup'
            )

        if self.custom_args and 'grub_directory_name' in self.custom_args:
            self.boot_directory_name = self.custom_args['grub_directory_name']
        else:
            self.boot_directory_name = 'grub'

        if self.custom_args and 'grub_load_command' in self.custom_args:
            self.grub_load = self.custom_args['grub_load_command']
        else:
            self.grub_load = 'source'

        if self.custom_args and 'config_options' in self.custom_args:
            self.config_options = self.custom_args['config_options']

        self.offline = bool(
            self.custom_args and self.custom_args.get('offline')
        )
        self.btrfs_path: Optional[Callable[[str], str]] = (
            self.custom_args.get('btrfs_path') if self.custom_args else None
        )

        self.terminal_output = (
            self.xml_state.get_build_type_bootloader_console()[0] or 'console'
        )

        self.terminal_input = (
            self.xml_state.get_build_type_bootloader_console()[1] or 'console'
        )

        self.gfxmode = self.xml_state.get_build_type_bootloader_video_mode()
        self.theme = self.get_boot_theme()
        self.timeout = self.get_boot_timeout_seconds()
        self.bootpartition = self.xml_state.build_type.get_bootpartition()
        self.timeout_style = (
            self.xml_state.get_build_type_bootloader_timeout_style()
        )
        self.displayname = self.xml_state.xml_data.get_displayname()
        self.bls = self.xml_state.get_build_type_bootloader_bls()
        self.serial_line_setup = (
            self.xml_state.get_build_type_bootloader_serial_line_setup()
        )
        self.continue_on_timeout = self.get_continue_on_timeout()
        self.failsafe_boot = self.failsafe_boot_entry_requested()
        self.mediacheck_boot = self.xml_state.build_type.get_mediacheck()
        self.xen_guest = self.xml_state.is_xen_guest()
        self.persistency_type = (
            self.xml_state.build_type.get_devicepersistency()
        )
        self.firmware = FirmWare(self.xml_state)
        self.target_table_type = self.firmware.get_partition_table_type()

        self.live_type = self.xml_state.build_type.get_flags()
        if not self.live_type:
            self.live_type = Defaults.get_default_live_iso_type()

        self.volume_id = (
            self.xml_state.build_type.get_volid() or Defaults.get_volume_id()
        )
        self.install_volid = (
            self.xml_state.build_type.get_volid()
            or Defaults.get_install_volume_id()
        )
        self.use_disk_password = (
            self.xml_state.get_build_type_bootloader_use_disk_password()
        )

        self.live_boot_options = [
            'root=live:CDLABEL={0}'.format(self.volume_id),
            'rd.live.image',
        ]
        self.install_boot_options = ['loglevel=0']
        if self.xml_state.get_initrd_system() == 'dracut':
            self.install_boot_options.append(
                'root=install:CDLABEL={0}'.format(self.install_volid)
            )
        if self.xml_state.build_type.get_hybridpersistent():
            self.live_boot_options += (
                Defaults.get_live_iso_persistent_boot_options(
                    self.xml_state.build_type.get_hybridpersistent_filesystem()
                )
            )

        if self.xml_state.is_xen_server():
            self.multiboot = True
        elif self.xen_guest:
            self.multiboot = False
        else:
            self.multiboot = False

        self.grub2 = BootLoaderTemplateGrub2()
        self.config: Optional[str] = None
        self.efi_boot_path: Optional[str] = None
        self.cmdline_failsafe: Optional[str] = None
        self.root_reference: Optional[str] = None
        self.cmdline: Optional[str] = None
        self.iso_boot = False
        self.early_boot_script_efi: Optional[str] = None
        self.boot_uuid: Optional[str] = None

    def write(self) -> None:
        """
        Write bootloader configuration

        * writes grub.cfg template by KIWI if template system is used
        * creates an embedded fat efi image for EFI ISO boot
        """
        if self.config:
            log.info('Writing KIWI template grub.cfg file')
            config_dir = self._get_grub2_boot_path()
            config_file = config_dir + '/grub.cfg'
            Path.create(config_dir)
            with open(config_file, 'w') as config:
                config.write(self.config)

    def write_meta_data(
        self,
        root_device: Optional[str] = None,
        write_device: Optional[str] = None,
        boot_options: str = '',
    ) -> None:
        """
        Write bootloader setup meta data files

        * cmdline arguments initialization
        * etc/default/grub setup file
        * etc/default/zipl2grub.conf.in (s390 only)

        :param string root_device: root device node
        :param string write_device: overlay root write device node
        :param string boot_options: kernel options as string
        :param bool iso_boot: indicate target is an ISO
        """
        self.cmdline = ' '.join(
            [self.get_boot_cmdline(root_device, write_device), boot_options]
        )
        self.cmdline_failsafe = ' '.join(
            [self.cmdline, Defaults.get_failsafe_kernel_options(), boot_options]
        )
        self.root_reference = self._get_root_cmdline_parameter(root_device)

        self._setup_default_grub()
        if self.arch.startswith('s390'):
            self._setup_zipl2grub_conf()

    def setup_disk_image_config(
        self,
        boot_uuid: Optional[str] = None,
        root_uuid: Optional[str] = None,
        hypervisor: Optional[str] = None,
        kernel: Optional[str] = None,
        initrd: Optional[str] = None,
        boot_options: Dict = {},
    ) -> None:
        """
        Create grub2 config file to boot from disk using grub2-mkconfig

        :param string boot_uuid: unused
        :param string root_uuid: unused
        :param string hypervisor: unused
        :param string kernel: unused
        :param string initrd: unused
        :param dict boot_options:

        options dictionary that has to contain the root and boot
        device and optional volume configuration. KIWI has to
        mount the system prior to run grub2-mkconfig.

        .. code:: python

            {
                'root_device': string,
                'boot_device': string,
                'efi_device': string,
                'system_volumes':
                    volume_manager_instance.get_volumes(),
                'system_root_volume':
                    volume_manager_instance.get_root_volume_name(),
                'system_partitions':
                    xml_state.get_partitions()
            }
        """
        self._mount_system(
            boot_options.get('device_map'),
            boot_options['root_device'],
            boot_options['boot_device'],
            boot_options.get('efi_device'),
            boot_options.get('system_volumes'),
            boot_options.get('system_root_volume'),
            boot_options.get('system_partitions'),
        )
        assert self.root_mount is not None
        config_file = os.sep.join(
            [
                self.root_mount.mountpoint,
                'boot',
                self.boot_directory_name,
                'grub.cfg',
            ]
        )
        # Setup/Update loader environment
        self._setup_loader_variables(
            self.xml_state.get_build_type_bootloader_environment_variables()
        )

        # Disable os-prober, it takes information from the host it
        # runs on which is not necessarily matching with the image
        os.environ.update({'GRUB_DISABLE_OS_PROBER': 'true'})
        Command.run(
            [
                'chroot',
                self.root_mount.mountpoint,
                os.path.basename(self._get_grub2_mkconfig_tool()),
                '-o',
                config_file.replace(self.root_mount.mountpoint, ''),
            ],
            os.environ,
        )
        if boot_options.get('root_device') != boot_options.get('boot_device'):
            # Create a boot -> . link on the boot partition.
            # The link is useful if the grub mkconfig command
            # references all boot files from /boot/... even if
            # an extra boot partition should cause it to read the
            # data from the toplevel
            bash_command = [
                'cd',
                os.sep.join([self.root_mount.mountpoint, 'boot']),
                '&&',
                'rm',
                '-f',
                'boot',
                '&&',
                'ln',
                '-s',
                '.',
                'boot',
            ]
            # not every filesystem supports symlinks, and the link is optional
            # therefore don't fail in case the link cannot be created
            Command.run(
                ['bash', '-c', ' '.join(bash_command)], raise_on_error=False
            )

        # Create UKI image if requested
        dracut_setup = self.xml_state.get_dracut_config('setup')
        if dracut_setup.uefi:
            boot_image = boot_options.get('boot_image')
            if boot_image:
                efi_uki_path = (
                    f'{self.root_mount.mountpoint}/boot/efi/EFI/Linux/'
                )
                Path.create(efi_uki_path)
                uki_image = boot_image.create_uki(self.cmdline)
                Command.run(['mv', uki_image, efi_uki_path])

        # Patch the written grub config file to actually work:
        # Unfortunately the grub tooling has several bugs and issues
        # which prevents it to work in image build environments.
        # More details can be found in the individual methods.
        # One fine day the following fix methods can hopefully
        # be deleted...
        self._fix_grub_root_device_reference(config_file, boot_options)
        self._fix_grub_loader_entries_boot_cmdline()
        self._fix_grub_loader_entries_linux_and_initrd_paths()
        self._fix_grub_etc_kernel_cmdline()
        self._fix_grub_env_blsdir(self.root_mount.mountpoint)

        # Select the menu entry of the first kernel flavor as default
        self._setup_kernel_flavor_default_entry(config_file)

        if self.firmware.efi_mode() and self.early_boot_script_efi:
            # in EFI mode the ESP is mounted by _mount_system()
            assert self.efi_mount is not None
            self._copy_grub_config_to_efi_path(
                self.efi_mount.mountpoint, self.early_boot_script_efi
            )
        self._umount_system()

    def setup_disk_image_config_on_tree(
        self,
        root_dir: str,
        cmdline: str,
        boot_image: Optional[BootImageBase] = None,
    ) -> None:
        """
        Create the grub2 config of an EFI disk image in the given
        root tree, without access to the disk devices. Used if the
        disk image is created from the root tree, e.g. by
        systemd-repart. grub2-mkconfig can't be used because it
        looks up the root device from the mounted root filesystem.
        Therefore the grub.cfg file is created from a template,
        with a menu entry for the kernel of each kernel flavor.
        etc/default/grub is setup such that grub2-mkconfig creates
        the config on the booted system the same way it does for
        a disk image created by the kiwi disk builder.

        The grub2 EFI images and the early boot script in the ESP
        below root_dir/boot/efi are created by setup_disk_boot_images
        which has to be called before. Its boot_uuid must be the
        UUID of the root filesystem.

        :param str root_dir: root tree of the disk image
        :param str cmdline: kernel command line including root=
        :param BootImageBase boot_image: boot image to create an UKI
        """
        self.cmdline = cmdline
        self.cmdline_failsafe = ' '.join(
            [cmdline, Defaults.get_failsafe_kernel_options()]
        )
        self._setup_default_grub(root_dir)
        self._setup_loader_variables(
            self.xml_state.get_build_type_bootloader_environment_variables(),
            root_dir,
        )
        self._fix_grub_env_blsdir(root_dir)

        dracut_setup = self.xml_state.get_dracut_config('setup')
        if dracut_setup.uefi:
            # The early boot script in the ESP chainloads the UKI,
            # see _create_early_boot_script_for_uki_chainload
            if boot_image:
                log.info('Creating UKI EFI binary')
                efi_uki_path = f'{root_dir}/boot/efi/EFI/Linux/'
                Path.create(efi_uki_path)
                Command.run(
                    ['mv', boot_image.create_uki(self.cmdline), efi_uki_path]
                )
        else:
            self._write_disk_config_on_tree(root_dir)

        if self.firmware.efi_mode() and self.early_boot_script_efi:
            self._copy_grub_config_to_efi_path(
                os.sep.join([root_dir, 'boot', 'efi']),
                self.early_boot_script_efi,
            )

    def _write_disk_config_on_tree(self, root_dir: str) -> None:
        """
        Write boot/<grub>/grub.cfg from the disk template to the
        given root tree, see setup_disk_image_config_on_tree

        :param str root_dir: root tree of the disk image
        """
        log.info('Creating grub2 disk config file from template')
        assert self.cmdline is not None
        assert self.cmdline_failsafe is not None
        bootpath = self._get_lookup_path(self.get_boot_path())
        if self.boot_uuid:
            search_params = f'--no-floppy --fs-uuid --set=root {self.boot_uuid}'
        else:
            search_params = '--no-floppy --file --set=root /boot/mbrid'
        parameters: Dict[str, Optional[Union[str, int]]] = {
            'search_params': search_params,
            'default_boot': '0',
            'boot_options': self.cmdline,
            'failsafe_boot_options': self.cmdline_failsafe,
            'gfxmode': self.gfxmode,
            'theme': self.theme,
            'boot_timeout': self.timeout,
            'boot_timeout_style': self.timeout_style or 'menu',
            'serial_line_setup': self.serial_line_setup or '',
            'bootpath': bootpath,
            'boot_directory_name': self.boot_directory_name,
            'terminal_input': self.terminal_input,
            'terminal_output': self.terminal_output,
        }
        title = self.get_menu_entry_title(plain=True)
        for index, flavor in enumerate(self.get_kernel_flavors()):
            suffix = f'_{index}' if index else ''
            boot_names = BootImageBase(
                self.xml_state, root_dir, root_dir
            ).get_boot_names(flavor)
            parameters[f'title{suffix}'] = self.get_kernel_flavor_title(
                title, flavor
            )
            parameters[f'kernel_file{suffix}'] = self._get_lookup_path(
                os.sep + os.path.relpath(boot_names.kernel_filename, root_dir)
            )
            parameters[f'initrd_file{suffix}'] = os.path.normpath(
                os.sep.join([bootpath, boot_names.initrd_name])
            )
        template = self.grub2.get_disk_template(
            self.failsafe_boot,
            'gfxterm' in self.terminal_output,
            'serial' in self.terminal_output or 'serial' in self.terminal_input,
            self._has_btrfs_relative_path(),
            kernel_count=len(self.get_kernel_flavors()),
        )
        try:
            config = template.substitute(parameters)
        except Exception as e:
            raise KiwiTemplateError(f'{type(e).__name__}: {format(e)}')
        config_dir = os.sep.join([root_dir, 'boot', self.boot_directory_name])
        Path.create(config_dir)
        with open(config_dir + '/grub.cfg', 'w') as config_file:
            config_file.write(config)

    def setup_install_image_config(
        self,
        mbrid: SystemIdentifier,
        hypervisor: str = 'xen.gz',
        kernel: str = 'linux',
        initrd: str = 'initrd',
    ) -> None:
        """
        Create grub2 config file to boot from an ISO install image

        :param string mbrid: mbrid file name on boot device
        :param string hypervisor: hypervisor name
        :param string kernel: kernel name
        :param string initrd: initrd name
        """
        log.info('Creating grub2 install config file from template')
        self.iso_boot = True
        has_graphics = False
        has_serial = False
        if 'gfxterm' in self.terminal_output:
            has_graphics = True
        if 'serial' in self.terminal_output or 'serial' in self.terminal_input:
            has_serial = True
        assert self.cmdline is not None
        assert self.cmdline_failsafe is not None
        # the identifier is calculated by the image builder
        mbrid_id = mbrid.get_id()
        assert mbrid_id is not None
        parameters = {
            'search_params': '--file --set=root /boot/' + mbrid_id,
            'default_boot': self.get_install_image_boot_default(),
            'kernel_file': kernel,
            'initrd_file': initrd,
            'boot_options': ' '.join(
                [self.cmdline] + self.install_boot_options
            ),
            'failsafe_boot_options': ' '.join(
                [self.cmdline_failsafe] + self.install_boot_options
            ),
            'gfxmode': self.gfxmode,
            'theme': self.theme,
            'boot_timeout': self.timeout,
            'boot_timeout_style': self.timeout_style or 'menu',
            'serial_line_setup': self.serial_line_setup or '',
            'bootpath': self.get_boot_path('iso'),
            'boot_directory_name': self.boot_directory_name,
            'efi_image_name': Defaults.get_efi_image_name(self.arch),
            'terminal_input': self.terminal_input,
            'terminal_output': self.terminal_output,
        }
        parameters.update(
            self._get_kernel_flavor_parameters(
                self.get_menu_entry_install_title(), kernel, initrd
            )
        )
        kernel_count = len(self.get_kernel_flavors())
        custom_template_path = self._get_custom_template()
        if custom_template_path:
            log.info('Using custom boot template')
            with open(custom_template_path) as custom_template_file:
                template = Template(custom_template_file.read())
        elif self.multiboot:
            log.info('Using multiboot install template')
            parameters['hypervisor'] = hypervisor
            template = self.grub2.get_multiboot_install_template(
                self.failsafe_boot,
                has_graphics,
                has_serial,
                self.continue_on_timeout,
                self._has_btrfs_relative_path(),
                kernel_count=kernel_count,
            )
        else:
            log.info('Using standard boot install template')
            template = self.grub2.get_install_template(
                self.failsafe_boot,
                has_graphics,
                has_serial,
                self.continue_on_timeout,
                self._has_btrfs_relative_path(),
                kernel_count=kernel_count,
            )
        try:
            self.config = template.substitute(parameters)
        except Exception as e:
            raise KiwiTemplateError(f'{type(e).__name__}: {format(e)}')
        if self.firmware.efi_mode() and self.early_boot_script_efi:
            self._copy_grub_config_to_efi_path(
                self.boot_dir, self.early_boot_script_efi, 'iso'
            )

    def setup_live_image_config(
        self,
        mbrid: SystemIdentifier,
        hypervisor: str = 'xen.gz',
        kernel: str = 'linux',
        initrd: str = 'initrd',
    ) -> None:
        """
        Create grub2 config file to boot a live media ISO image

        :param string mbrid: mbrid file name on boot device
        :param string hypervisor: hypervisor name
        :param string kernel: kernel name
        :param string initrd: initrd name
        """
        log.info('Creating grub2 live ISO config file from template')
        self.iso_boot = True
        has_graphics = False
        has_serial = False
        if 'gfxterm' in self.terminal_output:
            has_graphics = True
        if 'serial' in self.terminal_output or 'serial' in self.terminal_input:
            has_serial = True
        assert self.cmdline is not None
        assert self.cmdline_failsafe is not None
        # the identifier is calculated by the image builder
        mbrid_id = mbrid.get_id()
        assert mbrid_id is not None
        parameters = {
            'search_params': '--file --set=root /boot/' + mbrid_id,
            'default_boot': '0',
            'kernel_file': kernel,
            'initrd_file': initrd,
            'boot_options': ' '.join([self.cmdline] + self.live_boot_options),
            'failsafe_boot_options': ' '.join(
                [self.cmdline_failsafe] + self.live_boot_options
            ),
            'gfxmode': self.gfxmode,
            'theme': self.theme,
            'boot_timeout': self.timeout,
            'boot_timeout_style': self.timeout_style or 'menu',
            'serial_line_setup': self.serial_line_setup or '',
            'bootpath': self.get_boot_path('iso'),
            'boot_directory_name': self.boot_directory_name,
            'efi_image_name': Defaults.get_efi_image_name(self.arch),
            'terminal_input': self.terminal_input,
            'terminal_output': self.terminal_output,
        }
        parameters.update(
            self._get_kernel_flavor_parameters(
                self.get_menu_entry_title(plain=True), kernel, initrd
            )
        )
        kernel_count = len(self.get_kernel_flavors())
        custom_template_path = self._get_custom_template()
        if custom_template_path:
            log.info('Using custom boot template')
            with open(custom_template_path) as custom_template_file:
                template = Template(custom_template_file.read())
        elif self.multiboot:
            log.info('Using multiboot template')
            parameters['hypervisor'] = hypervisor
            template = self.grub2.get_multiboot_iso_template(
                self.failsafe_boot,
                has_graphics,
                has_serial,
                self.mediacheck_boot,
                self._has_btrfs_relative_path(),
                kernel_count=kernel_count,
            )
        else:
            log.info('Using standard boot template')
            template = self.grub2.get_iso_template(
                self.failsafe_boot,
                has_graphics,
                has_serial,
                self.mediacheck_boot,
                self._has_btrfs_relative_path(),
                kernel_count=kernel_count,
            )
        try:
            self.config = template.substitute(parameters)
        except Exception as e:
            raise KiwiTemplateError(f'{type(e).__name__}: {format(e)}')
        if self.firmware.efi_mode() and self.early_boot_script_efi:
            self._copy_grub_config_to_efi_path(
                self.boot_dir, self.early_boot_script_efi, 'iso'
            )

    def _get_kernel_flavor_parameters(
        self, title: str, kernel: str, initrd: str
    ) -> Dict[str, str]:
        """
        Template parameters of the boot menu entry of the kernel of
        each kernel flavor, see get_kernel_flavors()

        The parameters of the first flavor are title, kernel_file and
        initrd_file, those of each further flavor have the index of
        the flavor appended, see BootLoaderTemplateGrub2. The file
        names of a flavor are provided by
        Defaults.get_iso_kernel_flavor_file_name()

        :param str title: menu entry title
        :param str kernel: kernel file name
        :param str initrd: initrd file name

        :return: template parameters

        :rtype: dict
        """
        parameters = {}
        for index, flavor in enumerate(self.get_kernel_flavors()):
            suffix = f'_{index}' if index else ''
            parameters[f'title{suffix}'] = self.get_kernel_flavor_title(
                title, flavor
            )
            parameters[f'kernel_file{suffix}'] = (
                Defaults.get_iso_kernel_flavor_file_name(kernel, index, flavor)
            )
            parameters[f'initrd_file{suffix}'] = (
                Defaults.get_iso_kernel_flavor_file_name(initrd, index, flavor)
            )
        return parameters

    def setup_install_boot_images(
        self, mbrid: SystemIdentifier, lookup_path: Optional[str] = None
    ) -> None:
        """
        Create/Provide grub2 boot images and metadata

        In order to boot from the ISO grub2 modules, images and theme
        data needs to be created and provided at the correct place on
        the iso filesystem

        :param string mbrid: mbrid file name on boot device
        :param string lookup_path: custom module lookup path
        """
        log.info('Creating grub2 bootloader images')
        if self.firmware.efi_mode():
            self.efi_boot_path = self.create_efi_path(in_sub_dir='')

        # the identifier is calculated by the image builder
        mbrid_id = mbrid.get_id()
        assert mbrid_id is not None
        log.info('Creating identifier file %s', mbrid_id)
        grub_boot_path = self._get_grub2_boot_path()
        Path.create(grub_boot_path)
        mbrid.write(self.boot_dir + '/boot/' + mbrid_id)
        mbrid.write(self.boot_dir + '/boot/mbrid')

        if self.theme:
            self._copy_theme_data_to_boot_directory(lookup_path, 'iso')

        if self._supports_platform_modules():
            self._copy_bios_modules_to_boot_directory(lookup_path)
            self._setup_platform_image(mbrid=mbrid, lookup_path=lookup_path)

        if self.firmware.efi_mode():
            self._setup_EFI_path(lookup_path)

        if self.firmware.efi_mode() == 'efi':
            self._setup_efi_image(
                mbrid=mbrid, lookup_path=lookup_path, target_type='iso'
            )
            self._copy_efi_modules_to_boot_directory(lookup_path)
        elif self.firmware.efi_mode() == 'uefi':
            self._setup_secure_boot_efi_image(
                lookup_path=lookup_path, mbrid=mbrid, target_type='iso'
            )

        log.info('Creating loopback config')
        loopback_file = os.path.normpath(
            os.sep.join([grub_boot_path, 'loopback.cfg'])
        )
        self._create_loopback_config(loopback_file)

    def setup_live_boot_images(
        self, mbrid: SystemIdentifier, lookup_path: Optional[str] = None
    ) -> None:
        """
        Create/Provide grub2 boot images and metadata

        Calls setup_install_boot_images because no different action required
        """
        self.setup_install_boot_images(mbrid, lookup_path)

    def setup_disk_boot_images(
        self,
        boot_uuid: str,
        efi_uuid: Optional[str] = None,
        lookup_path: Optional[str] = None,
    ) -> None:
        """
        Create/Provide grub2 boot images and metadata

        In order to boot from the disk grub2 modules, images and theme
        data needs to be created and provided at the correct place in
        the filesystem

        :param string boot_uuid: boot device UUID
        :param string efi_uuid: EFI device UUID
        :param string lookup_path: custom module lookup path
        """
        log.info('Creating grub2 bootloader images')
        self.boot_uuid = boot_uuid

        if self.firmware.efi_mode():
            self.efi_boot_path = self.create_efi_path()

        if self.theme:
            self._copy_theme_data_to_boot_directory(lookup_path, 'disk')

        if not self.xen_guest and self._supports_platform_modules():
            self._copy_bios_modules_to_boot_directory(lookup_path)

        if self.firmware.efi_mode() == 'efi':
            self._setup_efi_image(
                uuid=boot_uuid, efi_uuid=efi_uuid, lookup_path=lookup_path
            )
            self._copy_efi_modules_to_boot_directory(lookup_path)
        elif self.firmware.efi_mode() == 'uefi':
            # shim-install requires access to the disk device, thus
            # it can't be used in offline mode
            if self.offline or not self._get_shim_install():
                self._setup_secure_boot_efi_image(
                    lookup_path=lookup_path, uuid=boot_uuid, efi_uuid=efi_uuid
                )

        if self.xen_guest:
            self._copy_xen_modules_to_boot_directory(lookup_path)

    def _copy_grub_config_to_efi_path(
        self, root_path: str, config_file: str, target_type: str = 'disk'
    ) -> None:
        efi_boot_paths = Defaults.get_shim_vendor_directories(root_path)
        if not efi_boot_paths:
            # not all distributors installs a vendor directory but
            # have them in their encoded early boot script. Thus
            # the following code tries to look up the vendor string
            # from the signed grub binary
            grub_images = Defaults.get_signed_grub_loader(
                self.root_dir, target_type
            )
            for grub_image in grub_images:
                if grub_image and grub_image.filename:
                    strings_abspath = Path.which('strings', access_mode=os.X_OK)
                    if not strings_abspath:
                        raise KiwiCommandNotFound(
                            'strings command not found on buildhost'
                        )
                    bash_command = [
                        strings_abspath,
                        grub_image.filename,
                        '|',
                        'grep',
                        r'EFI\/',
                    ]
                    vendor_paths = Command.run(
                        ['bash', '-c', ' '.join(bash_command)],
                        raise_on_error=False,
                        raise_on_command_not_found=True,
                    )
                    if vendor_paths and vendor_paths.output:
                        for path in vendor_paths.output.strip().split(
                            os.linesep
                        ):
                            efi_boot_paths.append(
                                os.path.normpath(
                                    os.sep.join([root_path, path.strip()])
                                )
                            )
        if not efi_boot_paths:
            efi_boot_paths = [
                os.path.normpath(os.sep.join([root_path, 'EFI/BOOT']))
            ]
        for efi_boot_path in efi_boot_paths:
            Path.create(efi_boot_path)
            grub_config_file_for_efi_boot = os.sep.join(
                [efi_boot_path, 'grub.cfg']
            )
            if config_file != grub_config_file_for_efi_boot:
                log.info(
                    'Copying {0} -> {1} to be found by EFI'.format(
                        config_file, grub_config_file_for_efi_boot
                    )
                )
                shutil.copy2(config_file, grub_config_file_for_efi_boot)

    def _supports_platform_modules(self) -> bool:
        if self.efi_csm and (
            self.arch == 'ix86'
            or self.arch == 'x86_64'
            or Defaults.is_ppc64_arch(self.arch)
        ):
            return True
        return False

    def _setup_zipl2grub_conf(self) -> None:
        zipl2grub_config_file = ''.join(
            [self.root_dir, '/etc/default/zipl2grub.conf.in']
        )
        zipl2grub_config_file_orig = ''.join(
            [self.root_dir, '/etc/default/zipl2grub.conf.in.orig']
        )
        target_type = self.xml_state.get_build_type_bootloader_targettype()
        target_blocksize = self.xml_state.build_type.get_target_blocksize()
        if target_type and os.path.exists(zipl2grub_config_file):
            if os.path.exists(zipl2grub_config_file_orig):
                # reset the original template file first
                shutil.copy2(zipl2grub_config_file_orig, zipl2grub_config_file)
            else:
                # no copy of the original template, create it
                shutil.copy2(zipl2grub_config_file, zipl2grub_config_file_orig)
            with open(zipl2grub_config_file) as zipl_config_file:
                zipl_config = zipl_config_file.read()
                zipl_config = re.sub(
                    r'(:menu)',
                    ':menu\n'
                    '    targettype = {0}\n'
                    '    targetbase = {1}\n'
                    '    targetblocksize = {2}\n'
                    '    targetoffset = {3}\n'
                    '    {4}'.format(
                        target_type if target_type != 'GPT' else 'SCSI',
                        self.custom_args['targetbase'],
                        target_blocksize or 512,
                        self._get_partition_start(
                            self.custom_args['targetbase']
                        ),
                        self._get_disk_geometry(self.custom_args['targetbase']),
                    ),
                    zipl_config,
                )
            log.debug('Updated zipl template as follows')
            with open(zipl2grub_config_file, 'w') as zipl_config_file:
                log.debug(zipl_config)
                zipl_config_file.write(zipl_config)

    def _setup_default_grub(self, root_dir: Optional[str] = None) -> None:
        """
        Create or update etc/default/grub by parameters required
        according to the root filesystem setup

        * GRUB_DEFAULT
        * GRUB_TIMEOUT
        * GRUB_TIMEOUT_STYLE
        * SUSE_BTRFS_SNAPSHOT_BOOTING
        * SUSE_REMOVE_LINUX_ROOT_PARAM
        * GRUB_BACKGROUND
        * GRUB_THEME
        * GRUB_SERIAL_COMMAND
        * GRUB_CMDLINE_LINUX
        * GRUB_CMDLINE_LINUX_DEFAULT
        * GRUB_GFXMODE
        * GRUB_TERMINAL_INPUT
        * GRUB_TERMINAL_OUTPUT
        * GRUB_DISTRIBUTOR
        * GRUB_DISABLE_LINUX_UUID
        * GRUB_DISABLE_LINUX_PARTUUID
        * GRUB_ENABLE_LINUX_LABEL

        :param str root_dir: root tree, defaults to the root_dir
        """
        assert self.cmdline is not None
        root_dir = root_dir or self.root_dir
        # elements to set only if not already in etc/default/grub
        grub_default_if_not_set_entries = {'GRUB_DEFAULT': 'saved'}
        # elements to set in any case
        grub_default_entries: Dict[str, Union[str, int]] = {
            'GRUB_TIMEOUT': self.timeout,
            'GRUB_GFXMODE': self.gfxmode,
        }
        if self.terminal_input:
            grub_default_entries['GRUB_TERMINAL_INPUT'] = '"{0}"'.format(
                self.terminal_input
            )
        if self.terminal_output:
            grub_default_entries['GRUB_TERMINAL_OUTPUT'] = '"{0}"'.format(
                self.terminal_output
            )
        grub_final_cmdline = re.sub(
            r'(^root=[^\s]+)|( root=[^\s]+)', '', self.cmdline
        ).strip()
        if self.persistency_type == 'by-label':
            label = re.search(r'(^root=[^\s]+)|( root=[^\s]+)', self.cmdline)
            if label:
                for match in label.groups():
                    if match and 'LABEL' in match:
                        grub_default_entries['GRUB_CMDLINE_LINUX'] = (
                            '"{0}"'.format(match.strip())
                        )
                        grub_default_entries['SUSE_REMOVE_LINUX_ROOT_PARAM'] = (
                            'true'
                        )
            grub_default_entries['GRUB_ENABLE_LINUX_LABEL'] = 'true'
            grub_default_entries['GRUB_DISABLE_LINUX_UUID'] = 'true'
        elif self.persistency_type == 'by-partuuid':
            grub_default_entries['GRUB_DISABLE_LINUX_UUID'] = 'true'
            grub_default_entries['GRUB_DISABLE_LINUX_PARTUUID'] = 'false'
        if self.displayname:
            grub_default_entries['GRUB_DISTRIBUTOR'] = '"{0}"'.format(
                self.displayname
            )
        if self.timeout_style:
            grub_default_entries['GRUB_TIMEOUT_STYLE'] = self.timeout_style
        if grub_final_cmdline:
            grub_default_entries['GRUB_CMDLINE_LINUX_DEFAULT'] = '"{0}"'.format(
                grub_final_cmdline
            )
        if self.serial_line_setup and (
            'serial' in self.terminal_input or 'serial' in self.terminal_output
        ):
            grub_default_entries['GRUB_SERIAL_COMMAND'] = '"{0}"'.format(
                self.serial_line_setup
            )
        if self.theme:
            theme_setup = '{0}/{1}/theme.txt'
            grub_default_entries['GRUB_THEME'] = theme_setup.format(
                ''.join(['/boot/', self.boot_directory_name, '/themes']),
                self.theme,
            )
            theme_background = '{0}/{1}/background.png'.format(
                ''.join(['/boot/', self.boot_directory_name, '/themes']),
                self.theme,
            )
            if os.path.exists(os.sep.join([root_dir, theme_background])):
                grub_default_entries['GRUB_BACKGROUND'] = theme_background
        if self.xml_state.build_type.get_btrfs_root_is_snapper_snapshot():
            grub_default_entries['SUSE_BTRFS_SNAPSHOT_BOOTING'] = 'true'
        if self.custom_args.get('crypto_disk'):
            grub_default_entries['GRUB_ENABLE_CRYPTODISK'] = 'y'

        enable_blscfg_implemented = Command.run(
            [
                'grep',
                '-q',
                'GRUB_ENABLE_BLSCFG',
                self._get_grub2_mkconfig_tool(),
            ],
            raise_on_error=False,
        )
        if self.bls and enable_blscfg_implemented.returncode == 0:
            grub_default_entries['GRUB_ENABLE_BLSCFG'] = 'true'

        if self.arch.startswith('s390') and self.host_key_certificates:
            # At the moment no generic enabler for secure execution
            # on s390 exists in grub upstream. Thus the following
            # variable setup is distribution specific:
            # Enable Secure Execution: SUSE specific variables
            host_key_list: List[str] = []
            signing_key_list: List[str] = []
            revocation_key_list: List[str] = []
            grub_default_entries['SUSE_S390_SE_ENABLE'] = 'true'
            grub_default_entries['SUSE_S390_SE_CA_CERT'] = (
                self.host_key_certificates[0]['hkd_ca_cert']
            )
            for host_key_certificate in self.host_key_certificates:
                signing_key_list.append(host_key_certificate['hkd_sign_cert'])
                host_key_list += host_key_certificate['hkd_cert']
                if host_key_certificate.get('hkd_revocation_list'):
                    revocation_key_list += host_key_certificate[
                        'hkd_revocation_list'
                    ]
            grub_default_entries['SUSE_S390_SE_HOST_KEY'] = ','.join(
                host_key_list
            )
            grub_default_entries['SUSE_S390_SE_HOST_KEY_SIGNING_KEY'] = (
                ','.join(signing_key_list)
            )
            if revocation_key_list:
                grub_default_entries['SUSE_S390_SE_REVOCATION_LIST'] = ','.join(
                    revocation_key_list
                )

        if grub_default_entries:
            log.info('Writing grub2 defaults file')
            grub_default_location = ''.join([root_dir, '/etc/default/'])
            if os.path.exists(grub_default_location):
                grub_default_file = ''.join([grub_default_location, 'grub'])
                grub_default = SysConfig(grub_default_file)
                grub_default_entries_sorted = OrderedDict(
                    sorted(grub_default_entries.items())
                )
                for key, value in list(grub_default_entries_sorted.items()):
                    log.info('{0}:{1}'.format(key, value))
                    grub_default[key] = value
                grub_default_if_not_set_entries_sorted = OrderedDict(
                    sorted(grub_default_if_not_set_entries.items())
                )
                for key, value in list(
                    grub_default_if_not_set_entries_sorted.items()
                ):
                    if not grub_default.get(key):
                        log.info('{0}:{1}'.format(key, value))
                        grub_default[key] = value
                grub_default.write()

    def _setup_secure_boot_efi_image(
        self,
        lookup_path: Optional[str],
        uuid: Optional[str] = None,
        efi_uuid: Optional[str] = None,
        mbrid: Optional[SystemIdentifier] = None,
        target_type: str = 'disk',
    ) -> None:
        """
        Provide the shim loader and the shim signed grub2 loader
        in the required boot path. Normally this task is done by
        the shim-install tool. However, shim-install does not exist
        on all distributions and the script does not operate well
        in e.g CD environments from which we generate live and/or
        install media. Thus shim-install is used if possible at
        install time of the bootloader because it requires access
        to the target block device. In any other case this setup
        code should act as the fallback solution
        """
        log.warning('Running fallback setup for shim secure boot efi image')
        if not lookup_path:
            lookup_path = self.boot_dir
        grub_images = Defaults.get_signed_grub_loader(lookup_path, target_type)
        shim_images = Defaults.get_shim_loader(lookup_path)
        if not grub_images:
            raise KiwiBootLoaderGrubSecureBootError(
                'Signed grub2 efi loader not found'
            )
        assert self.efi_boot_path is not None
        # The shim concept is based on a two step system including a
        # grub image(shim) that got signed by Microsoft followed by
        # a grub image that got signed by the shim. The shim image
        # is the one that gets loaded by the firmware which itself
        # loads the second stage grub image
        for grub_image in grub_images:
            if grub_image.binaryname:
                if shim_images:
                    target_grub_image_name = os.sep.join(
                        [self.efi_boot_path, grub_image.binaryname]
                    )
                else:
                    # Without shim a self signed grub image is used that
                    # gets loaded by the firmware
                    target_grub_image_name = os.sep.join(
                        [self.efi_boot_path, grub_image.targetname]
                    )
                if not self._efi_file_exists(target_grub_image_name):
                    log.info(f'Using grub image: {grub_image.filename}')
                    Command.run(
                        ['cp', grub_image.filename, target_grub_image_name]
                    )
        for shim_image in shim_images:
            if shim_image.filename:
                target_efi_image_name = os.sep.join(
                    [self.efi_boot_path, shim_image.binaryname]
                )
                if not self._efi_file_exists(target_efi_image_name):
                    log.info(f'Using shim image: {shim_image.filename}')
                    Command.run(
                        ['cp', shim_image.filename, target_efi_image_name]
                    )
        # mok manager
        mok_managers = Defaults.get_mok_manager(lookup_path)
        if mok_managers and shim_images:
            for mok_manager in mok_managers:
                target_mok_manager = os.sep.join(
                    [self.efi_boot_path, os.path.basename(mok_manager)]
                )
                if not self._efi_file_exists(target_mok_manager):
                    log.info(f'Using mok image: {mok_manager}')
                    Command.run(['cp', mok_manager, self.efi_boot_path])
        self._create_efi_config_search(uuid, efi_uuid, mbrid)

    @staticmethod
    def _efi_file_exists(file_path: str) -> bool:
        """
        Check if the given file exists, comparing the file name
        case insensitive. The EFI system partition is FAT based and
        thus case insensitive. Data synced from the distribution
        might already provide e.g. BOOTX64.EFI and we must not add
        a bootx64.efi duplicate next to it as such a duplicate
        conflicts on any case insensitive filesystem, e.g. when an
        ISO image gets extracted to a FAT formatted USB stick

        :param str file_path: file path to check

        :return: True if the file exists in any case, otherwise False

        :rtype: bool
        """
        if os.path.isfile(file_path):
            return True
        dir_name, file_name = os.path.split(file_path)
        try:
            entries = os.listdir(dir_name)
        except OSError:
            return False
        return file_name.lower() in (entry.lower() for entry in entries)

    def _setup_efi_image(
        self,
        uuid: Optional[str] = None,
        efi_uuid: Optional[str] = None,
        mbrid: Optional[SystemIdentifier] = None,
        lookup_path: Optional[str] = None,
        target_type: str = 'disk',
    ) -> None:
        """
        Provide the unsigned grub2 efi image in the required boot path
        If a prebuilt efi image as provided by the distribution could
        be found, this image will be used. If no such image could be
        found we create a custom image with a pre defined set of
        grub modules
        """
        if not lookup_path:
            lookup_path = self.boot_dir
        grub_images = Defaults.get_unsigned_grub_loader(
            lookup_path, target_type
        )
        can_write = self.xml_state.build_type.get_overlayroot_write_partition()
        if grub_images and can_write is not False:
            assert self.efi_boot_path is not None
            for grub_image in grub_images:
                log.info(f'Using prebuilt unsigned efi image: {grub_image}')
                target_grub_image_name = os.sep.join(
                    [self.efi_boot_path, grub_image.targetname]
                )
                Command.run(['cp', grub_image.filename, target_grub_image_name])
            self._create_efi_config_search(uuid, efi_uuid, mbrid)
        else:
            log.info('Creating unsigned efi image')
            self._create_efi_image(uuid, efi_uuid, mbrid, lookup_path)

    def _setup_chrp_config(self, mbrid: SystemIdentifier) -> None:
        early_boot_script = os.path.normpath(
            os.sep.join(
                [self._get_grub2_boot_path(), 'powerpc-ieee1275', 'grub.cfg']
            )
        )
        self._create_early_boot_script_for_mbrid_search(
            early_boot_script, mbrid
        )
        chrp_dir = os.path.normpath(os.sep.join([self.boot_dir, 'ppc']))
        Path.create(chrp_dir)
        chrp_bootinfo_file = os.sep.join([chrp_dir, 'bootinfo.txt'])
        chrp_config = (
            dedent(
                '''
            <chrp-boot>
            <description>{os_name}</description>
            <os-name>{os_name}</os-name>
            <boot-script>boot &device;:1,\\boot\\grub2\\powerpc-ieee1275\\{chrp_loader}</boot-script>
            </chrp-boot>
        '''
            ).strip()
            + os.linesep
        )
        with open(chrp_bootinfo_file, 'w') as chrp_bootinfo:
            chrp_bootinfo.write(
                chrp_config.format(
                    os_name=self.get_menu_entry_install_title(),
                    chrp_loader=Defaults.get_grub_chrp_loader(self.boot_dir),
                )
            )

    def _setup_platform_image(
        self, mbrid: SystemIdentifier, lookup_path: Optional[str] = None
    ) -> None:
        """
        Provide bios grub image
        """
        if not lookup_path:
            lookup_path = self.boot_dir
        grub_image = Defaults.get_grub_platform_core_loader(lookup_path)
        if grub_image:
            log.info(f'Using prebuilt bios image: {grub_image}')
        else:
            log.info('Creating bios image')
            self._create_platform_image(mbrid, lookup_path)
        if Defaults.is_ppc64_arch(Defaults.get_platform_name()):
            self._setup_chrp_config(mbrid)
            return
        bash_command = ' '.join(
            [
                'cat',
                self._get_grub_platform_modules_path(lookup_path)
                + '/cdboot.img',
                grub_image or self._get_grub_platform_image_name(lookup_path),
                '>',
                os.sep.join(
                    [
                        self._get_grub_platform_modules_path(lookup_path),
                        Defaults.get_iso_grub_loader(),
                    ]
                ),
            ]
        )
        Command.run(['bash', '-c', bash_command])

    def _create_embedded_fat_efi_image(self, path: str) -> None:
        """
        Creates a EFI system partition image at the given path.
        Must be called after setup_install_boot_images and write.
        """
        fat_image_mbsize = int(
            self.xml_state.build_type.get_efifatimagesize()
            or defaults.EFI_FAT_IMAGE_SIZE
        )
        efi_folder = Temporary(prefix='efi_folder').new_dir()
        efi_data = DataSync(self.boot_dir + '/EFI/', efi_folder.name)
        efi_data.sync_data(
            options=Defaults.get_sync_options(),
            exclude=Defaults.get_exclude_list_from_custom_exclude_files_for_efifatimage(
                self.root_dir
            ),
        )
        SparseFile.create(path, f'{fat_image_mbsize}M')
        mkdosfs_options = ['-n', 'BOOT']
        volume_id = Reproducible.get_seeded_hex('efi-fat-image')
        if volume_id:
            # mkdosfs < 4.3 does not honor SOURCE_DATE_EPOCH.
            # mcopy honors SOURCE_DATE_EPOCH
            mkdosfs_options = ['--invariant', '-i', volume_id[:8]] + (
                mkdosfs_options
            )
        Command.run(['mkdosfs'] + mkdosfs_options + [path])
        Command.run(
            ['mcopy', '-Do', '-s', '-i', path, efi_folder.name, '::EFI']
        )

    def _create_efi_image(
        self,
        uuid: Optional[str] = None,
        efi_uuid: Optional[str] = None,
        mbrid: Optional[SystemIdentifier] = None,
        lookup_path: Optional[str] = None,
    ) -> None:
        assert self.efi_boot_path is not None
        dracut_setup = self.xml_state.get_dracut_config('setup')
        early_boot_script = os.path.normpath(
            os.sep.join([self.efi_boot_path, 'earlyboot.cfg'])
        )
        self.early_boot_script_efi = early_boot_script
        if dracut_setup.uefi and efi_uuid:
            self._create_early_boot_script_for_uki_chainload(
                early_boot_script, efi_uuid
            )
        elif uuid:
            self._create_early_boot_script_for_uuid_search(
                early_boot_script, uuid
            )
        else:
            self._create_early_boot_script_for_mbrid_search(
                early_boot_script, mbrid
            )
        # EFI images are only created on architectures with EFI support
        efi_image_name = Defaults.get_efi_image_name(self.arch)
        efi_module_directory_name = Defaults.get_efi_module_directory_name(
            self.arch
        )
        assert efi_image_name and efi_module_directory_name
        root_efi_path = '/boot/efi/EFI/BOOT/'
        root_efi_image = root_efi_path + efi_image_name

        Path.create(self.root_dir + root_efi_path)

        module_list = Defaults.get_grub_efi_modules(multiboot=self.xen_guest)
        module_path = self._get_efi_modules_path(self.root_dir)
        if os.path.exists(module_path + '/linuxefi.mod'):
            module_list.append('linuxefi')

        early_boot_script_on_media = (
            self.root_dir + root_efi_path + 'earlyboot.cfg'
        )
        if early_boot_script != early_boot_script_on_media:
            log.debug(
                f'Copy earlyboot to media path: {early_boot_script_on_media}'
            )
            shutil.copy2(early_boot_script, early_boot_script_on_media)
        mkimage_call = Command.run(
            [
                'chroot',
                self.root_dir,
                os.path.basename(self._get_grub2_mkimage_tool())
                or 'grub2-mkimage',
                '-O',
                efi_module_directory_name,
                '-o',
                root_efi_image,
                '-c',
                root_efi_path + 'earlyboot.cfg',
                '-p',
                os.path.join(
                    self._get_lookup_path(self.get_boot_path()),
                    self.boot_directory_name,
                ),
                '-d',
                module_path.replace(self.root_dir, ''),
            ]
            + module_list
        )
        log.debug(mkimage_call.output)

        # Copy generated EFI image to the media directory if this
        # is different from the system root directory, e.g the case
        # for live image builds or when using a custom kiwi initrd
        efi_image_root_file = self.root_dir + root_efi_image
        efi_image_media_file = os.sep.join(
            [self.efi_boot_path, os.path.basename(efi_image_root_file)]
        )
        if efi_image_root_file != efi_image_media_file:
            log.debug(f'Copy grub image to media path: {efi_image_media_file}')
            Path.create(os.path.dirname(efi_image_media_file))
            shutil.copy2(efi_image_root_file, efi_image_media_file)

    def _create_efi_config_search(
        self,
        uuid: Optional[str] = None,
        efi_uuid: Optional[str] = None,
        mbrid: Optional[SystemIdentifier] = None,
    ) -> None:
        assert self.efi_boot_path is not None
        dracut_setup = self.xml_state.get_dracut_config('setup')
        efi_boot_config = self.efi_boot_path + '/grub.cfg'
        self.early_boot_script_efi = efi_boot_config
        if dracut_setup.uefi and efi_uuid:
            self._create_early_boot_script_for_uki_chainload(
                efi_boot_config, efi_uuid
            )
        elif uuid:
            self._create_early_boot_script_for_uuid_search(
                efi_boot_config, uuid
            )
        else:
            self._create_early_boot_script_for_mbrid_search(
                efi_boot_config, mbrid
            )

    def _create_platform_image(
        self, mbrid: SystemIdentifier, lookup_path: Optional[str] = None
    ) -> None:
        early_boot_script = os.path.normpath(
            os.sep.join([self._get_grub2_boot_path(), 'earlyboot.cfg'])
        )
        self._create_early_boot_script_for_mbrid_search(
            early_boot_script, mbrid
        )
        early_boot_script_on_media = os.sep.join(
            [self.root_dir, 'boot', self.boot_directory_name, 'earlyboot.cfg']
        )
        if early_boot_script != early_boot_script_on_media:
            log.debug(
                f'Copy earlyboot to media path: {early_boot_script_on_media}'
            )
            Path.create(os.path.dirname(early_boot_script_on_media))
            shutil.copy2(early_boot_script, early_boot_script_on_media)
        mkimage_call = Command.run(
            [
                'chroot',
                self.root_dir,
                os.path.basename(self._get_grub2_mkimage_tool())
                or 'grub2-mkimage',
                '-O',
                Defaults.get_grub_platform_module_directory_name(),
                '-o',
                self._get_grub_platform_image_name(self.root_dir).replace(
                    self.root_dir, ''
                ),
                '-c',
                early_boot_script.replace(self.boot_dir, ''),
                '-p',
                os.sep.join([self.get_boot_path(), self.boot_directory_name]),
                '-d',
                self._get_grub_platform_modules_path(self.root_dir).replace(
                    self.root_dir, ''
                ),
            ]
            + Defaults.get_grub_platform_modules(multiboot=self.xen_guest)
        )
        log.debug(mkimage_call.output)

        # Copy generated EFI image to the media directory if this
        # is different from the system root directory, e.g the case
        # for live image builds or when using a custom kiwi initrd
        bios_image_root_file = self._get_grub_platform_image_name(self.root_dir)
        # without a lookup path the boot directory is used, the
        # same as for the lookup of the grub modules
        bios_image_media_file = bios_image_root_file.replace(
            self.root_dir, lookup_path or self.boot_dir
        )
        if bios_image_root_file != bios_image_media_file:
            log.debug(f'Copy grub image to media path: {bios_image_media_file}')
            Path.create(os.path.dirname(bios_image_media_file))
            shutil.copy2(bios_image_root_file, bios_image_media_file)

    def _create_early_boot_script_for_uki_chainload(
        self, filename: str, uuid: str
    ) -> None:
        with open(filename, 'w') as early_boot:
            early_boot.write(
                f'search --no-floppy --set=root --fs-uuid {uuid}{os.linesep}'
            )
            early_boot.write(
                f'chainloader ($root)/EFI/Linux/kiwi.efi{os.linesep}'
            )
            early_boot.write(f'boot{os.linesep}')

    def _create_early_boot_script_for_uuid_search(
        self, filename: str, uuid: str
    ) -> None:
        with open(filename, 'w') as early_boot:
            if self._has_btrfs_relative_path():
                early_boot.write(
                    'set btrfs_relative_path="yes"{0}'.format(os.linesep)
                )
            if self.custom_args.get('boot_is_crypto'):
                early_boot.write('insmod cryptodisk{0}'.format(os.linesep))
                early_boot.write('insmod luks{0}'.format(os.linesep))
                early_boot.write(
                    'cryptomount -u {0}{1}'.format(
                        uuid.replace('-', ''), os.linesep
                    )
                )
                early_boot.write(
                    'set root="cryptouuid/{0}"{1}'.format(
                        uuid.replace('-', ''), os.linesep
                    )
                )
            early_boot.write(
                'search --fs-uuid --set=root {0}{1}'.format(uuid, os.linesep)
            )
            early_boot.write(
                'set prefix=($root){0}{1}'.format(
                    os.path.join(
                        self._get_lookup_path(self.get_boot_path()),
                        self.boot_directory_name,
                    ),
                    os.linesep,
                )
            )
            early_boot.write(
                '{0} ($root){1}/grub.cfg{2}'.format(
                    self.grub_load,
                    os.path.join(
                        self._get_lookup_path(self.get_boot_path()),
                        self.boot_directory_name,
                    ),
                    os.linesep,
                )
            )

    def _create_early_boot_script_for_mbrid_search(
        self, filename: str, mbrid: Optional[SystemIdentifier]
    ) -> None:
        with open(filename, 'w') as early_boot:
            if self._has_btrfs_relative_path():
                early_boot.write(
                    'set btrfs_relative_path="yes"{0}'.format(os.linesep)
                )
            if mbrid:
                early_boot.write(
                    f'search --file --set=root /boot/{mbrid.get_id()}{os.linesep}'
                )
            else:
                # Fallback search for /boot/mbrid
                early_boot.write(
                    f'search --file --set=root /boot/mbrid{os.linesep}'
                )
            early_boot.write(
                'set prefix=($root)/boot/{0}{1}'.format(
                    self.boot_directory_name, os.linesep
                )
            )
            early_boot.write(
                '{0} ($root)/boot/{1}/grub.cfg{2}'.format(
                    self.grub_load, self.boot_directory_name, os.linesep
                )
            )

    def _get_grub2_mkimage_tool(self) -> str:
        grub_mkimage_file_path = ''
        for grub_mkimage_tool in ['grub2-mkimage', 'grub-mkimage']:
            grub_mkimage_file_path = (
                Path.which(grub_mkimage_tool, root_dir=self.root_dir) or ''
            )
            if grub_mkimage_file_path:
                break
        return grub_mkimage_file_path

    def _get_grub2_mkconfig_tool(self) -> str:
        grub_mkconfig_file_path = ''
        for grub_mkconfig_tool in ['grub2-mkconfig', 'grub-mkconfig']:
            grub_mkconfig_file_path = (
                Path.which(grub_mkconfig_tool, root_dir=self.root_dir) or ''
            )
            if grub_mkconfig_file_path:
                break
        return grub_mkconfig_file_path

    def _get_grub2_boot_path(self) -> str:
        return self.boot_dir + '/boot/' + self.boot_directory_name

    def _get_grub_platform_image_name(self, lookup_path: Optional[str]) -> str:
        return os.sep.join(
            [
                self._get_grub_platform_modules_path(lookup_path),
                Defaults.get_grub_platform_image_name(),
            ]
        )

    def _get_efi_modules_path(
        self,
        lookup_path: Optional[str] = '',
        arch: str = '',
        raise_on_error: bool = True,
    ) -> str:
        # EFI modules are only used on architectures with EFI support
        efi_module_directory_name = Defaults.get_efi_module_directory_name(
            arch or self.arch
        )
        assert efi_module_directory_name
        return self._get_module_path(
            efi_module_directory_name, lookup_path, raise_on_error
        )

    def _get_grub_platform_modules_path(
        self, lookup_path: Optional[str] = None
    ) -> str:
        return self._get_module_path(
            Defaults.get_grub_platform_module_directory_name(), lookup_path
        )

    def _get_xen_modules_path(self, lookup_path: Optional[str] = None) -> str:
        xen_module_directory_name = Defaults.get_efi_module_directory_name(
            'x86_64_xen'
        )
        assert xen_module_directory_name
        return self._get_module_path(
            xen_module_directory_name,
            lookup_path,
        )

    def _get_module_path(
        self,
        format_name: str,
        lookup_path: Optional[str] = '',
        raise_on_error: bool = True,
    ) -> str:
        if not lookup_path:
            lookup_path = self.boot_dir
        return Defaults.get_grub_path(lookup_path, format_name, raise_on_error)

    def _find_theme_background_file(self, lookup_path: str) -> Optional[str]:
        background_pattern = os.sep.join(
            [
                lookup_path,
                'boot',
                self.boot_directory_name,
                'themes',
                '*',
                'background.png',
            ]
        )
        for background_file in glob.iglob(background_pattern):
            return background_file
        return None

    def _copy_theme_data_to_boot_directory(
        self, lookup_path: Optional[str], target: str
    ) -> None:
        if not lookup_path:
            lookup_path = self.boot_dir
        font_name = 'unicode.pf2'
        efi_font_dir = Defaults.get_grub_efi_font_directory(lookup_path)
        boot_fonts_dir = os.path.normpath(
            os.sep.join(
                [
                    self.boot_dir,
                    self.get_boot_path(target),
                    self.boot_directory_name,
                    'fonts',
                ]
            )
        )
        try:
            unicode_font = Defaults.get_grub_path(lookup_path, font_name)
            if not os.path.exists(os.sep.join([boot_fonts_dir, font_name])):
                Path.create(boot_fonts_dir)
                Command.run(['cp', unicode_font, boot_fonts_dir])
            if efi_font_dir:
                Command.run(['cp', unicode_font, efi_font_dir])
        except Exception as issue:
            raise KiwiBootLoaderGrubFontError(
                'Setting up unicode font failed with {0}'.format(issue)
            )

        boot_theme_dir = os.sep.join(
            [self.boot_dir, 'boot', self.boot_directory_name, 'themes']
        )
        Path.create(boot_theme_dir)

        assert self.theme is not None
        theme_dir = Defaults.get_grub_path(
            lookup_path, 'themes/' + self.theme, raise_on_error=False
        )
        # some theme packages install the theme to the boot directory,
        # e.g grub2-breeze-theme on Fedora to /boot/grub2/themes/breeze
        lookup_boot_theme_dir = os.sep.join(
            [
                lookup_path,
                'boot',
                self.boot_directory_name,
                'themes',
                self.theme,
            ]
        )
        boot_theme_background_file = self._find_theme_background_file(
            lookup_path
        )
        if theme_dir and os.path.exists(theme_dir):
            if boot_theme_background_file:
                # A background file was found. Preserve a copy of the
                # file which was created at install time of the theme
                # package by the activate-theme script
                boot_theme_background_backup_file = os.sep.join(
                    [self.boot_dir, 'background.png']
                )
                Command.run(
                    [
                        'cp',
                        boot_theme_background_file,
                        boot_theme_background_backup_file,
                    ]
                )
            # sync theme data from install path to boot path
            data = DataSync(theme_dir, boot_theme_dir)
            data.sync_data(options=['-a'])
            if boot_theme_background_file:
                # Install preserved background file to the theme
                Command.run(
                    [
                        'mv',
                        boot_theme_background_backup_file,
                        os.sep.join([boot_theme_dir, self.theme]),
                    ]
                )
        elif os.path.isdir(lookup_boot_theme_dir):
            # sync theme data from the boot path of the lookup path,
            # unless the lookup path is the boot directory itself
            if os.path.realpath(lookup_boot_theme_dir) != os.path.realpath(
                os.sep.join([boot_theme_dir, self.theme])
            ):
                data = DataSync(lookup_boot_theme_dir, boot_theme_dir)
                data.sync_data(options=['-a'])
        elif boot_theme_background_file:
            # assume all theme data is in the directory of the
            # background file and just sync that directory to the
            # boot path
            data = DataSync(
                os.path.dirname(boot_theme_background_file), boot_theme_dir
            )
            data.sync_data(options=['-a'])

        self._check_boot_theme_exists()

    def _check_boot_theme_exists(self) -> None:
        if self.theme:
            theme_dir = os.sep.join(
                [
                    self.boot_dir,
                    'boot',
                    self.boot_directory_name,
                    'themes',
                    self.theme,
                ]
            )
            if not os.path.exists(theme_dir):
                log.warning('Theme %s not found', theme_dir)
                log.warning('Set bootloader terminal to console mode')
                self.terminal_input = 'console'
                self.terminal_output = 'console'

    def _setup_EFI_path(self, lookup_path: Optional[str]) -> None:
        """
        Copy efi boot data from lookup_path to the root directory
        """
        if not lookup_path:
            lookup_path = self.boot_dir
        efi_path = lookup_path + '/boot/efi/'
        if os.path.exists(efi_path):
            efi_data = DataSync(efi_path, self.boot_dir)
            efi_data.sync_data(options=['-a'])

    def _copy_efi_modules_to_boot_directory(
        self, lookup_path: Optional[str]
    ) -> None:
        self._copy_modules_to_boot_directory_from(
            self._get_efi_modules_path(lookup_path)
        )
        if self.arch == 'x86_64':
            # Also copy the 32bit EFI modules if present
            efi32_module_path = self._get_efi_modules_path(
                lookup_path, 'i386', raise_on_error=False
            )
            if os.path.exists(efi32_module_path):
                self._copy_modules_to_boot_directory_from(efi32_module_path)

    def _copy_bios_modules_to_boot_directory(
        self, lookup_path: Optional[str]
    ) -> None:
        self._copy_modules_to_boot_directory_from(
            self._get_grub_platform_modules_path(lookup_path)
        )

    def _copy_xen_modules_to_boot_directory(
        self, lookup_path: Optional[str]
    ) -> None:
        self._copy_modules_to_boot_directory_from(
            self._get_xen_modules_path(lookup_path)
        )

    def _copy_modules_to_boot_directory_from(self, module_path: str) -> None:
        boot_module_path = (
            self._get_grub2_boot_path() + '/' + os.path.basename(module_path)
        )
        try:
            Path.create(boot_module_path)
            data = DataSync(module_path + '/', boot_module_path)
            data.sync_data(options=['-a'], exclude=['*.module'])
        except Exception as e:
            raise KiwiBootLoaderGrubModulesError(
                f'Module synchronisation failed with: {format(e)}'
            )

    def _get_shim_install(self) -> Optional[str]:
        return Path.which(filename='shim-install', root_dir=self.boot_dir)

    def _fix_grub_env_blsdir(self, root_dir: str) -> None:
        """
        Unset the blsdir variable in the grub environment

        grub2-mkconfig stores blsdir in the grub environment if the
        boot loader entries are on btrfs or zfs. The value is the path
        relative to the root of that filesystem in the image build
        environment, e.g. the chroot path of the image root tree.
        With it the installed system fails to detect the blscfg
        entries and GRUB cannot boot the system. Without blsdir GRUB
        uses the default location of the entries

        :param str root_dir: root tree of the image
        """
        grubenv_file = os.sep.join(
            [root_dir, 'boot', self.boot_directory_name, 'grubenv']
        )
        try:
            with open(grubenv_file, 'rb') as grubenv:
                blsdir_set = any(
                    line.startswith(b'blsdir=') for line in grubenv
                )
        except OSError:
            # no grub environment, nothing to fix
            return
        if blsdir_set:
            log.info('Unset blsdir from the build environment in grubenv')
            Command.run(
                [
                    'chroot',
                    root_dir,
                    'grub2-editenv',
                    '-',
                    'unset',
                    'blsdir',
                ]
            )

    def _fix_grub_etc_kernel_cmdline(self) -> None:
        if self.cmdline:
            assert self.root_mount is not None
            etc_kernel_cmdline_file = ''.join(
                [self.root_mount.mountpoint, '/etc/kernel/cmdline']
            )
            if os.path.exists(etc_kernel_cmdline_file):
                log.debug(f'Updating etc/kernel/cmdline to: {self.cmdline}')
                with open(etc_kernel_cmdline_file, 'w') as etc_kernel_cmdline:
                    etc_kernel_cmdline.write(self.cmdline)
                    etc_kernel_cmdline.write(os.linesep)

    def _fix_grub_root_device_reference(
        self, config_file: str, boot_options: Dict
    ) -> None:
        if self.root_reference:
            # grub2-mkconfig has no idea how the correct root= setup is
            # for disk images created with overlayroot enabled or in a
            # buildservice worker environment. Because of that the mkconfig
            # tool just finds the raw partition loop device and includes it
            # which is wrong. In this particular case we have to patch the
            # written config file and replace the wrong root= reference with
            # the correct value.
            with open(config_file) as grub_config_file:
                grub_config = grub_config_file.read()
                # The following expression matches any of the following
                # grub mkconfig root= settings and replaces it with a
                # correct value
                # 1. root=LOCAL-KIWI-MAPPED-DEVICE
                # 2. root=[a-zA-Z]=ANY-LINUX-BY-ID-VALUE
                grub_config = re.sub(
                    r'(root=[a-zA-Z]+=[a-zA-Z0-9:\.-]+)|(root={0})'.format(
                        boot_options.get('root_device')
                    ),
                    '{0}'.format(self.root_reference),
                    grub_config,
                )

            try:
                with open(config_file, 'w') as grub_config_file:
                    grub_config_file.write(grub_config)
            except OSError as issue:
                log.warning(f'{func_name()} skipped: {issue}')
                return

            if self.firmware.efi_mode():
                # in EFI mode the ESP is mounted by _mount_system()
                assert self.efi_mount is not None
                vendor_grubenv_file = Defaults.get_vendor_grubenv(
                    self.efi_mount.mountpoint
                )
                if vendor_grubenv_file:
                    self._setup_loader_variables([self.root_reference])

    def _fix_grub_loader_entries_boot_cmdline(self) -> None:
        if self.cmdline:
            # For distributions that follows the bootloader spec here:
            # https://www.freedesktop.org/wiki/Specifications/BootLoaderSpec
            # the menu entries are managed in extra files written to
            # boot/loader/entries. The grub2-mkconfig tool imports the
            # information from there and has no own menu entries data
            # in grub.cfg anymore. Unfortunately the system that writes
            # those new boot/loader/entries has several issues. It produces
            # a complete mess when used in chroot environments. In such
            # an environment it takes the proc/cmdline data from the host
            # that built the image and completely ignores the setup of
            # the image description. Overall for image building the
            # tooling is completely broken and we are forced to patch the
            # entire cmdline for the menuentries on such systems.
            assert self.root_mount is not None
            loader_entries_pattern = os.sep.join(
                [
                    self.root_mount.mountpoint,
                    'boot',
                    'loader',
                    'entries',
                    '*.conf',
                ]
            )
            for menu_entry_file in glob.iglob(loader_entries_pattern):
                with open(menu_entry_file) as grub_menu_entry_file:
                    menu_entry = grub_menu_entry_file.read()
                    menu_entry = re.sub(
                        r'options (.*)',
                        r'options {0}'.format(self.cmdline),
                        menu_entry,
                    )
                try:
                    with open(menu_entry_file, 'w') as grub_menu_entry_file:
                        grub_menu_entry_file.write(menu_entry)
                except OSError as issue:
                    log.warning(f'{func_name()} skipped: {issue}')
                    return

    def _fix_grub_loader_entries_linux_and_initrd_paths(self) -> None:
        # For the same reasons encoded in _fix_grub_loader_entries_boot_cmdline
        # this method exists. In this method the wrong paths to the linux
        # kernel and initrd gets fixed
        assert self.root_mount is not None
        loader_entries_pattern = os.sep.join(
            [self.root_mount.mountpoint, 'boot', 'loader', 'entries', '*.conf']
        )
        for menu_entry_file in glob.iglob(loader_entries_pattern):
            with open(menu_entry_file) as grub_menu_entry_file:
                menu_entry_lines = grub_menu_entry_file.read().split(os.linesep)

            for line_number, menu_entry_line in enumerate(menu_entry_lines):
                if bool(re.match(r'^(linux|initrd) .*', menu_entry_line)):

                    log.debug(f'Existing loader entry: {menu_entry_line}')
                    config_path = menu_entry_line.split(' ', 1)[0]

                    basename = os.path.basename(menu_entry_line)
                    if self.bootpartition:
                        config_path = f'{config_path} /{basename}'
                    else:
                        config_path = f'{config_path} /boot/{basename}'

                    menu_entry_lines[line_number] = config_path
                    log.debug(f'Updated loader entry: {config_path}')

            menu_entry = os.linesep.join(menu_entry_lines)
            try:
                with open(menu_entry_file, 'w') as grub_menu_entry_file:
                    grub_menu_entry_file.write(menu_entry)
            except OSError as issue:
                log.warning(f'{func_name()} skipped: {issue}')

    def _get_partition_start(self, disk_device: str) -> str:
        if self.target_table_type == 'dasd':
            blocks = self._get_dasd_disk_geometry_element(
                disk_device, 'blocks per track'
            )
            bash_command: Union[List[str], str] = [
                'fdasd',
                '-f',
                '-s',
                '-p',
                disk_device,
                '|',
                'grep',
                '"^ "',
                '|',
                'head',
                '-n',
                '1',
                '|',
                'tr',
                '-s',
                '" "',
            ]
            fdasd_call = Command.run(['bash', '-c', ' '.join(bash_command)])
            fdasd_output = fdasd_call.output
            try:
                start_track = int(fdasd_output.split(' ')[2].lstrip())
            except Exception:
                raise KiwiDiskGeometryError(
                    f'unknown partition format: {fdasd_output}'
                )
            return '{0}'.format(start_track * blocks)
        else:
            bash_command = ' '.join(
                [
                    'sfdisk',
                    '--dump',
                    disk_device,
                    '|',
                    'grep',
                    '"1 :"',
                    '|',
                    'cut',
                    '-f1',
                    '-d,',
                    '|',
                    'cut',
                    '-f2',
                    '-d=',
                ]
            )
            return Command.run(['bash', '-c', bash_command]).output.strip()

    def _get_disk_geometry(self, disk_device: str) -> str:
        disk_geometry = ''
        if self.target_table_type == 'dasd':
            disk_geometry = 'targetgeometry = {0},{1},{2}'.format(
                self._get_dasd_disk_geometry_element(disk_device, 'cylinders'),
                self._get_dasd_disk_geometry_element(
                    disk_device, 'tracks per cylinder'
                ),
                self._get_dasd_disk_geometry_element(
                    disk_device, 'blocks per track'
                ),
            )
        return disk_geometry

    def _get_dasd_disk_geometry_element(
        self, disk_device: str, search: str
    ) -> int:
        fdasd = ['fdasd', '-f', '-p', disk_device]
        bash_command = fdasd + ['|', 'grep', '"' + search + '"']
        fdasd_call = Command.run(['bash', '-c', ' '.join(bash_command)])
        fdasd_output = fdasd_call.output
        try:
            return int(fdasd_output.split(':')[1].lstrip())
        except Exception:
            raise KiwiDiskGeometryError(
                f'unknown format for disk geometry: {fdasd_output}'
            )

    def _create_loopback_config(self, filename: str) -> None:
        with open(filename, 'w') as loopback_cfg:
            loopback_cfg.write(
                'source /boot/{0}/grub.cfg{1}'.format(
                    self.boot_directory_name, os.linesep
                )
            )

    def _get_custom_template(self) -> str:
        if not self.xml_state.build_type.bootloader:
            return ''
        template_file = self.xml_state.build_type.bootloader[
            0
        ].get_grub_template()
        if not template_file:
            return ''
        template_path = os.path.join(
            os.path.abspath(self.xml_state.xml_data.description_dir),
            self.xml_state.build_type.bootloader[0].get_grub_template(),
        )
        if not os.path.exists(template_path):
            raise KiwiFileNotFound(
                f'failed to locate custom GRUB template {template_file}'
            )
        return template_path

    def _get_lookup_path(self, path: str) -> str:
        """
        Path grub2 uses to lookup the given path of the root tree on
        the boot filesystem. Without the btrfs_relative_path lookup
        grub2 resolves paths from the toplevel of a btrfs filesystem.
        If the root tree is stored in subvolumes, e.g /@, a path is
        therefore looked up at its location in the filesystem, as
        provided by the btrfs_path custom argument. This is done in
        offline mode only, otherwise grub2-mkconfig creates the paths
        from the mounted filesystem

        :param str path: path in the root tree, e.g /boot

        :return: path name, e.g /@/boot

        :rtype: str
        """
        if (
            self.offline
            and self.btrfs_path
            and not self._has_btrfs_relative_path()
        ):
            return self.btrfs_path(path)
        return path

    def _has_btrfs_relative_path(self) -> bool:
        if (
            self.xml_state.build_type.get_btrfs_set_default_volume()
            or self.xml_state.build_type.get_btrfs_root_is_snapper_snapshot()
        ):
            return True
        return False

    def _setup_kernel_flavor_default_entry(self, config_file: str) -> None:
        """
        Select the menu entry of the latest kernel of the first kernel
        flavor as the default menu entry, see get_kernel_flavors()

        grub2-mkconfig creates the menu entries for all installed
        kernels in its own order. The default entry is selected by
        the saved_entry variable of the grub environment, which is
        taken into account with GRUB_DEFAULT=saved, the default kiwi
        sets up, see _setup_default_grub()

        :param str config_file: path of the grub config file

        :raises KiwiBootLoaderGrubMenuEntryError:
            if no menu entry of the kernel was found
        """
        kernel_flavors = (
            self.xml_state.get_build_type_bootloader_kernel_flavors()
        )
        if not kernel_flavors:
            return
        assert self.root_mount is not None
        kernel_info = Kernel(self.root_mount.mountpoint).get_kernel(
            raise_on_not_found=True, flavor=kernel_flavors[0]
        )
        kernel_version = kernel_info.version if kernel_info else ''
        menu_entry_id = self._get_menu_entry_id(
            config_file, kernel_version
        ) or self._get_loader_entry_id(kernel_version)
        if not menu_entry_id:
            raise KiwiBootLoaderGrubMenuEntryError(
                f'No menu entry for kernel {kernel_version} of flavor '
                f'{kernel_flavors[0]} found in {config_file}'
            )
        grub_default_file = f'{self.root_mount.mountpoint}/etc/default/grub'
        if os.path.exists(grub_default_file):
            grub_default = SysConfig(grub_default_file).get('GRUB_DEFAULT')
            if grub_default and grub_default.strip('"\'') != 'saved':
                log.warning(
                    f'GRUB_DEFAULT={grub_default} is set, the default '
                    f'entry of kernel flavor {kernel_flavors[0]} is only '
                    'selected with GRUB_DEFAULT=saved'
                )
        self._setup_loader_variables([f'saved_entry={menu_entry_id}'])

    @staticmethod
    def _get_menu_entry_id(config_file: str, kernel_version: str) -> str:
        """
        Provide the id of the menu entry of the given kernel version
        in the given grub config file

        The id of an entry in a submenu is prefixed by the id of the
        submenu, separated by >. An entry in a submenu, which belongs
        to the kernel version only, is preferred over a top level
        entry, which grub2-mkconfig creates for the latest kernel no
        matter its version. Recovery entries are not taken into account

        :param str config_file: path of the grub config file
        :param str kernel_version: kernel version

        :return: menu entry id or empty string if not found

        :rtype: str
        """
        menu_ids: List[str] = []
        top_level_entry_id = ''
        with open(config_file) as config:
            for line in config:
                line = line.strip()
                if line == '}':
                    if menu_ids:
                        menu_ids.pop()
                elif line.endswith('{'):
                    menu_id = re.search(
                        r'^(?:menuentry|submenu)\s.*'
                        r'\$menuentry_id_option\s+\'([^\']+)\'',
                        line,
                    )
                    menu_ids.append(menu_id.group(1) if menu_id else '')
                elif re.match(r'(linux|linuxefi|linux16)\s', line):
                    entry_ids = [menu_id for menu_id in menu_ids if menu_id]
                    kernel_name = os.path.basename(line.split()[1])
                    if (
                        entry_ids
                        and 'recovery' not in entry_ids[-1]
                        and re.fullmatch(
                            rf'[^-]+-{re.escape(kernel_version)}', kernel_name
                        )
                    ):
                        if len(entry_ids) > 1:
                            return '>'.join(entry_ids)
                        top_level_entry_id = top_level_entry_id or entry_ids[0]
        return top_level_entry_id

    def _get_loader_entry_id(self, kernel_version: str) -> str:
        """
        Provide the id of the boot loader specification entry of the
        given kernel version, which is the entry file name without
        its extension. Such entries are used by grub if the menu
        entries are not part of the grub config file

        :param str kernel_version: kernel version

        :return: loader entry id or empty string if not found

        :rtype: str
        """
        assert self.root_mount is not None
        kernel = Kernel(self.root_mount.mountpoint)
        for loader_entry in sorted(
            glob.iglob(
                f'{self.root_mount.mountpoint}/boot/loader/entries/*.conf'
            )
        ):
            loader_entry_name = os.path.basename(loader_entry)
            if kernel.get_version_in_name(loader_entry_name) == kernel_version:
                return loader_entry_name[: -len('.conf')]
        return ''

    def _setup_loader_variables(
        self, variable_list: List[str], root_dir: Optional[str] = None
    ) -> None:
        """
        Run grub2-editenv for writing an updated environment blob

        :param list variable_list: list of name=value items
        :param str root_dir:
            root tree, defaults to the mounted root filesystem
        """
        if not root_dir and self.root_mount:
            root_dir = self.root_mount.mountpoint
        if root_dir and variable_list:
            log.info(f'Set grub environment variables: {variable_list}')
            Command.run(
                [
                    'chroot',
                    root_dir,
                    'grub2-editenv',
                    '-',
                    'set',
                ]
                + variable_list
            )
