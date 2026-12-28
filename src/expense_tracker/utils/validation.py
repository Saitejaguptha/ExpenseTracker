"""Checks on tool arguments that the types alone cannot make."""

from datetime import date

from expense_tracker.utils.errors import AppError, ErrorCode


def _invalid(message: str) -> AppError:
    """Build a validation AppError with the given message."""
    return AppError(ErrorCode.VALIDATION_ERROR, message)


def check_date_range(from_date: date, to_date: date) -> None:
    """Ensure from_date is not after to_date."""
    if from_date > to_date:
        raise _invalid("from_date must not be after to_date")


def check_delete_target(ids: list[int] | None, from_date: date | None, to_date: date | None) -> None:
    """Require exactly one way of choosing expenses: ids, or a full date range."""
    has_dates = from_date is not None or to_date is not None

    if ids is not None and has_dates:
        raise _invalid("Give either ids or a date range, not both")
    if ids is None and not has_dates:
        raise _invalid("Give either ids, or both from_date and to_date")
    if ids is not None:
        if not ids:
            raise _invalid("ids must contain at least one id")
        return
    if from_date is None or to_date is None:
        raise _invalid("from_date and to_date must be given together")
    check_date_range(from_date, to_date)


def reject_bool(value: object) -> object:
    """Refuse true and false, which Python would otherwise accept as the numbers 1 and 0."""
    if isinstance(value, bool):
        raise ValueError("Must be a whole number, not true or false")
    return value
