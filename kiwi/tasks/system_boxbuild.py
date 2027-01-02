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
import logging
from typing import Any, List

# project
from kiwi.tasks.base import CliTask
from kiwi.help import Help
from kiwi.boxbuild.box_build import BoxBuild
from kiwi.boxbuild.box_container_build import BoxContainerBuild
from kiwi.boxbuild.box_download import BoxDownload
from kiwi.boxbuild.box_import import BoxImport
from kiwi.boxbuild.boxes_config import BoxesConfig

from kiwi.exceptions import (
    KiwiBoxBuildError,
    KiwiBoxDownloadError,
)

log: Any = logging.getLogger('kiwi')


class SystemBoxbuildTask(CliTask):
    """
    Implements building of system images in a self contained
    virtual machine or container, called a box

    Attributes

    * :attr:`manual`
        Instance of Help
    """

    def process(self) -> None:
        """
        Build a system image from the specified description in a box.
        The box runs the kiwi build command with the provided
        build command arguments
        """
        self.manual = Help()
        if self._help():
            return

        config_file = self.command_args.get('--box-config') or ''

        if self.command_args.get('--list-boxes'):
            print(BoxesConfig(config_file).dump_config())

        elif self.command_args.get('--import'):
            self._import_box(config_file)

        elif self.command_args.get('--fetch'):
            if not self.command_args.get('--box'):
                raise KiwiBoxBuildError(
                    'Fetching a box requires --box to name the box'
                )
            self._fetch_box(self.command_args['--box'], config_file)

        elif self.command_args.get('--box'):
            keep_open = bool(self.command_args.get('--box-debug'))
            kiwi_version = self.command_args.get('--kiwi-version')
            kiwi_git = self.command_args.get('--kiwi-git')
            shared_path = self.command_args.get('--shared-path')
            box_setenv = self.command_args.get('--box-setenv') or []

            if self.command_args.get('--container'):
                if self._get_box_arch():
                    raise KiwiBoxBuildError(
                        'Architecture selection is not supported in '
                        'container mode, the box container always runs '
                        'for the host architecture'
                    )
                box_container_build = BoxContainerBuild(
                    boxname=self.command_args['--box'],
                    config_file=config_file,
                )
                with log.step(
                    'Building in {0} container box'.format(
                        self.command_args['--box']
                    )
                ):
                    box_container_build.run(
                        self._get_kiwi_build_command(),
                        keep_open,
                        kiwi_version,
                        shared_path,
                        kiwi_git,
                        box_setenv,
                    )
            else:
                request_update_check = not self.command_args.get(
                    '--no-update-check'
                )
                request_snapshot_mode = not self.command_args.get(
                    '--no-snapshot'
                )
                box_build = BoxBuild(
                    boxname=self.command_args['--box'],
                    ram=self.command_args.get('--box-memory'),
                    console=self.command_args.get('--box-console'),
                    smp=self.command_args.get('--box-smp-cpus'),
                    arch=self._get_box_arch(),
                    machine=self.command_args.get('--machine'),
                    cpu=self.command_args.get('--cpu') or 'host',
                    sharing_backend=self._get_sharing_backend(),
                    ssh_key=self.command_args.get('--ssh-key') or 'id_rsa',
                    ssh_port=self.command_args.get('--ssh-port') or '',
                    accel=not bool(self.command_args.get('--no-accel')),
                    config_file=config_file,
                )
                with log.step(
                    'Building in {0} box'.format(self.command_args['--box'])
                ):
                    box_build.run(
                        self._get_kiwi_build_command(),
                        request_update_check,
                        request_snapshot_mode,
                        keep_open,
                        kiwi_version,
                        shared_path,
                        kiwi_git,
                        box_setenv,
                    )

    def _import_box(self, config_file: str) -> None:
        """
        Import the box from the results of the kiwi image build of
        the box. The box configuration is written to the given
        config file and the box is fetched like with --fetch, into
        the local box cache, or in container mode, the container
        archive is loaded by podman
        """
        boxname = self.command_args.get('--box')
        if not boxname or not config_file:
            raise KiwiBoxBuildError(
                'Importing a box requires --box to name the box and '
                '--box-config to name the box config file to write'
            )
        container = bool(self.command_args.get('--container'))
        if container and self._get_box_arch():
            raise KiwiBoxBuildError(
                'Architecture selection is not supported in '
                'container mode, the box container always runs '
                'for the host architecture'
            )
        box_import = BoxImport(
            boxname,
            self.command_args['--import'],
            self._get_box_arch(),
            container,
        )
        with log.step(f'Importing {boxname} box'):
            box_import.write_config(
                config_file,
                ram=self.command_args.get('--box-memory'),
                smp=self.command_args.get('--box-smp-cpus'),
                console=self.command_args.get('--box-console'),
            )
        self._fetch_box(boxname, config_file)

    def _fetch_box(self, boxname: str, config_file: str) -> None:
        """
        Fetch the box without building. The box files are fetched
        into the local box cache. They are downloaded, or updated if
        a new version is available, and verified like for a build.
        In container mode the box container is pulled by podman
        """
        if self.command_args.get('--container'):
            if self._get_box_arch():
                raise KiwiBoxBuildError(
                    'Architecture selection is not supported in '
                    'container mode, the box container always runs '
                    'for the host architecture'
                )
            box = BoxDownload(boxname, config_file=config_file)
            with log.step(f'Fetching {boxname} container box'):
                if not box.fetch_container(raise_on_error=True):
                    raise KiwiBoxBuildError(
                        f'No container configured for the {boxname} box'
                    )
        else:
            box = BoxDownload(boxname, self._get_box_arch(), config_file)
            with log.step(f'Fetching {boxname} VM box'):
                try:
                    box.fetch(update_check=True, snapshot=True)
                except Exception as issue:
                    raise KiwiBoxDownloadError(
                        f'Failed to fetch box file(s): {issue}'
                    )
                log.info(f'Box files in: {box.box_dir}')

    def _help(self) -> bool:
        if self.command_args.get('help'):
            self.manual.show('kiwi::system::boxbuild')
            return True
        return False

    def _get_kiwi_build_command(self) -> List[str]:
        """
        Construct the kiwi system build command to run in the box
        from the global options and the arguments passed along with
        the kiwi subcommand of boxbuild
        """
        kiwi_build_command = ['system', 'build']
        translate_to_abspath = False
        for entry in self.command_args.get('system_build') or []:
            if translate_to_abspath:
                entry = os.path.abspath(os.path.normpath(entry))
                translate_to_abspath = False
            if entry == '--description' or entry == '--target-dir':
                translate_to_abspath = True
            kiwi_build_command.append(entry)

        final_kiwi_build_command = []
        if self.global_args.get('--debug'):
            final_kiwi_build_command.append('--debug')
        if self.global_args.get('--type'):
            final_kiwi_build_command.append('--type')
            final_kiwi_build_command.append(self.global_args['--type'])
        if self.global_args.get('--profile'):
            for profile in sorted(set(self.global_args['--profile'])):
                final_kiwi_build_command.append('--profile')
                final_kiwi_build_command.append(profile)
        if self.global_args.get('--kiwi-file'):
            final_kiwi_build_command.append('--kiwi-file')
            final_kiwi_build_command.append(self.global_args['--kiwi-file'])
        final_kiwi_build_command += kiwi_build_command
        missing_required_options = [
            option
            for option in ['--description', '--target-dir']
            if option not in final_kiwi_build_command
        ]
        if missing_required_options:
            raise KiwiBoxBuildError(
                'Required option(s) missing in kiwi build command: {0}'.format(
                    ', '.join(missing_required_options)
                )
            )
        log.info(
            'Building with:{0}    {1}'.format(
                os.linesep, final_kiwi_build_command
            )
        )
        return final_kiwi_build_command

    def _get_box_arch(self) -> str:
        box_arch = ''
        if self.command_args.get('--x86_64'):
            box_arch = 'x86_64'
        elif self.command_args.get('--aarch64'):
            box_arch = 'aarch64'
        elif self.command_args.get('--s390x'):
            box_arch = 's390x'
        elif self.command_args.get('--ppc64le'):
            box_arch = 'ppc64le'
        return box_arch

    def _get_sharing_backend(self) -> str:
        if self.command_args.get('--virtiofs-sharing'):
            return 'virtiofs'
        if self.command_args.get('--sshfs-sharing'):
            return 'sshfs'
        return '9p'
