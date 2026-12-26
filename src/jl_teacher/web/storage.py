"""Cloud storage API: connect, disconnect, state and start of the synchronization. Only for the same computer."""

import threading
from collections import Counter
from functools import partial
from typing import Any, cast

from flask import Blueprint, Flask, Response, abort, current_app, g, jsonify, request
from pydantic import TypeAdapter, ValidationError

from jl_teacher.files import StoreError
from jl_teacher.runtime import RuntimeHolder
from jl_teacher.services.sync import Deletions
from jl_teacher.services.synchronizer import CHANGE_DELAY, Synchronizer
from jl_teacher.storage.base import StorageError
from jl_teacher.storage.connection import Connection
from jl_teacher.storage.factory import open_storage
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
ONLY_LOCAL = "The cloud storage is only available on the computer that runs the app, at the address 127.0.0.1."

_CONNECTION: TypeAdapter[Connection] = TypeAdapter(Connection)


class ActiveSessions:
    """The sessions with a request that can change them."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._counts: Counter[int] = Counter()

    def __contains__(self, session_id: int) -> bool:
        with self._lock:
            return self._counts[session_id] > 0

    def _add(self, session_id: int, number: int) -> None:
        with self._lock:
            self._counts[session_id] += number

    def begin(self) -> None:
        """Call at the start of a request."""
        session_id = (request.view_args or {}).get("session_id")
        if session_id is not None and request.method != "GET":
            self._add(session_id, 1)
            g.active_session = session_id

    def end_with(self, response: Response) -> Response:
        """Call with the response. If it is streamed, the request ends with its last part."""
        if "active_session" in g:
            end = partial(self._add, g.active_session, -1)
            if response.is_streamed:
                response.call_on_close(end)
            else:
                end()
        return response


def synchronizer(app: Flask | None = None) -> Synchronizer:
    """The synchronizer of an app, by default of the current one."""
    return cast(Synchronizer, (app or current_app).extensions[EXTENSION_KEY])


def init_app(app: Flask, runtime: RuntimeHolder) -> Synchronizer:
    """Create the synchronizer. It gets to know which sessions are in use, and when something was changed.

    Call it after the registration of `close_db`, because the functions run in reverse order.
    """
    active = ActiveSessions()
    service = Synchronizer(runtime, open_storage, active.__contains__)
    app.extensions[EXTENSION_KEY] = service

    @app.teardown_appcontext
    def request_after_change(_exc: BaseException | None = None) -> None:
        if "db" in g and g.db.total_changes:
            service.request(CHANGE_DELAY)

    app.before_request(active.begin)
    app.after_request(active.end_with)
    return service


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
    return json_error(400, "Please complete the fields of the storage.")


def _body() -> Connection:
    connection = _CONNECTION.validate_python(request.get_json(silent=True))
    if connection.type not in settings().storage_types:
        abort(400, description="This storage is not available on this device.")
    return connection


def _set_connection(connection: Connection | None) -> None:
    settings_service().set_storage(connection)
    runtime_holder(current_app).replace()


@bp.get("")
def get_state() -> Response:
    """The connection and the SyncStatus. Query parameter `since`: revision for the ids in `changed`."""
    since = request.args.get("since", type=int)
    current = runtime_holder(current_app).current().settings
    state: dict[str, Any] = {
        "types": current.storage_types,
        "connection": current.storage.model_dump() if current.storage else None,
        **synchronizer().status(),
        # after the revision in the status, so that no change is missed
        "changed": [] if since is None else synchronizer().changed_since(since),
    }
    return jsonify(state)


@bp.post("/preview")
def preview() -> Response:
    """Check a storage. Nothing is stored. Body: Connection. Returns a Preview."""
    return jsonify(synchronizer().preview(db(), _body()))


@bp.put("")
def connect_storage() -> Response:
    """Use a storage and start the first synchronization. Body: Connection. Returns the new state."""
    connection = _body()
    synchronizer().preview(db(), connection)
    _set_connection(connection)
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
