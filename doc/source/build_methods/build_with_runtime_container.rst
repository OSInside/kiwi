.. _runtime_container_boxbuild:

Building with kiwi-boxbuild
===========================

.. sidebar:: Abstract

   This document describes the `kiwi-boxbuild` command. Like the
   {kiwi} `boxbuild` command described in :ref:`self_contained`,
   it builds an image in a self-contained virtual machine, called
   a box, but requires nothing else than `podman` on a Linux build
   host, or WSL2 on a Windows 11 build host.

Overview
--------

The `kiwi-boxbuild` command pulls a small runtime container and calls
the `kiwi-ng system boxbuild` command inside of it. The build itself
happens in a box as described in :ref:`self_contained`, which is
started from within the runtime container.

In contrast to calling `kiwi-ng system boxbuild` directly, there is
only the need for `podman` on the build host. The main {kiwi}
requirements as well as the `kiwi-systemdeps-boxbuild` requirements,
like QEMU, are already provided by the runtime container. Neither
{kiwi} nor its dependencies have to be installed on the build host.
This makes `kiwi-boxbuild` useful on host system distributions for
which no {kiwi} packages exist, or to keep the build host free from
the {kiwi} tool chain. On Windows 11, `kiwi-boxbuild` runs the
runtime as WSL2 distribution instead of a container, see
:ref:`runtime_container_boxbuild_windows`.

Requirements
------------

The `kiwi-boxbuild` command is provided by the `kiwi-boxbuild`
package. Add the {kiwi} repo from the Open Build Service. For details,
see :ref:`installation-from-obs`. The package only requires `podman`:

.. code:: bash

    $ sudo zypper in kiwi-boxbuild

The box is a KVM based virtual machine started from within the runtime
container. Therefore, the runtime container runs as a privileged
container, and the calling user needs access to the KVM device
:file:`/dev/kvm` on the build host. For building as a non-root user,
a rootless `podman` setup for this user is required.

Building with the kiwi-boxbuild command
---------------------------------------

The `kiwi-boxbuild` command is called in the same way as the
`kiwi-ng system boxbuild` command. The {kiwi} global options `--profile`,
`--type`, `--kiwi-file` and `--debug` are accepted directly by
`kiwi-boxbuild`, as these are passed along to the build in the box.
As with the `boxbuild` command, everything after the `kiwi` subcommand,
or the `--` separator, is passed along to the `build` command running
in the box. The following example builds the same image as the
`boxbuild` example from :ref:`self_contained`:

.. code:: bash

   $ git clone https://github.com/OSInside/kiwi-descriptions.git

   $ kiwi-boxbuild --profile Virtual --box leap kiwi \
         --description kiwi-descriptions/suse/x86_64/suse-leap-16.0 \
         --target-dir /tmp/myimage

The available boxes are listed with:

.. code:: bash

   $ kiwi-boxbuild --list-boxes

   Available boxes, select one with: kiwi-boxbuild --box NAME

     NAME        ARCHITECTURES                    MEMORY  CPUS  CONSOLE
     tumbleweed  x86_64, aarch64, s390x           8096M   4     hvc0
     leap        x86_64                           8096M   4     hvc0
     fedora      x86_64                           8096M   4     hvc0
     ubuntu      x86_64, aarch64                  8096M   4     hvc0
     universal   x86_64, aarch64, s390x, ppc64le  8096M   4     hvc0

The list is read from the `boxbuild --list-boxes` output in the runtime
container. As the runtime container only provides QEMU for the host
architecture, a box is only usable if it is provided for the host
architecture. Boxes which are not provided for it are named below the
list.

When called, `kiwi-boxbuild` performs the following steps:

.. figure:: ../.images/kiwi-boxbuild-steps.svg
   :align: center
   :alt: kiwi-boxbuild pulls the runtime container, starts it with the host directories mounted, calls kiwi-ng system boxbuild inside of it, and checks the build result.

   The steps performed by `kiwi-boxbuild`.

.. note::

   As with the `boxbuild` command, only the image description, the
   target directory and the optional shared path are shared with
   the box. No other data will be shared with the host.

Supported boxbuild options
--------------------------

`kiwi-boxbuild` provides the options of the `boxbuild` command which
apply to a box started from within the runtime container. For
a description of the options, see :ref:`kiwi_system_boxbuild` or
call `kiwi-boxbuild --help`.

