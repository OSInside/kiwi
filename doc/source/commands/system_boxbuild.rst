.. _kiwi_system_boxbuild:

kiwi-ng system boxbuild
=======================

.. _db_kiwi_system_boxbuild_desc:

Builds an image in a box: a virtual machine started with QEMU/KVM, or a
container, which contains {kiwi} and all tools to build images. Inside
of the box, `kiwi-ng system build` runs with the arguments after the
`kiwi` subcommand. Only the description and the target directory are
shared with the box. This allows to build images independent of the
build host, as a normal user, and for other distributions than the one
of the host. The boxes are provided in the `Open Build Service
<https://build.opensuse.org/project/show/Virtualization:Appliances:SelfContained>`__
and are downloaded and updated by the command. For an introduction, see
:ref:`self_contained`.

.. note::

   Migration: {kiwi} no longer looks up a box configuration file or a
   keyring in :file:`$PWD`, :file:`$HOME/.config/kiwi` or :file:`/etc`,
   neither with the former names :file:`kiwi_boxed_plugin.yml` and
   :file:`kiwi_boxed_plugin.gpg` nor with the current names
   :file:`kiwi_boxconfig.yml` and :file:`kiwi_boxconfig.gpg`. It also
   no longer reads the `KIWI_BOXED_PLUGIN_CFG` and
   `KIWI_BOXED_PLUGIN_KEYRING` environment variables. Files found there
   are ignored without a warning, and the box configuration and keyring
   that come with {kiwi} are used instead. Anyone using a custom box
   configuration file must now pass it with ``--box-config``, and put
   the keyring next to it with the matching name, for example
   :file:`my_boxes.gpg` next to :file:`my_boxes.yml`, or set
   `signing_key` on each box.

.. _db_kiwi_system_boxbuild_synopsis:

Usage
-----

.. code:: bash

   kiwi-ng [global options] system boxbuild \
       --box <name> \
       [options] \
       kiwi <build options>
   kiwi-ng system boxbuild --fetch --box <name> [options]
   kiwi-ng system boxbuild --import <path> --box <name> \
       --box-config <file> [options]
   kiwi-ng system boxbuild --list-boxes

`<build options>` are the options of `kiwi-ng system build`, with
``--description`` and ``--target-dir`` required. Of the global options,
``--debug``, ``--type``, ``--profile`` and ``--kiwi-file`` are passed on
to the build in the box. The global ``--setenv`` is not passed on, it
sets the environment of {kiwi} on the host, use ``--box-setenv``
instead. ``--`` is accepted instead of `kiwi`, as
in the former `kiwi-boxed-plugin`.

.. _db_kiwi_system_boxbuild_opts:

Options
-------

Either ``--box`` or ``--list-boxes`` must be given, otherwise the
command does nothing.

