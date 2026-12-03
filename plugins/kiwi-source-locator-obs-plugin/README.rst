KIWI - Source locator plugin for the Open Build Service
=======================================================

This plugin provides the following URI schemes for the repository
and image sources of a KIWI image description:

``obs://PROJECT/REPOSITORY``
  A repository of the Open Build Service. Outside of the Open Build
  Service it is translated into the download link of the repository on
  the configured download server, see `Configuration`_. Inside of the
  Open Build Service it is
  translated into the location of the repository in the build
  environment.

``obsrepositories:/``
  The repositories the Open Build Service provides in the build
  environment. It can only be used for a build inside of the Open Build
  Service.

Configuration
-------------

The plugin reads its settings from the following files, later files take
precedence:

#. `/usr/share/kiwi/plugins/kiwi-source-locator-obs-plugin.yml` and
   `/usr/share/kiwi/plugins/kiwi-source-locator-obs-plugin.yml.d/*.yml`
#. `/etc/kiwi/plugins/kiwi-source-locator-obs-plugin.yml` and
   `/etc/kiwi/plugins/kiwi-source-locator-obs-plugin.yml.d/*.yml`
#. `~/.config/kiwi/plugins/kiwi-source-locator-obs-plugin.yml`

``download_url``
  URL of the download server of the Open Build Service. Default:
  `http://download.opensuse.org/repositories`

``api_url``
  URL of the API server of the Open Build Service. Default:
  `https://api.opensuse.org`

``public``
  Whether the download server is publicly reachable, which is required
  for repositories with `imageinclude="true"`. Default: `true`

See `kiwi-source-locator-obs-plugin.yml` for an example. These settings
were part of the `obs` section of the KIWI runtime configuration before.

The plugin is registered in the `kiwi.source_locators` entry point group
of KIWI. It is maintained in the KIWI git repository and installed along
with the KIWI packages.
