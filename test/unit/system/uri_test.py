import os
from unittest.mock import patch, Mock
from pytest import raises, fixture
import unittest.mock as mock

from kiwi.system.uri import Uri

import kiwi

from kiwi.exceptions import (
    KiwiUriStyleUnknown,
    KiwiUriTypeUnknown,
    KiwiUriOpenError,
)


class TestUri:
    @fixture(autouse=True)
    def inject_fixtures(self, caplog):
        self._caplog = caplog

    def setup(self):
        self.mock_mkdtemp = mock.Mock()
        self.mock_manager = mock.Mock()
        self.runtime_config = Mock()
        kiwi.system.uri.RuntimeConfig = Mock(return_value=self.runtime_config)

    def setup_method(self, cls):
        self.setup()

    def test_is_remote_raises_style_error(self):
        uri = Uri('xxx', 'rpm-md')
        with raises(KiwiUriStyleUnknown):
            uri.is_remote()

    def test_is_remote_raises_type_error(self):
        uri = Uri('xtp://download.example.com', 'rpm-md')
        with raises(KiwiUriTypeUnknown):
            uri.is_remote()

    def test_translate_unknown_style(self):
        uri = Uri('xxx', 'rpm-md')
        with raises(KiwiUriStyleUnknown):
            uri.translate()

    def test_translate_unsupported_style(self):
        uri = Uri('ms://foo', 'rpm-md')
        with raises(KiwiUriStyleUnknown):
            uri.translate()

    def test_get_fragment(self):
        uri = Uri('file:///myimage.tar#tag')
        assert uri.get_fragment() == 'tag'
        uri = Uri('file:///myimage.tar')
        assert uri.get_fragment() == ''

    def test_is_remote(self):
        uri = Uri('https://example.com', 'rpm-md')
        assert uri.is_remote() is True
        uri = Uri('dir:///path/to/repo', 'rpm-md')
        assert uri.is_remote() is False
        uri = Uri('/path/to/repo')
        assert uri.is_remote() is False

    def test_uri_needs_encoding(self):
        uri = Uri(
            'https://user@mycompany.com:token_password@'
            'artifactory-edge.mycompany.com/artifactory/'
            'some_rpm_path/Base-Prod/sample.rpm'
        )
        assert (
            uri.translate(False)
            == 'https://user%40mycompany.com:token_password@'
            'artifactory-edge.mycompany.com/artifactory/'
            'some_rpm_path/Base-Prod/sample.rpm'
        )

    def test_is_public(self):
        # unknown uri schema is considered not public
        uri = Uri('xxx', 'rpm-md')
        assert uri.is_public() is False

        # https is public
        uri = Uri('https://example.com', 'rpm-md')
        assert uri.is_public() is True

        # local paths are not public
        uri = Uri('dir:///path/to/repo', 'rpm-md')
        assert uri.is_public() is False

        # unknown uri type considered not public
        uri = Uri('httpx://example.com', 'rpm-md')
        assert uri.is_public() is False

    @patch('kiwi.system.uri.SourceLocator.new')
    def test_source_locator(self, mock_SourceLocator_new):
        # URI schemes not handled by kiwi itself are handled by
        # their source locator plugin
        locator = Mock()
        locator.translate.return_value = '/translated'
        locator.is_remote.return_value = True
        locator.is_public.return_value = True
        mock_SourceLocator_new.return_value = locator
        uri = Uri('service://project/repo', 'container')
        assert uri.translate(False) == '/translated'
        locator.translate.assert_called_once_with(False)
        assert uri.is_remote() is True
        assert uri.is_public() is True
        mock_SourceLocator_new.assert_called_with(
            'service',
            'service://project/repo',
            'container',
            self.runtime_config,
        )

    def test_source_locator_not_installed(self):
        uri = Uri('service://project/repo', 'rpm-md')
        with raises(KiwiUriStyleUnknown) as exception_info:
            uri.translate()
        assert 'no source locator plugin installed for service' in (
            f'{exception_info.value}'
        )
        with raises(KiwiUriTypeUnknown):
            uri.is_remote()
        assert uri.is_public() is False

    @patch('kiwi.defaults.Defaults.is_buildservice_worker')
    def test_obs_source_locator(self, mock_buildservice):
        # obs URIs are handled by the obs source locator plugin of the
        # kiwi source tree, its own tests are part of the plugin
        mock_buildservice.return_value = True
        uri = Uri('obs://openSUSE:13.2/standard', 'yast2')
        assert (
            uri.translate()
            == '/usr/src/packages/SOURCES/repos/openSUSE:13.2/standard'
        )
        assert uri.is_remote() is False
        uri = Uri('obsrepositories:/')
        assert uri.translate() == '/usr/src/packages/SOURCES/repos'

    def test_alias_is_str(self):
        uri = Uri('https://example.com', 'rpm-md')
        assert isinstance(uri.alias(), str) is True

    def test_alias_is_uniq(self):
        uri1 = Uri('https://example.com', 'rpm-md')
        uri2 = Uri('https://example.com', 'rpm-md')
        assert uri1.alias() != uri2.alias()

    def test_credentials_file_name(self):
        uri = Uri(
            'http://example.com/foo?credentials=my_credentials&x=2', 'rpm-md'
        )
        assert uri.credentials_file_name() == 'my_credentials'

    def test_credentials_default_file_name(self):
        uri = Uri('http://example.com/foo', 'rpm-md')
        assert uri.credentials_file_name() == 'kiwiRepoCredentials'

    def test_translate_http_path_with_token(self):
        uri = Uri('http://foo.bar/baz?asdf', 'rpm-md')
        assert uri.translate() == 'http://foo.bar/baz?asdf'

    def test_translate_http_path_with_credentials(self):
        uri = Uri(
            'http://example.com/foo?credentials=kiwiRepoCredentials', 'rpm-md'
        )
        assert uri.translate() == 'http://example.com/foo'

    def test_translate_dir_path(self):
        uri = Uri('dir:///some/path', 'rpm-md')
        assert uri.translate() == '/some/path'

    @patch('os.path.abspath')
    def test_translate_dir_relative_path(self, mock_abspath):
        mock_abspath.side_effect = lambda path: os.sep.join(
            ['/current/dir', path]
        )
        uri = Uri('dir:some/path', 'rpm-md')
        assert uri.translate() == '/current/dir/some/path'

    def test_translate_http_path(self):
        uri = Uri('http://example.com/foo', 'rpm-md')
        assert uri.translate() == 'http://example.com/foo'

    def test_translate_https_path(self):
        uri = Uri('https://example.com/foo', 'rpm-md')
        assert uri.translate() == 'https://example.com/foo'

    def test_translate_ftp_path(self):
        uri = Uri('ftp://example.com/foo', 'rpm-md')
        assert uri.translate() == 'ftp://example.com/foo'

    @patch('kiwi.system.uri.urlopen')
    @patch('kiwi.system.uri.Request')
    def test_translate_metalink_uri(self, mock_Request, mock_urlopen):
        with open('../data/metalink') as metalink:
            mock_urlopen.return_value = metalink
            uri = Uri('https://metalink.com/foo', source_type='metalink')
            assert (
                uri.translate()
                == 'https://ftp.plusline.net/fedora/linux/releases/34/Everything/'
                'x86_64/os/'
            )

        mock_urlopen.side_effect = Exception
        with raises(KiwiUriOpenError):
            uri = Uri('https://metalink.com/foo', source_type='metalink')

    def test_print_sensitive(self):
        assert (
            Uri.print_sensitive('https://user:pass@location')
            == 'https://******@location'
        )
        assert (
            Uri.print_sensitive('https://server.example.com/location')
            == 'https://server.example.com/location'
        )