.. list-table::
   :header-rows: 1
   :widths: 38 62

   * - Option
     - Description
   * - ``--box <name>``
     - The box to build in, or with ``--fetch``, the box to fetch, or
       with ``--import``, the box to import.
   * - ``--fetch``
     - Fetch the box given by ``--box`` into the local box cache, :file:`$HOME/.kiwi_boxes`
       or the directory set by `KIWI_BOXED_CACHE_DIR`, without building.
       The box is downloaded, or updated if a new version is available,
       and verified as for a build, see
       :ref:`db_kiwi_system_boxbuild_verification`. This allows to
       prepare a box for a later build without network access, with
       ``--no-update-check``. The
       ``--box-config`` and architecture options apply. With
       ``--container``, the box container is pulled by podman instead.
   * - ``--import <path>``
     - Import the box given by ``--box`` from the results of the {kiwi}
       image build of the box in `<path>`, and fetch it as with
       ``--fetch``. The results must contain the system image of the box
       as `.qcow2` file and the tarball with the kernel and initrd of the
       box as `.tar*` file, or with ``--container``, the container
       archive of the box as `.docker.tar*` or `.oci.tar*` file. The box
       files of the other box type are imported as well if present. The
       box configuration is written to the file given by
       ``--box-config``. If the file exists, the box is added to it. For
       a box of the same name, the imported box files replace the ones
       of the same box type for the architecture, the kernel command
       line is kept. The box uses ``--box-memory``, ``--box-smp-cpus``,
       ``--box-console`` and the architecture options, by default 4G of
       memory, 1 CPU, the `hvc0` console and the host architecture. The
       kernel command line of a new box is the generic
       `root=LABEL=ROOT`, see the `System` profile in
       :ref:`db_kiwi_system_boxbuild_own_boxes`, edit the box
       configuration for a direct device assignment. The box files are
       copied into the local box cache, and copied again on an update
       check if they changed in `<path>`. The box files are not
       verified, unless `boxchecksums` are added to the box
       configuration. The container archive is referenced as local file
       by `container` and loaded by podman, see
       :ref:`db_kiwi_system_boxbuild_import`.
   * - ``--list-boxes``
     - List the available boxes.
   * - ``--box-config <file>``
     - The box configuration file. Its keyring is the file of the same
       name with the `.gpg` suffix, see
       :ref:`db_kiwi_system_boxbuild_verification`. Default: the box
       configuration and keyring that come with {kiwi}. With
       ``--import``, the box configuration file to write.
   * - ``--container``
     - Build in a container instead of a virtual machine. The virtual
       machine options have no effect. The box container always runs
       for the host architecture, the architecture options are not
       supported with ``--container``.
   * - ``--x86_64``, ``--aarch64``, ``--s390x``, ``--ppc64le``
     - The architecture of the box and the image. Default: the host
       architecture. The options take precedence in the given order.
       Not supported with ``--container``.
   * - ``--kiwi-version <version>``
     - Install this {kiwi} version from PyPI in the box. Mutually exclusive
       with ``--kiwi-git``.
   * - ``--kiwi-git <git_link>``
     - Build and install {kiwi} from the git link in the box, for example
       `https://github.com/OSInside/kiwi/tree/BRANCH_NAME`, by default
       from the default branch.
   * - ``--shared-path <path>``
     - An additional host path to share with the box, at the same path.
   * - ``--box-setenv <variable=value>``
     - Export the environment variable with the given value in the
       environment of {kiwi} in the box. Can be specified multiple
       times, for example ``--box-setenv SOURCE_DATE_EPOCH=0`` for a
       reproducible build, see :ref:`reproducible_builds`. The name
       consists of letters, digits and underscores and does not start
       with a digit. The value consists of letters, digits and the
       characters `_.,:/@+%=-`, or is empty. The names of the box
       variables used by the box itself, such as `kiwi_version` or
       `sharing_backend`, are not allowed. See
       :ref:`db_kiwi_system_boxbuild_box_environment`.
   * - ``--no-update-check``
     - Do not check for a new version of the box.
   * - ``--no-snapshot``
     - Write into the disk of the box, which keeps for example the
       package cache for later builds. Changes of ``--kiwi-version`` or
       ``--kiwi-git`` stay in the box. A box update discards them.

.. _db_kiwi_system_boxbuild_container_root:

.. warning::

   ``--fetch`` and ``--import`` with ``--container`` call podman with
   :command:`sudo`, and ask for the password of the root user if
   :command:`sudo` requires it. A build with ``--container`` needs
   privileges that can only be granted as root, therefore the box
   containers are run by the root user, and are pulled or loaded into
   the container storage of the root user. The box containers are
   thus not user specific, they are shared by all users of the host
   and are not visible in the container storage of the calling user,
   for example with :command:`podman images` without
   :command:`sudo`. Fetching or importing a VM box does not need
   these permissions, its box files are stored in the local box cache
   of the calling user.

Virtual Machine
~~~~~~~~~~~~~~~

