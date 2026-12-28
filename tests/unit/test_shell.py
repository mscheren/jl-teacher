import pytest

from jl_teacher.files import StoreError
from jl_teacher.shell import ShellSecretStore
from tests.fakes import FakeShell


def test_errors_of_the_vault_are_store_errors():
    shell = FakeShell()
    secrets = ShellSecretStore(shell.vault)
    shell.vault.fail = True
    for call in (lambda: secrets.get("a"), lambda: secrets.set("a", "hidden"), lambda: secrets.delete("a")):
        with pytest.raises(StoreError, match="secure storage"):
            call()
    secrets.discard()
