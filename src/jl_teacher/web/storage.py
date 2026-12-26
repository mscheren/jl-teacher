"""Cloud storage API: login, connect, disconnect, state, synchronize. Only for the same computer."""

from functools import partial
from typing import Annotated, Any, Literal, cast, get_args
from urllib.parse import urlsplit

from flask import Blueprint, Flask, Response, abort, current_app, g, jsonify, redirect, request
from pydantic import BaseModel, ConfigDict, StringConstraints, ValidationError
from werkzeug.wrappers import Response as BaseResponse

from jl_teacher.files import StoreError
from jl_teacher.runtime import RuntimeHolder
from jl_teacher.services.drive_login import DriveLogins, UnknownLogin
from jl_teacher.services.settings import SettingsService
from jl_teacher.services.sync import Deletions
from jl_teacher.services.synchronizer import CHANGE_DELAY, Synchronizer
from jl_teacher.storage.base import StorageError
from jl_teacher.storage.connection import ClientId, Connection, DriveConnection, FolderConnection, StorageType
from jl_teacher.storage.factory import open_storage
from jl_teacher.storage.oauth import client_secret_name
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
from jl_teacher.web.request_log import hide_query

bp = Blueprint("storage", __name__, url_prefix="/api/storage")

EXTENSION_KEY = "jl_synchronizer"
LOGINS_KEY = "jl_drive_logins"
CALLBACK = "/callback"
INCOMPLETE = "Please complete the fields of the storage."
ONLY_LOCAL = "The cloud storage is only available on the computer that runs the app, at the address 127.0.0.1."
OTHER_ACCOUNT = "This is another account than the connected one. Disconnect the storage first to change the account."


class _DriveClient(BaseModel):
    """The OAuth client that the user entered."""

    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)

    type: Literal["google_drive"]
    client_id: ClientId
    client_secret: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]


def synchronizer(app: Flask | None = None) -> Synchronizer:
    """The synchronizer of an app, by default of the current one."""
    return cast(Synchronizer, (app or current_app).extensions[EXTENSION_KEY])


def _logins() -> DriveLogins:
    return cast(DriveLogins, current_app.extensions[LOGINS_KEY])


def init_app(app: Flask, runtime: RuntimeHolder, service: SettingsService) -> Synchronizer:
    """Create the synchronizer. It gets to know which sessions are in use, and when something was changed.

    Call it after the registration of `close_db`, because the functions run in reverse order.
    """
    active = ActiveSessions()
    created = Synchronizer(runtime, partial(open_storage, get_secret=service.secret), active.__contains__)
    app.extensions[EXTENSION_KEY] = created
    app.extensions[LOGINS_KEY] = DriveLogins()
    hide_query(f"{bp.url_prefix}{CALLBACK}")

    @app.teardown_appcontext
    def request_after_change(_exc: BaseException | None = None) -> None:
        if "db" in g and g.db.total_changes:
            created.request(CHANGE_DELAY)

    app.before_request(active.begin)
    app.after_request(active.end_with)
    return created


@bp.before_request
def check_local() -> None:
    """Reject requests from other devices."""
    if not is_local_request():
        abort(403, description=ONLY_LOCAL)


@bp.errorhandler(StorageError)
def _storage_error(exc: StorageError) -> tuple[Response, int]:
    return json_error(502, str(exc))


@bp.errorhandler(StoreError)
def _store_error(exc: StoreError) -> tuple[Response, int]:
    return json_error(500, str(exc))


@bp.errorhandler(ValidationError)
def _invalid(_exc: ValidationError) -> tuple[Response, int]:
    return json_error(400, INCOMPLETE)


def _check_type(name: object) -> None:
    if name not in get_args(StorageType):
        abort(400, description=INCOMPLETE)
    if name not in settings().storage_types:
        abort(400, description="This storage is not available on this device.")