The following options of the `boxbuild` command are not provided by
`kiwi-boxbuild`, as they are not expected to work in the runtime
container:

``--container``
  The runtime container does not provide `podman` to run the box
  as a container. `kiwi-boxbuild` always builds in a virtual machine.

``--sshfs-sharing``, ``--ssh-key``, ``--ssh-port``
  The runtime container does not provide `sshfs`, and the box cannot
  connect to the build host through SSH.

``--9p-sharing``
  The `9p` backend is used by default, if `--virtiofs-sharing` is
  not specified.

``--x86_64``, ``--aarch64``
  The runtime container only provides QEMU for the architecture of
  the build host. `kiwi-boxbuild` always selects the box for the
  host architecture.

Sharing a host path with the box
--------------------------------

With `--shared-path HOST_PATH`, the given host directory is available
at the same location inside of the box as it is present on the host.
`kiwi-boxbuild` also accepts `--shared-path HOST_PATH:BOX_PATH` to make
the host directory available at `BOX_PATH` inside of the box instead:

.. code:: bash

   $ kiwi-boxbuild --box leap --shared-path /data/repos:/repos kiwi \
         --description kiwi-descriptions/suse/x86_64/suse-leap-16.0 \
         --target-dir /tmp/myimage

The location of the shared path inside of the box must not interfere
with the locations `kiwi-boxbuild` uses inside of the runtime container,
which are :file:`/description`, :file:`/result` and
:file:`/root/.kiwi_boxes`.

Using a custom boxes configuration
----------------------------------

The available boxes and their download locations are defined in the
boxes configuration file :file:`kiwi_boxconfig.yml`, see
:ref:`kiwi_system_boxbuild`. By default, the boxes configuration
provided with {kiwi} in the runtime container is used. With
`--box-config FILE`, the given host file is used instead. It is
shared read-only with the runtime container as
:file:`/etc/kiwi_boxconfig.yml`, for building as well as for
listing the boxes. Its keyring, the file of the same name with the
`.gpg` suffix, for example :file:`my_boxes.gpg`, is shared along with
it as :file:`/etc/kiwi_boxconfig.gpg`, if it exists:

.. code:: bash

   $ kiwi-boxbuild --box-config my_boxes.yml --list-boxes

   $ kiwi-boxbuild --box-config my_boxes.yml --box mybox kiwi \
         --description kiwi-descriptions/suse/x86_64/suse-leap-16.0 \
         --target-dir /tmp/myimage

The `signing_key` files of the boxes, see
:ref:`db_kiwi_system_boxbuild_verification`, are host paths as well.
A leading `~` is the home directory and a relative path is relative to
the current directory. For a build, `kiwi-boxbuild` copies the boxes
configuration along with its keyring and signing keys to a temporary
directory, in which the `signing_key` settings refer to the location of
the keys in the runtime, and uses this copy instead. If a signing key
does not exist, the build fails before it is started. The temporary
directory is deleted when the build is done.

Configuring the runtime container
---------------------------------

By default, `kiwi-boxbuild` uses the following runtime container:

.. code:: bash

   registry.opensuse.org/virtualization/appliances/selfcontained/runtime/images/boxbuild:latest

A different runtime container can be configured in the `boxbuild`
section of the {kiwi} runtime configuration file :file:`kiwi.yml`:

.. code:: yaml

   boxbuild:
     runtime_container: registry.example.com/my/boxbuild:latest

The runtime configuration files are read in the same order as
{kiwi} reads them, and a setting in a later file takes precedence:

1. :file:`/usr/share/kiwi/kiwi.yml` and the :file:`*.yml` files in
   :file:`/usr/share/kiwi/kiwi.yml.d`

2. :file:`/etc/kiwi.yml` and the :file:`*.yml` files in
   :file:`/etc/kiwi.yml.d`

3. :file:`~/.config/kiwi/config.yml`

4. The file given with the `--config` option of `kiwi-boxbuild`

The runtime container is expected to provide `kiwi-ng` as its entry
point, along with the requirements of the `boxbuild` command.

.. _runtime_container_boxbuild_github:

Building in a GitHub workflow
-----------------------------

The {kiwi} repository provides the `kiwi-boxbuild` GitHub action,
which builds an image in a GitHub workflow the same way as the
`kiwi-boxbuild` command: it starts the runtime container with
`podman` and builds the image in a box. The Linux runners provided
by GitHub offer `podman` and KVM, nothing else has to be installed.
The following workflow builds the image description in the
:file:`image` directory of a repository:

