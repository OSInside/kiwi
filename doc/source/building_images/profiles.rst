.. _image-profiles:

Profiles
========

.. sidebar:: Abstract

   This page describes profiles, which build variants of an image from
   one image description.

A profile is a named set of settings, used in addition to the settings
which do not belong to a profile. Profiles build variants of an image
from one image description, for example the same disk image for
different virtualization platforms.

.. figure:: ../.images/profiles.svg
   :align: center
   :alt: Building with the QEMU profile uses the settings without a profile, the settings of the QEMU profile and the settings of the VM profile, which QEMU requires. The settings of the VMWare profile are not used.

   The settings used for a build with the `QEMU` profile.

Diagram description:
   The image description contains settings without a `profiles`
   attribute and settings for the profiles `VM`, `QEMU` and `VMWare`. A
   build with `--profile QEMU` uses the settings without a profile, the
   settings of `QEMU`, and the settings of `VM`, which `QEMU` requires.
   The settings of `VMWare` are not used.

Profiles are declared with `profile` elements in the `profiles` section.
Each profile has a `name`, used to select it, and a `description` for
documentation purposes. Elements which support the `profiles` attribute,
such as `preferences`, `packages`, `repository` or `users`, are selected
using a comma-separated list of profile selectors. A profile includes
the settings of other profiles with `requires` elements:

.. code:: xml

   <image schemaversion="{schema_version}" name="{exc_image_base_name}">
       <profiles>
           <profile name="VM" description="virtual machine"/>
           <profile name="QEMU" description="virtual machine for QEMU">
               <requires profile="VM"/>
           </profile>
           <profile name="VMWare" description="virtual machine for VMWare">
               <requires profile="VM"/>
           </profile>
       </profiles>
       <preferences>
           <version>15.0</version>
           <packagemanager>zypper</packagemanager>
       </preferences>
       <preferences profiles="QEMU">
           <type image="oem" format="qcow2" filesystem="ext4"/>
       </preferences>
       <preferences profiles="VMWare">
           <type image="oem" format="vmdk" filesystem="ext4"/>
       </preferences>
   </image>

The profile to build is selected on the command line with the global
`--profile` option, which can be given multiple times. A profile with
the attribute `import="true"` is used if no profile is selected. For
details, see :ref:`building-build-with-profiles`.

Profile selectors
-----------------

A plain name matches a profile exactly. The ``*`` wildcard matches zero
or more characters, and a leading ``!`` excludes a matching profile.
Matching is case-sensitive. Use commas without spaces to separate
selectors. For example:

.. code:: xml

   <packages type="bootstrap" profiles="*-sap">
       <package name="SLES_SAP-release"/>
   </packages>
   <packages type="bootstrap" profiles="!*-sap">
       <package name="SLES-release"/>
   </packages>

At least one positive selector must match if positive selectors are
present. If there are only negative selectors, the section is selected
unless one of them matches. An exclusion always wins, even when another
active profile matches a positive selector. For example,
``Cloud*,!*-sap`` matches ``Cloud`` but not ``Cloud-sap``.

Selectors are evaluated against the active profile list, including
required profiles. Sections with selectors are not used when no profile
is active. Sections without the attribute (or with an empty attribute)
are still used in every build. Empty entries in an operator expression,
a bare ``!``, repeated leading NOT operators and spaces around
selectors or immediately after ``!`` are invalid.

The operators are reserved in section selectors; do not use ``*`` or
leading ``!`` in profile names. Profile declarations, ``--profile`` and
``requires`` still use concrete names, not selector expressions. The
legacy KIWI initrd kernel consistency check still expects a dedicated
package section with the exact kernel profile name.

For OBS builds, the OBS dependency parser must also support this syntax
before a description using these operators can be used.
