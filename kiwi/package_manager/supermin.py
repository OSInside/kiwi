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
import shlex
import logging
from tempfile import TemporaryDirectory
from typing import List, Dict, Optional, NamedTuple

# project
from kiwi.command import CommandCallT
from kiwi.command import Command
from kiwi.package_manager.base import PackageManagerBase
from kiwi.system.root_bind import RootBind
from kiwi.utils.temporary import Temporary
from kiwi.utils.rpm import Rpm
from kiwi.exceptions import KiwiRequestError

log = logging.getLogger('kiwi')

# rpm tags of the package scriptlets and the scriptlet phase names.
# The order is the order rpm calls them in a transaction, pretrans
# and posttrans for all packages, pre and post per package
SCRIPTLET_TAGS = {
    'PRETRANS': 'pretrans',
    'PREIN': 'pre',
    'POSTIN': 'post',
    'POSTTRANS': 'posttrans',
}
PACKAGE_MARKER = '@@kiwi-package@@'
SCRIPTLET_MARKER = '@@kiwi-scriptlet@@'


class ScriptletT(NamedTuple):
    package: str
    phase: str
    program: List[str]
    body: str


class PackageManagerSupermin(PackageManagerBase):
    """
    **Implements Installation of packages with supermin**

    supermin creates the root tree from packages which are installed
    on the build host. No repositories are used, which allows to
    build images without network access. As a consequence the image
    is identical in distribution, version and architecture to the
    build host. Collections, products, package exclusions, package
    deletion and updates are not supported.

    :param dict command_env:
        supermin command environment from repository
        runtime configuration
    """

    def post_init(self, custom_args: Optional[List[str]] = None) -> None:
        """
        Post initialization method

        :param list custom_args: unused
        """
        runtime_config = self.repository.runtime_config()
        self.command_env = runtime_config['command_env']
        self.prepare_dir: Optional[TemporaryDirectory] = None
        self.build_dir: Optional[TemporaryDirectory] = None
        self.supermin_packages: List[str] = []
        self.scriptlet_dir: Optional[TemporaryDirectory] = None

    def request_package(self, name: str) -> None:
        """
        Queue a package request

        :param str name: package name
        """
        self.package_requests.append(name)

    def request_collection(self, name: str) -> None:
        """
        Collections are not supported by supermin

        :param str name: collection name

        :raises KiwiRequestError: always
        """
        raise KiwiRequestError(f'supermin does not support collections: {name}')

    def request_product(self, name: str) -> None:
        """
        Products are not supported by supermin

        :param str name: product name

        :raises KiwiRequestError: always
        """
        raise KiwiRequestError(f'supermin does not support products: {name}')

    def request_package_exclusion(self, name: str) -> None:
        """
        Package exclusions are not supported by supermin

        :param str name: package name

        :raises KiwiRequestError: always
        """
        raise KiwiRequestError(
            f'supermin does not support package exclusions: {name}'
        )

    def setup_repository_modules(
        self, collection_modules: Dict[str, List[str]]
    ) -> None:
        """
        Repository modules not supported for supermin.
        The method does nothing in this scope

        :param dict collection_modules: unused
        """
        pass

    def process_install_requests_bootstrap(
        self,
        root_bind: Optional[RootBind] = None,
        bootstrap_package: Optional[str] = None,
    ) -> CommandCallT:
        """
        Process package install requests for bootstrap phase (no chroot)

        Prepare a supermin appliance from the requested packages
        and build it as a chroot tree. All packages, from the bootstrap
        and the system packages sections, are expected to be requested
        here, because supermin creates the root tree in one step.
        supermin deletes and creates its output directory new.
        Therefore the tree is built in a temporary directory next to
        the root directory and synced into the root directory. This
        keeps existing content of the root directory, e.g. from a
        derived container image or an existing root directory, the
        package files are installed on top of it. Nothing is mounted
        below the root directory at this stage. The list of packages
        used to build the root tree is written by supermin to the
        /packagelist file, which is not synced into the root tree.
        The rpm database of the build host is not synced into the
        root tree either. supermin copies it if the rpm package owns
        the database files, as %ghost files on e.g. Fedora. It lists
        all packages of the build host, the rpm database of the root
        tree is created for the packages in the root tree instead,
        see post_process_install_requests_bootstrap

        :param object root_bind: unused
        :param str bootstrap_package: unused

        :raises KiwiRequestError:
            if a requested package is not installed on the build host

        :return: process results in command type

        :rtype: namedtuple
        """
        self._check_requested_packages_installed()
        self.prepare_dir = Temporary(prefix='kiwi_supermin.').new_dir()
        self.build_dir = Temporary(
            path=os.path.dirname(os.path.abspath(self.root_dir)),
            prefix='kiwi_supermin_root.',
        ).new_dir()
        supermin_prepare = (
            ['supermin', '--prepare', '--use-installed']
            + ['-o', self.prepare_dir.name]
            + self.package_requests
        )
        supermin_build = [
            'supermin',
            '--build',
            '--include-packagelist',
            '-f',
            'chroot',
            '-o',
            self.build_dir.name,
            self.prepare_dir.name,
        ]
        host_rpm_dbpath = Rpm().expand_query('%_dbpath')
        # Like rpm, keep symlinks to directories in the root tree,
        # e.g. /lib -> usr/lib from a derived container image
        sync_to_root = [
            'rsync',
            '--archive',
            '--hard-links',
            '--acls',
            '--xattrs',
            '--keep-dirlinks',
            '--exclude',
            '/packagelist',
            '--exclude',
            os.path.join(host_rpm_dbpath, '*'),
            f'{self.build_dir.name}/',
            f'{self.root_dir}/',
        ]
        self.cleanup_requests()
        return Command.call(
            [
                'bash',
                '-c',
                ' && '.join(
                    shlex.join(command)
                    for command in (
                        supermin_prepare,
                        supermin_build,
                        sync_to_root,
                    )
                ),
            ],
            self.command_env,
        )

    def _check_requested_packages_installed(self) -> None:
        """
        Verify that all requested packages are installed on the
        build host. supermin silently skips requested packages
        which are not installed, which would create an incomplete
        root tree. Like supermin, packages can be requested by
        name or by a capability they provide

        :raises KiwiRequestError:
            if a requested package is not installed on the build host
        """
        missing_marker = 'no package provides '
        query = Command.run(
            ['rpm', '-q', '--whatprovides'] + self.package_requests,
            self.command_env,
            raise_on_error=False,
        )
        missing_packages = [
            line[len(missing_marker) :]
            for line in query.output.splitlines()
            if line.startswith(missing_marker)
        ]
        if missing_packages:
            raise KiwiRequestError(
                'Packages not installed on the build host: {0}'.format(
                    ', '.join(missing_packages)
                )
            )

    def post_process_install_requests_bootstrap(
        self, root_bind: Optional[RootBind] = None, delta_root: bool = False
    ) -> None:
        """
        Create the rpm database in the root tree for the packages
        supermin used to build the root tree and delete the temporary
        supermin directories

        :param object root_bind: unused
        :param bool delta_root: unused
        """
        if self.build_dir:
            packagelist = os.sep.join([self.build_dir.name, 'packagelist'])
            with open(packagelist) as packages:
                self.supermin_packages = packages.read().splitlines()
            self._create_rpm_database()
        for supermin_dir in (self.prepare_dir, self.build_dir):
            if supermin_dir:
                supermin_dir.cleanup()
        self.prepare_dir = None
        self.build_dir = None

    def _create_rpm_database(self) -> None:
        """
        Create the rpm database entries for the packages supermin
        used to build the root tree. The package headers are taken
        from the rpm database of the build host, which provides the
        packages supermin copied. Existing entries in the rpm database
        of the root tree, e.g. from a derived container image, are
        kept. Entries for other versions of the supermin packages are
        deleted, because supermin replaced their files, like an
        update with rpm would do
        """
        image_packages = self._get_installed_packages(['--root', self.root_dir])
        supermin_names = [
            self._get_package_name(package)
            for package in self.supermin_packages
        ]
        replaced_packages = [
            package
            for package in image_packages
            if package not in self.supermin_packages
            and self._get_package_name(package) in supermin_names
        ]
        if replaced_packages:
            self._delete_from_rpm_database(
                ['--root', self.root_dir], replaced_packages
            )
        new_packages = [
            package
            for package in self.supermin_packages
            if package not in image_packages
        ]
        if new_packages:
            # The build host rpm database can only be exported as
            # a whole. It is imported into a temporary rpm database,
            # reduced to the new packages and imported from there
            # into the root tree
            rpmdb_dir = Temporary(prefix='kiwi_supermin_rpmdb.').new_dir()
            Command.run(
                [
                    'bash',
                    '-c',
                    'set -o pipefail; rpmdb --exportdb | {0}'.format(
                        shlex.join(
                            ['rpmdb', '--dbpath', rpmdb_dir.name, '--importdb']
                        )
                    ),
                ]
            )
            other_packages = [
                package
                for package in self._get_installed_packages(
                    ['--dbpath', rpmdb_dir.name]
                )
                if package not in new_packages
            ]
            if other_packages:
                self._delete_from_rpm_database(
                    ['--dbpath', rpmdb_dir.name], other_packages
                )
            Command.run(
                [
                    'bash',
                    '-c',
                    'set -o pipefail; {0} | {1}'.format(
                        shlex.join(
                            ['rpmdb', '--dbpath', rpmdb_dir.name, '--exportdb']
                        ),
                        shlex.join(
                            ['rpmdb', '--root', self.root_dir, '--importdb']
                        ),
                    ),
                ]
            )
            rpmdb_dir.cleanup()

    @staticmethod
    def _get_installed_packages(rpm_options: List[str]) -> List[str]:
        """
        Installed packages from the rpm database selected by the
        given rpm options, in the supermin package list format

        :param list rpm_options: rpm options to select the database

        :return: list of name-[epoch:]version-release.arch

        :rtype: list
        """
        query = Command.run(
            ['rpm']
            + rpm_options
            + [
                '-qa',
                '--qf',
                '%{NAME}-%{EPOCHNUM}:%{VERSION}-%{RELEASE}'
                '%|ARCH?{.%{ARCH}}:{}|\\n',
            ]
        )
        # supermin lists the epoch only if it is not 0
        return [
            package.replace('-0:', '-', 1)
            for package in query.output.splitlines()
        ]

    @staticmethod
    def _delete_from_rpm_database(
        rpm_options: List[str], packages: List[str]
    ) -> None:
        """
        Delete the given packages from the rpm database selected by
        the given rpm options, without touching any file

        :param list rpm_options: rpm options to select the database
        :param list packages: list of name-[epoch:]version-release.arch
        """
        Command.run(
            ['rpm']
            + rpm_options
            + ['-e', '--justdb', '--nodeps', '--noscripts', '--notriggers']
            + packages
        )

    def process_install_requests(self) -> CommandCallT:
        """
        Process package install requests for image phase (chroot)

        supermin copies the files of the packages but does not call
        the package scriptlets. The scriptlets of all packages in the
        root tree are called here inside of the root tree (chroot).
        The scriptlets of the dependencies which are not requested
        are called first, followed by the scriptlets of the requested
        packages in the order of the requests. The scriptlets are
        taken from the rpm database of the root tree, created by
        post_process_install_requests_bootstrap. The scriptlet phases
        are called in the order rpm calls them in a transaction:
        all pretrans, pre and post per package, all posttrans.
        Triggers are not called. Like rpm, a failing scriptlet is
        reported but does not stop the processing

        :raises KiwiRequestError:
            if supermin did not create the root tree yet, if the
            scriptlets have been called already, because supermin
            does not support installing packages into an existing
            root tree, or if there are lua scriptlets but no rpmlua
            program in the root tree

        :return: process results in command type

        :rtype: namedtuple
        """
        if not self.supermin_packages:
            raise KiwiRequestError(
                'supermin did not create the root tree, no packages'
            )
        if self.scriptlet_dir:
            raise KiwiRequestError(
                'supermin can not install into an existing root tree: '
                '{0}'.format(', '.join(self.package_requests))
            )
        packages = self._get_packages_in_scriptlet_order()
        scriptlets = self._get_scriptlets(packages)
        lua_packages = sorted(
            set(
                scriptlet.package
                for scriptlet in scriptlets
                if scriptlet.program == ['<lua>']
            )
        )
        if lua_packages and not os.path.exists(
            os.sep.join([self.root_dir, 'usr/bin/rpmlua'])
        ):
            raise KiwiRequestError(
                'Lua scriptlets require rpmlua in the root tree, '
                'please add the rpm package for: {0}'.format(
                    ', '.join(lua_packages)
                )
            )
        # The scriptlets are stored below the shared directory which
        # is bind mounted into the root tree, such that they are not
        # part of the image and can be called inside of the root tree
        self.scriptlet_dir = Temporary(
            path=self.repository.shared_location,
            prefix='kiwi_supermin_scriptlets.',
        ).new_dir()
        scriptlet_calls = ['#!/bin/bash']
        for count, scriptlet in enumerate(scriptlets, start=1):
            scriptlet_call = list(scriptlet.program)
            if scriptlet.body:
                scriptlet_file = os.sep.join(
                    [
                        self.scriptlet_dir.name,
                        f'{count:05d}-{scriptlet.package}.{scriptlet.phase}',
                    ]
                )
                with open(scriptlet_file, 'w') as script:
                    script.write(scriptlet.body)
                if scriptlet.program == ['<lua>']:
                    scriptlet_call = ['rpmlua']
                # Like rpm, call the program with the scriptlet file
                # and the number of package instances after install
                scriptlet_call += [scriptlet_file, '1']
            phase_name = f'%{scriptlet.phase}({scriptlet.package})'
            scriptlet_calls.append(
                'echo {0}'.format(shlex.quote(f'Running {phase_name}'))
            )
            scriptlet_calls.append(
                '{0} || echo "warning: {1} scriptlet failed, '
                'exit status $?"'.format(shlex.join(scriptlet_call), phase_name)
            )
        scriptlet_runner = os.sep.join(
            [self.scriptlet_dir.name, 'kiwi_supermin_scriptlets.sh']
        )
        with open(scriptlet_runner, 'w') as runner:
            runner.write(os.linesep.join(scriptlet_calls) + os.linesep)
        self.cleanup_requests()
        return Command.call(
            ['chroot', self.root_dir, 'bash', scriptlet_runner],
            self.command_env,
        )

    def _get_packages_in_scriptlet_order(self) -> List[str]:
        """
        Packages from the supermin package list, which are not
        requested, followed by the requested packages in the order
        of the requests

        :return: list of name-[epoch:]version-release.arch

        :rtype: list
        """
        requested = []
        for name in self.package_requests:
            for package in self.supermin_packages:
                if (
                    self._get_package_name(package) == name
                    and package not in requested
                ):
                    requested.append(package)
        return [
            package
            for package in self.supermin_packages
            if package not in requested
        ] + requested

    def _get_scriptlets(self, packages: List[str]) -> List[ScriptletT]:
        """
        Scriptlets of the given packages from the rpm database of
        the root tree, in the order rpm calls them in a transaction

        :param list packages: list of name-[epoch:]version-release.arch

        :return: list of scriptlets

        :rtype: list
        """
        if not packages:
            return []
        query_format = PACKAGE_MARKER + '%{NAME}\\n'
        for tag in SCRIPTLET_TAGS:
            query_format += (
                f'{SCRIPTLET_MARKER}{tag}\\n[%{{{tag}PROG}}\\t]\\n'
                f'%|{tag}?{{%{{{tag}}}}}:{{}}|\\n'
            )
        query = Command.run(
            ['rpm', '--root', self.root_dir, '-q', '--qf', query_format]
            + packages
        )
        package_scriptlets: List[Dict[str, ScriptletT]] = []
        for package_data in query.output.split(PACKAGE_MARKER)[1:]:
            name, *scriptlets_data = package_data.split(SCRIPTLET_MARKER)
            scriptlets = {}
            for scriptlet_data in scriptlets_data:
                tag, program, body = scriptlet_data.split('\n', 2)
                # every query format block ends with a newline
                body = body[:-1]
                if program or body:
                    scriptlets[tag] = ScriptletT(
                        package=name.strip(),
                        phase=SCRIPTLET_TAGS[tag],
                        program=program.split('\t')[:-1] or ['/bin/sh'],
                        body=body,
                    )
            package_scriptlets.append(scriptlets)
        result = []
        for tags in (['PRETRANS'], ['PREIN', 'POSTIN'], ['POSTTRANS']):
            if tags == ['PREIN', 'POSTIN']:
                for scriptlets in package_scriptlets:
                    result += [
                        scriptlets[tag] for tag in tags if tag in scriptlets
                    ]
            else:
                result += [
                    scriptlets[tags[0]]
                    for scriptlets in package_scriptlets
                    if tags[0] in scriptlets
                ]
        return result

    @staticmethod
    def _get_package_name(package: str) -> str:
        """
        Package name from name-[epoch:]version-release.arch

        :param str package: supermin package list entry

        :return: package name

        :rtype: str
        """
        return package.rpartition('.')[0].rsplit('-', 2)[0]

    def process_delete_requests(self, force: bool = False) -> CommandCallT:
        """
        Package deletion is not supported by supermin

        :param bool force: unused

        :raises KiwiRequestError: always
        """
        raise KiwiRequestError(
            'supermin does not support deleting packages: {0}'.format(
                ', '.join(self.package_requests)
            )
        )

    def update(self) -> CommandCallT:
        """
        Package update is not supported by supermin, the packages
        are taken as they are installed on the build host

        :raises KiwiRequestError: always
        """
        raise KiwiRequestError('supermin does not support updating packages')

    def process_only_required(self) -> None:
        """
        Setup package processing only for required packages

        This is the only option in supermin, nothing to do here
        """
        pass

    def process_plus_recommended(self) -> None:
        """
        Setup package processing to also include recommended dependencies

        supermin only resolves required dependencies, nothing to do here
        """
        pass