.. list-table::
   :header-rows: 1
   :widths: 38 62

   * - Option
     - Description
   * - ``--box-memory <memory>``
     - The main memory, passed to the QEMU option `-m`, for example `8G`.
       Default: the memory of the box, 8096M for the {kiwi} boxes.
   * - ``--box-smp-cpus <number>``
     - The number of CPUs. Default: the processors of the box, 4 for
       the {kiwi} boxes.
   * - ``--box-console <ttyname>``
     - The kernel console. Default: the console of the box, `hvc0` for
       the {kiwi} boxes.
   * - ``--box-debug``
     - Keep the virtual machine running after the build and show the
       boot messages of the virtual machine and a trace of the build
       script in the box. Without this option the console shows the
       output of the build and kernel error messages only.
   * - ``--machine <qemu_machine>``
     - The QEMU machine type, required for cross architecture builds and
       for architectures without a default, such as Arm. `virt` is a good
       choice.
   * - ``--cpu <qemu_cpu>``
     - The QEMU CPU type. Default: the host CPU, which only works for the
       host architecture.
   * - ``--no-accel``
     - Run without KVM acceleration.
   * - ``--9p-sharing``, ``--virtiofs-sharing``, ``--sshfs-sharing``
     - The backend to share directories with the box. Default: 9p.
       virtiofs takes precedence over sshfs.
   * - ``--ssh-key <name>``
     - The ssh key to authorize. Default: `id_rsa`.
   * - ``--ssh-port <port>``
     - The host port for the ssh port of the box. Default: `10022`.

.. _db_kiwi_system_boxbuild_box_environment:

Box Environment and Files
-------------------------

The environment of {kiwi} in the box, and the files of the box, can be
adapted for a build in the following ways:

``--box-setenv <variable=value>``
  The variable is passed to the box as box variable
  `variable=_value_`, on the kernel command line of the virtual machine
  or in :file:`/container.cmdline` of the container. The build runner
  in the box exports all box variables in its environment when it
  starts, the build runs with this environment. This works with any
  box, the box does not need to be rebuilt. As the variable is a
  kernel parameter in the virtual machine, do not use the name of a
  kernel parameter, such as `root` or `console`.

:file:`boxroot` overlay tree
  If the image description contains the directory :file:`boxroot`, the
  build runner copies the files in it into the root of the box before
  the build, like the :file:`root` overlay tree of an image
  description is copied into the image. For example
  :file:`boxroot/etc/zypp/zypp.conf` replaces the configuration of
  zypper in the box. The :file:`boxroot` directory is not used by the
  image build itself. The changes to the box are discarded after the
  build, unless ``--no-snapshot`` is set for a virtual machine box.

:file:`/etc/boxprofile`
  If the box contains the file :file:`/etc/boxprofile`, the build
  runner sources it as bash script, after the :file:`boxroot` overlay
  tree is copied and before {kiwi} is installed for ``--kiwi-version``
  or ``--kiwi-git`` and the build is started. The file is provided by
  the :file:`boxroot` overlay tree of the image description, as
  :file:`boxroot/etc/boxprofile`, or is part of a box of your own, see
  :ref:`db_kiwi_system_boxbuild_own_boxes`. Variables it sets are only
  passed to {kiwi} if they are exported. As it is sourced after the box
  variables are exported, it takes precedence over ``--box-setenv`` for
  the same variable. `PATH` is set by the build runner before the build
  and can't be changed this way. For example, to install the {kiwi}
  version of ``--kiwi-version`` from a package index of your own:

  .. code:: bash

     $ mkdir -p my-image/boxroot/etc
     $ cat > my-image/boxroot/etc/boxprofile <<'EOF'
     export PIP_INDEX_URL=https://pypi.example.com/simple
     EOF
     $ kiwi-ng system boxbuild --box leap --kiwi-version 10.2.0 kiwi \
         --description my-image --target-dir /tmp/my-image

  The commands in the file run as root in the box, before each build.

.. _db_kiwi_system_boxbuild_verification:

Box Verification
----------------

The files of a virtual machine box are verified with signed checksum
files. For each architecture of a box, the box configuration file lists
the box files in `boxfiles` and the checksum files in `boxchecksums`:

.. code:: yaml

   boxfiles:
     - TumbleWeed-Box.x86_64-Kernel.tar.xz
     - TumbleWeed-Box.x86_64-System.qcow2
   boxchecksums:
     - TumbleWeed-Box.x86_64-Kernel.tar.xz.sha256
     - TumbleWeed-Box.x86_64-System.qcow2.sha256

