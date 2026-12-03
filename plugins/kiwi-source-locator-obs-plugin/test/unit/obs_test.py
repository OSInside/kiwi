import logging
import os
from importlib.metadata import EntryPoint
from unittest.mock import patch, Mock

from pytest import fixture, raises

from kiwi.exceptions import (
    KiwiPluginConfigFormatError,
    KiwiUriOpenError,
    KiwiUriStyleUnknown,
)
from kiwi.source_locator.base import SourceLocatorBase

from kiwi_source_locator_obs_plugin.obs import (
    DEFAULT_API_URL,
    DEFAULT_DOWNLOAD_URL,
    PLUGIN_NAME,
    SourceLocatorObs,
    SourceLocatorObsRepositories,
)

try:
    import tomllib
except ImportError:  # pragma: no cover
    # python < 3.11
    import toml as tomllib  # type: ignore[no-redef]


class TestSourceLocatorObs:
    @fixture(autouse=True)
    def inject_fixtures(self, caplog):
        self._caplog = caplog

    @fixture(autouse=True)
    def plugin_config(self):
        # settings of the plugin config file
        self.plugin_settings = {'download_url': 'obs_server'}
        with patch(
            'kiwi_source_locator_obs_plugin.obs.PluginConfig'
        ) as mock_PluginConfig:
            mock_PluginConfig.return_value.get.side_effect = (
                lambda key, default=None: self.plugin_settings.get(key, default)
            )
            self.mock_PluginConfig = mock_PluginConfig
            yield

    def _locator(self, uri, repo_type='rpm-md'):
        return SourceLocatorObs(uri, repo_type, Mock())

    @patch('kiwi_source_locator_obs_plugin.obs.requests.get')
    @patch('kiwi.defaults.Defaults.is_buildservice_worker')
    def test_translate_project(self, mock_buildservice, mock_request_get):
        mock_buildservice.return_value = False
        mock_request_get.return_value.url = 'https://download/redirected'
        locator = self._locator('obs://openSUSE:Leap:42.2/standard', 'yast2')
        assert locator.translate() == 'https://download/redirected'
        mock_request_get.assert_called_once_with(
            'obs_server/openSUSE:/Leap:/42.2/standard'
        )
        mock_request_get.return_value.raise_for_status.assert_called_once_with()

    @patch('kiwi_source_locator_obs_plugin.obs.requests.get')
    @patch('kiwi.defaults.Defaults.is_buildservice_worker')
    def test_translate_project_not_found(
        self, mock_buildservice, mock_request_get
    ):
        mock_buildservice.return_value = False
        mock_request_get.side_effect = Exception('error')
        self.plugin_settings['download_url'] = 'http://obs_server'
        locator = self._locator('obs://openSUSE:Leap:42.2/standard', 'yast2')
        with raises(KiwiUriOpenError) as exception_info:
            locator.translate(check_build_environment=False)
        assert (
            f'{exception_info.value}'
            == 'http://obs_server/openSUSE:/Leap:/42.2/standard: error'
        )

    @patch('kiwi.defaults.Defaults.is_buildservice_worker')
    def test_translate_project_inside_buildservice_unchecked(
        self, mock_buildservice
    ):
        # without the check of the build environment the download
        # link is used, but it is not verified in the isolated
        # build environment
        mock_buildservice.return_value = True
        locator = self._locator('obs://openSUSE:Leap:42.2/standard')
        with self._caplog.at_level(logging.WARNING):
            assert (
                locator.translate(False)
                == 'obs_server/openSUSE:/Leap:/42.2/standard'
            )
        assert 'without location verification' in self._caplog.text

    @patch('kiwi.defaults.Defaults.is_buildservice_worker')
    def test_translate_buildservice_path(self, mock_buildservice):
        mock_buildservice.return_value = True
        locator = self._locator('obs://openSUSE:13.2/standard', 'yast2')
        assert (
            locator.translate()
            == '/usr/src/packages/SOURCES/repos/openSUSE:13.2/standard'
        )

    @patch('kiwi.defaults.Defaults.is_buildservice_worker')
    def test_translate_buildservice_project(self, mock_buildservice):
        mock_buildservice.return_value = True
        locator = self._locator('obs://Virtualization:/Appliances/CentOS_7')
        assert (
            locator.translate()
            == '/usr/src/packages/SOURCES/repos/Virtualization:Appliances/CentOS_7'
        )

    @patch('kiwi.defaults.Defaults.is_buildservice_worker')
    def test_translate_buildservice_container_path(self, mock_buildservice):
        mock_buildservice.return_value = True
        locator = self._locator(
            'obs://project/repo/container#latest', 'container'
        )
        assert (
            locator.translate()
            == '/usr/src/packages/SOURCES/containers/project/repo/container#latest'
        )
        locator = self._locator('obs://project/repo/container', 'container')
        assert (
            locator.translate()
            == '/usr/src/packages/SOURCES/containers/project/repo/container'
        )

    @patch('kiwi.defaults.Defaults.is_buildservice_worker')
    def test_is_remote(self, mock_buildservice):
        locator = self._locator('obs://openSUSE:Leap:42.2/standard', 'yast2')
        mock_buildservice.return_value = False
        assert locator.is_remote() is True
        # inside of the buildservice the repository is local
        mock_buildservice.return_value = True
        assert locator.is_remote() is False

    def test_is_public(self):
        locator = self._locator('obs://openSUSE:Leap:42.2/standard', 'yast2')
        # without configuration the download server is public
        assert locator.is_public() is True
        # obs is public only if the configured download server is public
        self.plugin_settings['public'] = False
        assert locator.is_public() is False
        self.plugin_settings['public'] = True
        assert locator.is_public() is True
        self.mock_PluginConfig.assert_called_with(PLUGIN_NAME)

    def test_get_download_server_url(self):
        locator = self._locator('obs://openSUSE:Leap:42.2/standard', 'yast2')
        assert locator.get_download_server_url() == 'obs_server'
        self.mock_PluginConfig.assert_called_with(PLUGIN_NAME)
        # without configuration the public download server is used
        del self.plugin_settings['download_url']
        assert locator.get_download_server_url() == DEFAULT_DOWNLOAD_URL
        assert DEFAULT_DOWNLOAD_URL == (
            'http://download.opensuse.org/repositories'
        )

    def test_get_api_server_url(self):
        locator = self._locator('obs://openSUSE:Leap:42.2/standard', 'yast2')
        # without configuration the public API server is used
        assert locator.get_api_server_url() == DEFAULT_API_URL
        assert DEFAULT_API_URL == 'https://api.opensuse.org'
        self.plugin_settings['api_url'] = 'https://api.example.com'
        assert locator.get_api_server_url() == 'https://api.example.com'
        self.mock_PluginConfig.assert_called_with(PLUGIN_NAME)
        self.plugin_settings['api_url'] = 42
        with raises(KiwiPluginConfigFormatError) as exception_info:
            locator.get_api_server_url()
        assert 'api_url must be a URL' in f'{exception_info.value}'

    @patch('kiwi_source_locator_obs_plugin.obs.requests.get')
    @patch('kiwi.defaults.Defaults.is_buildservice_worker')
    def test_invalid_download_server_url(
        self, mock_buildservice, mock_request_get
    ):
        # an invalid plugin config is reported as such, and not as
        # failure to open the download link
        mock_buildservice.return_value = False
        locator = self._locator('obs://openSUSE:Leap:42.2/standard', 'yast2')
        for download_url in ['', 42, ['http://obs_server']]:
            self.plugin_settings['download_url'] = download_url
            with raises(KiwiPluginConfigFormatError):
                locator.translate()
        assert not mock_request_get.called


