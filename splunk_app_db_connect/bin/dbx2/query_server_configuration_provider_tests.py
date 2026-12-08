import pytest
import os
from dbx2.query_server_configuration_provider import QueryServerConfigurationProvider


@pytest.fixture
def provider():
    return QueryServerConfigurationProvider()


def test_get_configuration(provider, monkeypatch):
    # given
    monkeypatch.setattr(os.path, "exists", lambda path: True)
    monkeypatch.setattr(
        "builtins.open",
        lambda file_path, mode: ConfigurationFile(
            """
        port: 9995
        """
        ),
    )

    # when
    port = provider.get_configuration()

    # then
    assert port == 9995


def test_get_port_from_vm(provider, monkeypatch):
    # given
    monkeypatch.setattr(os.path, "exists", lambda path: True)
    monkeypatch.setattr(
        "builtins.open",
        lambda file_path, mode: ConfigurationFile(
            """
        -Dport=9996 -Djavax.net.debug=ssl:handshake:verbose
        """
        ),
    )

    # when
    port = provider.get_port_from_vm_options()

    # then
    assert port == 9996


class ConfigurationFile:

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
