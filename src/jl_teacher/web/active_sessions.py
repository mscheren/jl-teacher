"""Knows which sessions are changed by a request at the moment."""

import threading
from collections import Counter
from functools import partial

from flask import Response, g, request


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
        """Mark the request as ended. A streamed response ends it with its last part.

        Args:
            response: The response of the request.

        Returns:
            The same response.
        """
        if "active_session" in g:
            end = partial(self._add, g.active_session, -1)
            if response.is_streamed:
                response.call_on_close(end)
            else:
                end()
        return response
