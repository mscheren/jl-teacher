"""Cloud storage API: connect, disconnect, state, synchronize. Only for the same computer."""

from collections.abc import Callable
from functools import partial
from typing import Annotated, Any, cast, get_args

from flask import Blueprint, Flask, Response, abort, current_app, g, jsonify, request
from pydantic import BaseModel, ConfigDict, StringConstraints, ValidationError

from jl_teacher.files import StoreError
from jl_teacher.runtime import RuntimeHolder
from jl_teacher.services.drive_login import DriveLogins
from jl_teacher.services.settings import SettingsService
from jl_teacher.services.sync import Deletions
from jl_teacher.services.synchronizer import CHANGE_DELAY, Synchronizer
from jl_teacher.storage.base import StorageError
from jl_teacher.storage.connection import Connection, FolderConnection, StorageType, WebDavConnection
from jl_teacher.storage.factory import open_storage
from jl_teacher.storage.webdav import password_name
from jl_teacher.web.active_sessions import ActiveSessions
from jl_teacher.web.common import (
    db,
    is_local_request,
    json_body,
    json_error,
    runtime_holder,
    settings,
    settings_service,
)

bp = Blueprint("storage", __name__, url_prefix="/api/storage")

EXTENSION_KEY = "jl_synchronizer"
LOGINS_KEY = "jl_drive_logins"
INCOMPLETE = "Please complete the fields of the storage."
ONLY_LOCAL = "The cloud storage is only available on the computer that runs the app, at the address 127.0.0.1."


class _WebDavLogin(BaseModel):
    """The secret part of the body, in addition to WebDavConnection."""

    model_config = ConfigDict(hide_input_in_errors=True)

    password: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]


def synchronizer(app: Flask | None = None) -> Synchronizer:
    """The synchronizer of an app, by default of the current one."""
    return cast(Synchronizer, (app or current_app).extensions[EXTENSION_KEY])


def drive_logins() -> DriveLogins:
    """The logins at Google Drive."""
    return cast(DriveLogins, current_app.extensions[LOGINS_KEY])


def check_local() -> None:
    """Reject requests from other devices."""
    if not is_local_request():
        abort(403, description=ONLY_LOCAL)


def _invalid(exc: ValidationError) -> tuple[Response, int]:
    """The message of an own check, or a general one."""
    messages = [str(item["ctx"]["error"]) for item in exc.errors(include_input=False) if item["type"] == "value_error"]
    return json_error(400, messages[0] if messages else INCOMPLETE)


def prepare(blueprint: Blueprint) -> None:
    """Add the check and the error messages that all functions for storages need."""
    blueprint.before_request(check_local)
    blueprint.register_error_handler(StorageError, lambda exc: json_error(502, str(exc)))
    blueprint.register_error_handler(StoreError, lambda exc: json_error(500, str(exc)))
    blueprint.register_error_handler(ValidationError, _invalid)


prepare(bp)


def init_app(
    app: Flask, runtime: RuntimeHolder, service: SettingsService, open_browser: Callable[[str], None] | None
) -> Synchronizer:
    """Create the synchronizer. It gets to know which sessions are in use, and when something was changed.

    Call it after the registration of `close_db`, because the functions run in reverse order.
    """
    active = ActiveSessions()
    created = Synchronizer(runtime, partial(open_storage, get_secret=service.secret), active.__contains__)
    app.extensions[EXTENSION_KEY] = created
    app.extensions[LOGINS_KEY] = DriveLogins(open_browser)

    @app.teardown_appcontext
    def request_after_change(_exc: BaseException | None = None) -> None:
        if "db" in g and g.db.total_changes:
            created.request(CHANGE_DELAY)

    app.before_request(active.begin)
    app.after_request(active.end_with)
    return created


def check_type(name: object) -> None:
    """Reject the type of a storage that this device does not support."""
    if name not in get_args(StorageType):
        abort(400, description=INCOMPLETE)
    if name not in settings().storage_types:
        abort(400, description="This storage is not available on this device.")


def _requested() -> tuple[Connection, dict[str, str]]:
    """The connection from the body and its secrets.

    | Type | Body |
    | --- | --- |
    | Folder | FolderConnection |
    | WebDAV | WebDavConnection and `password` |
    | Google Drive | Only the type. The connection is the one of the finished login |
    """
    body = json_body()
    check_type(body.get("type"))
    if body.get("type") == "folder":
        return FolderConnection.model_validate(body), {}
    if body.get("type") == "webdav":
        password = _WebDavLogin.model_validate(body).password
        connection = WebDavConnection.model_validate({key: body[key] for key in body if key != "password"})
        return connection, {password_name(connection): password}
    login = drive_logins().done
    if login is None:
        abort(400, description="Please sign in at Google first.")
    return login.connection, login.secrets


def set_connection(connection: Connection | None, secrets: dict[str, str] | None = None) -> None:
    """Store a connection with its secrets, None to disconnect, and use it from now on."""
    settings_service().set_storage(connection, secrets)
    runtime_holder(current_app).replace()


@bp.get("")
def get_state() -> Response:
    """The connection, the login that is not connected yet, and the SyncStatus.

    Query parameter `since`: revision for the ids in `changed`.
    """
    since = request.args.get("since", type=int)
    current = runtime_holder(current_app).current().settings
    logins = drive_logins()
    state: dict[str, Any] = {
        "types": current.storage_types,
        "connection": current.storage.model_dump() if current.storage else None,
        "login": {
            "account": logins.done.connection.email if logins.done else None,
            "error": logins.error,
            "is_waiting": logins.is_external and logins.is_waiting,
        },
        **synchronizer().status(),
        # after the revision in the status, so that no change is missed
        "changed": [] if since is None else synchronizer().changed_since(since),
    }
    return jsonify(state)


@bp.post("/preview")
def preview() -> Response:
    """Check a storage. Nothing is stored. Body: see `_requested`. Returns a Preview."""
    connection, secrets = _requested()
    return jsonify(synchronizer().preview(db(), open_storage(connection, secrets.get)))


@bp.put("")
def connect_storage() -> Response:
    """Use a storage and start the first synchronization. Body as in `preview`. Returns the new state."""
    connection, secrets = _requested()
    open_storage(connection, secrets.get).check()
    set_connection(connection, secrets)
    drive_logins().forget()
    synchronizer().start()
    return get_state()


@bp.delete("")
def disconnect() -> Response:
    """Stop using the storage. The files stay there. Returns the new state."""
    set_connection(None)
    synchronizer().forget()
    return get_state()


@bp.delete("/files")
def delete_files() -> Response:
    """Disconnect the storage and delete all files of the app there. Returns the new state."""
    synchronizer().delete_files(lambda: set_connection(None))
    synchronizer().forget()
    return get_state()


@bp.post("/sync")
def start_sync() -> tuple[str, int]:
    """Synchronize now. Body: `{"deletions": "ask" | "apply" | "undo"}`, what to do with many deletions."""
    try:
        deletions = Deletions[str(json_body().get("deletions", "ask")).upper()]
    except KeyError:
        abort(400, description="Unknown value for the deletions.")
    synchronizer().request(deletions=deletions)
    return "", 202
