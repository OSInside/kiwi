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
import typer
import logging
import sys
import os
from importlib.metadata import entry_points, EntryPoint
from pathlib import Path
from typer.core import TyperGroup
from typing import Annotated, Any, Callable, Dict, Optional, List

if sys.version_info >= (3, 8):
    from typing import Literal  # pragma: no cover
else:  # pragma: no cover
    from typing_extensions import Literal  # pragma: no cover

# project
from kiwi.exceptions import (
    KiwiUnknownServiceName,
    KiwiCommandNotLoaded,
    KiwiLoadCommandUndefined,
    KiwiLoadPluginError,
)
from kiwi.version import __version__

# from kiwi.help import Help
from kiwi.defaults import Defaults

log = logging.getLogger('kiwi')


def mutually_exclusive(*names: str) -> Callable[..., Any]:
    """
    Create a typer option callback which rejects the combination
    of the option with any of the other options from the given
    group of mutually exclusive options

    Options provided on the command line are processed in the
    order they appear. Thus the callback of the later option sees
    the value of the former option in the context parameters

    :param str names: python parameter names of the options in the group

    :return: typer option callback

    :rtype: Callable
    """

    def callback(
        ctx: typer.Context, param: typer.CallbackParam, value: Any
    ) -> Any:
        if value:
            for option in ctx.command.params:
                if (
                    option.name != param.name
                    and option.name in names
                    and ctx.params.get(option.name)
                ):
                    raise typer.BadParameter(
                        f'mutually exclusive with {option.opts[0]}'
                    )
        return value

    return callback


class PassThroughGroup(TyperGroup):
    """
    **Command group for commands passing arguments to kiwi**

    Used by the system boxbuild and system stackbuild commands.
    Accepts the '--' separator as an alias for the kiwi
    subcommand, which keeps command lines written for the
    former kiwi-boxed-plugin and kiwi-stackbuild-plugin working
    """

    def parse_args(self, ctx: Any, args: List[str]) -> List[str]:
        # ctx is a click Context, click is vendored by newer typer
        # versions such that no common import location exists
        if '--' in args:
            separator = args.index('--')
            args = args[:separator] + ['kiwi'] + args[separator + 1 :]
        return super().parse_args(ctx, args)


class ManualPageGroup(TyperGroup):
    """
    **Command group for commands providing a manual page**

    Used by the system, result and image services. Accepts the
    positional argument 'help' after a command, e.g.
    "kiwi-ng system build help", which shows the manual page of
    that command. typer cannot express a trailing positional
    argument which replaces all options of a command, in
    particular not if the command has required options. Thus
    the request is recognized before the command line of the
    command gets parsed and the command itself is not invoked.
    The task of the command shows the manual page instead
    """

    def parse_args(self, ctx: Any, args: List[str]) -> List[str]:
        # ctx is a click Context, click is vendored by newer typer
        # versions such that no common import location exists
        if (
            len(args) == 2
            and args[1] == 'help'
            and self.get_command(ctx, args[0])
        ):
            Cli.request_manual_page(ctx.info_name, args[0])
            raise typer.Exit(0)
        return super().parse_args(ctx, args)


