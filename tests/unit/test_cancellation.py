"""Decision between a cancelled request and a stored result."""

from jl_teacher.web.cancellation import MAX_DECISIONS, Cancellations


def test_first_decision_counts():
    cancellations = Cancellations()
    assert cancellations.cancel("early")
    assert cancellations.is_cancelled("early")
    assert not cancellations.keep("early")
    assert cancellations.cancel("early")

    assert not cancellations.is_cancelled("late")
    assert cancellations.keep("late")
    assert not cancellations.cancel("late")
    assert not cancellations.is_cancelled("late")


def test_old_decisions_are_forgotten():
    cancellations = Cancellations()
    for number in range(MAX_DECISIONS + 1):
        cancellations.cancel(str(number))
    assert not cancellations.is_cancelled("0")
    assert cancellations.is_cancelled("1")
    assert cancellations.is_cancelled(str(MAX_DECISIONS))