A checksum file contains the sha256 checksum and the name of one or
more box files, as written by `sha256sum`. Its signature is the
detached signature in the file with the name of the checksum file and
the `.asc` extension appended, for example
:file:`TumbleWeed-Box.x86_64-System.qcow2.sha256.asc`. The checksum
files and their signatures are downloaded along with the box files.
{kiwi} verifies the signatures with `sqv`, the signature verification
tool of the Sequoia OpenPGP project, and the keys of the box keyring,
or the `signing_key` of the box, and each box file with the checksum
of its name. If a signature or a checksum does not match, the command
fails.

Downloaded box files are verified before they replace the box files
in :file:`$KIWI_BOXED_CACHE_DIR`. Box files from the cache are verified
unless ``--no-update-check`` is set. With ``--no-snapshot``, the
system image of the box changes when it is used and is only verified
when it is downloaded.

The Open Build Service creates the checksum files and signs them with
the key of the project. The keyring that comes with {kiwi} contains the
key of the `Virtualization:Appliances` project, which builds the boxes
of the default box configuration. The keyring of a box configuration
file given by ``--box-config`` is the file of the same name with the
`.gpg` suffix, for example :file:`my_boxes.gpg` for
:file:`my_boxes.yml`. For a box built in another way, sign its checksum
files and provide the keyring with the public key, for example:

.. code:: bash

   $ sha256sum My-Box.x86_64-Kernel.tar.xz > My-Box.x86_64-Kernel.tar.xz.sha256
   $ gpg --armor --detach-sign My-Box.x86_64-Kernel.tar.xz.sha256
   $ gpg --export KEY_ID > my_boxes.gpg

The keyring applies to all boxes of the box configuration file. To verify the checksum files of a
box with its own key instead, set `signing_key` next to `boxchecksums`
for the architecture of the box:

.. code:: yaml

   boxchecksums:
     - My-Box.x86_64-Kernel.tar.xz.sha256
     - My-Box.x86_64-System.qcow2.sha256
   signing_key: /etc/kiwi/my_box.gpg

The `signing_key` file holds the public key, for example as exported
with `gpg --export KEY_ID`, and replaces the keyring for this box and
architecture. A relative path is relative to the current directory and
a leading `~` is expanded to the home directory. If the keyring or the
`signing_key` file does not exist, the command fails.

.. _db_kiwi_system_boxbuild_own_boxes:

Building Your Own Boxes
-----------------------

The boxes are {kiwi} images themselves. The descriptions of the boxes
of the default box configuration are in the `boxes
<https://github.com/OSInside/kiwi/tree/main/boxes>`__ directory of the
{kiwi} source repository, one per distribution, for example
:file:`boxes/tumbleweed`, :file:`boxes/leap`, :file:`boxes/fedora` and
:file:`boxes/ubuntu`. A box of your own is best derived from one of
them.

Profiles
~~~~~~~~

A box description provides the parts of a box as profiles:

`Kernel`
  A `pxe` type with ``initrd_system="dracut"``. It creates a
  :file:`.tar.xz` archive with the kernel and the initrd. QEMU boots the
  kernel and the initrd from it directly. The archive must contain a
  file matching :file:`*.kernel`, and a file matching :file:`*.initrd`
  if the box sets `use_initrd`.

`System`
  An `oem` type with ``format="qcow2"`` and ``<oem-resize>`` set to
  `false`. It creates the disk of the virtual machine, which is booted
  with the kernel of the `Kernel` profile. The firmware and bootloader
  settings determine the partition layout, and the `root=` option of
  the `cmdline` of the box must select the root partition. This is
  done by a direct device assignment, which depends on the partition
  layout, for example :file:`/dev/vda3` for `x86_64` with UEFI
  firmware, :file:`/dev/vda2` for `aarch64` and :file:`/dev/vda1` for
  `s390x` without a boot partition. Or it is done by the generic
  `root=LABEL=ROOT`, which selects the root filesystem by the default
  label {kiwi} assigns to it, and is expected to be true for any box
  description that does not set a custom `rootfs_label`.

`Container`
  A `docker` type with :file:`/usr/lib/systemd/systemd` as entry point,
  used by ``--container``. This profile is optional.

What a Box Provides
~~~~~~~~~~~~~~~~~~~

