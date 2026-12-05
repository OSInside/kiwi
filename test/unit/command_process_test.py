import logging
from unittest.mock import patch, Mock, call
from pytest import raises, fixture
from builtins import bytes

from kiwi.command_process import CommandProcess, CommandIterator
from kiwi.logger_console import KiwiConsole
from kiwi.utils.install_progress import PackageManagerEventT

from kiwi.exceptions import KiwiCommandError


class TestCommandProcess:
    @fixture(autouse=True)
    def inject_fixtures(self, caplog):
        self._caplog = caplog

    def setup(self):
        # data read from stdout and stderr, an empty read is the EOF
        self.data_out = [bytes(b'data\n'), bytes(b'')]
        self.data_err = [bytes(b'error\n'), bytes(b'')]
        self.os_read = patch('kiwi.command_process.os.read').start()
        self.os_read.side_effect = self.read

    def setup_method(self, cls):
        self.setup()

    def teardown_method(self, cls):
        patch.stopall()

    def read(self, fd, size):
        return self.data_out.pop(0) if fd == 1 else self.data_err.pop(0)

    def _process(self, mock_command, returncode=0):
        process = CommandProcess(mock_command)
        process.command.command.output_available.return_value = True
        process.command.command.error_available.return_value = True
        process.command.command.output.fileno.return_value = 1
        process.command.command.error.fileno.return_value = 2
        process.command.command.process.returncode = returncode
        return process

    @patch('kiwi.command.Command')
    def test_returncode(self, mock_command):
        command = Mock()
        mock_command.return_value = command
        process = CommandProcess(command)
        assert process.returncode() == command.process.returncode

    @patch('kiwi.command.Command')
    def test_poll_show_progress(self, mock_command):
        process = self._process(mock_command)
        with self._caplog.at_level(logging.DEBUG):
            process.poll_show_progress(lambda line: None, [], True)
            assert 'system: data' in self._caplog.text
            assert 'system: error' in self._caplog.text

    @patch('kiwi.command_process.Progress')
    @patch('kiwi.command.Command')
    def test_poll_show_progress_no_events(self, mock_command, mock_Progress):
        progress = mock_Progress.return_value.__enter__.return_value
        task = progress.add_task.return_value
        process = self._process(mock_command)
        with self._caplog.at_level(logging.INFO):
            process.poll_show_progress(lambda line: None, ['install'], True)
        # the progress is written to the console of the log messages
        # and replaced by the summary when done
        assert mock_Progress.call_args.kwargs == {
            'console': KiwiConsole.stdout,
            'transient': True,
            'disable': not KiwiConsole.stdout.is_terminal,
        }
        progress.add_task.assert_called_once_with('Processing', total=1000)
        # without progress events the progress is complete at the end
        assert progress.update.call_args_list == [call(task, completed=1000)]
        assert 'installed' not in self._caplog.text
        # in plain mode, e.g with --debug, there is no progress display
        with patch.object(KiwiConsole, 'plain', True):
            process.poll_show_progress(lambda line: None, ['install'], True)
        assert mock_Progress.call_args.kwargs['disable'] is True

    @patch('kiwi.command_process.Progress')
    @patch('kiwi.command.Command')
    def test_poll_show_progress_events(self, mock_command, mock_Progress):
        progress = mock_Progress.return_value.__enter__.return_value
        task = progress.add_task.return_value
        process = self._process(mock_command)
        events = {
            'data': PackageManagerEventT(
                phase='install',
                description='Installing data',
                current=1,
                total=2,
                package='data',
            ),
            'error': PackageManagerEventT(
                phase='script',
                description='Running %post(data)',
                package='%post(data)',
            ),
        }
        with self._caplog.at_level(logging.INFO):
            process.poll_show_progress(events.get, ['install'], True)
        assert progress.update.call_args_list == [
            call(task, description='1/2 Installing data', completed=500),
            call(task, description='Running %post(data)', completed=500),
            call(task, completed=1000),
        ]
        assert '1 package installed, 1 script run' in self._caplog.text

    @patch('kiwi.command.Command')
    def test_poll_show_progress_raises(self, mock_command):
        process = self._process(mock_command, returncode=1)
        with raises(KiwiCommandError):
            process.poll_show_progress(lambda line: None, [])

    @patch('kiwi.command.Command')
    def test_poll(self, mock_command):
        process = self._process(mock_command, returncode=0)
        with self._caplog.at_level(logging.DEBUG):
            process.poll()
            assert 'system: data' in self._caplog.text

    @patch('kiwi.command.Command')
    def test_poll_raises(self, mock_command):
        process = self._process(mock_command, returncode=1)
        with raises(KiwiCommandError):
            process.poll()

    @patch('kiwi.command.Command')
    def test_poll_and_watch(self, mock_command):
        process = self._process(mock_command, returncode=1)
        with self._caplog.at_level(logging.DEBUG):
            result = process.poll_and_watch()
            assert '--------------out start-------------' in self._caplog.text
            assert 'data' in self._caplog.text
            assert '--------------out stop--------------' in self._caplog.text
            assert result.stderr == 'error\n'

    def test_command_iterator(self):
        iterator = CommandIterator(Mock())
        assert iterator.__iter__() == iterator

    def test_kill(self):
        iterator = CommandIterator(Mock())
        iterator.kill()
        iterator.command.process.kill.assert_called_once_with()

    def test_get_pid(self):
        iterator = CommandIterator(Mock())
        assert iterator.get_pid() == iterator.command.process.pid

    @patch('kiwi.command.Command')
    def test_poll_show_progress_split_method(self, mock_command):
        self.data_out = [bytes(b'one;two\n'), bytes(b'')]
        process = self._process(mock_command)
        lines = []

        def event(line):
            lines.append(line)

        with self._caplog.at_level(logging.DEBUG):
            process.poll_show_progress(
                event, [], True, split_method=lambda line: line.split(';')
            )
        assert lines == ['one', 'two', 'error']
        assert 'system: one\n' in self._caplog.text
        assert 'system: two\n' in self._caplog.text

    @patch('kiwi.command.Command')
    def test_command_iterator_records(self, mock_command):
        # records are provided once complete, before the end of the
        # line, a rest which ends in a character is kept until the
        # character is complete
        self.data_out = [
            bytes(b'a;b;c'),
            bytes('d;\u00e4'.encode()[:-1]),
            bytes('\u00e4'.encode()[-1:] + b';e\n;\n'),
            bytes(b''),
        ]
        self.data_err = [bytes(b'')]
        iterator = self._process(mock_command).command
        iterator.split_method = lambda output: output.split(';')
        records = []
        for line in iterator:
            if line.stdout_line:
                records.append(line.stdout_line)
        assert records == ['a', 'b', 'cd', '\u00e4', 'e']

    @patch('kiwi.command.Command')
    def test_command_iterator_lines(self, mock_command):
        # lines are read in chunks, which end anywhere in a line, the
        # lines of stdout and stderr keep the order they were read in
        # and the last line is read without a line break
        self.data_out = [
            bytes(b'out 1\nou'),
            bytes(b't 2\nout 3\n'),
            bytes(b'last'),
        ]
        self.data_err = [bytes(b'err 1\n'), bytes(b''), bytes(b'')]
        process = self._process(mock_command)
        iterator = process.command
        available = {'out': [True, True, False, True, True], 'err': [True]}
        iterator.command.output_available.side_effect = lambda: available[
            'out'
        ].pop(0)
        iterator.command.error_available.side_effect = lambda: (
            available['err'].pop(0) if available['err'] else True
        )
        self.data_out.append(bytes(b''))
        lines = [
            line.stdout_line or f'stderr: {line.stderr_line}'
            for line in iterator
            if line.stdout_line or line.stderr_line
        ]
        assert lines == ['out 1', 'stderr: err 1', 'out 2', 'out 3', 'last']
        assert iterator.get_error_output() == 'err 1\n'
        iterator.command.process.wait.assert_called_once_with()
        # the data is read from the file descriptors directly
        assert self.os_read.call_args_list[0] == call(1, 65536)

    @patch('kiwi.command.Command')
    def test_command_iterator_last_error_line(self, mock_command):
        self.data_err = [bytes(b'error'), bytes(b'')]
        iterator = self._process(mock_command).command
        assert [line.stderr_line for line in iterator if line.stderr_line] == [
            'error'
        ]
        assert iterator.get_error_output() == 'error'
