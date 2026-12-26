"""How the user reaches a storage. Secrets are kept separately, see secret_store.py."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

StorageType = Literal["folder", "google_drive"]

ClientId = Annotated[
    str, StringConstraints(strip_whitespace=True, pattern=r"^[\w.-]+\.apps\.googleusercontent\.com$", max_length=200)
]


class _Connection(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class FolderConnection(_Connection):
    """A folder of the computer."""

    type: Literal["folder"]
    path: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000)]


class DriveConnection(_Connection):
    """Google Drive with an OAuth client of the user. Files of another client are not visible."""

    type: Literal["google_drive"]
    client_id: ClientId
    account_id: str
    email: str  # only for the UI, it can change


Connection = Annotated[FolderConnection | DriveConnection, Field(discriminator="type")]