.. code:: yaml

   jobs:
     build:
       runs-on: ubuntu-latest
       steps:
         - uses: actions/checkout@v4
         - uses: OSInside/kiwi/.github/actions/kiwi-boxbuild@v1
           with:
             description: image
             box: tumbleweed
             profile: Virtual
             box-memory: 6G
         - uses: actions/upload-artifact@v4
           with:
             name: image
             path: kiwi-result

The action is versioned independently of {kiwi}. It is referred to
by its major version tag, for example `v1` as in the example, which
follows the compatible releases of that major version. To always use
the same release, refer to the commit of the release instead of the
tag. The major version tags have no dots and don't collide with the
{kiwi} release tags, which are `vMAJOR.MINOR.PATCH`.

The action accepts the following inputs:

``description``
  Path to the image description directory, required.

``target-dir``
  Directory for the build results, default: :file:`kiwi-result`.
  The absolute path is provided as `target-dir` output of the action.

``box``
  Name of the box to build in, default: `tumbleweed`. The box must be
  provided for the architecture of the runner.

``profile``, ``type``
  The profiles and the image type to build, passed along as the
  {kiwi} `--profile` and `--type` options.

``box-memory``, ``box-smp-cpus``
  The memory and the number of CPUs of the box. The default memory of
  the boxes, 8G, exceeds the memory of some runners.

``boxbuild-options``
  Further options for the `boxbuild` command, e.g
  `--kiwi-git https://github.com/OSInside/kiwi/tree/main` to build
  with {kiwi} from a git branch.

``build-options``
  Further options for the build command in the box, e.g
  `--set-repo https://download.opensuse.org/tumbleweed/repo/oss`.

``runtime-container``
  The runtime container, default: the runtime container used by
  `kiwi-boxbuild`.

``cache-boxes``
  Keep the downloaded box files in the GitHub actions cache, default:
  `true`. The cache is renewed weekly, {kiwi} checks the box for updates
  in any case.

The build fails if the build in the box fails, or if the box did not
run at all, for example because it could not be started. The build log
of the box is shown in the workflow log and kept as :file:`result.log`
in the target directory.

The `CI-BoxBuild` workflow of the {kiwi} repository uses the action to
build one of the integration build tests with {kiwi} from the branch
the workflow runs for. It is started manually from the Actions tab of
the repository.

The version of the action is kept in the :file:`VERSION` file in the
action directory. A release is made by changing the version there:
when the change is merged to the main branch, the
`CI-BoxBuild-Action-Release` workflow moves the tag of its major
version to the release. Increase the major version for changes which
are incompatible for users of the action, e.g. a removed or renamed
input, which creates a new major version tag. Increase the minor
version for new features and the patch version for fixes.

.. _runtime_container_boxbuild_windows:

Building on Windows 11
----------------------

`kiwi-boxbuild` can also be called on Windows 11. It detects that it
runs on Windows and uses the runtime as WSL2 distribution instead of
the runtime container, as there is no `podman` on Windows. The build
itself happens in a box, a virtual machine started with QEMU/KVM
inside of the WSL2 distribution, in the same way as on Linux.

.. important::

   {kiwi} is an image builder for Linux images, also when it is called
   on Windows 11. WSL2 provides the Linux environment {kiwi} runs in,
   and the box is a Linux system. The image descriptions and the built
   images are the same as for a build on a Linux host. {kiwi} does not
   build Windows images.

Requirements on Windows 11
~~~~~~~~~~~~~~~~~~~~~~~~~~

* WSL2 in version 2.4.4 or later, which registers distributions from
  `.wsl` image files. Check the version with `wsl --version`, update
  it with `wsl --update`.

* Nested virtualization in WSL2. The box is a KVM based virtual
  machine started inside of WSL2, which is itself a virtual machine.
  This requires a WSL2 kernel and setup that allow for nested
  virtualization:

  - The CPU and the firmware must support virtualization, and it must
    be enabled.
  - Nested virtualization must be enabled for WSL2 in the WSL
    configuration file :file:`%USERPROFILE%\\.wslconfig`:

    .. code:: ini

       [wsl2]
       nestedVirtualization=true

  - The WSL2 kernel must provide KVM. If the default kernel does not,
    a custom kernel can be configured with the `kernel` setting in the
    `[wsl2]` section of :file:`.wslconfig`.

  Nested virtualization is available if :file:`/dev/kvm` exists in
  WSL2. `kiwi-boxbuild` checks this before the build and stops with an
  error if it is missing. With `--no-accel`, the box runs without KVM,
  which works without nested virtualization but is very slow.

