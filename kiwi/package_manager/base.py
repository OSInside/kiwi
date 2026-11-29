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
from types import TracebackType
from typing import List, Dict, Optional, Type

from kiwi.api_helper import decommissioned
from kiwi.command import CommandCallT
from kiwi.system.root_bind import RootBind
from kiwi.repository.base import RepositoryBase
from kiwi.utils.install_progress import PackageManagerEventT


class PackageManagerBase:
    """
    **Implements base class for Package Management**

    :param object repository: instance of :class:`Repository`
    :param str root_dir: root directory path name
    :param list package_requests: list of packages to install or delete
    :param list collection_requests: list of collections to install
    :param list product_requests: list of products to install
    """

    def __init__(
        self,
        repository: RepositoryBase,
        custom_args: List = [],
        release_version: str = '',
    ) -> None:
        self.repository = repository
        self.root_dir = repository.root_dir
        self.package_requests: List[str] = []
        self.collection_requests: List[str] = []
        self.product_requests: List[str] = []
        self.exclude_requests: List[str] = []
        self.release_version = release_version or '0'

        self.post_init(custom_args or [])

    def __enter__(self) -> 'PackageManagerBase':
        return self

    def post_init(self, custom_args: List = []) -> None:
        """
        Post initialization method

        Implementation in specialized package manager class

        :param list custom_args: unused
        """
        pass

    def request_package(self, name: str) -> None:
        """
        Queue a package request

        Implementation in specialized package manager class

        :param str name: unused
        """
        raise NotImplementedError

    def request_collection(self, name: str) -> None:
        """
        Queue a package collection

        Implementation in specialized package manager class

        :param str name: unused
        """
        raise NotImplementedError

    def request_product(self, name: str) -> None:
        """
        Queue a product request

        Implementation in specialized package manager class

        :param str name: unused
        """
        raise NotImplementedError

    @decommissioned
    def request_package_lock(self, name: str) -> None:
        pass  # pragma: no cover

    def request_package_exclusion(self, name: str) -> None:
        """
        Queue a package exclusion(skip) request

        Implementation in specialized package manager class

        :param str name: unused
        """
        raise NotImplementedError

    def setup_repository_modules(
        self, collection_modules: Dict[str, List[str]]
    ) -> None:
        """
        Setup repository modules and streams

        Implementation in specialized package manager class

        :param dict collection_modules: unused
        """
        raise NotImplementedError

    def process_install_requests_bootstrap(
        self,
        root_bind: Optional[RootBind] = None,
        bootstrap_package: Optional[str] = None,
    ) -> CommandCallT:
        """
        Process package install requests for bootstrap phase (no chroot)

        Implementation in specialized package manager class
        """
        raise NotImplementedError

    def process_install_requests(self) -> CommandCallT:
        """
        Process package install requests for image phase (chroot)

        Implementation in specialized package manager class
        """
        raise NotImplementedError

    def process_delete_requests(self, force: bool = False) -> CommandCallT:
        """
        Process package delete requests (chroot)

        Implementation in specialized package manager class

        :param bool force: unused
        """
        raise NotImplementedError

    def update(self) -> CommandCallT:
        """
        Process package update requests (chroot)

        Implementation in specialized package manager class
        """
        raise NotImplementedError

    def process_only_required(self) -> None:
        """
        Setup package processing only for required packages

        Implementation in specialized package manager class
        """
        raise NotImplementedError

    def process_plus_recommended(self) -> None:
        """
        Setup package processing to also include recommended dependencies

        Implementation in specialized package manager class
        """
        raise NotImplementedError

    #: Phases of a package manager run the progress is counted for
    #: in this order, e.g download and install, see InstallProgress
    progress_phases: List[str] = []

    def get_progress_event(
        self, package_manager_output: str
    ) -> Optional[PackageManagerEventT]:
        """
        Progress event from a line of package manager output, e.g the
        download or installation of a package, or a package script

        Implementation in specialized package manager class. Without
        an implementation no progress is shown, only that the package
        manager is processing

        :param str package_manager_output: line of output

        :return: progress event or None

        :rtype: PackageManagerEventT
        """
        return None

    def split_output_line(self, package_manager_output: str) -> List[str]:
        """
        Records of package manager output

        Some package managers write records of their output without
        a line break, e.g the progress of each package. Such output
        is split into its records, such that each record is logged
        and read for progress events on its own, as soon as it is
        complete. The given output is a line, or the output read so
        far of a line which is not complete yet. The last record is
        the unfinished rest of the output, it is empty if the output
        ends with a complete record, see CommandIterator

        Implementation in specialized package manager class. Without
        an implementation the output is a single record

        :param str package_manager_output: output

        :return: records of the output

        :rtype: list
        """
        return [package_manager_output]

    @decommissioned
    def database_consistent(self) -> None:
        pass  # pragma: no cover

    @decommissioned
    def dump_reload_package_database(self, version: int = 45) -> None:
        pass  # pragma: no cover

    def post_process_install_requests_bootstrap(
        self, root_bind: Optional[RootBind] = None, delta_root: bool = False
    ) -> None:
        """
        Process extra code required after bootstrapping

        Implementation in specialized package manager class
        """
        pass

    def post_process_delete_requests(
        self, root_bind: Optional[RootBind] = None
    ) -> None:
        """
        Process extra code required after deleting packages

        Implementation in specialized package manager class
        """
        pass

    @staticmethod
    def has_failed(returncode: int) -> bool:
        """
        Evaluate given result return code

        Any returncode != 0 is considered an error unless
        overwritten in specialized package manager class

        :param int returncode: return code number

        :return: True|False

        :rtype: boolean
        """
        return returncode != 0

    def get_error_details(self) -> str:
        """
        Provide further error details

        In case the package manager call failed this
        method will return package manager specific error
        information if there is any

        :return: further error data as str or empty str

        :rtype: str
        """
        return ''

    def clean_leftovers(self) -> None:
        """
        Cleans package manager related data not needed in the
        resulting image such as custom macros

        Implementation in specialized package manager class
        """
        pass

    def cleanup_requests(self) -> None:
        """
        Cleanup request queues
        """
        del self.package_requests[:]
        del self.collection_requests[:]
        del self.product_requests[:]
        del self.exclude_requests[:]

    def __exit__(
        self,
        exc_type: Optional[Type[BaseException]],
        exc_value: Optional[BaseException],
        traceback: Optional[TracebackType],
    ) -> None:
        if self.repository:
            self.repository.cleanup()
