"""How the user reaches a storage. Secrets are kept separately, see secret_store.py."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, StringConstraints

StorageType = Literal["folder"]


class FolderConnection(BaseModel):
    """A folder of the computer."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    type: Literal["folder"]
    path: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000)]


Connection = FolderConnection