def _requested() -> tuple[Connection, dict[str, str]]:
    """The connection from the body and its secrets. For Google Drive it is the one of the finished login."""
    body = json_body()
    _check_type(body.get("type"))
    if body.get("type") == "folder":
        return FolderConnection.model_validate(body), {}
    login = _logins().done
    if login is None:
        abort(400, description="Please sign in at Google first.")
    return login.connection, login.secrets


def _set_connection(connection: Connection | None, secrets: dict[str, str] | None = None) -> None:
    settings_service().set_storage(connection, secrets)
    runtime_holder(current_app).replace()


@bp.get("")
def get_state() -> Response:
    """The connection, the login that is not connected yet, and the SyncStatus.

    Query parameter `since`: revision for the ids in `changed`.
    """
    since = request.args.get("since", type=int)
    current = runtime_holder(current_app).current().settings
    login = _logins().done
    state: dict[str, Any] = {
        "types": current.storage_types,
        "connection": current.storage.model_dump() if current.storage else None,
        "login": {"account": login.connection.email if login else None, "error": _logins().error},
        **synchronizer().status(),
        # after the revision in the status, so that no change is missed
        "changed": [] if since is None else synchronizer().changed_since(since),
    }
    return jsonify(state)


@bp.post("/login")
def start_login() -> Response:
    """Start the login at Google. Body: _DriveClient, or empty for the client that is connected.

    Returns the address for the browser as `{"url"}`.
    """
    connection = settings().storage
    if request.get_data() or not isinstance(connection, DriveConnection):
        client = _DriveClient.model_validate(json_body())
        _check_type(client.type)
        client_id, client_secret = client.client_id, client.client_secret
    else:
        client_id = connection.client_id
        client_secret = settings_service().secret(client_secret_name(client_id)) or ""
    port = urlsplit(request.host_url).port or 80
    redirect_uri = f"http://127.0.0.1:{port}{bp.url_prefix}{CALLBACK}"
    page = f"{request.host_url}#/settings"
    return jsonify({"url": _logins().begin(client_id, client_secret, redirect_uri, page)})


@bp.delete("/login")
def cancel_login() -> Response:
    """Drop the login. Returns the new state."""
    _logins().forget()
    return get_state()


@bp.get(CALLBACK)
def finish_login() -> BaseResponse:
    """The browser comes back from Google. The settings page shows the result."""
    logins = _logins()
    try:
        page = logins.finish(request.args.get("state", ""), request.args.get("code"))
    except UnknownLogin:
        abort(400, description="This login is not valid anymore. Please start it again in the settings of the app.")
    connection = settings().storage
    if (login := logins.done) and isinstance(connection, DriveConnection):
        if (login.connection.client_id, login.connection.account_id) == (connection.client_id, connection.account_id):
            _set_connection(login.connection, login.secrets)
            logins.forget()
            synchronizer().request()
        else:
            logins.forget(OTHER_ACCOUNT)
    return redirect(page)


@bp.post("/preview")
def preview() -> Response:
    """Check a storage. Nothing is stored. Body: FolderConnection or `{"type"}`. Returns a Preview."""
    connection, secrets = _requested()
    return jsonify(synchronizer().preview(db(), open_storage(connection, secrets.get)))


@bp.put("")
def connect_storage() -> Response:
    """Use a storage and start the first synchronization. Body as in `preview`. Returns the new state."""
    connection, secrets = _requested()
    open_storage(connection, secrets.get).check()
    _set_connection(connection, secrets)
    _logins().forget()
    synchronizer().start()
    return get_state()


@bp.delete("")
def disconnect() -> Response:
    """Stop using the storage. The files stay there. Returns the new state."""
    _set_connection(None)
    synchronizer().forget()
    return get_state()


@bp.delete("/files")
def delete_files() -> Response:
    """Disconnect the storage and delete all files of the app there. Returns the new state."""
    synchronizer().delete_files(lambda: _set_connection(None))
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