A box starts the build itself when it boots, takes the build options
from the kernel command line and returns the result to the host. The
reference descriptions implement this with the following parts, which
a box of your own needs as well:

:file:`images.sh`
  Installs the build runner :file:`/usr/local/bin/run_kiwi`, which is
  the part of the file after its first lines. The build runner reads
  the options of `kiwi-ng system build` from the kernel command line,
  or from :file:`/container.cmdline` in a container. It waits for the
  network interface `lan0` and mounts the shared directories by their
  tags `kiwidescription`, `kiwibundle` and `custompath`, with the 9p,
  virtiofs or sshfs sharing backend. It runs the build, bundles the
  result into :file:`/bundle`, writes :file:`result.log` and
  :file:`result.code` there and powers off the virtual machine unless
  ``--box-debug`` is set. It also installs {kiwi} for ``--kiwi-version``
  and ``--kiwi-git``. Before the build it exports the box variables of
  the command line, such as those of ``--box-setenv``, copies the
  :file:`boxroot` overlay tree of the image description into the box
  and sources :file:`/etc/boxprofile`, see
  :ref:`db_kiwi_system_boxbuild_box_environment`. :file:`images.sh` is
  shared by all boxes and is located in the :file:`boxes` directory.

:file:`root/usr/lib/systemd/system/kiwi.service`
  The systemd unit which runs the build runner once the network is
  online. :file:`config.sh` enables it, as well as `systemd-networkd`,
  `systemd-resolved` and `sshd` for the `Kernel` and `System` profiles.

:file:`root/etc/udev/rules.d/70-persistent-net.rules` and :file:`root/etc/systemd/network`
  Name the network interface `lan0` and configure it by DHCP.

:file:`root/etc/systemd/system/*getty*.service.d/override.conf`
  Provide a root shell on the console if the kernel command line
  contains `kiwi-no-halt`, which is set by ``--box-debug``.

:file:`box-key-unsafe.tgz`
  An archive with the ssh key pair of the root user of the box, used to
  mount the shared directories from the host with the sshfs sharing
  backend. Its private key is published, therefore the key must not be
  trusted for anything else. The archive is shared by all boxes and is
  located in the :file:`boxes` directory.

The packages include {kiwi} and the tools it needs for the builds, such
as `python3-kiwi` and `kiwi-systemdeps` on openSUSE, as well as a
kernel, `openssh`, `sshfs` and `netcat-openbsd` for the sshfs sharing
backend, `python3-pip` for ``--kiwi-version`` and `git` and the Python
build tools for ``--kiwi-git``. See the package list of the reference
description of your distribution.

Building the Box Files
~~~~~~~~~~~~~~~~~~~~~~

The reference descriptions are built in the Open Build Service. They
use the repositories of the build service project by
``obsrepositories:/``, and :file:`images.sh` and
:file:`box-key-unsafe.tgz` are added to each package. For a build with
{kiwi}, copy a description along with these files, change the `name`
of the image in :file:`appliance.kiwi`, and set the repositories on the
command line. Each profile is built into its own target directory, as
the results of both profiles have the same base name:

.. code:: bash

   $ git clone https://github.com/OSInside/kiwi
   $ cp -a kiwi/boxes/tumbleweed my-box
   $ cp kiwi/boxes/images.sh kiwi/boxes/box-key-unsafe.tgz my-box/
   $ sed -i 's/name="TumbleWeed-Box"/name="My-Box"/' my-box/appliance.kiwi
   $ for profile in Kernel System; do
         sudo kiwi-ng --profile ${profile} system build \
             --description my-box --target-dir /tmp/my-box-${profile} \
             --set-repo {exc_repo_tumbleweed}
     done

The `Kernel` profile creates :file:`My-Box.x86_64-{version}.tar.xz`, the
`System` profile :file:`My-Box.x86_64-{version}.qcow2`, where
`{version}` is the `version` of :file:`appliance.kiwi`. Use
``--add-repo`` to add more repositories, for example one providing a
newer {kiwi}.

Publishing the Box Files
~~~~~~~~~~~~~~~~~~~~~~~~

The box configuration refers to the box files by name. With names that
do not contain the version, the box configuration stays the same for
new versions of the box. Copy the box files with such names, create and
sign their checksum files as described in
:ref:`db_kiwi_system_boxbuild_verification`, and export the public key
to the keyring of your box configuration file:

