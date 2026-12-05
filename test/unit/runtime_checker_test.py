import sys
import logging
from unittest.mock import patch, Mock
from pytest import raises, fixture
import pytest

from .test_helper import argv_kiwi_tests, load_description

import kiwi

from kiwi.defaults import Defaults
from kiwi.xml_state import XMLState
from kiwi.runtime_checker import RuntimeChecker
from kiwi.exceptions import KiwiRuntimeError


class TestRuntimeChecker:
    @fixture(autouse=True)
    def inject_fixtures(self, caplog):
        self._caplog = caplog

    def setup(self):
        Defaults.set_platform_name('x86_64')
        Defaults.set_runtime_checker_metadata(
            '../data/runtime_checker_metadata.yml'
        )
        self.xml_state = XMLState(
            load_description('../data/example_runtime_checker_config.xml')
        )
        self.runtime_config = Mock()
        self.runtime_config.get_oci_archive_tool.return_value = 'umoci'
        kiwi.runtime_checker.RuntimeConfig = Mock(
            return_value=self.runtime_config
        )
        self.runtime_checker = RuntimeChecker(self.xml_state)

    def setup_method(self, cls):
        self.setup()

    @patch('kiwi.runtime_checker.Uri')
    def test_check_image_include_repos_publicly_resolvable(self, mock_Uri):
        uri = Mock()
        uri.is_public.return_value = False
        mock_Uri.return_value = uri
        with raises(KiwiRuntimeError):
            self.runtime_checker.check_image_include_repos_publicly_resolvable()

    @patch('kiwi.runtime_checker.Command.run')
    def test_check_target_dir_on_unsupported_filesystem(self, mock_Command_run):
        stat = Mock()
        stat.output = 'bogus'
        mock_Command_run.return_value = stat
        with raises(KiwiRuntimeError):
            self.runtime_checker.check_target_dir_on_unsupported_filesystem(
                '/some/root_dir'
            )

    def test_invalid_target_dir_pointing_to_shared_cache_1(self):
        with raises(KiwiRuntimeError):
            self.runtime_checker.check_target_directory_not_in_shared_cache(
                '/var/cache//kiwi/foo'
            )

    def test_invalid_target_dir_pointing_to_shared_cache_2(self):
        with raises(KiwiRuntimeError):
            self.runtime_checker.check_target_directory_not_in_shared_cache(
                '/var/cache/kiwi'
            )

    @patch('os.getcwd')
    def test_invalid_target_dir_pointing_to_shared_cache_3(self, mock_getcwd):
        mock_getcwd.return_value = '/'
        with raises(KiwiRuntimeError):
            self.runtime_checker.check_target_directory_not_in_shared_cache(
                'var/cache/kiwi'
            )

    def test_invalid_target_dir_pointing_to_shared_cache_4(self):
        with raises(KiwiRuntimeError):
            self.runtime_checker.check_target_directory_not_in_shared_cache(
                '//var/cache//kiwi/foo'
            )

    @patch('os.path.isdir')
    def test_check_dracut_module_versions_compatible_to_kiwi_no_dracut(
        self, mock_os_path_isdir
    ):
        mock_os_path_isdir.return_value = False
        self.runtime_checker.check_dracut_module_versions_compatible_to_kiwi(
            'root_dir'
        )
        # does not raise if no dracut is installed

    @patch('os.listdir')
    @patch('os.path.isdir')
    @patch('kiwi.runtime_checker.Command.run')
    def test_check_dracut_module_versions_compatible_to_kiwi(
        self, mock_Command_run, mock_os_path_isdir, mock_os_listdir
    ):
        mock_os_path_isdir.return_value = True
        command = Mock()
        command.output = '1.2.3-1.2'
        mock_Command_run.return_value = command
        mock_os_listdir.return_value = ['55kiwi-dump']
        package_manager = Mock()
        package_manager.return_value = 'zypper'
        self.xml_state.get_package_manager = package_manager
        with raises(KiwiRuntimeError) as exception_data:
            self.runtime_checker.check_dracut_module_versions_compatible_to_kiwi(
                'root_dir'
            )
        assert "'dracut-kiwi-oem-dump': 'got:1.2.3, need:>=9.20.1'" in str(
            exception_data.value
        )
        mock_Command_run.assert_called_once_with(
            [
                'chroot',
                'root_dir',
                'rpm',
                '-q',
                '--qf',
                '%{VERSION}',
                'dracut-kiwi-oem-dump',
            ]
        )
        package_manager.return_value = 'apt'
        mock_Command_run.reset_mock()
        with raises(KiwiRuntimeError) as exception_data:
            self.runtime_checker.check_dracut_module_versions_compatible_to_kiwi(
                'root_dir'
            )
        assert "'dracut-kiwi-oem-dump': 'got:1.2.3, need:>=9.20.1'" in str(
            exception_data.value
        )
        mock_Command_run.assert_called_once_with(
            [
                'chroot',
                'root_dir',
                'dpkg-query',
                '-W',
                '-f',
                '${Version}',
                'dracut-kiwi-oem-dump',
            ]
        )
        mock_Command_run.side_effect = Exception
        # If the package manager call failed with an exception
        # the expected behavior is the runtime check to just pass
        # because there is no data to operate on. Best guess approach
        with self._caplog.at_level(logging.DEBUG):
            self.runtime_checker.check_dracut_module_versions_compatible_to_kiwi(
                'root_dir'
            )

    def test_valid_target_dir_1(self):
        assert (
            self.runtime_checker.check_target_directory_not_in_shared_cache(
                '/var/cache/kiwi-fast-tmpsystemdir'
            )
            is None
        )

    def test_valid_target_dir_2(self):
        assert (
            self.runtime_checker.check_target_directory_not_in_shared_cache(
                '/foo/bar'
            )
            is None
        )

    def test_check_repositories_configured(self):
        self.xml_state.delete_repository_sections()
        with raises(KiwiRuntimeError):
            self.runtime_checker.check_repositories_configured()

    @patch('kiwi.runtime_checker.Command.run')
    @patch('kiwi.runtime_checker.Path.which')
    def test_check_supermin_used_on_rpm_based_host(
        self, mock_which, mock_command_run
    ):
        # not supermin, nothing to check
        self.runtime_checker.check_supermin_used_on_rpm_based_host()
        mock_which.assert_not_called()

        self.xml_state.get_package_manager = Mock(return_value='supermin')
        mock_which.return_value = None
        with raises(KiwiRuntimeError):
            self.runtime_checker.check_supermin_used_on_rpm_based_host()

        mock_which.return_value = '/usr/bin/supermin'
        mock_command_run.return_value = Mock(
            output='arch/pacman\tnot-detected\n'
            'debian/dpkg\tdetected\n'
            'fedora/rpm\tnot-detected\n'
        )
        with raises(KiwiRuntimeError) as issue:
            self.runtime_checker.check_supermin_used_on_rpm_based_host()
        assert 'debian/dpkg' in str(issue.value)
        mock_command_run.assert_called_with(['supermin', '--list-drivers'])

        mock_command_run.return_value = Mock(
            output='\narch/pacman\tnot-detected\nopensuse/rpm\tdetected\n'
        )
        self.runtime_checker.check_supermin_used_on_rpm_based_host()

    def test_check_package_requests_supported_by_supermin(self):
        self.xml_state.get_bootstrap_collections = Mock(
            return_value=['bootstrap-collection']
        )
        self.xml_state.get_system_collections = Mock(return_value=['base'])
        self.xml_state.get_bootstrap_products = Mock(return_value=[])
        self.xml_state.get_system_products = Mock(return_value=['openSUSE'])
        self.xml_state.get_bootstrap_ignore_packages = Mock(
            return_value=['foo']
        )
        self.xml_state.get_system_ignore_packages = Mock(return_value=['foo'])
        # not supermin, all requests are fine
        self.runtime_checker.check_package_requests_supported_by_supermin()
        self.xml_state.get_package_manager = Mock(return_value='supermin')
        with raises(KiwiRuntimeError) as issue:
            self.runtime_checker.check_package_requests_supported_by_supermin()
        assert '<namedCollection>: base, bootstrap-collection' in str(
            issue.value
        )
        assert '<product>: openSUSE' in str(issue.value)
        assert '<ignore>: foo\n' in str(issue.value)
        self.xml_state.get_bootstrap_collections = Mock(return_value=[])
        self.xml_state.get_system_collections = Mock(return_value=[])
        self.xml_state.get_system_products = Mock(return_value=[])
        self.xml_state.get_bootstrap_ignore_packages = Mock(return_value=[])
        self.xml_state.get_system_ignore_packages = Mock(return_value=[])
        self.runtime_checker.check_package_requests_supported_by_supermin()

    def test_check_repositories_configured_supermin(self):
        self.xml_state.get_package_manager = Mock(return_value='supermin')
        with self._caplog.at_level(logging.WARNING):
            self.runtime_checker.check_repositories_configured()
            assert 'will be ignored' in self._caplog.text
        self._caplog.clear()
        self.xml_state.delete_repository_sections()
        with self._caplog.at_level(logging.WARNING):
            self.runtime_checker.check_repositories_configured()
            assert 'will be ignored' not in self._caplog.text

    def test_check_volume_setup_defines_reserved_labels(self):
        xml_state = XMLState(
            load_description('../data/example_runtime_checker_config.xml'),
            ['vmxSimpleFlavour'],
            'oem',
        )
        runtime_checker = RuntimeChecker(xml_state)
        with raises(KiwiRuntimeError):
            runtime_checker.check_volume_setup_defines_reserved_labels()

    def test_appx_invalid_name(self):
        xml_state = XMLState(
            load_description('../data/example_runtime_checker_config.xml'),
            ['wsl_launcher'],
            'appx',
        )
        runtime_checker = RuntimeChecker(xml_state)
        with raises(KiwiRuntimeError):
            runtime_checker.check_appx_naming_conventions_valid()

    def test_appx_invalid_id(self):
        xml_state = XMLState(
            load_description('../data/example_runtime_checker_config.xml'),
            ['wsl_id'],
            'appx',
        )
        runtime_checker = RuntimeChecker(xml_state)
        with raises(KiwiRuntimeError):
            runtime_checker.check_appx_naming_conventions_valid()

    def test_check_volume_setup_defines_multiple_fullsize_volumes(self):
        with raises(KiwiRuntimeError):
            self.runtime_checker.check_volume_setup_defines_multiple_fullsize_volumes()

    def test_check_volume_setup_has_no_root_definition(self):
        with raises(KiwiRuntimeError):
            self.runtime_checker.check_volume_setup_has_no_root_definition()

    def test_check_partuuid_persistency_type_used_with_mbr(self):
        xml_state = XMLState(
            load_description('../data/example_runtime_checker_config.xml'),
            ['vmxFlavour'],
            'iso',
        )
        runtime_checker = RuntimeChecker(xml_state)
        with raises(KiwiRuntimeError):
            runtime_checker.check_partuuid_persistency_type_used_with_mbr()

    @patch('kiwi.runtime_checker.CommandCapabilities.has_option_in_help')
    def test_check_luksformat_options_valid(self, mock_has_option_in_help):
        mock_has_option_in_help.return_value = False
        with raises(KiwiRuntimeError):
            self.runtime_checker.check_luksformat_options_valid()

    @patch('kiwi.runtime_checker.Path.which')
    def test_check_container_tool_chain_installed(self, mock_which):
        mock_which.return_value = False
        xml_state = XMLState(
            load_description('../data/example_runtime_checker_config.xml'),
            ['docker'],
            'docker',
        )
        runtime_checker = RuntimeChecker(xml_state)
        with raises(KiwiRuntimeError):
            runtime_checker.check_container_tool_chain_installed()

    @patch('kiwi.runtime_checker.Path.which')
    def test_check_container_tool_chain_installed_unknown_tool(
        self, mock_which
    ):
        self.runtime_config.get_oci_archive_tool.return_value = 'budah'
        mock_which.return_value = False
        xml_state = XMLState(
            load_description('../data/example_runtime_checker_config.xml'),
            ['docker'],
            'docker',
        )
        runtime_checker = RuntimeChecker(xml_state)
        with raises(KiwiRuntimeError):
            runtime_checker.check_container_tool_chain_installed()

    @patch('kiwi.runtime_checker.Path.which')
    def test_check_container_tool_chain_installed_buildah(self, mock_which):
        self.runtime_config.get_oci_archive_tool.return_value = 'buildah'
        mock_which.return_value = False
        xml_state = XMLState(
            load_description('../data/example_runtime_checker_config.xml'),
            ['docker'],
            'docker',
        )
        runtime_checker = RuntimeChecker(xml_state)
        with raises(KiwiRuntimeError):
            runtime_checker.check_container_tool_chain_installed()

    @patch('kiwi.runtime_checker.Path.which')
    @patch('kiwi.runtime_checker.CommandCapabilities.check_version')
    def test_check_container_tool_chain_installed_with_version(
        self, mock_cmdver, mock_which
    ):
        mock_which.return_value = True
        mock_cmdver.return_value = False
        xml_state = XMLState(
            load_description('../data/example_runtime_checker_config.xml'),
            ['docker'],
            'docker',
        )
        runtime_checker = RuntimeChecker(xml_state)
        with raises(KiwiRuntimeError):
            runtime_checker.check_container_tool_chain_installed()

    @patch('kiwi.runtime_checker.Path.which')
    @patch('kiwi.runtime_checker.CommandCapabilities.check_version')
    @patch('kiwi.runtime_checker.CommandCapabilities.has_option_in_help')
    def test_check_container_tool_chain_installed_with_multitags(
        self, mock_cmdoptions, mock_cmdver, mock_which
    ):
        mock_which.return_value = True
        mock_cmdver.return_value = True
        mock_cmdoptions.return_value = False
        xml_state = XMLState(
            load_description('../data/example_runtime_checker_config.xml'),
            ['docker'],
            'docker',
        )
        runtime_checker = RuntimeChecker(xml_state)
        with raises(KiwiRuntimeError):
            runtime_checker.check_container_tool_chain_installed()

    @patch('kiwi.runtime_checker.Defaults.get_boot_image_description_path')
    def test_check_consistent_kernel_in_boot_and_system_image(
        self, mock_boot_path
    ):
        mock_boot_path.return_value = '../data'
        xml_state = XMLState(
            load_description('../data/example_runtime_checker_config.xml'),
            ['vmxFlavour'],
            'oem',
        )
        runtime_checker = RuntimeChecker(xml_state)
        with raises(KiwiRuntimeError):
            runtime_checker.check_consistent_kernel_in_boot_and_system_image()

    def test_check_initrd_selection_required(self):
        xml_state = XMLState(
            load_description(
                '../data/example_runtime_checker_no_initrd_system_reference.xml'
            )
        )
        runtime_checker = RuntimeChecker(xml_state)
        with raises(KiwiRuntimeError):
            runtime_checker.check_initrd_selection_required()

    def test_check_boot_description_exists_no_boot_ref(self):
        xml_state = XMLState(
            load_description(
                '../data/example_runtime_checker_no_boot_reference.xml'
            )
        )
        runtime_checker = RuntimeChecker(xml_state)
        with raises(KiwiRuntimeError):
            runtime_checker.check_boot_description_exists()

    def test_check_boot_description_exists_does_not_exist(self):
        xml_state = XMLState(
            load_description(
                '../data/example_runtime_checker_boot_desc_not_found.xml'
            )
        )
        runtime_checker = RuntimeChecker(xml_state)
        with raises(KiwiRuntimeError):
            runtime_checker.check_boot_description_exists()

    def test_check_xen_uniquely_setup_as_server_or_guest_for_ec2(self):
        self.xml_state.build_type.get_firmware = Mock(return_value='ec2')
        self.xml_state.is_xen_server = Mock(return_value=True)
        self.xml_state.is_xen_guest = Mock(return_value=True)
        with raises(KiwiRuntimeError):
            self.runtime_checker.check_xen_uniquely_setup_as_server_or_guest()

    def test_check_efi_fat_image_has_correct_size(self):
        self.xml_state.build_type.get_efifatimagesize = Mock(return_value='200')
        with raises(KiwiRuntimeError):
            self.runtime_checker.check_efi_fat_image_has_correct_size()

    def test_check_xen_uniquely_setup_as_server_or_guest_for_xen(self):
        self.xml_state.build_type.get_firmware = Mock(return_value=None)
        self.xml_state.is_xen_server = Mock(return_value=True)
        self.xml_state.is_xen_guest = Mock(return_value=True)
        with raises(KiwiRuntimeError):
            self.runtime_checker.check_xen_uniquely_setup_as_server_or_guest()

    def test_check_dracut_module_for_disk_overlay_in_package_list(self):
        xml_state = XMLState(
            load_description('../data/example_runtime_checker_config.xml'),
            ['vmxFlavour'],
            'iso',
        )
        xml_state.build_type.get_overlayroot = Mock(return_value=True)
        runtime_checker = RuntimeChecker(xml_state)
        with raises(KiwiRuntimeError):
            runtime_checker.check_dracut_module_for_disk_overlay_in_package_list()

    @pytest.mark.parametrize(
        "tool_name, tool_binary",
        [("isomd5sum", "implantisomd5"), ("checkmedia", "tagmedia")],
    )
    @patch('kiwi.runtime_checker.Path.which')
    @patch('kiwi.runtime_checker.RuntimeConfig')
    def test_check_mediacheck_installed_implantisomd5_missing(
        self, mock_RuntimeConfig, mock_which, tool_name, tool_binary
    ):
        runtime_config = Mock()
        runtime_config.get_iso_media_tag_tool.return_value = tool_name
        mock_RuntimeConfig.return_value = runtime_config

        mock_which.return_value = False
        xml_state = XMLState(
            load_description('../data/example_runtime_checker_config.xml'),
            ['vmxFlavour'],
            'iso',
        )
        runtime_checker = RuntimeChecker(xml_state)
        with raises(KiwiRuntimeError) as rt_err_ctx:
            runtime_checker.check_mediacheck_installed()

        assert (
            f"Required tool {tool_binary} not found in caller environment"
            in str(rt_err_ctx.value)
        )

    @patch('kiwi.runtime_checker.Path.which')
    @patch('kiwi.runtime_checker.RuntimeConfig')
    @patch('kiwi.runtime_checker.FirmWare')
    @patch('kiwi.runtime_checker.CommandCapabilities.check_version')
    def test_check_checkmedia_used_with_msdos_table(
        self,
        mock_CommandCapabilities_check_version,
        mock_FirmWare,
        mock_RuntimeConfig,
        mock_which,
    ):
        mock_CommandCapabilities_check_version.return_value = False
        firmware = Mock()
        firmware.get_partition_table_type.return_value = 'gpt'
        mock_FirmWare.return_value = firmware
        runtime_config = Mock()
        runtime_config.get_iso_media_tag_tool.return_value = 'checkmedia'
        mock_RuntimeConfig.return_value = runtime_config
        mock_which.return_value = True
        xml_state = XMLState(
            load_description('../data/example_runtime_checker_config.xml'),
            ['vmxFlavour'],
            'iso',
        )
        runtime_checker = RuntimeChecker(xml_state)
        with raises(KiwiRuntimeError) as runtime_context:
            runtime_checker.check_checkmedia_used_with_msdos_table()

        assert (
            'ISO media tag tool tagmedia < v6.6 does not support gpt'
            in format(runtime_context)
        )

    def test_check_dracut_module_for_live_iso_in_package_list(self):
        xml_state = XMLState(
            load_description('../data/example_runtime_checker_config.xml'),
            ['vmxFlavour'],
            'iso',
        )
        runtime_checker = RuntimeChecker(xml_state)
        with raises(KiwiRuntimeError):
            runtime_checker.check_dracut_module_for_live_iso_in_package_list()

    def test_check_dracut_module_for_disk_oem_in_package_list(self):
        xml_state = XMLState(
            load_description('../data/example_runtime_checker_config.xml'),
            ['vmxFlavour'],
            'oem',
        )
        runtime_checker = RuntimeChecker(xml_state)
        with raises(KiwiRuntimeError):
            runtime_checker.check_dracut_module_for_disk_oem_in_package_list()

    def test_check_dracut_module_for_oem_install_in_package_list(self):
        xml_state = XMLState(
            load_description('../data/example_runtime_checker_config.xml'),
            ['vmxFlavour'],
            'oem',
        )
        runtime_checker = RuntimeChecker(xml_state)
        with raises(KiwiRuntimeError):
            runtime_checker.check_dracut_module_for_oem_install_in_package_list()

    def test_check_volume_label_used_with_lvm(self):
        with raises(KiwiRuntimeError):
            self.runtime_checker.check_volume_label_used_with_lvm()

    def test_check_swap_name_used_with_lvm(self):
        xml_state = XMLState(
            load_description('../data/example_runtime_checker_config.xml'),
            ['vmxFlavour'],
            'oem',
        )
        runtime_checker = RuntimeChecker(xml_state)
        with raises(KiwiRuntimeError):
            runtime_checker.check_swap_name_used_with_lvm()

    def test_check_preferences_data_no_version(self):
        xml_state = XMLState(
            load_description('../data/example_runtime_checker_config.xml'),
            ['docker'],
            'docker',
        )
        runtime_checker = RuntimeChecker(xml_state)
        with raises(KiwiRuntimeError):
            runtime_checker.check_image_version_provided()

    def test_check_image_type_unique(self):
        xml_state = XMLState(
            load_description(
                '../data/example_runtime_checker_conflicting_types.xml'
            )
        )
        runtime_checker = RuntimeChecker(xml_state)
        with raises(KiwiRuntimeError):
            runtime_checker.check_image_type_unique()

    def test_check_include_references_unresolvable(self):
        xml_state = XMLState(
            load_description(
                '../data/example_runtime_checker_include_nested_reference.xml'
            )
        )
        runtime_checker = RuntimeChecker(xml_state)
        with raises(KiwiRuntimeError):
            runtime_checker.check_include_references_unresolvable()

    def test_check_bootloader_env_compatible_with_loader(self):
        self.xml_state.get_build_type_bootloader_name = Mock(
            return_value='systemd_boot'
        )
        self.xml_state.get_build_type_bootloader_environment_variables = Mock(
            return_value=['some']
        )
        with raises(KiwiRuntimeError):
            self.runtime_checker.check_bootloader_env_compatible_with_loader()

    def test_check_kernel_flavor_supported(self):
        xml_data = load_description('../data/example_kernel_flavor_config.xml')
        for profile in ['flavor', 'noFlavor']:
            RuntimeChecker(
                XMLState(xml_data, [profile])
            ).check_kernel_flavor_supported()
        with raises(KiwiRuntimeError) as issue:
            RuntimeChecker(
                XMLState(xml_data, ['flavorKiwiInitrd'])
            ).check_kernel_flavor_supported()
        assert 'require the dracut initrd system' in str(issue.value)
        with raises(KiwiRuntimeError) as issue:
            RuntimeChecker(
                XMLState(xml_data, ['flavorUKI'])
            ).check_kernel_flavor_supported()
        assert 'not supported with UKI' in str(issue.value)
        xml_state = XMLState(xml_data, ['flavor'])
        xml_state.get_build_type_bootloader_name = Mock(return_value='zipl')
        xml_state.get_host_key_certificates = Mock(
            return_value=[{'hkd_cert': ['host.crt']}]
        )
        with raises(KiwiRuntimeError) as issue:
            RuntimeChecker(xml_state).check_kernel_flavor_supported()
        assert 'not supported with zipl secure execution' in str(issue.value)
        # secure execution through grub is not affected
        xml_state.get_build_type_bootloader_name = Mock(
            return_value='grub2_s390x_emu'
        )
        RuntimeChecker(xml_state).check_kernel_flavor_supported()

    def test_check_kernel_flavors_installed(self, tmp_path):
        xml_data = load_description('../data/example_kernel_flavor_config.xml')
        runtime_checker = RuntimeChecker(XMLState(xml_data, ['flavor']))
        with raises(KiwiRuntimeError) as issue:
            runtime_checker.check_kernel_flavors_installed(str(tmp_path))
        assert 'kernel flavor(s): rt, default' in str(issue.value)
        assert 'kernel versions are:\nnone' in str(issue.value)
        for version in ['6.4.0-1-default', '6.4.0-1-64kb']:
            modules_dir = tmp_path / 'lib' / 'modules' / version
            modules_dir.mkdir(parents=True)
            (modules_dir / 'vmlinuz').touch()
        with raises(KiwiRuntimeError) as issue:
            runtime_checker.check_kernel_flavors_installed(str(tmp_path))
        assert 'kernel flavor(s): rt\n' in str(issue.value)
        assert '6.4.0-1-64kb, 6.4.0-1-default' in str(issue.value)
        modules_dir = tmp_path / 'lib' / 'modules' / '6.4.0-2-rt'
        modules_dir.mkdir(parents=True)
        (modules_dir / 'vmlinuz').touch()
        runtime_checker.check_kernel_flavors_installed(str(tmp_path))
        # nothing to check without kernel flavors
        RuntimeChecker(
            XMLState(xml_data, ['noFlavor'])
        ).check_kernel_flavors_installed(str(tmp_path / 'none'))

    def test_check_package_in_list(self):
        assert RuntimeChecker._package_in_list(['a', 'b'], ['b']) == 'b'
        assert RuntimeChecker._package_in_list(['a', 'b'], ['c']) == ''

    def teardown(self):
        sys.argv = argv_kiwi_tests

    def teardown_method(self, cls):
        self.teardown()
