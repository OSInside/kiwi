Plugin Architecture
===================

{kiwi} can be extended by plugins of the following kinds:

* Task plugins provide commands, see :ref:`task_plugins`.
* Source locator plugins provide URI schemes for the repository and
  image sources of an image description, see :ref:`source_locator_plugins`.

.. _task_plugins:

Task plugins
------------

Each command provided by {kiwi} is written as a task plugin under the
**kiwi.tasks** namespace. As a developer, you can extend the {kiwi}
system command space with custom task plugins, following the conventions
below.

Naming conventions
~~~~~~~~~~~~~~~~~~

Task plugin file name
  The file name of a task plugin must follow the pattern
  :file:`system_<command>.py`. This allows you to invoke the task
  with :command:`kiwi-ng system <command> ...`

Task plugin option handling
  {kiwi} uses the typer module to handle options. Each task plugin
  must use typer to allow option handling. The typer definition
  must be provided in a file named :file:`cli.py` and must live in the
  toplevel of the plugin python namespace. The :file:`cli.py` file
  must provide a dictionary named `typers` that maps the command name
  to its `typer.Typer` instance.

Task plugin class
  The implementation of the plugin must be a class that matches the naming
  convention ``System<Command>Task``. The class must inherit from the
  ``CliTask`` base class. On the plugin startup, {kiwi} expects an
  implementation of the `process` method.

Task plugin entry point
  Registration of the plugin must be done in :file:`pyproject.toml`
  using the `tool.poetry.plugins` concept. The entry point group must be
  `kiwi.tasks`, and the name of the toplevel plugin python namespace must
  contain the `_plugin` substring. Otherwise, {kiwi} does not load the
  :file:`cli.py` of the plugin. The namespaces `kiwi_boxed_plugin` and
  `kiwi_stackbuild_plugin` are ignored because their commands are now part
  of {kiwi} itself.

  .. code::

      [tool.poetry]
      name = "kiwi_<pluginname>_plugin"

      packages = [
          { include = "kiwi_<pluginname>_plugin"},
      ]

      [tool.poetry.plugins]
      [tool.poetry.plugins."kiwi.tasks"]
      system_<command> = "kiwi_<pluginname>_plugin.tasks.system_<command>"

Example plugin
~~~~~~~~~~~~~~

.. note::

   The following example assumes an existing Python project
   which was set up using poetry and pyproject.toml.

1. Assuming the project namespace is **kiwi_relax_plugin**, create the task
   plugin directory :file:`kiwi_relax_plugin/tasks`.

2. Create the entry point in :file:`pyproject.toml`.

   Assuming we want to create the system command **justdoit**, this is
   the following entry point definition in :file:`pyproject.toml`:

   .. code:: toml

      [tool.poetry]
      name = "kiwi_relax_plugin"

      packages = [
          { include = "kiwi_relax_plugin"},
      ]

      [tool.poetry.plugins]
      [tool.poetry.plugins."kiwi.tasks"]
      system_justdoit = "kiwi_relax_plugin.tasks.system_justdoit"

3. Create the typer cli interface in the file
   :file:`kiwi_relax_plugin/cli.py` with the following
   content:

   .. code:: python

       import typer
       from typing import Annotated

       # typers variable must be provided for kiwi plugins
       typers = {
           'justdoit': typer.Typer(add_completion=False)
       }

       system = typers['justdoit']

       @system.callback(
           help='What is it good for',
           invoke_without_command=True,
           subcommand_metavar=''
       )
       def justdoit(
           ctx: typer.Context,
           now: Annotated[bool, typer.Option(help='For --now option')] = False
       ):
           Cli=ctx.obj
           Cli.subcommand_args['justdoit'] = {
               '--now': now,
               'help': False
           }
           Cli.global_args['command'] = 'justdoit'
           Cli.global_args['system'] = True
           Cli.cli_ok = True

