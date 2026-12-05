import sys
from unittest.mock import patch, call
from pytest import raises, fixture
import logging

from ..test_helper import argv_kiwi_tests

import kiwi.xml_parse
from kiwi.tasks.base import CliTask

from kiwi.defaults import Defaults
from kiwi.exceptions import KiwiConfigFileNotFound


class TestCliTask:
    @fixture(autouse=True)
    def inject_fixtures(self, caplog):
        self._caplog = caplog

    @patch('kiwi.logger_console.KiwiConsole.set_plain')
    @patch('kiwi.logger.Logger.setLogLevel')
    @patch('kiwi.logger.Logger.setLogFlag')
    @patch('kiwi.logger.Logger.set_logfile')
    @patch('kiwi.logger.Logger.set_log_socket')
    @patch('kiwi.cli.Cli.load_command')
    @patch('kiwi.cli.Cli.get_command_args')
    @patch('kiwi.cli.Cli.get_global_args')
    @patch('kiwi.runtime_config.RuntimeConfig')
    def setup(
        self,
        mock_runtime_config,
        mock_global_args,
        mock_command_args,
        mock_load_command,
        mock_set_log_socket,
        mock_setlog,
        mock_setLogFlag,
        mock_setLogLevel,
        mock_set_plain,
    ):
        Defaults.set_platform_name('x86_64')
        mock_global_args.return_value = {
            '--debug': True,
            '--debug-run-scripts-in-screen': True,
            '--logfile': 'stdout',
            '--logsocket': 'log_socket',
            '--loglevel': None,
            '--profile': ['vmxFlavour'],
            '--setenv': ['SOURCE_DATE_EPOCH=42'],
            '--type': None,
        }
        mock_command_args.return_value = {
            'system': True,
            'prepare': True,
            '--description': 'description',
            '--root': 'directory',
        }

        self.task = CliTask()

        mock_load_command.assert_called_once_with()
        assert mock_command_args.call_args_list == [
            call(raise_if_no_command=False),
            call(),
        ]
        mock_global_args.assert_called_once_with()
        assert mock_setLogLevel.call_args_list == [
            call(logging.DEBUG),
            call(logging.CRITICAL, except_for=['file', 'socket']),
        ]
        mock_setLogFlag.assert_called_once_with('run-scripts-in-screen')
        # the debug output is plain, no colors and ASCII only
        mock_set_plain.assert_called_once_with()
        mock_setlog.assert_called_once_with('stdout')
        mock_runtime_config.assert_called_once_with()

        mock_setLogLevel.reset_mock()
        mock_global_args.return_value = {
            '--debug': True,
            '--debug-run-scripts-in-screen': True,
            '--logfile': 'some',
            '--logsocket': 'log_socket',
            '--loglevel': None,
            '--profile': ['vmxFlavour'],
            '--setenv': [],
            '--type': None,
        }
        self.task = CliTask()
        assert mock_setLogLevel.call_args_list == [
            call(logging.DEBUG),
            call(logging.DEBUG, only_for=['file', 'socket']),
        ]

    @patch('kiwi.logger_console.KiwiConsole.set_plain')
    @patch('kiwi.logger.Logger.setLogLevel')
    @patch('kiwi.logger.Logger.setLogFlag')
    @patch('kiwi.logger.Logger.set_logfile')
    @patch('kiwi.logger.Logger.set_log_socket')
    @patch('kiwi.cli.Cli.load_command')
    @patch('kiwi.cli.Cli.get_command_args')
    @patch('kiwi.cli.Cli.get_global_args')
    @patch('kiwi.runtime_config.RuntimeConfig')
    def setup_method(
        self,
        cls,
        mock_runtime_config,
        mock_global_args,
        mock_command_args,
        mock_load_command,
        mock_set_log_socket,
        mock_setlog,
        mock_setLogFlag,
        mock_setLogLevel,
        mock_set_plain,
    ):
        self.setup()

    @patch('kiwi.logger.Logger.setLogLevel')
    @patch('kiwi.cli.Cli.load_command')
    @patch('kiwi.cli.Cli.get_command_args')
    @patch('kiwi.cli.Cli.get_global_args')
    @patch('kiwi.runtime_config.RuntimeConfig')
    def test_setup_custom_log_level(
        self,
        mock_runtime_config,
        mock_global_args,
        mock_command_args,
        mock_load_command,
        mock_setLogLevel,
    ):
        Defaults.set_platform_name('x86_64')
        mock_global_args.return_value = {
            '--debug': None,
            '--logfile': None,
            '--logsocket': None,
            '--debug-run-scripts-in-screen': None,
            '--loglevel': '10',
            '--setenv': [],
        }
        self.task = CliTask()
        mock_setLogLevel.assert_called_once_with(10)

    @patch('kiwi.logger.Logger.setLogLevel')
    @patch('kiwi.cli.Cli.load_command')
    @patch('kiwi.cli.Cli.get_command_args')
    @patch('kiwi.cli.Cli.get_global_args')
    @patch('kiwi.runtime_config.RuntimeConfig')
    def test_setup_custom_log_level_invalid(
        self,
        mock_runtime_config,
        mock_global_args,
        mock_command_args,
        mock_load_command,
        mock_setLogLevel,
    ):
        Defaults.set_platform_name('x86_64')
        mock_global_args.return_value = {
            '--debug': None,
            '--logfile': None,
            '--logsocket': None,
            '--debug-run-scripts-in-screen': None,
            '--loglevel': 'bogus',
            '--setenv': [],
        }
        self.task = CliTask()
        mock_setLogLevel.assert_called_once_with(20)

    @patch('kiwi.logger_console.KiwiConsole.set_plain')
    @patch('kiwi.logger.Logger.setLogLevel')
    @patch('kiwi.cli.Cli.load_command')
    @patch('kiwi.cli.Cli.get_command_args')
    @patch('kiwi.cli.Cli.get_global_args')
    @patch('kiwi.runtime_config.RuntimeConfig')
    def test_debug_output_plain_without_task_setup(
        self,
        mock_runtime_config,
        mock_global_args,
        mock_command_args,
        mock_load_command,
        mock_setLogLevel,
        mock_set_plain,
    ):
        mock_global_args.return_value = {
            '--debug': True,
            '--setenv': [],
        }
        mock_command_args.return_value = {}
        CliTask(should_perform_task_setup=False)
        # the debug output is plain before the runtime config is read,
        # which happens before the task setup, see App
        mock_set_plain.assert_called_once_with()
        assert not mock_setLogLevel.called
        mock_runtime_config.assert_called_once_with()

    def test_eleventuple_token(self):
        assert self.task.eleventuple_token(
            'a,b,,d,e,f,{1;2;3},x y z,jammy,false,metalink'
        ) == [
            'a',
            'b',
            '',
            'd',
            'e',
            'f',
            ['1', '2', '3'],
            'x y z',
            'jammy',
            False,
            'metalink',
        ]
        assert self.task.eleventuple_token('a,b,,d,e,f,{1;2;3}') == [
            'a',
            'b',
            '',
            'd',
            'e',
            'f',
            ['1', '2', '3'],
            None,
            None,
            None,
            None,
        ]

    def test_attr_token(self):
        assert self.task.attr_token('a=b') == ['a', 'b']

    @patch('kiwi.tasks.base.RuntimeChecker')
    def test_load_xml_description(self, mock_runtime_checker):
        self.task.load_xml_description('../data/description')
        mock_runtime_checker.assert_called_once_with(self.task.xml_state)
        assert self.task.config_file == '../data/description/config.xml'
        assert isinstance(self.task.xml_data, kiwi.xml_parse.image)
        assert self.task.xml_state.profiles == ['vmxFlavour']

    def test_load_xml_description_buildservice(self):
        self.task.load_xml_description('../data/description.buildservice')
        assert (
            self.task.config_file
            == '../data/description.buildservice/appliance.kiwi'
        )

    def test_load_xml_description_raises(self):
        with raises(KiwiConfigFileNotFound):
            self.task.load_xml_description('foo')
        with raises(KiwiConfigFileNotFound):
            self.task.load_xml_description('path', 'custom_kiwi_file')

    def teardown(self):
        sys.argv = argv_kiwi_tests

    def teardown_method(self, cls):
        self.teardown()
