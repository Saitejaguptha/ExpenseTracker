"""Pydantic types for tool arguments and results."""

import datetime as dt
from decimal import ROUND_HALF_UP, Decimal
from typing import Annotated, Literal

from pydantic import BaseModel, BeforeValidator, Field, PlainSerializer, StringConstraints, WithJsonSchema

from expense_tracker.utils.dates import parse_date, parse_month
from expense_tracker.utils.validation import reject_bool

CENT = Decimal("0.01")

# ---- Arguments ---------------------------------------------------------------

def _empty_to_none(value: object) -> object:
    """Convert blank strings to None for optional inputs."""
    return None if isinstance(value, str) and not value.strip() else value


DateInput = Annotated[
    dt.date,
    BeforeValidator(parse_date),
    WithJsonSchema({"type": "string", "description": "YYYY-MM-DD or DD-MM-YYYY"}),
]
OptionalDateInput = Annotated[DateInput | None, BeforeValidator(_empty_to_none)]
MonthInput = Annotated[
    dt.date,
    BeforeValidator(parse_month),
    WithJsonSchema({"type": "string", "description": "Month as YYYY-MM"}),
]
OptionalMonthInput = Annotated[MonthInput | None, BeforeValidator(_empty_to_none)]
AmountInput = Annotated[Decimal, Field(gt=0, max_digits=14, decimal_places=2)]
CategoryInput = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=50)]
UserInput = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=50, pattern=r"^[A-Za-z0-9_.-]+$"),
]
DisplayNameInput = Annotated[str, StringConstraints(strip_whitespace=True, max_length=100)]
NoteInput = Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)]
IdInput = Annotated[int, Field(gt=0, le=2**63 - 1), BeforeValidator(reject_bool)]
PaymentMethod = Literal["cash", "upi", "credit_card", "debit_card", "net_banking", "wallet", "other"]

Money = Annotated[
    Decimal,
    PlainSerializer(lambda value: f"{value.quantize(CENT, rounding=ROUND_HALF_UP):f}", return_type=str),
    WithJsonSchema({"type": "string", "description": "Decimal amount as text, for example 1250.50"}),
]
Month = Annotated[
    dt.date,
    PlainSerializer(lambda value: value.strftime("%Y-%m"), return_type=str),
    WithJsonSchema({"type": "string", "description": "Month as YYYY-MM"}),
]


class User(BaseModel):
    """A registered expense tracker user."""

    id: int
    username: str
    display_name: str


class Category(BaseModel):
    """An expense category."""

    id: int
    name: str


class Expense(BaseModel):
    """A recorded expense entry."""

    id: int
    date: dt.date
    amount: Money
    category: str
    payment_method: PaymentMethod | None
    note: str


class ExpenseSearch(BaseModel):
    """Search results for a date range with total spend."""

    from_date: dt.date
    to_date: dt.date
    expenses: list[Expense]
    total: Money


class DeletedExpenses(BaseModel):
    """Result of deleting expenses by IDs or date range."""

    deleted_ids: list[int]
    not_found_ids: list[int]


class Budget(BaseModel):
    """A monthly overall or category budget."""

    id: int
    month: Month
    category: str | None = Field(description="Null for the overall budget, which covers every category")
    amount: Money


class BudgetStatus(Budget):
    """A monthly budget with spent, remaining, and threshold status."""

    spent: Money
    remaining: Money = Field(description="Negative when over budget")
    percent_used: Money
    over_budget: bool


class CategoryTotal(BaseModel):
    """Aggregated spending for a single category."""

    category: str
    total: Money
    count: int


class MonthSummary(BaseModel):
    """Monthly spending summary across all categories."""

    month: Month
    total: Money
    by_category: list[CategoryTotal]
