from jl_teacher.files import StoreError
from jl_teacher.shell import ShellSecretStore
from tests.errors import raises
from tests.fakes import FakeShell


def test_errors_of_the_vault_are_store_errors():
    shell = FakeShell()
    secrets = ShellSecretStore(shell.vault)
    shell.vault.fail = True
    for call in (lambda: secrets.get("a"), lambda: secrets.set("a", "hidden"), lambda: secrets.delete("a")):
        with raises(StoreError, "phone.no_secure_storage"):
            call()
    secrets.discard()
