"""Storage of conversation summaries. `closed` is a conversation with a summary."""

import pytest

from jl_teacher.repository import messages, sessions, summaries
from jl_teacher.repository.sessions import Kind
from tests.fakes import SUMMARY_RESULT


@pytest.fixture
def session_id(conn):
    return sessions.create_session(conn, Kind.CONVERSATION)


@pytest.fixture
def closed(conn, session_id):
    last = messages.add_message(conn, session_id, "user", "駅に会う")
    assert summaries.add_summary(conn, session_id, SUMMARY_RESULT, last)
    return session_id


def test_summary_is_stored_and_deleted(conn, closed):
    assert summaries.get_summary(conn, closed) == SUMMARY_RESULT
    assert summaries.delete_summary(conn, closed)
    assert summaries.get_summary(conn, closed) is None
    assert not summaries.delete_summary(conn, closed)


def test_summary_of_an_older_state_is_not_stored(conn, session_id):
    first = messages.add_message(conn, session_id, "user", "はい")
    messages.add_message(conn, session_id, "assistant", "いいえ")
    assert not summaries.add_summary(conn, session_id, SUMMARY_RESULT, first)
    assert summaries.get_summary(conn, session_id) is None


def test_existing_summary_is_kept(conn, closed):
    last = messages.list_messages(conn, closed)[-1]["id"]
    assert not summaries.add_summary(conn, closed, {**SUMMARY_RESULT, "overview": "別"}, last)
    assert summaries.get_summary(conn, closed) == SUMMARY_RESULT


def test_messages_of_other_conversations_do_not_count(conn, session_id):
    last = messages.add_message(conn, session_id, "user", "はい")
    other = sessions.create_session(conn, Kind.CONVERSATION)
    messages.add_message(conn, other, "user", "はい")
    assert summaries.add_summary(conn, session_id, SUMMARY_RESULT, last)


def test_deleted_session(conn, closed):
    last = messages.list_messages(conn, closed)[-1]["id"]
    sessions.delete_session(conn, closed)
    assert summaries.get_summary(conn, closed) is None
    assert not summaries.add_summary(conn, closed, SUMMARY_RESULT, last)