.. code:: bash

   $ mkdir publish
   $ cp /tmp/my-box-Kernel/My-Box.x86_64-*.tar.xz publish/My-Box.x86_64-Kernel.tar.xz
   $ cp /tmp/my-box-System/My-Box.x86_64-*.qcow2 publish/My-Box.x86_64-System.qcow2
   $ cp /tmp/my-box-System/My-Box.x86_64-*.packages publish/My-Box.x86_64-System.packages
   $ cd publish
   $ for file in My-Box.x86_64-Kernel.tar.xz My-Box.x86_64-System.qcow2; do
         sha256sum ${file} > ${file}.sha256
         gpg --armor --detach-sign ${file}.sha256
     done
   $ gpg --export KEY_ID > ../my_boxes.gpg

Upload the files of :file:`publish` to a web server. The box files are
downloaded by HTTP or HTTPS. For a box built and used on a system
without internet access, see :ref:`db_kiwi_system_boxbuild_import`.
Then add the box to your box
configuration file :file:`my_boxes.yml`, next to its keyring
:file:`my_boxes.gpg`:

.. code:: yaml

   box:
     -
       name: mybox
       mem_mb: 8096M
       processors: 4
       console: hvc0
       arch:
         -
           name: x86_64
           cmdline:
             - root=/dev/vda3
             - rd.plymouth=0
           source: https://example.com/boxes
           packages_file: My-Box.x86_64-System.packages
           boxfiles:
             - My-Box.x86_64-Kernel.tar.xz
             - My-Box.x86_64-System.qcow2
           boxchecksums:
             - My-Box.x86_64-Kernel.tar.xz.sha256
             - My-Box.x86_64-System.qcow2.sha256
           container: ''
           use_initrd: true

`source` is the location of the box files, `boxfiles` lists the
:file:`.tar.xz` archive of the `Kernel` profile and the :file:`.qcow2`
disk of the `System` profile. `packages_file` is downloaded on each
update check and compared to the one of the former download. The box
files are only downloaded again if it has changed, therefore publish
the :file:`.packages` file of each new version of the box along with
it. `container` is the container image of the `Container` profile,
pushed to a container registry, or empty for a box without one. The
box is then used with ``--box-config``:

.. code:: bash

   $ kiwi-ng system boxbuild --box-config my_boxes.yml --list-boxes
   $ kiwi-ng system boxbuild --box-config my_boxes.yml --box mybox kiwi \
       --description kiwi-descriptions/suse/x86_64/suse-leap-16.0 \
       --target-dir /tmp/myimage

.. _db_kiwi_system_boxbuild_import:

Boxes for Airgapped Systems
---------------------------

The standard use case of :command:`kiwi-ng system boxbuild` is to build
in the boxes as provided with {kiwi}. They are built in the Open Build
Service and downloaded on first use, see
:ref:`db_kiwi_system_boxbuild_own_boxes`. On private systems without
access to the internet, these boxes can't be downloaded. Instead, a box
can be built on the system itself and imported for later
:command:`boxbuild` calls, in an airgapped procedure:

1. Build the box from a box image description that uses the
   `supermin` package manager. `supermin` creates the image from the
   packages installed on the build host, no repository is needed. The
   box is therefore identical in distribution, version and
   architecture to the build host, which must be rpm based. All
   packages listed in the :file:`appliance.kiwi` of the box
   description, as well as `supermin`, must be installed on the build
   host, for example from the installation media.

2. Import the results of the box build with ``--import``. This writes
   a box configuration, which refers to the results of the build as
   box files, and fetches the box into the local box cache.

Example box descriptions for this procedure are in the {kiwi} git
repository at :file:`boxes/airgapped`:
:file:`boxes/airgapped/tumbleweed` for an openSUSE Tumbleweed build
host and :file:`boxes/airgapped/fedora` for a Fedora Rawhide build
host. They provide the profiles of a box as described in
:ref:`db_kiwi_system_boxbuild_own_boxes`, and refer to shared files of
the :file:`boxes` directory by symbolic links, therefore build them
from within the git repository. On a system without internet access,
clone the git repository on another system and copy it over.

