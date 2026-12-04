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
import os
import logging
from collections import namedtuple, deque
from kiwi.command import CommandCallT
from typing import Any, NamedTuple, List, Callable, Optional, Deque
from rich.progress import (
    BarColumn,
    Progress,
    SpinnerColumn,
    TaskProgressColumn,
    TextColumn,
)
from rich.table import Column

# project
from kiwi.utils.codec import Codec
from kiwi.logger_console import KiwiConsole, get_progress_indent
from kiwi.utils.install_progress import InstallProgress, PackageManagerEventT

from kiwi.exceptions import KiwiCommandError

log: Any = logging.getLogger('kiwi')

# maximum number of bytes read from the output of a command at once
READ_SIZE = 65536


class PollT(NamedTuple):
    stdout_line: str
    stderr_line: str


class CommandProcess:
    """
    **Implements processing of non blocking Command calls**

    Provides methods to iterate over non blocking instances of
    the Command class with and without progress information

    :param subprocess command: instance of subprocess
    :param string log_topic: topic string for logging
    """

    def __init__(
        self, command: CommandCallT, log_topic: str = 'system'
    ) -> None:
        self.command = CommandIterator(command)
        self.log_topic = log_topic

    def poll(self) -> None:
        """
        Iterate over process, raise on error and log output
        """
        for lineT in self.command:
            line = lineT.stdout_line
            if line:
                log.debug('%s: %s', self.log_topic, line)
        if self.command.get_error_code() != 0:
            raise KiwiCommandError(self.command.get_error_output())

    def poll_show_progress(
        self,
        event_method: Callable[[str], Optional[PackageManagerEventT]],
        progress_phases: List[str],
        with_stderr: bool = False,
        split_method: Optional[Callable[[str], List[str]]] = None,
    ) -> None:
        """
        Iterate over process and show progress in percent
        raise on error and log output

        The event method reads progress events from the process
        output, e.g the download and installation of a package or a
        running package script, see InstallProgress

        :param function event_method: method reading progress events
        :param list progress_phases: phases counted by the progress
        :param bool with_stderr: read the stderr output too
        :param function split_method:
            method splitting output into its records, for output
            which contains several records in one line, see
            CommandIterator
        """
        install_progress = InstallProgress(progress_phases)
        with Progress(
            TextColumn(
                get_progress_indent(*log.get_tree_position()), style='dim'
            ),
            SpinnerColumn(),
            TextColumn(
                '{task.description}',
                table_column=Column(
                    width=48, no_wrap=True, overflow='ellipsis'
                ),
            ),
            BarColumn(),
            TaskProgressColumn(),
            console=KiwiConsole.stdout,
            transient=True,
            # a progress display on a console which is not a terminal
            # is not updated, the summary is logged instead. In plain
            # mode, e.g with --debug, there is no progress display
            # as its spinner and bar use multibyte characters
            disable=(not KiwiConsole.stdout.is_terminal or KiwiConsole.plain),
        ) as progress:
            task = progress.add_task('Processing', total=InstallProgress.TOTAL)
            self.command.split_method = split_method
            for lineT in self.command:
                lines = [lineT.stdout_line]
                if with_stderr:
                    lines.append(lineT.stderr_line)
                for line in lines:
                    if not line:
                        continue
                    log.debug('%s: %s', self.log_topic, line)
                    event = event_method(line)
                    if event:
                        install_progress.update(event)
                        progress.update(
                            task,
                            description=install_progress.description
                            or 'Processing',
                            completed=install_progress.completed,
                        )
            # the process is done
            progress.update(task, completed=InstallProgress.TOTAL)
        summary = install_progress.summary()
        if summary:
            log.info(f'{summary}')
        if self.command.get_error_code() != 0:
            raise KiwiCommandError(self.command.get_error_output())

    def poll_and_watch(self) -> Any:
        """
        Iterate over process don't raise on error and log
        stdout and stderr
        """
        log.debug(self.log_topic)
        log.debug('--------------out start-------------')
        for lineT in self.command:
            line = lineT.stdout_line
            if line:
                log.debug(line)
        log.debug('--------------out stop--------------')

        error_code = self.command.get_error_code()
        error_output = self.command.get_error_output()
        result = namedtuple('result', ['stderr', 'returncode'])
        if error_output:
            log.debug('--------------err start-------------')
            for line in error_output.split(os.linesep):
                log.debug(line)
            log.debug('--------------err stop--------------')
        return result(stderr=error_output, returncode=error_code)

    def returncode(self) -> int:
        return self.command.get_error_code()


