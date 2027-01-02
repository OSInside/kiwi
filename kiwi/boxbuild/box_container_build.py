# Copyright (c) 2025 SUSE LLC.  All rights reserved.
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
from tempfile import NamedTemporaryFile
from typing import List, Optional

# project
from kiwi.command import Command
from kiwi.defaults import Defaults
from kiwi.boxbuild.defaults import BoxBuildDefaults
from kiwi.boxbuild.box_download import BoxDownload

from kiwi.exceptions import KiwiBoxBuildError

log = logging.getLogger('kiwi')


class BoxContainerBuild:
    """
    **Implements boxbuild command for container based build**

    Implements an interface to run a kiwi build box using
    the podman container engine

    :param str boxname: name of the box from kiwi_boxconfig.yml
    :param str config_file: path to the boxes config file
    """

    def __init__(self, boxname: str, config_file: str = '') -> None:
        self.kiwi_cache = f'/{Defaults.get_shared_cache_location()}'
        self.box = BoxDownload(boxname, config_file=config_file)
        self.kiwi_exit: Optional[int] = None

    def run(
        self,
        kiwi_build_command: List[str],
        keep_open: bool = False,
        kiwi_version: Optional[str] = None,
        custom_shared_path: Optional[str] = None,
        kiwi_git: Optional[str] = None,
    ) -> None:
        """
        Start the build process in a container

        :param list kiwi_build_command:
            kiwi build command line Example:

            .. code:: python

                [
                    '--type', 'oem', 'system', 'build',
                    '--description', 'some/description',
                    '--target-dir', 'some/target-dir'
                ]

        :param bool keep_open: keep container running True|False
        :param str kiwi_version: pip install this kiwi version
        :param str custom_shared_path: make this path available in the container
        :param str kiwi_git:
            git link to install kiwi from source, Example:
            https://github.com/OSInside/kiwi/tree/BRANCH_NAME
        """
        self.kiwi_build_command = kiwi_build_command
        desc = os.path.abspath(self._pop_arg_param('--description'))
        target_dir = os.path.abspath(self._pop_arg_param('--target-dir'))
        BoxBuildDefaults.create_build_target_dir(target_dir)

        container_name = self.box.fetch_container()

        container_cmdline = [
            'kiwi="{0}"'.format(' '.join(self.kiwi_build_command))
        ]
        if keep_open:
            container_cmdline.append('kiwi-no-halt')
        if kiwi_version:
            container_cmdline.append('kiwi_version=_{0}_'.format(kiwi_version))
        if kiwi_git:
            container_cmdline += BoxBuildDefaults.get_kiwi_git_box_args(
                kiwi_git
            )
        if custom_shared_path:
            custom_shared_path = os.path.abspath(custom_shared_path)
            if not os.path.exists(custom_shared_path):
                raise KiwiBoxBuildError(
                    f'Custom share path {custom_shared_path} does not exist'
                )
            container_cmdline.append(
                'custom_mount=_{0}_'.format(custom_shared_path)
            )

        if not os.path.exists(desc):
            raise KiwiBoxBuildError(f'Image description {desc} does not exist')

        self.cmdline = NamedTemporaryFile(prefix='cmdline')
        with open(self.cmdline.name, 'w') as cmdline:
            cmdline.write('{0}'.format(' '.join(container_cmdline)))
            cmdline.write(os.linesep)

        if not os.path.isdir(self.kiwi_cache):
            Command.run(['sudo', 'mkdir', '-p', self.kiwi_cache])
        # The box container runs systemd as its entry point. To keep
        # the host isolated from that systemd instance, the container
        # is not privileged and does not share the host /dev. podman
        # therefore provides a private /dev, a read-only /sys and the
        # default device cgroup, such that e.g. udev in the container
        # can not act on host devices. Only the capabilities needed
        # to prepare an image root tree are added: CAP_SYS_ADMIN for
        # the bind mounts of the kernel filesystems into the image
        # root, CAP_MKNOD to create device nodes in the image root
        # and AUDIT_WRITE for tools writing audit records. The LSM
        # confinement is disabled as it would deny the mount calls.
        # As a consequence, loop devices are not available and
        # image types that need them can not be built in a container.
        container_run = [
            'sudo',
            'podman',
            'run',
            '--rm',
            '-ti',
            '--systemd',
            'always',
            '--net',
            'host',
            '--cap-add',
            'AUDIT_WRITE',
            '--cap-add',
            'CAP_MKNOD',
            '--cap-add',
            'CAP_SYS_ADMIN',
            '--security-opt',
            'label=disable',
            '--security-opt',
            'apparmor=unconfined',
            '--volume',
            '/var/cache/kiwi:/var/cache/kiwi',
            '--volume',
            f'{self.cmdline.name}:/container.cmdline',
            '--volume',
            f'{target_dir}:/bundle',
            '--volume',
            f'{desc}:/description',
        ]
        if custom_shared_path:
            container_run.append('--volume')
            container_run.append(f'{custom_shared_path}:{custom_shared_path}')
        container_run.append(container_name)

        log.debug('Calling podman: {0}'.format(container_run))
        os.system(' '.join(container_run))

        build_log_file = os.sep.join(
            [target_dir, BoxBuildDefaults.result_log_name]
        )
        self.kiwi_exit = BoxBuildDefaults.get_build_exit_code(target_dir)

        if self.kiwi_exit != 0:
            raise KiwiBoxBuildError(
                f'Box build failed. Find build log at: {build_log_file!r}'
            )

        log.info(f'Box build done. Find build log at: {build_log_file!r}')

    def _pop_arg_param(self, arg: str) -> str:
        arg_index = self.kiwi_build_command.index(arg)
        arg_value = ''
        if arg_index:
            arg_value = self.kiwi_build_command[arg_index + 1]
            del self.kiwi_build_command[arg_index + 1]
            del self.kiwi_build_command[arg_index]
        return arg_value