Building the Box
~~~~~~~~~~~~~~~~

Build the `System` and the `Kernel` profile into one target directory.
The `Container` profile is optional, build it for a box that is used
with ``--container``. With ``--allow-existing-root``, the builds after
the first one reuse the root directory of the former build in the
target directory:

.. code:: bash

   $ git clone https://github.com/OSInside/kiwi
   $ cd kiwi
   $ for profile in System Kernel Container; do
         sudo kiwi-ng --profile ${profile} system build \
             --description boxes/airgapped/tumbleweed \
             --target-dir /tmp/my-box --allow-existing-root
     done

The target directory then contains the box files: the :file:`.qcow2`
disk of the `System` profile, the :file:`.tar.xz` archive with the
kernel and the initrd of the `Kernel` profile and the
:file:`.docker.tar` container archive of the `Container` profile, for
example :file:`TumbleWeed-Box.x86_64-{version}.qcow2`,
:file:`TumbleWeed-Box.x86_64-{version}.tar.xz` and
:file:`TumbleWeed-Box.x86_64-{version}.docker.tar`, where `{version}`
is the `version` of :file:`appliance.kiwi`.

Importing the Box
~~~~~~~~~~~~~~~~~

Import the box from the target directory. This writes the box
configuration :file:`my_boxes.yml` with the box `mybox`, and fetches
the box into the local box cache:

.. code:: bash

   $ kiwi-ng system boxbuild --import /tmp/my-box \
       --box mybox --box-config my_boxes.yml

The box configuration refers to the box files in the target directory.
A new build of the box into the same target directory is copied into
the local box cache on the next update check, a new import is only
needed if the names of the box files changed, for example by a new
`version`. If the target directory contains a container archive, it is
added to the box as well, `container` of the box then refers to it as
local file, for example
`file:///tmp/my-box/TumbleWeed-Box.x86_64-{version}.docker.tar`. With
``--container``, the import requires the container archive and loads
it instead of fetching the VM box:

.. code:: bash

   $ kiwi-ng system boxbuild --import /tmp/my-box --container \
       --box mybox --box-config my_boxes.yml

Instead of a pull from a registry, the container archive is loaded by
:command:`sudo podman load` into the container storage of the root
user, which runs the box containers. The name of the loaded container
image is stored in the box directory of the local box cache. The
container archive is only loaded again if it changed, or if the loaded
image was removed. This requires :command:`sudo`, see
:ref:`root privileges in container mode <db_kiwi_system_boxbuild_container_root>`.

Using the Box
~~~~~~~~~~~~~

The imported box is used with ``--box-config``, like any other box. The
image to build in the box can't use online repositories either, its
packages can for example come from a local repository shared with the
box by ``--shared-path``:

.. code:: bash

   $ kiwi-ng system boxbuild --box-config my_boxes.yml --box mybox kiwi \
       --description my-image --target-dir /tmp/my-image
   $ kiwi-ng system boxbuild --box-config my_boxes.yml --box mybox --container kiwi \
       --description my-image --target-dir /tmp/my-image

.. _db_kiwi_system_boxbuild_env:

Environment
-----------

.. list-table::
   :header-rows: 1
   :widths: 38 62

   * - Variable
     - Description
   * - `KIWI_BOXED_CACHE_DIR`
     - The directory for the boxes. Default: :file:`$HOME/.kiwi_boxes`.

.. _db_kiwi_system_boxbuild_example:

Example
-------

.. code:: bash

   $ git clone https://github.com/OSInside/kiwi-descriptions
   $ kiwi-ng --profile Virtual system boxbuild --box leap kiwi \
       --description kiwi-descriptions/suse/x86_64/suse-leap-16.0 \
       --target-dir /tmp/myimage

A reproducible build, see :ref:`reproducible_builds`:

.. code:: bash

   $ kiwi-ng --profile Virtual system boxbuild --box leap \
       --box-setenv SOURCE_DATE_EPOCH=0 kiwi \
       --description kiwi-descriptions/suse/x86_64/suse-leap-16.0 \
       --target-dir /tmp/myimage