class CommandIterator:
    """
    **Implements an Iterator for Instances of Command**

    The output is provided line by line. With a split method, the
    output is provided record by record. A split method splits
    output into its records, for output which contains several
    records in one line, e.g the progress of each package. Records
    are provided once they are complete, without waiting for the end
    of the line. The last record of the output given to the split
    method is the unfinished rest of it, which is empty if the output
    ends with a complete record

    :param subprocess command: instance of subprocess
    :param function split_method: method splitting output into records
    """

    def __init__(
        self,
        command: CommandCallT,
        split_method: Optional[Callable[[str], List[str]]] = None,
    ) -> None:
        self.command = command
        self.split_method = split_method
        self.command_error_output = bytes(b'')
        self.command_output_line = bytes(b'')
        self.command_error_line = bytes(b'')
        self.output_eof_reached = False
        self.errors_eof_reached = False
        # lines of stdout and stderr in the order they were read
        self.lines: Deque[PollT] = deque()

    def __next__(self) -> PollT:
        """
        Next line of the process output

        Each item carries either a line of stdout or of stderr, in
        the order the output was read. If no complete line is
        available, an item with empty lines is returned

        :return: PollT(stdout_line, stderr_line)

        :rtype: PollT
        """
        if not self.lines:
            if self.output_eof_reached and self.errors_eof_reached:
                # all output is read, wait for the process to exit
                self.command.process.wait()
                raise StopIteration()
            self._read_available_output()
        if self.lines:
            return self.lines.popleft()
        return PollT(stdout_line='', stderr_line='')

    def _read_available_output(self) -> None:
        """
        Read the data available on stdout and stderr

        The data is read from the file descriptors directly, there
        is no data buffered on the python side which the select
        call of the availability check would not see. Otherwise
        such data stays unread until new data arrives on the same
        channel, and the lines of stdout and stderr get out of order
        """
        if not self.output_eof_reached and self.command.output_available():
            data = os.read(self.command.output.fileno(), READ_SIZE)
            if not data:
                self.output_eof_reached = True
                # last line without a line break
                if self.command_output_line:
                    self._add_line(self.command_output_line, is_error=False)
                    self.command_output_line = bytes(b'')
            else:
                self.command_output_line = self._add_lines(
                    self.command_output_line + data, is_error=False
                )
        if not self.errors_eof_reached and self.command.error_available():
            data = os.read(self.command.error.fileno(), READ_SIZE)
            if not data:
                self.errors_eof_reached = True
                # last line without a line break
                if self.command_error_line:
                    self._add_line(self.command_error_line, is_error=True)
                    self.command_error_line = bytes(b'')
            else:
                self.command_error_output += data
                self.command_error_line = self._add_lines(
                    self.command_error_line + data, is_error=True
                )

    def _add_lines(self, data: bytes, is_error: bool) -> bytes:
        """
        Add the complete lines of the given data

        :param bytes data: data read from stdout or stderr
        :param bool is_error: data is from stderr

        :return: rest of the data after the last line break

        :rtype: bytes
        """
        *lines, rest = data.split(b'\n')
        for line in lines:
            if self.split_method:
                for record in self.split_method(Codec.decode(line)):
                    if record:
                        self._add_record(record, is_error)
            else:
                self._add_line(line, is_error)
        if self.split_method and rest:
            try:
                # the rest might end in the middle of a character
                text = rest.decode()
            except UnicodeDecodeError:
                return rest
            *records, text = self.split_method(text)
            for record in records:
                if record:
                    self._add_record(record, is_error)
            rest = text.encode()
        return rest

    def _add_line(self, line: bytes, is_error: bool) -> None:
        self._add_record(Codec.decode(line), is_error)

    def _add_record(self, record: str, is_error: bool) -> None:
        if is_error:
            self.lines.append(PollT(stdout_line='', stderr_line=record))
        else:
            self.lines.append(PollT(stdout_line=record, stderr_line=''))

    def get_error_output(self) -> str:
        """
        Provide data which was sent to the stderr channel

        :return: stderr data

        :rtype: str
        """
        return Codec.decode(self.command_error_output)

    def get_error_code(self) -> int:
        """
        Provide return value from processed command

        :return: errorcode

        :rtype: int
        """
        return self.command.process.returncode

    def get_pid(self) -> int:
        """
        Provide process ID of command while running

        :return: pid

        :rtype: int
        """
        return self.command.process.pid

    def kill(self) -> None:
        """
        Send kill signal SIGTERM to command process
        """
        self.command.process.kill()

    def __iter__(self) -> 'CommandIterator':
        return self
