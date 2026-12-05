from unittest.mock import Mock
from pytest import raises

from kiwi.repository.supermin import RepositorySupermin

from kiwi.exceptions import KiwiRepositorySetupError


class TestRepositorySupermin:
    def setup(self):
        root_bind = Mock()
        root_bind.root_dir = '/root-dir'
        root_bind.shared_location = '/shared-dir'
        self.repo = RepositorySupermin(root_bind)

    def setup_method(self, cls):
        self.setup()

    def test_runtime_config(self):
        assert self.repo.runtime_config()['command_env']['LANG'] == 'C'

    def test_add_repo(self):
        with raises(KiwiRepositorySetupError):
            self.repo.add_repo('some', 'https://some')

    def test_noop_methods(self):
        self.repo.setup_package_database_configuration()
        self.repo.use_default_location()
        self.repo.import_trusted_keys(['key'])
        self.repo.delete_repo('some')
        self.repo.delete_all_repos()
        self.repo.delete_repo_cache('some')
        self.repo.cleanup_unused_repos()
