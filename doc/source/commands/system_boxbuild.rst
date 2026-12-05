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
   kiwi-ng system boxbuild --import <file> --box <name> \
       --box-config <file> [options]
   kiwi-ng system boxbuild --import <file> --container --box <name> \
       --box-config <file>
   kiwi-ng system boxbuild --list-boxes

`<build options>` are the options of `kiwi-ng system build`, with
``--description`` and ``--target-dir`` required. Of the global options,
``--debug``, ``--type``, ``--profile`` and ``--kiwi-file`` are passed on
to the build in the box. ``--`` is accepted instead of `kiwi`, as in the
former `kiwi-boxed-plugin`.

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
     - The box to build in. With ``--fetch``, the box to fetch, with
       ``--import``, the name of the imported box.
   * - ``--fetch``
     - Fetch the box given by ``--box`` into the local box cache,
       :file:`$HOME/.kiwi_boxes` or the directory set by
       `KIWI_BOXED_CACHE_DIR`, without building.
       The box is downloaded, or updated if a new version is available,
       and verified as for a build, see
       :ref:`db_kiwi_system_boxbuild_verification`. This allows to
       prepare a box for a later build without network access, with
       ``--no-update-check``. The ``--box-config`` and architecture
       options apply. With ``--container``, the box container is pulled
       by podman instead. Mutually exclusive with ``--import``.
   * - ``--import <file>``
     - Import a box system image in qcow2 format into the local box
       cache without building and add it to the box configuration file,
       see :ref:`db_kiwi_system_boxbuild_import`. Requires ``--box`` and
       ``--box-config``. With ``--container``, the file is an OCI
       container archive, loaded by `sudo podman load -i <file>`, and
       the loaded image is added as box container instead. Mutually
       exclusive with ``--fetch``.
   * - ``--list-boxes``
     - List the available boxes.
   * - ``--box-config <file>``
     - The box configuration file. Its keyring is the file of the same
       name with the `.gpg` suffix, see
       :ref:`db_kiwi_system_boxbuild_verification`. Default: the box
       configuration and keyring that come with {kiwi}.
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
   * - ``--no-update-check``
     - Do not check for a new version of the box.
   * - ``--no-snapshot``
     - Write into the disk of the box, which keeps for example the
       package cache for later builds. Changes of ``--kiwi-version`` or
       ``--kiwi-git`` stay in the box. A box update discards them.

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
     - The number of CPUs. Default: 4.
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
when it is downloaded. A box imported by ``--import`` is not verified,
see :ref:`db_kiwi_system_boxbuild_import`.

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
  settings determine the partition layout, and the root partition must
  match the `root=` option of the `cmdline` of the box, for example
  :file:`/dev/vda3` for `x86_64` with UEFI firmware, :file:`/dev/vda2`
  for `aarch64` and :file:`/dev/vda1` for `s390x` without a boot
  partition.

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
  and ``--kiwi-git``. :file:`images.sh` is shared by all boxes and is
  located in the :file:`boxes` directory.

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
downloaded by HTTP or HTTPS, a local directory is not supported as
`source` of a box. Then add the box to your box configuration file
:file:`my_boxes.yml`, next to its keyring :file:`my_boxes.gpg`:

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

Importing a Box
---------------

A box which is not available for download, for example on a host
without network access, is imported from its system image in qcow2
format, the image of the `System` profile of a box description:

.. code:: bash

   $ kiwi-ng system boxbuild --import My-Box.x86_64-System.qcow2 \
       --box mybox --box-config my_boxes.yml

The system image is copied to the local box cache, and the kernel and
initrd are extracted from the :file:`/boot` directory of its root
partition, which is the partition with the filesystem label `ROOT`.
This connects the image read-only to a network block device by
`qemu-nbd` and requires `sudo` permissions. Boxes are built with grub
and without a boot partition, the kernel command line of the box is
therefore taken from the grub config on the root partition,
:file:`/boot/grub2/grub.cfg` or :file:`/boot/grub/grub.cfg`. These are
the options of the `linux` command of the menu entry for the kernel,
or with the boot loader spec (`blscfg`), the `options` of the loader
entry for the kernel in :file:`/boot/loader/entries`. The `console`
options are not taken over, the box console is set by boxbuild, nor
are options which use a grub variable. Without a `root` option, the
partition labeled `ROOT` is set as root device, for example
`root=/dev/vda3`. The box is then added to
the box configuration file given by ``--box-config``, which is created
if it does not exist. Its architecture is the host architecture, or
the one selected by an architecture option:

.. code:: yaml

   box:
   - name: mybox
     mem_mb: 8096M
     processors: 4
     console: hvc0
     arch:
     - name: x86_64
       cmdline:
       - root=UUID=041cfbc5-f9df-4c92-adb9-6afe68645ede
       boxfiles:
       - My-Box.x86_64-System.qcow2
       use_initrd: true

The file is written as new, comments in it are not kept. A box without
`source` is an imported box: it is used from the local box cache as
it is, it is not downloaded and not verified, the responsibility for
its integrity is with the user who imports it. Importing the box again
replaces its system image and kernel command line. A box which is
configured for download in the box configuration file can't be
replaced by an import, choose another box name. The box is then
used with ``--box-config``:

.. code:: bash

   $ kiwi-ng system boxbuild --box-config my_boxes.yml --box mybox kiwi \
       --description kiwi-descriptions/suse/x86_64/suse-leap-16.0 \
       --target-dir /tmp/myimage

A container box is imported from an OCI container archive by
``--import`` with ``--container``:

.. code:: bash

   $ kiwi-ng system boxbuild --import my-box.oci.tar --container \
       --box mybox --box-config my_boxes.yml

The archive is loaded by `sudo podman load -i <file>` and must contain
exactly one image. The name podman reports for the loaded image is
added as `container` of the box for the host architecture, the
architecture options are not supported. A box can be imported as
virtual machine and as container under the same name, the settings of
both imports are kept in its entry, and importing the container again
replaces it. The box is then used with ``--box-config`` and
``--container``.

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