class Cli:
    """
    **Implements the main command line interface**

    An instance of the Cli class builds the entry point for the
    application and implements methods to load further command plugins
    which itself provides their own command line interface
    """

    global_args: Dict = {}
    subcommand_args: Dict = {}
    plugins: Dict[str, typer.Typer] = {}
    cli_ok = False

    # plugins which provided commands that are now part of kiwi
    obsolete_plugins = ['kiwi_boxed_plugin', 'kiwi_stackbuild_plugin']

    # system
    system = typer.Typer(
        cls=ManualPageGroup,
        help='system command for building images. The system space '
        'can also be extended by custom command plugins.',
    )

    # result
    result = typer.Typer(
        cls=ManualPageGroup,
        help='result command for listing image result information '
        'and create result bundles.',
    )

    # image
    image = typer.Typer(
        cls=ManualPageGroup,
        help='image command for retrieving image information '
        'prior building.',
    )

    # system boxbuild
    boxbuild = typer.Typer(
        cls=PassThroughGroup, add_completion=True, invoke_without_command=True
    )

    # system stackbuild
    stackbuild = typer.Typer(
        cls=PassThroughGroup, add_completion=True, invoke_without_command=True
    )

    system.add_typer(boxbuild, name='boxbuild')
    system.add_typer(stackbuild, name='stackbuild')

    cli = typer.Typer()
    cli.add_typer(system, name='system')
    cli.add_typer(result, name='result')
    cli.add_typer(image, name='image')

    def __init__(self) -> None:
        Cli.cli_ok = False
        exit_code = 1
        # load plugins...
        Cli.plugins.update(self.load_plugin_cli())
        # add plugin cli's if there are any loaded
        for system_subcommand in sorted(Cli.plugins.keys()):
            Cli.system.add_typer(
                Cli.plugins[system_subcommand],
                name=system_subcommand,
                context_settings={'obj': Cli},
            )
        try:
            Cli.cli()
        except SystemExit as e:
            # avoid standalone mode: typer always exits here once the
            # command line is parsed. Keep the status of a usage error
            # and of a clean exit without a command to run, such as
            # --help, --version or a manual page request
            if e.code:
                sys.exit(e.code)
            if not Cli.cli_ok:
                sys.exit(0)
        if not Cli.cli_ok:
            sys.exit(exit_code)

        self.command_args = self.get_command_args(raise_if_no_command=False)
        self.command_loaded = None

    def version(self, perform: bool) -> None:
        if perform:
            print(f'KIWI (next generation) version {__version__}')
            raise typer.Exit(0)

    @staticmethod
    def _as_path_name(path: Optional[Path]) -> Optional[str]:
        """
        Convert an optional Path option value into its string
        representation. Options annotated with a Path type are
        provided as PosixPath instance which cannot be used in
        a string context. An unset option stays unset

        :param Path path: option value or None

        :return: path name or None

        :rtype: str|None
        """
        return f'{path}' if path is not None else None

    @staticmethod
    def _as_path_names(paths: Optional[List[Path]]) -> List[str]:
        """
        Convert an optional list of Path option values into a
        list of their string representations

        :param list paths: list of option values or None

        :return: list of path names

        :rtype: list
        """
        return [f'{path}' for path in paths or []]

    @staticmethod
    @cli.callback()
    def main(
        config: Annotated[
            Optional[Path],
            typer.Option(
                help='use specified runtime configuration file. If '
                'not specified the runtime configuration is looked '
                'up at ~/.config/kiwi/config.yml or /etc/kiwi.yml'
            ),
        ] = None,
        debug: Annotated[
            bool,
            typer.Option(
                '--debug',
                help='print debug information, same as: --loglevel 10',
            ),
        ] = False,
        debug_run_scripts_in_screen: Annotated[
            bool,
            typer.Option(
                '--debug-run-scripts-in-screen',
                help='run scripts called by kiwi in a screen session',
            ),
        ] = False,
        kiwi_file: Annotated[
            Optional[str],
            typer.Option(
                help='<kiwifile> Basename of kiwi file which contains '
                'the main image configuration elements. If not specified '
                'kiwi searches for a file named config.xml or a file '
                'matching *.kiwi'
            ),
        ] = None,
        logfile: Annotated[
            Optional[Path],
            typer.Option(
                help='<filename> create a log file containing all log '
                'information including debug information even if this '
                'was not requested by the debug switch. The special '
                'call: "--logfile stdout" sends all information to '
                'standard out instead of writing to a file'
            ),
        ] = None,
        logsocket: Annotated[
            Optional[Path],
            typer.Option(
                help='<socketfile> send log data to the given Unix '
                'Domain socket in the same format as with --logfile'
            ),
        ] = None,
        loglevel: Annotated[
            Optional[int],
            typer.Option(
                help='<number> specify logging level as number. '
                'Details about the available log levels can be found at: '
                'https://docs.python.org/3/library/logging.html#logging-levels '
                'Setting a log level causes all message >= level to be '
                'displayed.'
            ),
        ] = None,
        profile: Annotated[
            Optional[List[str]],
            typer.Option(
                help='<name> Profile name, multiple profiles can be selected '
                'by passing this option multiple times'
            ),
        ] = [],
        setenv: Annotated[
            Optional[List[str]],
            typer.Option(
                help='<variable=value> export environment variable and its '
                'value into the caller environment. This option can be '
                'specified multiple times  '
            ),
        ] = [],
        shared_cache_dir: Annotated[
            Optional[Path],
            typer.Option(
                help='<directory> An alternative shared cache directory. '
                'The directory is shared via bind mount between the '
                'build host and image root system and contains '
                'information about package repositories and their '
                'cache and meta data.'
            ),
        ] = Path(os.sep + Defaults.get_shared_cache_location()),
        target_arch: Annotated[
            Optional[str],
            typer.Option(
                help='<name> set the image architecture. By default the host '
                'architecture is used as the image architecture. If the '
                'specified architecture name does not match the host '
                'architecture and is therefore requesting a cross '
                'architecture image build, it is important to understand '
                'that for this process to work a preparatory step to '
                'support the image architecture and binary format on the '
                'building host is required first.'
            ),
        ] = None,
        temp_dir: Annotated[
            Optional[Path],
            typer.Option(
                help='<directory> An alternative base temporary directory. '
                'The provided path is used as base directory to store '
                'temporary files and directories.'
            ),
        ] = Path(Defaults.get_temp_location()),
        type: Annotated[
            Optional[str],
            typer.Option(
                help='<build_type> Image build type. If not set the '
                'default XML specified build type will be used'
            ),
        ] = None,
        version: Annotated[
            Optional[bool],
            typer.Option(
                '--version', help='show program version', callback=version
            ),
        ] = None,
    ) -> None:
        """
        KIWI - Appliance Builder
        """
        # start from a clean state, get_command_args() merges the
        # subcommand arguments into the global arguments
        Cli.global_args = {}
        Cli.global_args['--config'] = Cli._as_path_name(config)
        Cli.global_args['--debug'] = debug
        Cli.global_args['--debug-run-scripts-in-screen'] = (
            debug_run_scripts_in_screen
        )
        Cli.global_args['--kiwi-file'] = kiwi_file
        Cli.global_args['--logfile'] = Cli._as_path_name(logfile)
        Cli.global_args['--loglevel'] = loglevel
        Cli.global_args['--logsocket'] = Cli._as_path_name(logsocket)
        Cli.global_args['--profile'] = profile
        Cli.global_args['--setenv'] = setenv
        Cli.global_args['--shared-cache-dir'] = Cli._as_path_name(
            shared_cache_dir
        )
        Cli.global_args['--target-arch'] = target_arch
        Cli.global_args['--temp-dir'] = Cli._as_path_name(temp_dir)
        Cli.global_args['--type'] = type
        Cli.global_args['command'] = None
        Cli.global_args['image'] = False
        Cli.global_args['result'] = False
        Cli.global_args['system'] = False

    @staticmethod
    def request_manual_page(service: str, command: str) -> None:
        """
        Select the given command for showing its manual page

        Called for e.g. "kiwi-ng system build help". The command
        is selected like on a regular call but only carries the
        help flag. The task of the command checks for this flag
        and shows the manual page instead of running the command

        :param str service: service name, e.g. system
        :param str command: command name, e.g. build
        """
        Cli.subcommand_args[command] = {'help': True}
        Cli.global_args[command] = True
        Cli.global_args['command'] = command
        Cli.global_args[service] = True
        Cli.cli_ok = True

    @staticmethod
    @image.command()
    def info(
        description: Annotated[
            Path,
            typer.Option(
                help='<directory> The description must be a directory '
                'containing a kiwi XML description and '
                'optional metadata files'
            ),
        ],
        resolve_package_list: Annotated[
            Optional[bool],
            typer.Option(
                '--resolve-package-list',
                help='solve package dependencies and return a '
                'list of all packages including their attributes '
                'e.g. size, shasum, etc...',
            ),
        ] = False,
        list_profiles: Annotated[
            Optional[bool],
            typer.Option(
                '--list-profiles',
                help='list profiles available for the selected/default type',
            ),
        ] = False,
        print_kiwi_env: Annotated[
            Optional[bool],
            typer.Option(
                '--print-kiwi-env',
                help='list profiles available for the selected/default type',
            ),
        ] = False,
        ignore_repos: Annotated[
            Optional[bool],
            typer.Option(
                '--ignore-repos',
                help='ignore all repos from the XML configuration',
            ),
        ] = False,
        add_repo: Annotated[
            Optional[List[str]],
            typer.Option(
                help='<source,type,alias,priority,imageinclude, '
                'package_gpgcheck,{signing_keys},components,distribution, '
                'repo_gpgcheck,repo_sourcetype> Add repository source, '
                'type, alias, priority, imageinclude(true|false), '
                'package_gpgcheck(true|false), list of signing_keys '
                'enclosed in curly brackets delimited by a colon, '
                'component list for debian based repos as string '
                'delimited by a space, main distribution name for '
                'debian based repos, repo_gpgcheck(true|false) and '
                'repo_sourcetype(metalink|baseurl|mirrorlist). The '
                'option can be specified multiple times'
            ),
        ] = [],
        add_repo_credentials: Annotated[
            Optional[List[str]],
            typer.Option(
                help='<user:pass_or_filename> '
                'For repo sources of the form: uri://user:pass@location, '
                'set the user and password connected to the set-repo '
                'specification. If the provided value describes a '
                'filename in the filesystem, the first line of that '
                'file is read and used as credentials information.'
                '--add-repo-credentials is connected with the first '
                '--add-repo specification and so on. The option can be '
                'specified multiple times'
            ),
        ] = [],
        print_xml: Annotated[
            Optional[bool],
            typer.Option('--print-xml', help='print image description in XML'),
        ] = False,
        print_yaml: Annotated[
            Optional[bool],
            typer.Option(
                '--print-yaml', help='print image description in YAML'
            ),
        ] = False,
        print_toml: Annotated[
            Optional[bool],
            typer.Option(
                '--print-toml', help='print image description in TOML'
            ),
        ] = False,
    ) -> None:
        """
        Provide information about the specified image description
        """
        Cli.subcommand_args['info'] = {
            '--description': Cli._as_path_name(description),
            '--resolve-package-list': resolve_package_list,
            '--list-profiles': list_profiles,
            '--print-kiwi-env': print_kiwi_env,
            '--ignore-repos': ignore_repos,
            '--add-repo': add_repo,
            '--add-repo-credentials': add_repo_credentials,
            '--print-xml': print_xml,
            '--print-yaml': print_yaml,
            '--print-toml': print_toml,
            'help': False,
        }
        Cli.global_args['info'] = True
        Cli.global_args['command'] = 'info'
        Cli.global_args['image'] = True
        Cli.cli_ok = True

    @staticmethod
    @image.command()
    def resize(
        target_dir: Annotated[
            Path,
            typer.Option(
                help='<directory> The target directory '
                'to expect image build results'
            ),
        ],
        size: Annotated[
            str,
            typer.Option(
                help='<size-unit> New size of the image. The value is either '
                'a size in bytes or can be specified with m=MB '
                'or g=GB. Example: 20g'
            ),
        ],
        root: Annotated[
            Optional[Path],
            typer.Option(
                help='<directory> The path to the root directory, if not '
                'specified kiwi searches the root directory '
                'in build/image-root below the specified target '
                'directory'
            ),
        ] = None,
    ) -> None:
        """
        For disk based images, allow to resize the image to a new
        disk geometry. The additional space is free and not in use
        by the image. In order to make use of the additional free
        space a repartition process is required like it is provided
        by kiwi's oem boot code. Therefore the resize operation is
        useful for oem image builds most of the time
        """
        Cli.subcommand_args['resize'] = {
            '--target-dir': Cli._as_path_name(target_dir),
            '--size': size,
            '--root': Cli._as_path_name(root),
            'help': False,
        }
        Cli.global_args['resize'] = True
        Cli.global_args['command'] = 'resize'
        Cli.global_args['image'] = True
        Cli.cli_ok = True

    @staticmethod
    @result.command()
    def list(
        target_dir: Annotated[
            Path,
            typer.Option(
                help='the target directory to expect image build results'
            ),
        ],
    ) -> None:
        """
        List result information from a previously built image
        """
        Cli.subcommand_args['list'] = {
            '--target-dir': Cli._as_path_name(target_dir),
            'help': False,
        }
        Cli.global_args['list'] = True
        Cli.global_args['command'] = 'list'
        Cli.global_args['result'] = True
        Cli.cli_ok = True

    @staticmethod
    @result.command()
    def bundle(
        target_dir: Annotated[
            Path,
            typer.Option(
                help='<directory> The target directory to '
                'expect image build results'
            ),
        ],
        id: Annotated[
            str,
            typer.Option(
                help='<bundle_id> The bundle id. A free form text '
                'appended to the version information of the result '
                'image filename'
            ),
        ],
        bundle_dir: Annotated[
            str,
            typer.Option(
                help='<directory> Directory to store the bundle results'
            ),
        ],
        bundle_format: Annotated[
            Optional[str],
            typer.Option(
                help='<format> The bundle format to create the bundle. '
                'If provided this setting will overwrite an eventually '
                'provided bundle_format attribute from the main '
                'image description'
            ),
        ] = None,
        zsync_source: Annotated[
            Optional[str],
            typer.Option(
                help='<download_location> Specify the download '
                'location from which the bundle file(s) can be '
                'fetched from. The information is effective if zsync '
                'is used to sync the bundle. The zsync control file '
                'is only created for those bundle files which are '
                'marked for compression because in a kiwi build '
                'only those are meaningful for a partial binary '
                'file download. It is expected that all files from a '
                'bundle are placed to the same download location'
            ),
        ] = None,
        package_as_rpm: Annotated[
            Optional[bool],
            typer.Option(
                '--package-as-rpm',
                help='Take all result files and create an rpm package out of it',
            ),
        ] = False,
        no_compress: Annotated[
            Optional[bool],
            typer.Option(
                '--no-compress', help='Do not compress the result image file(s)'
            ),
        ] = False,
    ) -> None:
        """
        Create result bundle from the image build results in the
        specified target directory. Each result image will contain
        the specified bundle identifier as part of its filename.
        Uncompressed image files will also become xz compressed
        and a sha sum will be created from every result image.
        """
        Cli.subcommand_args['bundle'] = {
            '--target-dir': Cli._as_path_name(target_dir),
            '--id': id,
            '--bundle-dir': bundle_dir,
            '--bundle-format': bundle_format,
            '--zsync-source': zsync_source,
            '--package-as-rpm': package_as_rpm,
            '--no-compress': no_compress,
            'help': False,
        }
        Cli.global_args['bundle'] = True
        Cli.global_args['command'] = 'bundle'
        Cli.global_args['result'] = True
        Cli.cli_ok = True

    @staticmethod
    @system.command()
    def build(
        description: Annotated[
            Path,
            typer.Option(
                help='<directory> The description must be a '
                'directory containing a kiwi XML description '
                'and optional metadata files'
            ),
        ],
        target_dir: Annotated[
            Path,
            typer.Option(
                help='<directory> The target directory to '
                'store the system image file(s)'
            ),
        ],
        allow_existing_root: Annotated[
            Optional[bool],
            typer.Option(
                '--allow-existing-root',
                help='Allow to use an existing root directory '
                'from an earlier build attempt. Use with caution '
                'this could cause an inconsistent root tree if the '
                'existing contents does not fit to the former '
                'image type setup',
            ),
        ] = False,
        clear_cache: Annotated[
            Optional[bool],
            typer.Option(
                '--clear-cache',
                help='Delete repository cache for each of the '
                'used repositories before installing any package',
            ),
        ] = False,
        ignore_repos: Annotated[
            Optional[bool],
            typer.Option(
                '--ignore-repos',
                help='Ignore all repos from the XML configuration',
            ),
        ] = False,
        ignore_repos_used_for_build: Annotated[
            Optional[bool],
            typer.Option(
                '--ignore-repos-used-for-build',
                help='Ignore all repos from the XML configuration '
                'except the ones marked as imageonly',
            ),
        ] = False,
        set_repo: Annotated[
            Optional[str],
            typer.Option(
                help='<source,type,alias,priority,imageinclude, '
                'package_gpgcheck,{signing_keys},components,distribution, '
                'repo_gpgcheck,repo_sourcetype> Overwrite the first XML '
                'listed repository source, type, alias, priority, '
                'imageinclude(true|false), package_gpgcheck(true|false), '
                'list of signing_keys enclosed in curly brackets delimited '
                'by a colon, component list for debian based repos as string '
                'delimited by a space, main distribution name for '
                'debian based repos, repo_gpgcheck(true|false) and '
                'repo_sourcetype(metalink|baseurl|mirrorlist)'
            ),
        ] = None,
        set_repo_credentials: Annotated[
            Optional[str],
            typer.Option(
                help='<user:pass_or_filename> '
                'For repo sources of the form: uri://user:pass@location, '
                'set the user and password connected to the set-repo '
                'specification. If the provided value describes a '
                'filename in the filesystem, the first line of that '
                'file is read and used as credentials information.'
            ),
        ] = None,
        add_repo: Annotated[
            Optional[List[str]],
            typer.Option(
                help='Same as --set-repo, but it adds the repo to the '
                'current list of repositories. The option can be specified '
                'multiple times'
            ),
        ] = [],
        add_repo_credentials: Annotated[
            Optional[List[str]],
            typer.Option(
                help='Same as --set-repo-credentials, but The first '
                '--add-repo-credentials is connected with the first '
                '--add-repo specification and so on. The option can be '
                'specified multiple times'
            ),
        ] = [],
        add_package: Annotated[
            Optional[List[str]],
            typer.Option(
                help='<name> Install the given package name '
                'The option can be specified multiple times'
            ),
        ] = [],
        add_bootstrap_package: Annotated[
            Optional[List[str]],
            typer.Option(
                help='<name> Install the given package name as '
                'part of the early bootstrap process. The option '
                'can be specified multiple times'
            ),
        ] = [],
        delete_package: Annotated[
            Optional[List[str]],
            typer.Option(
                help='<name> Delete the given package name '
                'The option can be specified multiple times'
            ),
        ] = [],
        set_container_derived_from: Annotated[
            Optional[str],
            typer.Option(
                help='<uri> Overwrite the source location of the '
                'base container for the selected image type. '
                'The setting is only effective if the configured '
                'image type is setup with an initial derived_from reference'
            ),
        ] = None,
        set_container_tag: Annotated[
            Optional[str],
            typer.Option(
                help='<name> Overwrite the container tag in the '
                'container configuration. The setting is only '
                'effective if the container configuraiton provides '
                'an initial tag value'
            ),
        ] = None,
        add_container_label: Annotated[
            Optional[List[str]],
            typer.Option(
                help='<name=value> Add a container label in the '
                'container configuration metadata. The label with '
                'the provided key-value pair will be overwritten '
                'in case it was already defined in the XML description. '
                'The option can be specified multiple times'
            ),
        ] = [],
        set_type_attr: Annotated[
            Optional[List[str]],
            typer.Option(
                help='<attribute=value> Overwrite/set the attribute '
                'with the provided value in the selected build type '
                'section. The option can be specified multiple times'
            ),
        ] = [],
        set_release_version: Annotated[
            Optional[str],
            typer.Option(
                help='<version> Overwrite/set the release-version '
                'element in the selected build type preferences section'
            ),
        ] = None,
        signing_key: Annotated[
            Optional[List[Path]],
            typer.Option(
                help='<key-file> Includes the given key-file as a trusted '
                'key for package manager validations. The option can be '
                'specified multiple times'
            ),
        ] = [],
        ca_cert: Annotated[
            Optional[List[Path]],
            typer.Option(
                help='include additional CA certificate to import immediately '
                'after bootstrap and make available during the build process.'
            ),
        ] = [],
        ca_target_distribution: Annotated[
            Optional[Literal['suse', 'redhat', 'debian', 'archlinux']],
            typer.Option(
                help='Specify target distribution for the import of '
                'certificates via the --ca-cert options(s) and/or the '
                'provided <certificates> from the image description. '
                'The selected distribution is used in KIWI to map the '
                'distribution specific CA storage path and update tool '
                'for the import process.'
            ),
        ] = None,
    ) -> None:
        """
        Build a system image from the specified description. The
        build command combines the prepare and create commands.
        """
        Cli.subcommand_args['build'] = {
            '--description': Cli._as_path_name(description),
            '--target-dir': Cli._as_path_name(target_dir),
            '--allow-existing-root': allow_existing_root,
            '--clear-cache': clear_cache,
            '--ignore-repos': ignore_repos,
            '--ignore-repos-used-for-build': ignore_repos_used_for_build,
            '--set-repo': set_repo,
            '--set-repo-credentials': set_repo_credentials,
            '--add-repo': add_repo,
            '--add-repo-credentials': add_repo_credentials,
            '--add-package': add_package,
            '--add-bootstrap-package': add_bootstrap_package,
            '--delete-package': delete_package,
            '--set-container-derived-from': set_container_derived_from,
            '--set-container-tag': set_container_tag,
            '--add-container-label': add_container_label,
            '--set-type-attr': set_type_attr,
            '--set-release-version': set_release_version,
            '--signing-key': Cli._as_path_names(signing_key),
            '--ca-cert': Cli._as_path_names(ca_cert),
            '--ca-target-distribution': ca_target_distribution,
            'help': False,
        }
        Cli.global_args['build'] = True
        Cli.global_args['command'] = 'build'
        Cli.global_args['system'] = True
        Cli.cli_ok = True

    @staticmethod
    @system.command()
    def prepare(
        description: Annotated[
            Path,
            typer.Option(
                help='<directory> The description must be a '
                'directory containing a kiwi XML description '
                'and optional metadata files'
            ),
        ],
        root: Annotated[
            Path,
            typer.Option(
                help='<directory> The path to the new root '
                'directory of the system '
            ),
        ],
        allow_existing_root: Annotated[
            Optional[bool],
            typer.Option(
                '--allow-existing-root',
                help='Allow to use an existing root directory '
                'from an earlier build attempt. Use with caution '
                'this could cause an inconsistent root tree if the '
                'existing contents does not fit to the former '
                'image type setup',
            ),
        ] = False,
        clear_cache: Annotated[
            Optional[bool],
            typer.Option(
                '--clear-cache',
                help='Delete repository cache for each of the '
                'used repositories before installing any package',
            ),
        ] = False,
        ignore_repos: Annotated[
            Optional[bool],
            typer.Option(
                '--ignore-repos',
                help='Ignore all repos from the XML configuration',
            ),
        ] = False,
        ignore_repos_used_for_build: Annotated[
            Optional[bool],
            typer.Option(
                '--ignore-repos-used-for-build',
                help='Ignore all repos from the XML configuration '
                'except the ones marked as imageonly',
            ),
        ] = False,
        set_repo: Annotated[
            Optional[str],
            typer.Option(
                help='<source,type,alias,priority,imageinclude, '
                'package_gpgcheck,{signing_keys},components,distribution, '
                'repo_gpgcheck,repo_sourcetype> Overwrite the first XML '
                'listed repository source, type, alias, priority, '
                'imageinclude(true|false), package_gpgcheck(true|false), '
                'list of signing_keys enclosed in curly brackets delimited '
                'by a colon, component list for debian based repos as string '
                'delimited by a space, main distribution name for '
                'debian based repos, repo_gpgcheck(true|false) and '
                'repo_sourcetype(metalink|baseurl|mirrorlist)'
            ),
        ] = None,
        set_repo_credentials: Annotated[
            Optional[str],
            typer.Option(
                help='<user:pass_or_filename> '
                'For repo sources of the form: uri://user:pass@location, '
                'set the user and password connected to the set-repo '
                'specification. If the provided value describes a '
                'filename in the filesystem, the first line of that '
                'file is read and used as credentials information.'
            ),
        ] = None,
        add_repo: Annotated[
            Optional[List[str]],
            typer.Option(
                help='Same as --set-repo, but it adds the repo to the '
                'current list of repositories. The option can be specified '
                'multiple times'
            ),
        ] = [],
        add_repo_credentials: Annotated[
            Optional[List[str]],
            typer.Option(
                help='Same as --set-repo-credentials, but The first '
                '--add-repo-credentials is connected with the first '
                '--add-repo specification and so on. The option can be '
                'specified multiple times'
            ),
        ] = [],
        add_package: Annotated[
            Optional[List[str]],
            typer.Option(
                help='<name> Install the given package name '
                'The option can be specified multiple times'
            ),
        ] = [],
        add_bootstrap_package: Annotated[
            Optional[List[str]],
            typer.Option(
                help='<name> Install the given package name as '
                'part of the early bootstrap process. The option '
                'can be specified multiple times'
            ),
        ] = [],
        delete_package: Annotated[
            Optional[List[str]],
            typer.Option(
                help='<name> Delete the given package name '
                'The option can be specified multiple times'
            ),
        ] = [],
        set_container_derived_from: Annotated[
            Optional[str],
            typer.Option(
                help='<uri> Overwrite the source location of the '
                'base container for the selected image type. '
                'The setting is only effective if the configured '
                'image type is setup with an initial derived_from reference'
            ),
        ] = None,
        set_container_tag: Annotated[
            Optional[str],
            typer.Option(
                help='<name> Overwrite the container tag in the '
                'container configuration. The setting is only '
                'effective if the container configuraiton provides '
                'an initial tag value'
            ),
        ] = None,
        add_container_label: Annotated[
            Optional[List[str]],
            typer.Option(
                help='<name=value> Add a container label in the '
                'container configuration metadata. The label with '
                'the provided key-value pair will be overwritten '
                'in case it was already defined in the XML description. '
                'The option can be specified multiple times'
            ),
        ] = [],
        set_type_attr: Annotated[
            Optional[List[str]],
            typer.Option(
                help='<attribute=value> Overwrite/set the attribute '
                'with the provided value in the selected build type '
                'section. The option can be specified multiple times'
            ),
        ] = [],
        set_release_version: Annotated[
            Optional[str],
            typer.Option(
                help='<version> Overwrite/set the release-version '
                'element in the selected build type preferences section'
            ),
        ] = None,
        signing_key: Annotated[
            Optional[List[Path]],
            typer.Option(
                help='<key-file> Includes the given key-file as a trusted '
                'key for package manager validations. The option can be '
                'specified multiple times'
            ),
        ] = [],
        ca_cert: Annotated[
            Optional[List[Path]],
            typer.Option(
                help='include additional CA certificate to import immediately '
                'after bootstrap and make available during the build process.'
            ),
        ] = [],
        ca_target_distribution: Annotated[
            Optional[Literal['suse', 'redhat', 'debian', 'archlinux']],
            typer.Option(
                help='Specify target distribution for the import of '
                'certificates via the --ca-cert options(s) and/or the '
                'provided <certificates> from the image description. '
                'The selected distribution is used in KIWI to map the '
                'distribution specific CA storage path and update tool '
                'for the import process.'
            ),
        ] = None,
    ) -> None:
        """
        Prepare and install a new system root tree for chroot access.
        """
        Cli.subcommand_args['prepare'] = {
            '--description': Cli._as_path_name(description),
            '--root': Cli._as_path_name(root),
            '--allow-existing-root': allow_existing_root,
            '--clear-cache': clear_cache,
            '--ignore-repos': ignore_repos,
            '--ignore-repos-used-for-build': ignore_repos_used_for_build,
            '--set-repo': set_repo,
            '--set-repo-credentials': set_repo_credentials,
            '--add-repo': add_repo,
            '--add-repo-credentials': add_repo_credentials,
            '--add-package': add_package,
            '--add-bootstrap-package': add_bootstrap_package,
            '--delete-package': delete_package,
            '--set-container-derived-from': set_container_derived_from,
            '--set-container-tag': set_container_tag,
            '--add-container-label': add_container_label,
            '--set-type-attr': set_type_attr,
            '--set-release-version': set_release_version,
            '--signing-key': Cli._as_path_names(signing_key),
            '--ca-cert': Cli._as_path_names(ca_cert),
            '--ca-target-distribution': ca_target_distribution,
            'help': False,
        }
        Cli.global_args['prepare'] = True
        Cli.global_args['command'] = 'prepare'
        Cli.global_args['system'] = True
        Cli.cli_ok = True

    @staticmethod
    @system.command()
    def update(
        root: Annotated[
            Path,
            typer.Option(help='<directory> The path to the root directory'),
        ],
        add_package: Annotated[
            Optional[List[str]],
            typer.Option(
                help='<name> Install the given package name '
                'The option can be specified multiple times'
            ),
        ] = [],
        delete_package: Annotated[
            Optional[List[str]],
            typer.Option(
                help='<name> Delete the given package name '
                'The option can be specified multiple times'
            ),
        ] = [],
    ) -> None:
        """
        Update root system with latest repository updates
        and optionally allow to add or delete packages.
        """
        Cli.subcommand_args['update'] = {
            '--root': Cli._as_path_name(root),
            '--add-package': add_package,
            '--delete-package': delete_package,
            'help': False,
        }
        Cli.global_args['update'] = True
        Cli.global_args['command'] = 'update'
        Cli.global_args['system'] = True
        Cli.cli_ok = True

    @staticmethod
    @system.command()
    def create(
        root: Annotated[
            Path,
            typer.Option(help='<directory> The path to the root directory'),
        ],
        target_dir: Annotated[
            Path,
            typer.Option(
                help='<directory> The target directory to '
                'store the system image file(s)'
            ),
        ],
        signing_key: Annotated[
            Optional[List[Path]],
            typer.Option(
                help='<key-file> Includes the given key-file as a trusted '
                'key for package manager validations. The option can be '
                'specified multiple times'
            ),
        ] = [],
    ) -> None:
        """
        Create an image from the specified root directory.
        """
        Cli.subcommand_args['create'] = {
            '--root': Cli._as_path_name(root),
            '--target-dir': Cli._as_path_name(target_dir),
            '--signing-key': Cli._as_path_names(signing_key),
            'help': False,
        }
        Cli.global_args['create'] = True
        Cli.global_args['command'] = 'create'
        Cli.global_args['system'] = True
        Cli.cli_ok = True

    @staticmethod
    @boxbuild.callback(
        help='build a system image in a self contained VM or container',
        subcommand_metavar='kiwi [OPTIONS]',
    )
    def boxbuild_options(
        box: Annotated[
            Optional[str],
            typer.Option(
                help='<name> Name of the box to use for the build process. '
                'With --fetch the name of the box to fetch. With --import '
                'the name of the box to import.',
            ),
        ] = None,
        import_dir: Annotated[
            Optional[Path],
            typer.Option(
                '--import',
                help='<path> Import the box given by --box from the '
                'results of the kiwi image build of the box in path. '
                'The results must contain the system image as .qcow2 '
                'file and the kernel/initrd tarball as .tar* file, or '
                'with --container the container archive as .docker.tar* '
                'or .oci.tar* file. The box files of the other box type '
                'are imported if present. The box configuration is '
                'written to the file given by --box-config, along with '
                'the --box-memory, --box-smp-cpus, --box-console and '
                'architecture options. By default the box uses 4G of '
                'memory, 1 CPU and the hvc0 console. The box is fetched '
                'like with --fetch afterwards, with --container the '
                'container archive is loaded by podman.',
            ),
        ] = None,
        fetch: Annotated[
            Optional[bool],
            typer.Option(
                '--fetch',
                help='Fetch the box given by --box into the local box '
                'cache without building. The box is downloaded, or '
                'updated if a new version is available, and verified. '
                'The box architecture options are taken into account. '
                'With --container the box container is pulled by podman '
                'instead.',
            ),
        ] = False,
        list_boxes: Annotated[
            Optional[bool],
            typer.Option('--list-boxes', help='show available build boxes.'),
        ] = False,
        box_config: Annotated[
            Optional[Path],
            typer.Option(
                help='<file> Boxes configuration file to use instead '
                'of the one provided by kiwi. With --import the boxes '
                'configuration file to write.'
            ),
        ] = None,
        box_memory: Annotated[
            Optional[str],
            typer.Option(
                help='<vmgb> Number of GBs to reserve as main memory '
                'for the virtual machine. By default 8GB will be used.'
            ),
        ] = None,
        box_console: Annotated[
            Optional[str],
            typer.Option(
                help='<ttyname> Name of console in the kernel settings '
                'for the virtual machine. By default set to hvc0.'
            ),
        ] = None,
        box_smp_cpus: Annotated[
            Optional[int],
            typer.Option(
                help='<number> Number of CPUs to use in the SMP setup. '
                'By default the number of processors from the box '
                'configuration will be used.'
            ),
        ] = None,
        box_debug: Annotated[
            Optional[bool],
            typer.Option(
                '--box-debug',
                help='In debug mode the started virtual machine will be kept open.',
            ),
        ] = False,
        container: Annotated[
            Optional[bool],
            typer.Option(
                '--container',
                help='Build in container instead of a VM. Options related to '
                'building in a VM will have no effect. The container runs '
                'for the host architecture, selecting a box architecture '
                'is not supported in container mode.',
            ),
        ] = False,
        kiwi_version: Annotated[
            Optional[str],
            typer.Option(
                callback=mutually_exclusive('kiwi_version', 'kiwi_git'),
                help='<version> Specify a KIWI version to use for '
                'the build. The referenced KIWI will be fetched from '
                'pip and replaces the box installed KIWI version. '
                'Note: If --no-snapshot is used in combination '
                'with this option, the change of the KIWI version will '
                'be permanently stored in the used box. '
                'This option is mutually exclusive with --kiwi-git.',
            ),
        ] = None,
        kiwi_git: Annotated[
            Optional[str],
            typer.Option(
                callback=mutually_exclusive('kiwi_version', 'kiwi_git'),
                help='<git_link> Specify a KIWI git link to use for '
                'the build, e.g. '
                'https://github.com/OSInside/kiwi/tree/BRANCH_NAME. '
                'The referenced KIWI source will be cloned, built and '
                'installed in the box and replaces the box installed '
                'KIWI version. If no /tree/BRANCH_NAME is part of the '
                'link, the default branch of the repository is used. '
                'Note: If --no-snapshot is used in combination '
                'with this option, the change of the KIWI version will '
                'be permanently stored in the used box. '
                'This option is mutually exclusive with --kiwi-version.',
            ),
        ] = None,
        shared_path: Annotated[
            Optional[Path],
            typer.Option(
                help='<path> Optional host path to share with the box. '
                'The same path as it is present on the host will also '
                'be available inside of the box during build time.'
            ),
        ] = None,
        box_setenv: Annotated[
            Optional[List[str]],
            typer.Option(
                '--box-setenv',
                help='<variable=value> Export the environment variable '
                'with the given value in the environment of kiwi called '
                'in the box. This option can be specified multiple times. '
                'For example --box-setenv SOURCE_DATE_EPOCH=0 for '
                'reproducible builds. The variable name can contain '
                'letters, digits and underscores, the value letters, '
                'digits and the characters _.,:/@+%=-',
            ),
        ] = [],
        no_update_check: Annotated[
            Optional[bool],
            typer.Option(
                '--no-update-check',
                help='Skip check for available box update. The option '
                'has no effect if the selected box does not yet exist '
                'on the host.',
            ),
        ] = False,
        no_snapshot: Annotated[
            Optional[bool],
            typer.Option(
                '--no-snapshot',
                help='Run box with snapshot mode switched off. This '
                'causes the box disk file to be modified by the build '
                'process and allows to keep a persistent package cache '
                'as part of the box. The option can be used to increase '
                'the build performance due to data stored in the box '
                'which does not have to be reloaded from the network. '
                'On the contrary this option invalidates the immutable '
                'box attribute and should be used with care. On update '
                'of the box all data stored will be wiped. To prevent '
                'this combine the option with the --no-update-check option.',
            ),
        ] = False,
        no_accel: Annotated[
            Optional[bool],
            typer.Option(
                '--no-accel',
                help='Run box without hardware acceleration. By default '
                'KVM acceleration is activated',
            ),
        ] = False,
        qemu_9p_sharing: Annotated[
            Optional[bool],
            typer.Option(
                '--9p-sharing',
                help='Select 9p backend to use for sharing data '
                'between the host and the box.',
            ),
        ] = False,
        virtiofs_sharing: Annotated[
            Optional[bool],
            typer.Option(
                '--virtiofs-sharing',
                help='Select virtiofsd backend to use for sharing data '
                'between the host and the box.',
            ),
        ] = False,
        sshfs_sharing: Annotated[
            Optional[bool],
            typer.Option(
                '--sshfs-sharing',
                help='Select sshfs backend to use for sharing data '
                'between the host and the box.',
            ),
        ] = False,
        ssh_key: Annotated[
            Optional[str],
            typer.Option(
                help='<name> Name of ssh key to authorize for '
                'connection. By default id_rsa is used.'
            ),
        ] = 'id_rsa',
        ssh_port: Annotated[
            Optional[int],
            typer.Option(
                help='<port> Port number to use to forward the '
                'guest SSH port to the host By default 10022 is used.'
            ),
        ] = 10022,
        x86_64: Annotated[
            Optional[bool],
            typer.Option(
                '--x86_64',
                help='Select box for the x86_64 architecture. If no '
                'architecture is selected the host architecture is '
                'used for selecting the box. The selected box '
                'architecture also specifies the target architecture '
                'for the image build with that box.',
            ),
        ] = False,
        aarch64: Annotated[
            Optional[bool],
            typer.Option(
                '--aarch64',
                help='Select box for the aarch64 architecture. If no '
                'architecture is selected the host architecture is '
                'used for selecting the box. The selected box '
                'architecture also specifies the target architecture '
                'for the image build with that box.',
            ),
        ] = False,
        s390x: Annotated[
            Optional[bool],
            typer.Option(
                '--s390x',
                help='Select box for the s390x architecture. If no '
                'architecture is selected the host architecture is '
                'used for selecting the box. The selected box '
                'architecture also specifies the target architecture '
                'for the image build with that box.',
            ),
        ] = False,
        ppc64le: Annotated[
            Optional[bool],
            typer.Option(
                '--ppc64le',
                help='Select box for the ppc64le architecture. If no '
                'architecture is selected the host architecture is '
                'used for selecting the box. The selected box '
                'architecture also specifies the target architecture '
                'for the image build with that box.',
            ),
        ] = False,
        machine: Annotated[
            Optional[str],
            typer.Option(
                help='<qemu_machine> Machine name used '
                'by QEMU. By default no specific value is used here '
                'and qemu selects its default machine type. For cross '
                'arch builds or for system architectures for which '
                'QEMU defines no default like for Arm, it is required '
                'to specify a machine name. If you do not care about '
                'reproducing the idiosyncrasies of a particular bit '
                'of hardware, the best option is to use the virt '
                'machine type.'
            ),
        ] = None,
        cpu: Annotated[
            Optional[str],
            typer.Option(
                help='<qemu_cpu> CPU type used by QEMU. By default '
                'the host CPU type is used which is only a good '
                'selection if the host and the selected box are from '
                'the same architecture. On cross arch builds it is '
                'required to specify the CPU emulation the box should use'
            ),
        ] = None,
    ) -> None:
        Cli.subcommand_args['boxbuild'] = {
            '--box': box,
            '--fetch': fetch,
            '--import': Cli._as_path_name(import_dir),
            '--list-boxes': list_boxes,
            '--box-config': Cli._as_path_name(box_config),
            '--box-memory': box_memory,
            '--box-console': box_console,
            '--box-smp-cpus': (
                f'{box_smp_cpus}' if box_smp_cpus is not None else None
            ),
            '--box-debug': box_debug,
            '--container': container,
            '--kiwi-version': kiwi_version,
            '--kiwi-git': kiwi_git,
            '--shared-path': Cli._as_path_name(shared_path),
            '--box-setenv': box_setenv,
            '--no-update-check': no_update_check,
            '--no-snapshot': no_snapshot,
            '--no-accel': no_accel,
            '--9p-sharing': qemu_9p_sharing,
            '--virtiofs-sharing': virtiofs_sharing,
            '--sshfs-sharing': sshfs_sharing,
            '--ssh-key': ssh_key,
            '--ssh-port': f'{ssh_port}',
            '--x86_64': x86_64,
            '--aarch64': aarch64,
            '--s390x': s390x,
            '--ppc64le': ppc64le,
            '--machine': machine,
            '--cpu': cpu,
            'system_build': [],
            'help': False,
        }
        Cli.global_args['boxbuild'] = True
        Cli.global_args['command'] = 'boxbuild'
        Cli.global_args['system'] = True
        Cli.cli_ok = True

    @staticmethod
    @boxbuild.command(
        name='kiwi',
        context_settings={
            'allow_extra_args': True,
            'ignore_unknown_options': True,
        },
    )
    def boxbuild_kiwi(ctx: typer.Context) -> None:
        """
        List of command parameters as supported by the kiwi-ng
        build command. The information given here is passed
        along to the kiwi-ng system build command running in
        the virtual machine or container.
        """
        Cli.subcommand_args['boxbuild']['system_build'] = ctx.args

    @staticmethod
    @stackbuild.callback(
        help='build an image based on a given stash container root.\n\n'
        'If no --description is provided, stackbuild rebuilds the '
        'image from '
        'the stash container and passes the kiwi subcommand arguments '
        'to the kiwi-ng system create command. If a --description is '
        'provided, this description takes over precedence and a new '
        'image from this description based on the given stash container '
        'root will be built. In this case the kiwi subcommand arguments '
        'are passed to the kiwi-ng system build command.',
        subcommand_metavar='kiwi [OPTIONS]',
    )
    def stackbuild_options(
        stash: Annotated[
            List[str],
            typer.Option(
                help='<name> Name of the stash container. See system stash '
                '--list for available stashes. Multiple --stash options will '
                'be stacked together in the given order'
            ),
        ],
        target_dir: Annotated[
            Path,
            typer.Option(
                help='<directory> The target directory to store the '
                'system image file(s)'
            ),
        ],
        description: Annotated[
            Optional[Path],
            typer.Option(help='<directory> Path to KIWI image description'),
        ] = None,
        from_registry: Annotated[
            Optional[str],
            typer.Option(
                help='<URI> Pull given stash container name from the '
                'provided registry URI'
            ),
        ] = None,
    ) -> None:
        Cli.subcommand_args['stackbuild'] = {
            '--stash': stash,
            '--target-dir': Cli._as_path_name(target_dir),
            '--description': Cli._as_path_name(description),
            '--from-registry': from_registry,
            'system_build_or_create': [],
            'help': False,
        }
        Cli.global_args['stackbuild'] = True
        Cli.global_args['command'] = 'stackbuild'
        Cli.global_args['system'] = True
        Cli.cli_ok = True

    @staticmethod
    @stackbuild.command(
        name='kiwi',
        context_settings={
            'allow_extra_args': True,
            'ignore_unknown_options': True,
        },
    )
    def stackbuild_kiwi(ctx: typer.Context) -> None:
        """
        List of command parameters as supported by the kiwi-ng
        build or create command. The information given here is passed
        along to the kiwi-ng system build or the kiwi-ng system create
        command depending on the presence of the --description
        option.
        """
        Cli.subcommand_args['stackbuild']['system_build_or_create'] = ctx.args

    @staticmethod
    @system.command()
    def stash(
        root: Annotated[
            Optional[Path],
            typer.Option(
                help='<directory> The path to the root directory, '
                'usually the result of a former system prepare or '
                'build call'
            ),
        ] = None,
        tag: Annotated[
            Optional[str],
            typer.Option(
                help='<name> The tag name for the container. '
                'By default set to: latest'
            ),
        ] = None,
        container_name: Annotated[
            Optional[str],
            typer.Option(
                help='<name> The name of the container. By default '
                'set to the image name of the stash'
            ),
        ] = None,
        stash_list: Annotated[
            Optional[bool],
            typer.Option('--list', help='List the available stashes'),
        ] = False,
    ) -> None:
        """
        Create a container from the given root directory.
        """
        Cli.subcommand_args['stash'] = {
            '--root': Cli._as_path_name(root),
            '--tag': tag,
            '--container-name': container_name,
            '--list': stash_list,
            'help': False,
        }
        Cli.global_args['stash'] = True
        Cli.global_args['command'] = 'stash'
        Cli.global_args['system'] = True
        Cli.cli_ok = True

    def get_servicename(self) -> str:
        """
        Extract service name from argument parse result

        :return: service name

        :rtype: str
        """
        if Cli.global_args.get('image') is True:
            return 'image'
        elif Cli.global_args.get('system') is True:
            return 'system'
        elif Cli.global_args.get('result') is True:
            return 'result'
        else:
            raise KiwiUnknownServiceName('Unknown/Invalid Servicename')

    def get_command(self) -> str:
        """
        Extract selected command name

        :return: command name
        :rtype: str
        """
        return Cli.global_args['command']

    def get_command_args(self, raise_if_no_command: bool = True) -> Dict:
        """
        Get argument dict for selected command
        including global options

        :return:
            Contains dictionary of command arguments

            .. code:: python

                {
                    '--some-option-name': 'value'
                }

        :rtype: dict
        """
        result = Cli.global_args
        command = self.get_command()
        if Cli.subcommand_args.get(command):
            result.update(Cli.subcommand_args.get(command) or {})
        elif raise_if_no_command:
            raise KiwiCommandNotLoaded(f'{command} command not loaded')
        return result

    def get_global_args(self) -> Dict:
        """
        Get argument dict for global arguments

        :return:
            Contains dictionary of global arguments

            .. code:: python

                {
                    '--some-global-option': 'value'
                }

        :rtype: dict
        """
        result = {}
        for arg, value in list(Cli.global_args.items()):
            if not arg == 'command':
                if arg == '--type' and value == 'vmx':
                    log.warning(
                        'vmx type is now a subset of oem, --type set to oem'
                    )
                    value = 'oem'
                if arg == '--shared-cache-dir' and value:
                    Defaults.set_shared_cache_location(value)
                if arg == '--temp-dir' and value:
                    Defaults.set_temp_location(value)
                if arg == '--target-arch' and value:
                    Defaults.set_platform_name(value)
                if arg == '--config' and value:  # pragma: no cover
                    Defaults.set_custom_runtime_config_file(value)
                result[arg] = value
        return result

    def load_plugin_cli(self) -> Dict[str, typer.Typer]:
        """
        Loads plugin command line interface

        The loading is based on the plugin entry point name
        and requires the presence of a Typer based cli.py.
        The implementation of cli.py in the plugin also
        requires to provide a dict named typers. The matching
        of an entry point to be a valid kiwi plugin requires
        the entry point group to be set to kiwi.tasks and
        the entry point value must container the _plugin
        substring.

        :return: list of typer.Typer instances

        :rtype: list
        """
        plugin_typers = {}
        for entry in self._get_module_entries():
            module_name = entry.value.split('.')[0]
            if module_name in Cli.obsolete_plugins:
                continue
            if '_plugin' in entry.value:
                plugin_entry = EntryPoint(
                    name='cli', value=f'{module_name}.cli', group='kiwi.tasks'
                )
                try:
                    plugin = plugin_entry.load()
                    plugin_typers.update(plugin.typers)
                except ModuleNotFoundError:
                    # plugin gets skipped if it does not provide
                    # a typer based cli
                    pass
                except Exception as issue:
                    raise KiwiLoadPluginError(f'{plugin_entry}: {issue}')
        return plugin_typers

    def load_command(self) -> Any:
        """
        Loads task class plugin according to service and command name

        :return: loaded task module

        :rtype: object
        """
        discovered_tasks = {}
        for entry in self._get_module_entries():
            if entry.value.split('.')[0] in Cli.obsolete_plugins:
                continue
            discovered_tasks[entry.name] = entry.load()

        service = self.get_servicename()
        command = self.get_command()

        if not command:
            raise KiwiLoadCommandUndefined(
                'No command specified for {0} service'.format(service)
            )

        self.command_loaded = discovered_tasks.get(f'{service}_{command}')
        if not self.command_loaded:
            prefix = 'usage:'
            discovered_tasks_for_service = ''
            for task in discovered_tasks:
                if task.startswith(service):
                    discovered_tasks_for_service += '{0} kiwi-ng {1}\n'.format(
                        prefix, task.replace('_', ' ')
                    )
                    prefix = '      '
            raise KiwiCommandNotLoaded(
                'Command "{0}" not found\n\n{1}'.format(
                    command, discovered_tasks_for_service
                )
            )
        return self.command_loaded

    def _get_module_entries(self) -> List[EntryPoint]:
        """
        Lookup module entries matching the kiwi.tasks entry group
        """
        entries: List[EntryPoint] = []
        if sys.version_info >= (3, 12):
            for entry in list(entry_points()):  # pragma: no cover
                if entry.group == 'kiwi.tasks':
                    entries.append(entry)
        else:  # pragma: no cover
            for entry in dict.get(entry_points(), 'kiwi.tasks') or {}:
                entries.append(entry)
        return entries
