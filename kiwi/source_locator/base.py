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
from kiwi.runtime_config import RuntimeConfig


class SourceLocatorBase:
    """
    **Base class for source locator plugins**

    A source locator handles the URIs of a URI scheme which is
    not handled by kiwi itself, e.g a scheme for the repositories
    of a specific service. A source locator plugin provides a
    subclass of this class and registers it in the
    kiwi.source_locators entry point group, with the URI scheme
    as name of the entry point.

    :param str uri: URI to handle, e.g obs://project/repository
    :param str repo_type: repository type, e.g rpm-md or container
    :param RuntimeConfig runtime_config: kiwi runtime configuration
    """

    def __init__(
        self, uri: str, repo_type: str, runtime_config: RuntimeConfig
    ) -> None:
        self.uri = uri
        self.repo_type = repo_type
        self.runtime_config = runtime_config

    def translate(self, check_build_environment: bool = True) -> str:
        """
        Translate the URI into a standard URL or a local path

        Implementation in specialized source locator class

        :param bool check_build_environment: specify if the translation
            should depend on the environment the build is called in,
            e.g a build in the Open Build Service

        :return: translated location

        :rtype: str
        """
        raise NotImplementedError

    def is_remote(self) -> bool:
        """
        Check if the URI refers to a remote location

        Implementation in specialized source locator class

        :return: True|False

        :rtype: bool
        """
        raise NotImplementedError

    def is_public(self) -> bool:
        """
        Check if the URI refers to a publicly reachable location

        A location is not considered public unless the specialized
        source locator class says so

        :return: True|False

        :rtype: bool
        """
        return False
