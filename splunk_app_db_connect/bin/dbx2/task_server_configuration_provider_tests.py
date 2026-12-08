import pytest
import os
from dbx2.task_server_configuration_provider import TaskServerConfigurationProvider


@pytest.fixture
def provider():
    return TaskServerConfigurationProvider()


def test_get_configuration_fips_enabled(provider, monkeypatch):
    # given
    monkeypatch.setattr(os.path, "exists", lambda path: True)
    monkeypatch.setattr(
        "builtins.open",
        lambda file_path, mode: TaskServerYml(
            """
        fipsEnabled: true
        """
        ),
    )

    # when
    fips_enabled = provider.get_configuration()

    # then
    assert fips_enabled is True


def test_get_configuration_fips_disabled(provider, monkeypatch):
    # given
    monkeypatch.setattr(os.path, "exists", lambda path: True)
    monkeypatch.setattr(
        "builtins.open",
        lambda file_path, mode: TaskServerYml(
            """
        fipsEnabled: false
        """
        ),
    )

    # when
    fips_enabled = provider.get_configuration()

    # then
    assert fips_enabled is False


class TaskServerYml:

    def __init__(self, content):
        self.content = content
        self.lines = content.splitlines()

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        pass

    def __iter__(self):
        return iter(self.lines)

    def read(self):
        return self.content
