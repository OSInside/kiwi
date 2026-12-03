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
import logging
from urllib.parse import urlparse

import requests

# project
from kiwi.defaults import Defaults
from kiwi.plugin_config import PluginConfig
from kiwi.source_locator.base import SourceLocatorBase
from kiwi.exceptions import (
    KiwiPluginConfigFormatError,
    KiwiUriStyleUnknown,
    KiwiUriOpenError,
)

log = logging.getLogger('kiwi')

# Name of the plugin config file, see PluginConfig, e.g
# /etc/kiwi/plugins/kiwi-source-locator-obs-plugin.yml
PLUGIN_NAME = 'kiwi-source-locator-obs-plugin'

# Download server of the public open buildservice repositories
DEFAULT_DOWNLOAD_URL = 'http://download.opensuse.org/repositories'

# API server of the public open buildservice
DEFAULT_API_URL = 'https://api.opensuse.org'


class SourceLocatorObs(SourceLocatorBase):
    """
    **Source locator for obs://PROJECT/REPOSITORY URIs**

    Inside of the Open Build Service the URI is translated into
    the location of the repository in the build environment.
    Outside of it, the URI is translated into the download link
    of the repository on the configured download server.

    The servers are configured in the plugin config file:

    download_url: http://download.opensuse.org/repositories
    api_url: https://api.opensuse.org
    public: true
    """

    def translate(self, check_build_environment: bool = True) -> str:
        uri = urlparse(self.uri)
        name = _project_name(self.uri)
        if check_build_environment and Defaults.is_buildservice_worker():
            return _buildservice_path(
                name=name,
                urischeme=uri.scheme,
                repo_type=self.repo_type,
                fragment=uri.fragment,
            )
        return self._obs_project_download_link(name)

    def is_remote(self) -> bool:
        # inside of the buildservice the repository is part of the
        # build environment
        return not Defaults.is_buildservice_worker()

    def is_public(self) -> bool:
        # obs is public but only if the configured download server is
        # public. If not configured the download server is public
        return bool(PluginConfig(PLUGIN_NAME).get('public', True))

    def get_download_server_url(self) -> str:
        """
        URL of the configured download server, the download server
        of the public open buildservice if none is configured

        :raises KiwiPluginConfigFormatError: if the configured
            download_url is not a string

        :return: URL

        :rtype: str
        """
        return _get_url_setting('download_url', DEFAULT_DOWNLOAD_URL)

    def get_api_server_url(self) -> str:
        """
        URL of the configured API server, the API server of the
        public open buildservice if none is configured

        :raises KiwiPluginConfigFormatError: if the configured
            api_url is not a string

        :return: URL

        :rtype: str
        """
        return _get_url_setting('api_url', DEFAULT_API_URL)

    def _obs_project_download_link(self, name: str) -> str:
        name_parts = name.split(os.sep)
        repository = name_parts.pop()
        project = os.sep.join(name_parts)
        # a plugin config error is reported as such, not as failure
        # to open the download link
        download_link = os.sep.join(
            [
                self.get_download_server_url(),
                project.replace(':', ':/'),
                repository,
            ]
        )
        try:
            if not Defaults.is_buildservice_worker():
                request = requests.get(download_link)
                request.raise_for_status()
                return request.url
            else:
                log.warning(
                    'Using {0} without location verification due to build '
                    'in isolated environment'.format(download_link)
                )
                return download_link
        except Exception as issue:
            raise KiwiUriOpenError(f'{download_link}: {issue}')


class SourceLocatorObsRepositories(SourceLocatorBase):
    """
    **Source locator for obsrepositories:/ URIs**

    The URI refers to the repositories the Open Build Service
    provides in the build environment, it can only be used for
    a build inside of the Open Build Service.
    """

    def translate(self, check_build_environment: bool = True) -> str:
        uri = urlparse(self.uri)
        if not Defaults.is_buildservice_worker():
            raise KiwiUriStyleUnknown(
                'Only the buildservice can use the {0} schema'.format(
                    uri.scheme
                )
            )
        return _buildservice_path(
            name=_project_name(self.uri),
            urischeme=uri.scheme,
            repo_type=self.repo_type,
            fragment=uri.fragment,
        )

    def is_remote(self) -> bool:
        return False


def _get_url_setting(key: str, default: str) -> str:
    url = PluginConfig(PLUGIN_NAME).get(key)
    if url is None:
        return default
    if not isinstance(url, str) or not url:
        raise KiwiPluginConfigFormatError(
            f'{PLUGIN_NAME}: {key} must be a URL, got {url!r}'
        )
    return url


def _project_name(uri: str) -> str:
    parsed_uri = urlparse(uri)
    return ''.join([parsed_uri.netloc, parsed_uri.path]).replace(':/', ':')


def _buildservice_path(
    name: str, urischeme: str, repo_type: str, fragment: str = ''
) -> str:
    """
    Special to openSUSE buildservice. If the buildservice builds
    the image it arranges the repos for each build in a special
    environment, the so called build worker.
    """
    bs_source_dir = '/usr/src/packages/SOURCES'
    if repo_type == 'container':
        if urischeme == 'obsrepositories':
            local_path = os.sep.join(
                [bs_source_dir, 'containers/_obsrepositories', name]
            )
        else:
            local_path = os.sep.join([bs_source_dir, 'containers', name])
        if fragment:
            local_path = ''.join([local_path, '#', fragment])
    else:
        local_path = os.sep.join([bs_source_dir, 'repos', name])
    return os.path.abspath(os.path.normpath(local_path))