class TestSourceLocatorObsRepositories:
    def _locator(self, uri, repo_type='rpm-md'):
        return SourceLocatorObsRepositories(uri, repo_type, Mock())

    @patch('kiwi.defaults.Defaults.is_buildservice_worker')
    def test_translate_outside_buildservice(self, mock_buildservice):
        mock_buildservice.return_value = False
        with raises(KiwiUriStyleUnknown):
            self._locator('obsrepositories:/').translate()

    @patch('kiwi.defaults.Defaults.is_buildservice_worker')
    def test_translate(self, mock_buildservice):
        mock_buildservice.return_value = True
        assert (
            self._locator('obsrepositories:/').translate()
            == '/usr/src/packages/SOURCES/repos'
        )

    @patch('kiwi.defaults.Defaults.is_buildservice_worker')
    def test_translate_container_path(self, mock_buildservice):
        mock_buildservice.return_value = True
        locator = self._locator(
            'obsrepositories:/container#latest', 'container'
        )
        assert locator.translate() == ''.join(
            [
                '/usr/src/packages/SOURCES/containers/',
                '_obsrepositories/container#latest',
            ]
        )

    def test_is_remote_and_public(self):
        locator = self._locator('obsrepositories:/')
        assert locator.is_remote() is False
        assert locator.is_public() is False


def test_entry_points():
    # The entry points registered in pyproject.toml provide the
    # source locator classes of the plugin for the URI schemes
    pyproject = os.path.join(
        os.path.dirname(__file__), '..', '..', 'pyproject.toml'
    )
    with open(pyproject, 'rb') as pyproject_file:
        project = tomllib.loads(pyproject_file.read().decode())
    entries = project['tool']['poetry']['plugins']['kiwi.source_locators']
    assert {
        name: EntryPoint(
            name=name, value=value, group='kiwi.source_locators'
        ).load()
        for name, value in entries.items()
    } == {
        'obs': SourceLocatorObs,
        'obsrepositories': SourceLocatorObsRepositories,
    }
    assert issubclass(SourceLocatorObs, SourceLocatorBase)
