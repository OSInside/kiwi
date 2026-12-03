from importlib.metadata import EntryPoint
from unittest.mock import patch, Mock

from pytest import mark, raises

from kiwi.exceptions import KiwiLoadPluginError
from kiwi.source_locator import SourceLocator
from kiwi.source_locator.base import SourceLocatorBase


class SourceLocatorTest(SourceLocatorBase):
    pass


def entry_point(name, value):
    return EntryPoint(name=name, value=value, group='kiwi.source_locators')


class TestSourceLocator:
    @patch('kiwi.source_locator.SourceLocator.get_entries')
    def test_new(self, mock_get_entries):
        runtime_config = Mock()
        mock_get_entries.return_value = [
            entry_point('other', f'{__name__}:Mock'),
            entry_point('test', f'{__name__}:SourceLocatorTest'),
        ]
        locator = SourceLocator.new(
            'test', 'test://project/repo', 'container', runtime_config
        )
        assert isinstance(locator, SourceLocatorTest)
        assert locator.uri == 'test://project/repo'
        assert locator.repo_type == 'container'
        assert locator.runtime_config == runtime_config

    @patch('kiwi.source_locator.SourceLocator.get_entries')
    def test_new_not_installed(self, mock_get_entries):
        mock_get_entries.return_value = []
        assert (
            SourceLocator.new('test', 'test://repo', 'rpm-md', Mock()) is None
        )

    @patch('kiwi.source_locator.SourceLocator.get_entries')
    def test_new_load_error(self, mock_get_entries):
        mock_get_entries.return_value = [
            entry_point('test', 'no_such_module:SourceLocatorTest')
        ]
        with raises(KiwiLoadPluginError):
            SourceLocator.new('test', 'test://repo', 'rpm-md', Mock())

    @patch('kiwi.source_locator.SourceLocator.get_entries')
    def test_new_no_source_locator_class(self, mock_get_entries):
        for value in [
            # not a class
            f'{__name__}:entry_point',
            # not a SourceLocatorBase class
            f'{__name__}:TestSourceLocator',
        ]:
            mock_get_entries.return_value = [entry_point('test', value)]
            with raises(KiwiLoadPluginError) as exception_info:
                SourceLocator.new('test', 'test://repo', 'rpm-md', Mock())
            assert 'not a SourceLocatorBase class' in f'{exception_info.value}'

    @mark.no_source_locator_mock
    @patch('kiwi.source_locator.entry_points')
    def test_get_entries(self, mock_entry_points):
        entries = [entry_point('test', 'module:SourceLocatorTest')]
        mock_entry_points.return_value.select.return_value = entries
        assert SourceLocator.get_entries() == entries
        mock_entry_points.return_value.select.assert_called_once_with(
            group='kiwi.source_locators'
        )


class TestSourceLocatorBase:
    def setup_method(self, cls):
        self.locator = SourceLocatorBase('test://repo', 'rpm-md', Mock())

    def test_translate(self):
        with raises(NotImplementedError):
            self.locator.translate()

    def test_is_remote(self):
        with raises(NotImplementedError):
            self.locator.is_remote()

    def test_is_public(self):
        assert self.locator.is_public() is False
