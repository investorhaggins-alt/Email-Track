from app.services.suppression import add_suppression, is_suppressed


def test_not_suppressed_by_default(db):
    assert is_suppressed(db, "nobody@example.com") is False


def test_add_and_check_suppression(db):
    add_suppression(db, "Bad@Example.com", reason="bounce", source="bounce")
    assert is_suppressed(db, "bad@example.com") is True  # case-insensitive


def test_add_suppression_idempotent(db):
    first = add_suppression(db, "dup@example.com", reason="bounce", source="bounce")
    second = add_suppression(db, "dup@example.com", reason="complaint", source="complaint")
    assert first.id == second.id  # first record wins, no duplicate row
