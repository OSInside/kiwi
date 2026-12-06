import os
import tarfile
import yaml
from unittest.mock import patch
from pytest import raises

from kiwi.boxbuild.box_import import BoxImport
from kiwi.boxbuild.box_download import BoxDownload
from kiwi.exceptions import (
    KiwiBoxConfigError,
    KiwiBoxImportError,
    KiwiBoxSignatureError,
)

SYSTEM = 'My-Box.x86_64-1.1.1.qcow2'
KERNEL = 'My-Box.x86_64-1.1.1.tar.xz'
CONTAINER = 'My-Box.x86_64-1.1.1.docker.tar'


class TestBoxImport:
    def _create_results(self, results, files=(SYSTEM, KERNEL)):
        """
        Create kiwi build results of a box in the given directory.
        The kernel tarball contains the kernel and initrd like the
        result of a kiwi pxe image build
        """
        results.mkdir(exist_ok=True)
        for name in files:
            if name == KERNEL:
                payload = results / 'payload'
                payload.mkdir(exist_ok=True)
                for member in ['My-Box-6.1.kernel', 'My-Box.initrd']:
                    (payload / member).write_text(member)
                with tarfile.open(results / name, 'w:xz') as tar:
                    for member in ['My-Box-6.1.kernel', 'My-Box.initrd']:
                        tar.add(payload / member, arcname=member)
            else:
                (results / name).write_text(name)
        # further results of a kiwi build are ignored
        (results / 'My-Box.x86_64-1.1.1.packages').write_text('packages')
        (results / 'kiwi.result.json').write_text('{}')
        (results / 'build').mkdir(exist_ok=True)

    def _read_config(self, config_file):
        with open(config_file) as config:
            return yaml.safe_load(config)

    def test_import_dir_not_found(self, tmp_path):
        with raises(KiwiBoxImportError):
            BoxImport('mybox', str(tmp_path / 'missing'), 'x86_64')

    def test_box_files_missing(self, tmp_path):
        self._create_results(tmp_path / 'results', files=[KERNEL])
        with raises(KiwiBoxImportError) as issue:
            BoxImport('mybox', str(tmp_path / 'results'), 'x86_64')
        assert '.qcow2' in str(issue.value)

    def test_box_files_ambiguous(self, tmp_path):
        self._create_results(
            tmp_path / 'results', files=[SYSTEM, KERNEL, 'Other.tar']
        )
        with raises(KiwiBoxImportError) as issue:
            BoxImport('mybox', str(tmp_path / 'results'), 'x86_64')
        assert 'Other.tar' in str(issue.value)

    def test_write_config_defaults(self, tmp_path):
        self._create_results(tmp_path / 'results')
        config_file = str(tmp_path / 'my_boxes.yml')
        with patch('platform.machine', return_value='x86_64'):
            BoxImport('mybox', str(tmp_path / 'results')).write_config(
                config_file
            )
        assert self._read_config(config_file) == {
            'box': [
                {
                    'name': 'mybox',
                    'mem_mb': '4G',
                    'processors': 1,
                    'console': 'hvc0',
                    'arch': [
                        {
                            'name': 'x86_64',
                            'cmdline': ['root=LABEL=ROOT'],
                            'source': f'dir://{tmp_path}/results',
                            'boxfiles': [KERNEL, SYSTEM],
                            'boxchecksums': [],
                            'container': '',
                            'use_initrd': True,
                        }
                    ],
                }
            ]
        }

    def test_write_config_options(self, tmp_path):
        self._create_results(tmp_path / 'results')
        config_file = str(tmp_path / 'my_boxes.yml')
        BoxImport('mybox', str(tmp_path / 'results'), 'aarch64').write_config(
            config_file, ram='8G', smp='2', console='ttyAMA0'
        )
        box = self._read_config(config_file)['box'][0]
        assert box['mem_mb'] == '8G'
        assert box['processors'] == 2
        assert box['console'] == 'ttyAMA0'
        assert box['arch'][0]['name'] == 'aarch64'

    def test_write_config_invalid_smp(self, tmp_path):
        self._create_results(tmp_path / 'results')
        box_import = BoxImport('mybox', str(tmp_path / 'results'), 'x86_64')
        with raises(KiwiBoxImportError):
            box_import.write_config(str(tmp_path / 'my_boxes.yml'), smp='a')

    def test_write_config_invalid_arch(self, tmp_path):
        self._create_results(tmp_path / 'results')
        config_file = tmp_path / 'my_boxes.yml'
        box_import = BoxImport('mybox', str(tmp_path / 'results'), 'i586')
        with raises(KiwiBoxImportError):
            box_import.write_config(str(config_file))
        assert not config_file.exists()

    def test_write_config_existing_file(self, tmp_path):
        self._create_results(tmp_path / 'results')
        config_file = str(tmp_path / 'my_boxes.yml')
        BoxImport('other', str(tmp_path / 'results'), 'x86_64').write_config(
            config_file
        )
        BoxImport('mybox', str(tmp_path / 'results'), 'x86_64').write_config(
            config_file
        )
        BoxImport('mybox', str(tmp_path / 'results'), 'aarch64').write_config(
            config_file
        )
        # import of the same box and arch replaces the arch config
        BoxImport('mybox', str(tmp_path / 'results'), 'x86_64').write_config(
            config_file, ram='8G'
        )
        boxes = self._read_config(config_file)['box']
        assert [box['name'] for box in boxes] == ['other', 'mybox']
        assert boxes[1]['mem_mb'] == '8G'
        assert [arch['name'] for arch in boxes[1]['arch']] == [
            'x86_64',
            'aarch64',
        ]

    def test_write_config_existing_box_keeps_cmdline(self, tmp_path):
        self._create_results(tmp_path / 'results')
        config_file = tmp_path / 'my_boxes.yml'
        BoxImport('mybox', str(tmp_path / 'results'), 'x86_64').write_config(
            str(config_file)
        )
        config = self._read_config(config_file)
        arch = config['box'][0]['arch'][0]
        arch['cmdline'] = ['root=/dev/vda3']
        arch['packages_file'] = 'My-Box.packages'
        config_file.write_text(yaml.safe_dump(config))
        BoxImport('mybox', str(tmp_path / 'results'), 'x86_64').write_config(
            str(config_file)
        )
        arch = self._read_config(config_file)['box'][0]['arch'][0]
        assert arch['cmdline'] == ['root=/dev/vda3']
        assert 'packages_file' not in arch

    def test_container_archive_is_no_kernel_tarball(self, tmp_path):
        self._create_results(
            tmp_path / 'results', files=[SYSTEM, KERNEL, CONTAINER]
        )
        box_import = BoxImport('mybox', str(tmp_path / 'results'), 'x86_64')
        assert box_import.kernel == KERNEL
        assert box_import.container == CONTAINER

    def test_container_archive_missing(self, tmp_path):
        self._create_results(tmp_path / 'results')
        with raises(KiwiBoxImportError) as issue:
            BoxImport(
                'mybox', str(tmp_path / 'results'), 'x86_64', container=True
            )
        assert '.docker.tar' in str(issue.value)

    def test_write_config_container(self, tmp_path):
        results = tmp_path / 'results'
        self._create_results(results, files=[CONTAINER])
        config_file = str(tmp_path / 'my_boxes.yml')
        BoxImport('mybox', str(results), 'x86_64', container=True).write_config(
            config_file
        )
        assert self._read_config(config_file)['box'][0]['arch'] == [
            {
                'name': 'x86_64',
                'cmdline': ['root=LABEL=ROOT'],
                'source': f'dir://{results}',
                'boxfiles': [],
                'boxchecksums': [],
                'container': f'file://{results}/{CONTAINER}',
                'use_initrd': True,
            }
        ]

    def test_write_config_container_incomplete_vm_files(self, tmp_path):
        results = tmp_path / 'results'
        self._create_results(results, files=[SYSTEM, CONTAINER])
        box_import = BoxImport('mybox', str(results), 'x86_64', container=True)
        # the incomplete VM box files are not imported
        assert box_import.system == ''
        assert box_import.kernel == ''
        assert box_import.container == CONTAINER

    def test_write_config_vm_and_container_imports_are_merged(self, tmp_path):
        vm_results = tmp_path / 'vm'
        container_results = tmp_path / 'container'
        self._create_results(vm_results)
        self._create_results(container_results, files=[CONTAINER])
        config_file = str(tmp_path / 'my_boxes.yml')
        BoxImport('mybox', str(vm_results), 'x86_64').write_config(config_file)
        BoxImport(
            'mybox', str(container_results), 'x86_64', container=True
        ).write_config(config_file)
        arch = self._read_config(config_file)['box'][0]['arch'][0]
        assert arch['source'] == f'dir://{vm_results}'
        assert arch['boxfiles'] == [KERNEL, SYSTEM]
        assert arch['container'] == f'file://{container_results}/{CONTAINER}'
        # a new VM import keeps the container
        BoxImport('mybox', str(vm_results), 'x86_64').write_config(config_file)
        arch = self._read_config(config_file)['box'][0]['arch'][0]
        assert arch['container'] == f'file://{container_results}/{CONTAINER}'

    def test_write_config_existing_file_invalid(self, tmp_path):
        self._create_results(tmp_path / 'results')
        config_file = tmp_path / 'my_boxes.yml'
        config_file.write_text('box: no-list')
        with raises(KiwiBoxConfigError):
            BoxImport(
                'mybox', str(tmp_path / 'results'), 'x86_64'
            ).write_config(str(config_file))
        assert config_file.read_text() == 'box: no-list'

    def test_import_and_fetch(self, tmp_path):
        results = tmp_path / 'results'
        cache = tmp_path / 'cache'
        cache.mkdir()
        self._create_results(results)
        config_file = str(tmp_path / 'my_boxes.yml')
        BoxImport('mybox', str(results), 'x86_64').write_config(config_file)
        with patch.dict('os.environ', {'KIWI_BOXED_CACHE_DIR': str(cache)}):
            box = BoxDownload('mybox', 'x86_64', config_file)
            vm_setup = box.fetch(update_check=True, snapshot=True)
            box_dir = cache / 'mybox'
            assert vm_setup.system == f'{box_dir}/{SYSTEM}'
            assert vm_setup.kernel == f'{box_dir}/kernel.x86_64'
            assert vm_setup.initrd == f'{box_dir}/initrd.x86_64'
            assert vm_setup.append == 'console=hvc0 root=LABEL=ROOT'
            assert vm_setup.ram == '4G'
            assert vm_setup.smp == 1
            assert (box_dir / SYSTEM).read_text() == SYSTEM
            assert (box_dir / 'kernel.x86_64').read_text() == (
                'My-Box-6.1.kernel'
            )
            assert (box_dir / 'initrd.x86_64').read_text() == 'My-Box.initrd'

            # unchanged box files in the source directory are not copied
            # again, also if the box was changed without snapshot mode
            (box_dir / SYSTEM).write_text('changed in box')
            BoxDownload('mybox', 'x86_64', config_file).fetch()
            assert (box_dir / SYSTEM).read_text() == 'changed in box'

            # a new build of the box in the source directory is copied
            (results / SYSTEM).write_text('rebuild')
            os.utime(results / SYSTEM, ns=(0, 0))
            BoxDownload('mybox', 'x86_64', config_file).fetch()
            assert (box_dir / SYSTEM).read_text() == 'rebuild'

            # without the source directory the box from the cache
            # is used
            for name in os.listdir(results):
                if os.path.isfile(results / name):
                    os.unlink(results / name)
            BoxDownload('mybox', 'x86_64', config_file).fetch()
            assert (box_dir / SYSTEM).read_text() == 'rebuild'

    def test_fetch_local_source_with_checksums_is_verified(self, tmp_path):
        results = tmp_path / 'results'
        cache = tmp_path / 'cache'
        cache.mkdir()
        self._create_results(results)
        (results / f'{SYSTEM}.sha256').write_text('sum')
        (results / f'{SYSTEM}.sha256.asc').write_text('signature')
        config_file = tmp_path / 'my_boxes.yml'
        BoxImport('mybox', str(results), 'x86_64').write_config(
            str(config_file)
        )
        config = self._read_config(config_file)
        config['box'][0]['arch'][0]['boxchecksums'] = [f'{SYSTEM}.sha256']
        config_file.write_text(yaml.safe_dump(config))
        with patch.dict('os.environ', {'KIWI_BOXED_CACHE_DIR': str(cache)}):
            # no keyring next to the config file
            with raises(KiwiBoxSignatureError):
                BoxDownload('mybox', 'x86_64', str(config_file)).fetch()
        assert not (cache / 'mybox' / SYSTEM).exists()
