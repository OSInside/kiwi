from unittest.mock import Mock

from pytest import mark, raises

from kiwi.exceptions import KiwiDescriptionInvalid
from kiwi.xml_state import XMLState
from kiwi.defaults import Defaults
from .test_helper import load_description


@mark.parametrize(
    'selector, profiles, expected',
    [
        (None, [], True),
        ('', [], True),
        (None, ['Cloud'], True),
        ('Cloud', ['Cloud'], True),
        ('Cloud', ['Cloud-sap'], False),
        ('Cloud,VMware', ['VMware'], True),
        ('Cloud,VMware', ['Other'], False),
        ('Cloud, VMware', ['VMware'], False),
        ('Cloud', [], False),
        ('*-sap', ['Cloud-sap'], True),
        ('*-sap', ['Cloud'], False),
        ('Cloud*', ['Cloud'], True),
        ('ppc64le-*-sap', ['ppc64le-512-raw-sap'], True),
        ('*-sap', ['Cloud-SAP'], False),
        ('Cloud.*', ['Cloud.foo'], True),
        ('Cloud.*', ['Cloud-foo'], False),
        ('A?*', ['A?b'], True),
        ('A?*', ['Ab'], False),
        ('A[1]*', ['A[1]x'], True),
        ('A[1]*', ['A1x'], False),
        ('!Cloud', ['Cloud'], False),
        ('!Cloud', ['VMware'], True),
        ('!*-sap', ['VMware'], True),
        ('!*-sap', ['VMware-sap'], False),
        ('!Cloud,!VMware', ['VMware'], False),
        ('!Cloud,!VMware', ['Other'], True),
        ('Cloud*,!*-sap', ['Cloud'], True),
        ('Cloud*,!*-sap', ['Cloud-sap'], False),
        ('Cloud*,!*-sap', ['VMware'], False),
        ('Cloud*,!*-sap', ['Cloud', 'VMware-sap'], False),
        ('!*-sap,Cloud*', ['Cloud', 'VMware-sap'], False),
        ('!*-sap', ['Cloud', 'VMware-sap'], False),
        ('*', ['Cloud'], True),
        ('!*', ['Cloud'], False),
        ('*', [], False),
        ('!*-sap', [], False),
    ],
)
def test_profile_selector(selector, profiles, expected):
    assert XMLState._matches_profiles(selector, profiles) is expected


@mark.parametrize(
    'selector',
    ['!', '!!Cloud', 'Cloud*,', ',!Cloud', 'Cloud*, !Cloud', '! Cloud'],
)
def test_invalid_profile_selector(selector):
    with raises(KiwiDescriptionInvalid):
        XMLState._matches_profiles(selector, ['Cloud'])


def test_profiled_sections_keep_order():
    state = object.__new__(XMLState)
    state.profiles = ['Cloud']
    sections = []
    for selector in (None, '*-sap', 'Cloud', '!*-sap', 'Cloud*'):
        section = Mock()
        section.get_profiles.return_value = selector
        sections.append(section)
    assert state._profiled(sections) == [
        sections[0],
        sections[2],
        sections[3],
        sections[4],
    ]


def test_profiled_build_types():
    state = object.__new__(XMLState)
    state.xml_data = Mock()
    state.preferences_matches_host_architecture = Mock(return_value=True)
    preferences = []
    for selector, image in [
        (None, 'iso'),
        ('Cloud*', 'oem'),
        ('!*-sap', 'docker'),
        ('*-sap', 'pxe'),
    ]:
        section = Mock()
        section.get_profiles.return_value = selector
        image_type = Mock()
        image_type.get_image.return_value = image
        section.get_type.return_value = [image_type]
        preferences.append(section)
    state.xml_data.get_preferences.return_value = preferences
    assert state._get_profiled_build_types(['Cloud']) == ['oem', 'docker']
    assert state._get_profiled_build_types(['Cloud-sap']) == ['oem', 'pxe']
    assert state._get_profiled_build_types(['Cloud'], 'oem') == ['oem']
    state.preferences_matches_host_architecture.return_value = False
    assert state._get_profiled_build_types(['Cloud']) == []


def test_profile_selectors_with_inherited_profiles():
    Defaults.set_platform_name('x86_64')
    xml_data = load_description('../data/example_config.xml')
    state = XMLState(xml_data, ['composedProfile'])
    assert 'xenDomUFlavour' in state.profiles
    assert state._matches_profiles('xenDom*', state.profiles)
    assert not state._matches_profiles('!xenDom*', state.profiles)


def test_profile_selectors_with_package_sections():
    Defaults.set_platform_name('x86_64')
    xml_data = load_description('../data/example_config.xml')
    for section in xml_data.get_packages():
        if section.get_type() == 'bootstrap':
            section.set_profiles('!xenDom*')
        if section.get_profiles() == 'vmxFlavour':
            section.set_profiles('vmx*,!xenDom*')
    state = XMLState(xml_data, ['vmxFlavour'])
    assert 'filesystem' in state.get_bootstrap_packages()
    assert 'kernel-default' in state.get_system_packages()
    state = XMLState(xml_data, ['xenDomUFlavour'])
    assert 'filesystem' not in state.get_bootstrap_packages()
    assert 'kernel-default' not in state.get_system_packages()