4. Create the plugin code in the file
   :file:`kiwi_relax_plugin/tasks/system_justdoit.py` with the following
   content:

   .. code:: python

       # These imports requires kiwi to be part of your environment
       # It can be either installed from pip into a virtual development
       # environment or from the distribution package manager.
       from kiwi.tasks.base import CliTask
       from kiwi.help import Help

       class SystemJustdoitTask(CliTask):
           def process(self):
               self.manual = Help()
               if self.command_args.get('help') is True:
                   # The following will invoke man to show the man page
                   # for the requested command. Thus, for the call to
                   # succeed, a man page needs to be written and
                   # installed by the plugin.
                   return self.manual.show('kiwi::relax::justdoit')

               if self.command_args.get('--now'):
                   print(
                       'https://genius.com/Frankie-goes-to-hollywood-relax-lyrics'
                   )

5. Test the plugin

   .. code:: bash

       $ poetry run kiwi-ng system justdoit --now

.. _source_locator_plugins:

Source locator plugins
----------------------

The `path` attribute of the `source` element of a repository or an image
is a URI. {kiwi} itself handles the `http://`, `https://`, `ftp://`,
`dir://` and `file://` URI schemes. Further URI schemes are provided by
source locator plugins, for example the `obs://` and
`obsrepositories:/` schemes by the `kiwi-source-locator-obs-plugin`. Its
source code is part of the {kiwi} git repository in
:file:`plugins/kiwi-source-locator-obs-plugin` and serves as an example
of a source locator plugin.

Source locator class
  The implementation of the plugin must be a class which inherits from
  the ``SourceLocatorBase`` base class in
  :file:`kiwi/source_locator/base.py`. {kiwi} creates an instance for
  each URI of the scheme, with the URI, the repository type and the
  {kiwi} runtime configuration. The class must implement the following
  methods:

  `translate(check_build_environment)`
    Translates the URI into a standard URL or into a local path, which
    the package manager can use. If `check_build_environment` is set,
    the translation can depend on the environment the build is called
    in.

  `is_remote()`
    Returns `True` if the translated location is remote, `False` if it
    is local on the build host.

  `is_public()`
    Returns `True` if the location is publicly reachable. Optional, the
    default implementation returns `False`.

Source locator entry point
  Registration of the plugin must be done in :file:`pyproject.toml`
  using the `tool.poetry.plugins` concept. The entry point group must be
  `kiwi.source_locators`, and the name of the entry point must be the
  URI scheme the class handles. A plugin can provide classes for more
  than one URI scheme:

  .. code::

      [tool.poetry]
      name = "kiwi-source-locator-<pluginname>-plugin"

      packages = [
          { include = "kiwi_source_locator_<pluginname>_plugin"},
      ]

      [tool.poetry.plugins]
      [tool.poetry.plugins."kiwi.source_locators"]
      <scheme> = "kiwi_source_locator_<pluginname>_plugin.<module>:<Class>"

  If no plugin provides the URI scheme of a source, {kiwi} fails with
  an error message which names the missing scheme.

Plugin configuration
  Settings of a plugin belong into a configuration file of the plugin,
  not into the {kiwi} runtime configuration file, see
  :ref:`plugin_config`. The ``PluginConfig`` class in
  :file:`kiwi/plugin_config.py` reads and merges the configuration
  files of the given plugin name. Use the name of the plugin project
  as name:

  .. code:: python

      from kiwi.plugin_config import PluginConfig

      plugin_config = PluginConfig('kiwi-source-locator-<pluginname>-plugin')
      server = plugin_config.get('server', 'https://mirror.example.com')

  The configuration files are read once per process and plugin.

Example source locator plugin
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

The following example provides the URI scheme `mirror://PATH`, which
refers to `PATH` on a mirror server:

.. code:: python

    # kiwi_source_locator_mirror_plugin/mirror.py
    from urllib.parse import urlparse

    from kiwi.source_locator.base import SourceLocatorBase


    class SourceLocatorMirror(SourceLocatorBase):
        def translate(self, check_build_environment: bool = True) -> str:
            uri = urlparse(self.uri)
            return f'https://mirror.example.com/{uri.netloc}{uri.path}'

        def is_remote(self) -> bool:
            return True

        def is_public(self) -> bool:
            return True

.. code:: toml

    [tool.poetry.plugins]
    [tool.poetry.plugins."kiwi.source_locators"]
    mirror = "kiwi_source_locator_mirror_plugin.mirror:SourceLocatorMirror"
