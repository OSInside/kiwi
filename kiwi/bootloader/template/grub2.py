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
import os
import re
from string import Template
from textwrap import dedent


class BootLoaderTemplateGrub2:
    """
    **grub2 configuraton file templates**
    """

    def __init__(self) -> None:
        self.header = (
            dedent(
                '''
            # kiwi generated one time grub2 config file
            search ${search_params}
            set default=${default_boot}
            if [ -n "$$extra_cmdline" ]; then
              submenu "Bootable snapshot $$snapshot_num" {
                menuentry "If OK, run snapper rollback and reboot." { true; }
              }
            fi
            if [ -n "$${iso_path}" ]; then
                isoboot="iso-scan/filename=$${iso_path}"
            fi
        '''
            ).strip()
            + os.linesep
        )

        self.header_btrfs_relative_path = (
            dedent(
                '''
            set btrfs_relative_path="y"
            export btrfs_relative_path
        '''
            ).strip()
            + os.linesep
        )

        self.timeout = (
            dedent(
                '''
            set timeout=${boot_timeout}
        '''
            ).strip()
            + os.linesep
        )

        self.timeout_style = (
            dedent(
                '''
            set timeout_style=${boot_timeout_style}
        '''
            ).strip()
            + os.linesep
        )

        self.header_gfxmode = (
            dedent(
                '''
            if [ "$${grub_platform}" = "efi" ]; then
                echo "Please press 't' to show the boot menu on this console"
            fi
            set gfxmode=${gfxmode}
        '''
            ).strip()
            + os.linesep
        )

        self.header_serial = (
            dedent(
                '''
            ${serial_line_setup}
        '''
            ).strip()
            + os.linesep
        )

        self.header_terminal_setup = (
            dedent(
                '''
            terminal_input ${terminal_input}
            terminal_output ${terminal_output}
        '''
            ).strip()
            + os.linesep
        )

        self.fonts = (
            dedent(
                '''
            set font=($$root)${bootpath}/${boot_directory_name}/fonts/unicode.pf2
            set ascii_font=${boot_directory_name}/themes/${theme}/ascii.pf2
            set sans_bold_14_font=${boot_directory_name}/themes/${theme}/DejaVuSans-Bold14.pf2
            set sans_10_font=${boot_directory_name}/themes/${theme}/DejaVuSans10.pf2
            set sans_12_font=${boot_directory_name}/themes/${theme}/DejaVuSans12.pf2
        '''
            ).strip()
            + os.linesep
        )

        # The fonts of a theme are loaded from the theme directory. This
        # requires wildcard support by the grub regexp module. Without
        # it, only the predefined font files are loaded
        self.header_theme = (
            self.fonts
            + dedent(
                '''
            if [ -f $${font} ];then
                loadfont $${font}
            fi
            for theme_font in ($$root)${bootpath}/${boot_directory_name}/themes/${theme}/*.pf2; do
                if [ -f $${theme_font} ];then
                    loadfont $${theme_font}
                    set theme_fonts_loaded=true
                fi
            done
            if [ -z "$${theme_fonts_loaded}" ];then
                if [ -f ($$root)${bootpath}/$${ascii_font} ];then
                    loadfont ($$root)${bootpath}/$${ascii_font}
                fi
                if [ -f ($$root)${bootpath}/$${sans_bold_14_font} ];then
                    loadfont ($$root)${bootpath}/$${sans_bold_14_font}
                fi
                if [ -f ($$root)${bootpath}/$${sans_10_font} ];then
                    loadfont ($$root)${bootpath}/$${sans_10_font}
                fi
                if [ -f ($$root)${bootpath}/$${sans_12_font} ];then
                    loadfont ($$root)${bootpath}/$${sans_12_font}
                fi
            fi
            if [ -f ($$root)${bootpath}/${boot_directory_name}/themes/${theme}/theme.txt ];then
                set theme=($$root)${bootpath}/${boot_directory_name}/themes/${theme}/theme.txt
                export theme
            fi
        '''
            ).strip()
            + os.linesep
        )

        self.header_theme_iso = (
            self.fonts
            + dedent(
                '''
            if [ -f $${font} ];then
                loadfont $${font}
            fi
            for theme_font in ($$root)/boot/${boot_directory_name}/themes/${theme}/*.pf2; do
                if [ -f $${theme_font} ];then
                    loadfont $${theme_font}
                    set theme_fonts_loaded=true
                fi
            done
            if [ -z "$${theme_fonts_loaded}" ];then
                if [ -f ($$root)/boot/$${ascii_font} ];then
                    loadfont ($$root)/boot/$${ascii_font}
                fi
                if [ -f ($$root)/boot/$${sans_bold_14_font} ];then
                    loadfont ($$root)/boot/$${sans_bold_14_font}
                fi
                if [ -f ($$root)/boot/$${sans_10_font} ];then
                    loadfont ($$root)/boot/$${sans_10_font}
                fi
                if [ -f ($$root)/boot/$${sans_12_font} ];then
                    loadfont ($$root)/boot/$${sans_12_font}
                fi
            fi
            if [ -f ($$root)/boot/${boot_directory_name}/themes/${theme}/theme.txt ];then
                set theme=($$root)/boot/${boot_directory_name}/themes/${theme}/theme.txt
            fi
        '''
            ).strip()
            + os.linesep
        )

        self.menu_entry_boot_snapshots = (
            dedent(
                '''
            if [ -f "/.snapshots/grub-snapshot.cfg" ]; then
                source "/.snapshots/grub-snapshot.cfg"
            fi
        '''
            ).strip()
            + os.linesep
        )

        self.menu_entry_console_switch = (
            dedent(
                '''
            if [ "$${grub_platform}" = "efi" ]; then
                hiddenentry "Text mode" --hotkey "t" {
                    set textmode=true
                    terminal_output console
                }
            fi
        '''
            ).strip()
            + os.linesep
        )

        self.menu_entry_multiboot = (
            dedent(
                '''
            menuentry "${title}" --class os --unrestricted {
                set gfxpayload=keep
                echo Loading hypervisor...
                multiboot ${bootpath}/${hypervisor} dummy
                echo Loading kernel...
                module ${bootpath}/${kernel_file} dummy ${boot_options}
                echo Loading initrd...
                module ${bootpath}/${initrd_file} dummy
            }
        '''
            ).strip()
            + os.linesep
        )

        self.menu_entry = (
            dedent(
                '''
            menuentry "${title}" --class os --unrestricted {
                set gfxpayload=keep
                echo Loading kernel...
                linux ($$root)${bootpath}/${kernel_file} $${extra_cmdline} $${isoboot} ${boot_options}
                echo Loading initrd...
                initrd ($$root)${bootpath}/${initrd_file}
            }
        '''
            ).strip()
            + os.linesep
        )

        self.header_disk = (
            dedent(
                '''
            # kiwi generated grub2 config file
            search ${search_params}
            set default=${default_boot}
        '''
            ).strip()
            + os.linesep
        )

        self.menu_entry_disk = (
            dedent(
                '''
            menuentry "${title}" --class os --unrestricted {
                set gfxpayload=keep
                echo Loading kernel...
                linux ($$root)${kernel_file} ${boot_options}
                echo Loading initrd...
                initrd ($$root)${initrd_file}
            }
        '''
            ).strip()
            + os.linesep
        )

        self.menu_entry_disk_failsafe = (
            dedent(
                '''
            menuentry "Failsafe -- ${title}" --class os --unrestricted {
                set gfxpayload=keep
                echo Loading kernel...
                linux ($$root)${kernel_file} ${failsafe_boot_options}
                echo Loading initrd...
                initrd ($$root)${initrd_file}
            }
        '''
            ).strip()
            + os.linesep
        )

        self.menu_entry_failsafe_multiboot = (
            dedent(
                '''
            menuentry "Failsafe -- ${title}" --class os --unrestricted {
                set gfxpayload=keep
                echo Loading hypervisor...
                multiboot ${bootpath}/${hypervisor} dummy
                echo Loading kernel...
                module ${bootpath}/${kernel_file} dummy ${failsafe_boot_options}
                echo Loading initrd...
                module ${bootpath}/${initrd_file} dummy
            }
        '''
            ).strip()
            + os.linesep
        )

        self.menu_entry_failsafe = (
            dedent(
                '''
            menuentry "Failsafe -- ${title}" --class os --unrestricted {
                set gfxpayload=keep
                echo Loading kernel...
                linux ($$root)${bootpath}/${kernel_file} $${extra_cmdline} $${isoboot} ${failsafe_boot_options}
                echo Loading initrd...
                initrd ($$root)${bootpath}/${initrd_file}
            }
        '''
            ).strip()
            + os.linesep
        )

        self.menu_install_entry_multiboot = (
            dedent(
                '''
            menuentry "Install -- ${title}" --class os --unrestricted {
                set gfxpayload=keep
                echo Loading hypervisor...
                multiboot ${bootpath}/${hypervisor} dummy
                echo Loading kernel...
                module ${bootpath}/${kernel_file} dummy cdinst=1 ${failsafe_boot_options}
                echo Loading initrd...
                module ${bootpath}/${initrd_file} dummy
            }
        '''
            ).strip()
            + os.linesep
        )

        self.menu_install_entry = (
            dedent(
                '''
            menuentry "Install ${title}" --class os --unrestricted {
                set gfxpayload=keep
                echo Loading kernel...
                linux ($$root)${bootpath}/${kernel_file} cdinst=1 $${isoboot} ${boot_options}
                echo Loading initrd...
                initrd ($$root)${bootpath}/${initrd_file}
            }
        '''
            ).strip()
            + os.linesep
        )

        self.menu_mediacheck_entry_multiboot = (
            dedent(
                '''
            menuentry "Mediacheck" --class os --unrestricted {
                set gfxpayload=keep
                echo Loading hypervisor...
                multiboot ${bootpath}/${hypervisor} dummy
                echo Loading kernel...
                module ${bootpath}/${kernel_file} dummy mediacheck=1 plymouth.enable=0 ${failsafe_boot_options}
                echo Loading initrd...
                module ${bootpath}/${initrd_file} dummy
            }
        '''
            ).strip()
            + os.linesep
        )

        self.menu_mediacheck_entry = (
            dedent(
                '''
            menuentry "Mediacheck" --class os --unrestricted {
                set gfxpayload=keep
                echo Loading kernel...
                linux ($$root)${bootpath}/${kernel_file} mediacheck=1 plymouth.enable=0 $${isoboot} ${boot_options}
                echo Loading initrd...
                initrd ($$root)${bootpath}/${initrd_file}
            }
        '''
            ).strip()
            + os.linesep
        )

        self.menu_install_entry_failsafe_multiboot = (
            dedent(
                '''
            menuentry "Failsafe -- Install ${title}" --class os --unrestricted {
                set gfxpayload=keep
                echo Loading hypervisor...
                multiboot ${bootpath}/${hypervisor} dummy
                echo Loading kernel...
                module ${bootpath}/${kernel_file} dummy cdinst=1 ${failsafe_boot_options}
                echo Loading initrd...
                module ${bootpath}/${initrd_file} dummy
            }
        '''
            ).strip()
            + os.linesep
        )

        self.menu_install_entry_failsafe = (
            dedent(
                '''
            menuentry "Failsafe -- Install ${title}" --class os --unrestricted {
                set gfxpayload=keep
                echo Loading kernel...
                linux ($$root)${bootpath}/${kernel_file} cdinst=1 $${isoboot} ${failsafe_boot_options}
                echo Loading initrd...
                initrd ($$root)${bootpath}/${initrd_file}
            }
        '''
            ).strip()
            + os.linesep
        )

        self.menu_iso_harddisk_entry = (
            dedent(
                '''
            menuentry "Boot from Hard Disk" --class os --unrestricted {
                exit
            }
        '''
            ).strip()
            + os.linesep
        )

    def get_iso_template(
        self,
        failsafe: bool = True,
        has_graphics: bool = True,
        has_serial: bool = False,
        checkiso: bool = False,
        has_btrfs_relative_path: bool = False,
        kernel_count: int = 1,
    ) -> Template:
        """
        Bootloader configuration template for live ISO media

        :param bool failsafe: with failsafe true|false
        :param bool has_graphics: supports graphics terminal
        :param bool has_serial: supports serial terminal
        :param int kernel_count:
            number of kernels to create a boot menu entry for,
            see _get_kernel_menu_entries()

        :return: instance of :class:`Template`

        :rtype: Template
        """
        if has_btrfs_relative_path:
            template_data = self.header_btrfs_relative_path
            template_data += self.header
        else:
            template_data = self.header
        template_data += self.timeout
        template_data += self.timeout_style
        if has_graphics:
            template_data += self.header_gfxmode
            template_data += self.header_theme_iso
        if has_serial:
            template_data += self.header_serial
        template_data += self.header_terminal_setup
        template_data += self._get_kernel_menu_entries(
            self.menu_entry, kernel_count
        )
        if failsafe:
            template_data += self.menu_entry_failsafe
        if checkiso:
            template_data += self.menu_mediacheck_entry
        template_data += self.menu_iso_harddisk_entry
        template_data += self.menu_entry_boot_snapshots
        if has_graphics:
            template_data += self.menu_entry_console_switch
        return Template(template_data)

    def get_disk_template(
        self,
        failsafe: bool = True,
        has_graphics: bool = True,
        has_serial: bool = False,
        has_btrfs_relative_path: bool = False,
        kernel_count: int = 1,
    ) -> Template:
        """
        Bootloader configuration template for disk images whose
        grub.cfg can't be created by grub2-mkconfig, e.g. if the
        disk is created by systemd-repart without access to the
        disk devices. kernel_file and initrd_file are absolute
        paths on the filesystem that provides the root device

        :param bool failsafe: with failsafe true|false
        :param bool has_graphics: supports graphics terminal
        :param bool has_serial: supports serial terminal
        :param bool has_btrfs_relative_path: btrfs relative path lookup
        :param int kernel_count:
            number of kernels to create a boot menu entry for,
            see _get_kernel_menu_entries()

        :return: instance of :class:`Template`

        :rtype: Template
        """
        if has_btrfs_relative_path:
            template_data = self.header_btrfs_relative_path
            template_data += self.header_disk
        else:
            template_data = self.header_disk
        template_data += self.timeout
        template_data += self.timeout_style
        if has_graphics:
            template_data += self.header_gfxmode
            template_data += self.header_theme
        if has_serial:
            template_data += self.header_serial
        template_data += self.header_terminal_setup
        template_data += self._get_kernel_menu_entries(
            self.menu_entry_disk, kernel_count
        )
        if failsafe:
            template_data += self.menu_entry_disk_failsafe
        if has_graphics:
            template_data += self.menu_entry_console_switch
        return Template(template_data)

    def get_multiboot_iso_template(
        self,
        failsafe: bool = True,
        has_graphics: bool = True,
        has_serial: bool = False,
        checkiso: bool = False,
        has_btrfs_relative_path: bool = False,
        kernel_count: int = 1,
    ) -> Template:
        """
        Bootloader configuration template for live ISO media with
        hypervisor, e.g Xen dom0

        :param bool failsafe: with failsafe true|false
        :param bool has_graphics: supports graphics terminal
        :param bool has_serial: supports serial terminal
        :param int kernel_count:
            number of kernels to create a boot menu entry for,
            see _get_kernel_menu_entries()

        :return: instance of :class:`Template`

        :rtype: Template
        """
        if has_btrfs_relative_path:
            template_data = self.header_btrfs_relative_path
            template_data += self.header
        else:
            template_data = self.header
        template_data += self.timeout
        template_data += self.timeout_style
        if has_graphics:
            template_data += self.header_gfxmode
            template_data += self.header_theme_iso
        if has_serial:
            template_data += self.header_serial
        template_data += self.header_terminal_setup
        template_data += self._get_kernel_menu_entries(
            self.menu_entry_multiboot, kernel_count
        )
        if failsafe:
            template_data += self.menu_entry_failsafe_multiboot
        if checkiso:
            template_data += self.menu_mediacheck_entry_multiboot
        template_data += self.menu_iso_harddisk_entry
        template_data += self.menu_entry_boot_snapshots
        if has_graphics:
            template_data += self.menu_entry_console_switch
        return Template(template_data)

    def get_install_template(
        self,
        failsafe: bool = True,
        has_graphics: bool = True,
        has_serial: bool = False,
        with_timeout: bool = True,
        has_btrfs_relative_path: bool = False,
        kernel_count: int = 1,
    ) -> Template:
        """
        Bootloader configuration template for install media

        :param bool failsafe: with failsafe true|false
        :param bool has_graphics: supports graphics terminal
        :param bool has_serial: supports serial terminal
        :param int kernel_count:
            number of kernels to create a boot menu entry for,
            see _get_kernel_menu_entries()

        :return: instance of :class:`Template`

        :rtype: Template
        """
        if has_btrfs_relative_path:
            template_data = self.header_btrfs_relative_path
            template_data += self.header
        else:
            template_data = self.header
        if with_timeout:
            template_data += self.timeout
            template_data += self.timeout_style
        if has_graphics:
            template_data += self.header_gfxmode
            template_data += self.header_theme_iso
        if has_serial:
            template_data += self.header_serial
        template_data += self.header_terminal_setup
        template_data += self.menu_iso_harddisk_entry
        template_data += self._get_kernel_menu_entries(
            self.menu_install_entry, kernel_count
        )
        if failsafe:
            template_data += self.menu_install_entry_failsafe
        template_data += self.menu_entry_boot_snapshots
        if has_graphics:
            template_data += self.menu_entry_console_switch
        return Template(template_data)

    def get_multiboot_install_template(
        self,
        failsafe: bool = True,
        has_graphics: bool = True,
        has_serial: bool = False,
        with_timeout: bool = True,
        has_btrfs_relative_path: bool = False,
        kernel_count: int = 1,
    ) -> Template:
        """
        Bootloader configuration template for install media with
        hypervisor, e.g Xen dom0

        :param bool failsafe: with failsafe true|false
        :param bool has_graphics: supports graphics terminal
        :param bool has_serial: supports serial terminal
        :param int kernel_count:
            number of kernels to create a boot menu entry for,
            see _get_kernel_menu_entries()

        :return: instance of :class:`Template`

        :rtype: Template
        """
        if has_btrfs_relative_path:
            template_data = self.header_btrfs_relative_path
            template_data += self.header
        else:
            template_data = self.header
        if with_timeout:
            template_data += self.timeout
            template_data += self.timeout_style
        if has_graphics:
            template_data += self.header_gfxmode
            template_data += self.header_theme_iso
        if has_serial:
            template_data += self.header_serial
        template_data += self.header_terminal_setup
        template_data += self.menu_iso_harddisk_entry
        template_data += self._get_kernel_menu_entries(
            self.menu_install_entry_multiboot, kernel_count
        )
        if failsafe:
            template_data += self.menu_install_entry_failsafe_multiboot
        template_data += self.menu_entry_boot_snapshots
        if has_graphics:
            template_data += self.menu_entry_console_switch
        return Template(template_data)

    @staticmethod
    def _get_kernel_menu_entries(menu_entry: str, kernel_count: int) -> str:
        """
        Provide the given menu entry once for each kernel

        The entry of the first kernel uses the title, kernel_file and
        initrd_file parameters. The entry of each further kernel uses
        the parameters of the same name with the index of the kernel
        appended, e.g title_1, kernel_file_1 and initrd_file_1

        :param str menu_entry: menu entry template
        :param int kernel_count: number of kernels

        :return: menu entries template data

        :rtype: str
        """
        menu_entries = menu_entry
        for index in range(1, kernel_count):
            menu_entries += re.sub(
                r'\$\{(title|kernel_file|initrd_file)\}',
                rf'${{\g<1>_{index}}}',
                menu_entry,
            )
        return menu_entries