* The `kiwi-boxbuild` executable for Windows, built from the sources
  in :file:`tools/kiwi-boxbuild` of the {kiwi} repository with
  `cargo build --release` on Windows.

* `curl.exe`, which is part of Windows 11, to download the runtime.

How the runtime is used
~~~~~~~~~~~~~~~~~~~~~~~

On the first call, `kiwi-boxbuild` downloads the WSL2 image of the
runtime and registers it as the WSL2 distribution `kiwi-boxbuild`.
The image and the files of the distribution are stored in
:file:`%LOCALAPPDATA%\\kiwi-boxbuild`. On each call, `kiwi-boxbuild`
checks for a newer image, in the same way as `podman` pulls a newer
runtime container. A newer image replaces the distribution.

By default, the WSL2 image for the architecture of the host is used,
for example for x86_64:

.. code:: bash

   https://download.opensuse.org/repositories/Virtualization:/Appliances:/SelfContained:/runtime/images/boxbuild.x86_64-WSL.wsl

The boxes are downloaded into the distribution, see
:ref:`runtime_container_boxbuild_windows_limits`.

Running a Build
~~~~~~~~~~~~~~~

`kiwi-boxbuild` is called in the same way as on Linux, with Windows
paths for the image description and the target directory, for example
in PowerShell:

.. code:: powershell

   > kiwi-boxbuild --profile Virtual --box leap kiwi `
         --description C:\work\suse-leap-16.0 `
         --target-dir C:\work\result

WSL2 mounts the Windows drives below :file:`/mnt`, for example
:file:`C:\\work` is available as :file:`/mnt/c/work`. `kiwi-boxbuild`
passes all paths to {kiwi} by their location in WSL2. With
`--shared-path HOST_PATH`, the host directory is shared at its location
in WSL2, for example :file:`C:\\repos` at :file:`/mnt/c/repos`.

.. _runtime_container_boxbuild_windows_limits:

Limitations on Windows
~~~~~~~~~~~~~~~~~~~~~~

Compared to a build on Linux, the following limitations apply on
Windows 11:

Paths on Windows drives only
  The image description, the target directory, a shared path and a
  boxes configuration file given with `--box-config` must be
  located on a Windows drive, as only these are mounted in WSL2.
  Network shares cannot be used.

No box path for a shared path
  The form `--shared-path HOST_PATH:BOX_PATH` is not supported, the
  host directory is always shared at its location in WSL2.

Boxes are downloaded again after a runtime update
  The boxes are stored in the WSL2 distribution. When a newer WSL2
  image of the runtime replaces the distribution, the boxes are
  removed with it and downloaded again on the next build.

No sizing of /dev/shm for virtiofs
  With `--virtiofs-sharing`, {kiwi} backs the memory of the box by a
  file in :file:`/dev/shm`. On Linux, `kiwi-boxbuild` sizes
  :file:`/dev/shm` of the runtime container to hold it. On Windows,
  :file:`/dev/shm` of the WSL2 distribution is used as it is, the
  memory of the box must fit into it.

Builds without nested virtualization are slow
  Without nested virtualization, the box can only run without KVM
  acceleration, using `--no-accel`, which makes a build very slow.

No packaged executable
  There is no `kiwi-boxbuild` package for Windows, the executable has
  to be built from the sources, see
  :ref:`runtime_container_boxbuild_windows`.

Configuring the WSL2 image
~~~~~~~~~~~~~~~~~~~~~~~~~~

A different WSL2 image of the runtime can be configured with the
`runtime_wsl_image` setting in the `boxbuild` section of the {kiwi}
runtime configuration file, as URL or as path of a local `.wsl` file.
A local file is registered as it is, without an update check:

.. code:: yaml

   boxbuild:
     runtime_wsl_image: https://example.com/images/boxbuild.x86_64-WSL.wsl

On Windows, the user configuration file is
:file:`%USERPROFILE%\\.config\\kiwi\\config.yml`, or the file given with
the `--config` option of `kiwi-boxbuild`.
