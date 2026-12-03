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
import sys
from abc import ABCMeta, abstractmethod
from importlib.metadata import entry_points, EntryPoint
from typing import List, Optional

# project
from kiwi.runtime_config import RuntimeConfig
from kiwi.source_locator.base import SourceLocatorBase
from kiwi.exceptions import KiwiLoadPluginError

SOURCE_LOCATOR_GROUP = 'kiwi.source_locators'


class SourceLocator(metaclass=ABCMeta):
    """
    **Source locator factory**

    Provides the source locator plugin which handles the given
    URI scheme. Source locator plugins register a subclass of
    SourceLocatorBase in the kiwi.source_locators entry point
    group, with the URI scheme as entry point name, e.g:

    [tool.poetry.plugins."kiwi.source_locators"]
    obs = "kiwi_source_locator_obs_plugin.obs:SourceLocatorObs"
    """

    @abstractmethod
    def __init__(self) -> None:
        return None  # pragma: no cover

    @staticmethod
    def new(
        scheme: str, uri: str, repo_type: str, runtime_config: RuntimeConfig
    ) -> Optional[SourceLocatorBase]:
        """
        Source locator instance for the given URI scheme

        :param str scheme: URI scheme, e.g obs
        :param str uri: URI to handle
        :param str repo_type: repository type
        :param RuntimeConfig runtime_config: kiwi runtime configuration

        :raises KiwiLoadPluginError: if the plugin cannot be loaded

        :return: source locator instance or None if no plugin
            for the URI scheme is installed

        :rtype: SourceLocatorBase
        """
        for entry in SourceLocator.get_entries():
            if entry.name == scheme:
                try:
                    locator_class = entry.load()
                except Exception as issue:
                    raise KiwiLoadPluginError(f'{entry}: {issue}')
                if not (
                    isinstance(locator_class, type)
                    and issubclass(locator_class, SourceLocatorBase)
                ):
                    raise KiwiLoadPluginError(
                        f'{entry}: not a SourceLocatorBase class'
                    )
                return locator_class(uri, repo_type, runtime_config)
        return None

    @staticmethod
    def get_entries() -> List[EntryPoint]:
        """
        Entry points of the installed source locator plugins

        :return: list of EntryPoint

        :rtype: list
        """
        if sys.version_info >= (3, 10):
            return list(entry_points().select(group=SOURCE_LOCATOR_GROUP))
        else:  # pragma: no cover
            return list(dict.get(entry_points(), SOURCE_LOCATOR_GROUP) or [])
