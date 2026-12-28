"""Checks for errors with a text for users."""

import pytest

from jl_teacher.catalogue import Text, UserError


def raises[E: UserError](error: type[E], key: str, **values: object) -> pytest.RaisesExc[E]:
    """Like `pytest.raises`, for an error whose text has this key and at least these values."""

    def fits(raised: E) -> bool:
        text = raised.text
        return isinstance(text, Text) and text.key == key and values.items() <= text.values.items()

    return pytest.raises(error, check=fits)
