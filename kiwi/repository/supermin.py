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
from typing import List, Dict, Optional

# project
from kiwi.repository.base import RepositoryBase
from kiwi.system.uri import Uri

log = logging.getLogger('kiwi')


class RepositorySupermin(RepositoryBase):
    """
    **Implements repository handling for supermin**

    supermin takes all packages from the build host, there is
    no support for repositories by intention. This allows to
    build images without access to a remote repository
    """

    def post_init(self, custom_args: List = []) -> None:
        """
        Post initialization method

        Create runtime environment

        :param list custom_args: unused
        """
        self.command_env = dict(os.environ, LANG='C')

    def setup_package_database_configuration(self) -> None:
        """
        Setup package database configuration

        The rpm database of the image root is created by the
        supermin package manager from the build host rpm database
        """
        pass

    def use_default_location(self) -> None:
        """
        Call repository operations with default repository manager setup

        No repository setup exists for supermin
        """
        pass

    def runtime_config(self) -> Dict:
        """
        supermin runtime configuration and environment
        """
        return {'command_env': self.command_env}

    def add_repo(
        self,
        name: str,
        uri: str,
        repo_type: str = '',
        prio: Optional[int] = None,
        dist: Optional[str] = None,
        components: Optional[str] = None,
        user: Optional[str] = None,
        secret: Optional[str] = None,
        credentials_file: Optional[str] = None,
        repo_gpgcheck: Optional[bool] = None,
        pkg_gpgcheck: Optional[bool] = None,
        sourcetype: Optional[str] = None,
        customization_script: Optional[str] = None,
        architectures: Optional[str] = None,
    ) -> None:
        """
        Repositories are ignored by supermin, packages are
        installed from the build host

        :param str name: repository name
        :param str uri: repository URI
        """
        log.warning(
            'supermin ignores repository: {0}: {1}'.format(
                name, Uri.print_sensitive(uri)
            )
        )

    def import_trusted_keys(self, signing_keys: List) -> None:
        """
        No repositories, no keys to import for supermin

        :param list signing_keys: unused
        """
        pass

    def delete_repo(self, name: str) -> None:
        """
        No repositories to delete for supermin

        :param str name: unused
        """
        pass

    def delete_all_repos(self) -> None:
        """
        No repositories to delete for supermin
        """
        pass

    def delete_repo_cache(self, name: str) -> None:
        """
        No repository cache to delete for supermin

        :param str name: unused
        """
        pass

    def cleanup_unused_repos(self) -> None:
        """
        No repositories to cleanup for supermin
        """
        pass
