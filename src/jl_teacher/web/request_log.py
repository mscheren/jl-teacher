"""Keeps secrets in addresses out of the log of the requests."""

import logging
import re


class _WithoutQuery(logging.Filter):
    def __init__(self, path: str):
        super().__init__()
        self.path = path

    def filter(self, record: logging.LogRecord) -> bool:
        """Shorten the address. The record itself is always kept.

        Args:
            record: The record of a request.

        Returns:
            Always True.
        """
        if isinstance(record.args, tuple):
            pattern = rf"({re.escape(self.path)})\?\S*"
            record.args = tuple(re.sub(pattern, r"\1", arg) if isinstance(arg, str) else arg for arg in record.args)
        return True


def hide_query(path: str) -> None:
    """Do not log the query parameters of a path.

    Args:
        path: The path without parameters.
    """
    log = logging.getLogger("werkzeug")
    if not any(isinstance(item, _WithoutQuery) and item.path == path for item in log.filters):
        log.addFilter(_WithoutQuery(path))
