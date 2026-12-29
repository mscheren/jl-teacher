"""Login at Google Drive: start, answer of Google, cancel. Only for the same computer."""

from typing import Annotated, Literal
from urllib.parse import parse_qs, urlsplit

from flask import Blueprint, Response, jsonify, redirect, render_template, request
from pydantic import BaseModel, ConfigDict, StringConstraints
from werkzeug.wrappers import Response as BaseResponse

from jl_teacher.catalogue import Text
from jl_teacher.files import StoreError
from jl_teacher.services.drive_login import INVALID_LOGIN, UnknownLogin
from jl_teacher.storage.connection import ClientId, DriveConnection
from jl_teacher.storage.oauth import client_secret_name
from jl_teacher.web.common import settings, settings_service
from jl_teacher.web.request_log import hide_query
from jl_teacher.web.responses import json_body, reject, translated
from jl_teacher.web.storage import check_type, drive_logins, get_state, prepare, set_connection, synchronizer

bp = Blueprint("drive_login", __name__, url_prefix="/api/storage")
prepare(bp)

CALLBACK = "/callback"
CONFIRMED = Text("drive.confirmed")
OTHER_ACCOUNT = Text("drive.other_account")

hide_query(f"{bp.url_prefix}{CALLBACK}")


class _DriveClient(BaseModel):
    """The OAuth client that the user entered."""

    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)

    type: Literal["google_drive"]
    client_id: ClientId
    client_secret: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]


@bp.post("/login")
def start_login() -> Response:
    """Start the login at Google. Body: _DriveClient, or empty for the client that is connected.

    Returns:
        `{"url": str | null}`, null if the address was opened outside of the app.
    """
    connection = settings().storage
    if request.get_data() or not isinstance(connection, DriveConnection):
        client = _DriveClient.model_validate(json_body())
        check_type(client.type)
        client_id, client_secret = client.client_id, client.client_secret
    else:
        client_id = connection.client_id
        client_secret = settings_service().secret(client_secret_name(client_id)) or ""
    port = urlsplit(request.host_url).port or 80
    redirect_uri = f"http://127.0.0.1:{port}{bp.url_prefix}{CALLBACK}"
    page = f"{request.host_url}#/settings"
    logins = drive_logins()
    url = logins.begin(client_id, client_secret, redirect_uri, page)
    if logins.is_external:
        return jsonify({"url": None})
    return jsonify({"url": url})


@bp.delete("/login")
def cancel_login() -> Response:
    """Drop the login.

    Returns:
        The new state, see `storage.get_state`.
    """
    drive_logins().forget()
    return get_state()


def _complete() -> None:
    """Finish the accepted login. If it is for the connected account, the login of the connection is renewed."""
    logins = drive_logins()
    login = logins.complete()
    connection = settings().storage
    if login is None or not isinstance(connection, DriveConnection):
        return
    if (login.connection.client_id, login.connection.account_id) != (connection.client_id, connection.account_id):
        logins.forget(OTHER_ACCOUNT)
        return
    try:
        set_connection(login.connection, login.secrets)
    except StoreError as exc:
        logins.forget(exc.text)
        return
    logins.forget()
    synchronizer().request()


@bp.get(CALLBACK)
def finish_login() -> BaseResponse | tuple[str, int]:
    """The browser comes back from Google. On Android this is another browser without the access token.

    Therefore this function does nothing without the state of a login that was started in the app. On Android it only
    accepts the answer, because the network of an app in the background is blocked. `complete_login` does the rest.

    Returns:
        A redirect to the app, or a page with a message: in another browser, or with status 400 for an invalid login.
    """
    try:
        page = drive_logins().accept(request.args.get("state", ""), request.args.get("code"))
    except UnknownLogin:
        return render_template("login.html", message=translated(INVALID_LOGIN)), 400
    if not drive_logins().is_external:
        _complete()
        return redirect(page)
    return render_template("login.html", message=translated(drive_logins().error or CONFIRMED)), 200


@bp.post("/login/complete")
def complete_login() -> tuple[str, int]:
    """Finish the login after the answer in another browser. The page calls it while it is visible.

    Returns:
        Status 204. The result is in the state, see `storage.get_state`.
    """
    _complete()
    return "", 204


@bp.post("/login/answer")
def enter_answer() -> Response:
    """Finish the login with the address that the browser could not open. Body: `{"address": str}`.

    Returns:
        The new state, see `storage.get_state`.
    """
    address = str(json_body().get("address", "")).strip()
    values = parse_qs(address.partition("?")[2].partition("#")[0])
    try:
        drive_logins().accept(values.get("state", [""])[0], values.get("code", [None])[0])
    except UnknownLogin:
        reject(400, INVALID_LOGIN)
    _complete()
    return get_state()
