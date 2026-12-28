"""Supabase client and database queries scoped per user."""

import logging
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from typing import Any, Protocol

import httpx
from postgrest.exceptions import APIError
from supabase import Client, ClientOptions, create_client

from expense_tracker.config import Settings
from expense_tracker.models import Budget, BudgetStatus, Category, CategoryTotal, Expense, User
from expense_tracker.utils.errors import AppError, ErrorCode

logger = logging.getLogger(__name__)

DEFAULT_USER = "local"
DEFAULT_CATEGORIES = (
    "Food",
    "Transport",
    "Shopping",
    "Bills",
    "Entertainment",
    "Health",
    "Travel",
    "Education",
    "Other",
)
CENT = Decimal("0.01")

USERS = "expense_users"
CATEGORIES = "expense_categories"
ENTRIES = "expense_entries"
BUDGETS = "expense_budgets"

ENTRY_COLUMNS = "id,date:expense_date,amount::text,payment_method,note,category:expense_categories(name)"
SETUP_MESSAGE = "The database is not set up. Run the Supabase migrations first."


class Query(Protocol):
    """Protocol for executable PostgREST query builders."""

    def execute(self) -> Any:
        """Execute the query and return the response."""
        ...


def create_supabase_client(settings: Settings, transport: httpx.BaseTransport | None = None) -> Client:
    """Build a Supabase client configured with the project's secret key and timeout."""
    return create_client(
        settings.supabase_url,
        settings.supabase_secret_key.get_secret_value(),
        ClientOptions(
            auto_refresh_token=False,
            persist_session=False,
            httpx_client=httpx.Client(timeout=settings.request_timeout_seconds, transport=transport),
        ),
    )


def _translate(exc: APIError) -> AppError:
    """Turn a database error into a safe, client-facing AppError."""
    code = str(exc.code or "")
    logger.warning("database error", extra={"fields": {"db_code": code, "db_message": exc.message}})

    if code in ("PGRST202", "PGRST205", "42P01", "42883"):
        return AppError(ErrorCode.DATABASE_NOT_READY, SETUP_MESSAGE)
    if code == "42501":
        return AppError(ErrorCode.DATABASE_NOT_READY, "The server lacks a database permission.")
    if code in ("401", "403", "PGRST301", "PGRST302") or "api key" in (exc.message or "").lower():
        return AppError(ErrorCode.DATABASE_AUTH, "Supabase rejected the key. Check SUPABASE_SECRET_KEY.")
    if code == "23505":
        return AppError(ErrorCode.CONFLICT, "That already exists")
    if code == "23503":
        return AppError(ErrorCode.NOT_FOUND, "Referenced record does not exist.")
    if code[:2] in ("22", "23"):
        return AppError(ErrorCode.VALIDATION_ERROR, "The database rejected a value")
    if code[:1] == "5" and len(code) == 3:
        return AppError(ErrorCode.DATABASE_UNAVAILABLE, "Supabase is unavailable. Try again shortly.")
    return AppError(ErrorCode.DATABASE_ERROR, "The database request failed.")


def _run(query: Query, *, write: bool = False) -> Any:
    """Execute a query and return its data."""
    try:
        return query.execute().data
    except APIError as exc:
        raise _translate(exc) from exc
    except httpx.HTTPError as exc:
        logger.warning("cannot reach database", extra={"fields": {"reason": type(exc).__name__}})
        message = "Could not reach Supabase. Check SUPABASE_URL and the network."
        if isinstance(exc, httpx.TimeoutException):
            message = "Supabase took too long to answer."
        if write and not isinstance(exc, (httpx.ConnectError, httpx.ConnectTimeout)):
            message += " The change may or may not have been saved: check before trying again."
        raise AppError(ErrorCode.DATABASE_UNAVAILABLE, message) from exc


def _to_expense(row: dict[str, Any]) -> Expense:
    """Validate a joined expense row into an Expense model."""
    return Expense.model_validate({**row, "category": row["category"]["name"]})


class ExpenseDatabase:
    """Database access layer for users, categories, expenses, and budgets."""

    def __init__(self, client: Client) -> None:
        """Initialize with a Supabase client."""
        self._client = client

    def _live(self, table: str, columns: str, user_id: int) -> Any:
        """Select non-deleted rows for the given user."""
        return self._client.table(table).select(columns).eq("user_id", user_id).is_("deleted_at", "null")

    def _update(self, table: str, row_id: int, user_id: int, changes: dict[str, Any]) -> Any:
        """Build an update query for a non-deleted row owned by the given user."""
        return (
            self._client.table(table)
            .update(changes)
            .eq("user_id", user_id)
            .eq("id", row_id)
            .is_("deleted_at", "null")
        )

    def _rpc(self, function: str, user_id: int, params: dict[str, Any], *, write: bool = False) -> Any:
        """Call a Supabase RPC function scoped to the given user."""
        query = self._client.rpc(function, {"p_user_id": user_id, **params}, get=not write)
        return _run(query, write=write)

    def list_users(self) -> list[User]:
        """Return all active registered users sorted by username."""
        rows = _run(
            self._client.table(USERS).select("id,username,display_name").is_("deleted_at", "null").order("username")
        )
        return [User.model_validate(row) for row in rows]

    def resolve_user(self, username: str = DEFAULT_USER) -> User:
        """Find an active user by username, ignoring case."""
        for user in self.list_users():
            if user.username.lower() == username.lower():
                return user
        raise AppError(ErrorCode.NOT_FOUND, f"No user named '{username}'. Call register_user first.")

    def register_user(self, username: str, display_name: str = "") -> User:
        """Create a new user and seed default categories for them."""
        try:
            rows = _run(
                self._client.table(USERS)
                .insert({"username": username, "display_name": display_name})
                .select("id,username,display_name"),
                write=True,
            )
        except AppError as exc:
            if exc.code is ErrorCode.CONFLICT:
                raise AppError(ErrorCode.CONFLICT, f"A user named '{username}' already exists") from exc
            raise
        if not rows:
            raise AppError(ErrorCode.DATABASE_ERROR, "Failed to create user")
        user = User.model_validate(rows[0])
        seed = [{"user_id": user.id, "name": name} for name in DEFAULT_CATEGORIES]
        _run(self._client.table(CATEGORIES).insert(seed), write=True)
        return user

    def list_categories(self, user_id: int) -> list[Category]:
        """Return all active categories for the user sorted by name."""
        rows = _run(self._live(CATEGORIES, "id,name", user_id).order("name"))
        return [Category.model_validate(row) for row in rows]

    def find_category(self, user_id: int, name: str) -> Category:
        """Find a user's category by name, ignoring case."""
        categories = self.list_categories(user_id)
        for category in categories:
            if category.name.lower() == name.lower():
                return category
        known = ", ".join(category.name for category in categories) or "none yet"
        raise AppError(ErrorCode.NOT_FOUND, f"No category named '{name}'. Existing categories: {known}")

    def add_category(self, user_id: int, name: str) -> Category:
        """Insert a new category for the user and return it."""
        row = {"user_id": user_id, "name": name}
        try:
            rows = _run(self._client.table(CATEGORIES).insert(row).select("id,name"), write=True)
        except AppError as exc:
            if exc.code is ErrorCode.CONFLICT:
                raise AppError(ErrorCode.CONFLICT, f"A category named '{name}' already exists") from exc
            raise
        if not rows:
            raise AppError(ErrorCode.DATABASE_ERROR, "Failed to create category")
        return Category.model_validate(rows[0])

    def add_expense(
        self,
        user_id: int,
        day: date,
        amount: Decimal,
        category_id: int,
        payment_method: str | None,
        note: str,
    ) -> Expense:
        """Insert a new expense entry for the user and return it."""
        row = {
            "user_id": user_id,
            "expense_date": day.isoformat(),
            "amount": str(amount),
            "category_id": category_id,
            "payment_method": payment_method,
            "note": note,
        }
        rows = _run(self._client.table(ENTRIES).insert(row).select(ENTRY_COLUMNS), write=True)
        if not rows:
            raise AppError(ErrorCode.DATABASE_ERROR, "Failed to create expense")
        return _to_expense(rows[0])

    def update_expense(self, user_id: int, expense_id: int, changes: dict[str, Any]) -> Expense:
        """Update fields on a user's existing expense and return the updated record."""
        rows = _run(self._update(ENTRIES, expense_id, user_id, changes).select(ENTRY_COLUMNS), write=True)
        if not rows:
            raise AppError(ErrorCode.NOT_FOUND, f"No expense with id {expense_id}")
        return _to_expense(rows[0])

    def search_expenses(self, user_id: int, from_date: date, to_date: date) -> list[Expense]:
        """Return every expense for the user in the inclusive date range, newest first."""
        rows = self._rpc("expense_search", user_id, {"p_from": from_date.isoformat(), "p_to": to_date.isoformat()})
        return [Expense.model_validate(row) for row in rows]

    def recent_expenses(self, user_id: int, limit: int) -> list[Expense]:
        """Return up to limit most recent active expenses for the user."""
        rows = _run(
            self._live(ENTRIES, ENTRY_COLUMNS, user_id).order("expense_date", desc=True).order("id", desc=True).limit(limit)
        )
        return [_to_expense(row) for row in rows]

    def delete_expenses(
        self, user_id: int, ids: list[int] | None = None, from_date: date | None = None, to_date: date | None = None
    ) -> list[int]:
        """Soft delete a user's expenses by ids or date range, returning deleted ids."""
        params = {
            "p_ids": ids,
            "p_from": from_date.isoformat() if from_date else None,
            "p_to": to_date.isoformat() if to_date else None,
        }
        return self._rpc("expense_soft_delete", user_id, params, write=True)

    def summarize(self, user_id: int, from_date: date, to_date: date) -> list[CategoryTotal]:
        """Return per-category spending totals for the user in the inclusive date range."""
        rows = self._rpc("expense_summary", user_id, {"p_from": from_date.isoformat(), "p_to": to_date.isoformat()})
        return [CategoryTotal.model_validate({**row, "count": row["expense_count"]}) for row in rows]

    def set_budget(self, user_id: int, month: date, category: Category | None, amount: Decimal) -> Budget:
        """Create or update a monthly overall or category budget for the user."""
        params = {
            "p_month": month.isoformat(),
            "p_category_id": category.id if category else None,
            "p_amount": str(amount),
        }
        rows = self._rpc("expense_set_budget", user_id, params, write=True)
        if not rows:
            raise AppError(ErrorCode.DATABASE_ERROR, "Failed to save budget")
        return Budget.model_validate({**rows[0], "category": category.name if category else None})

    def budget_status(self, user_id: int, month: date) -> list[BudgetStatus]:
        """Return each budget for the user's month with spent, remaining, and percent used."""
        statuses = []
        for row in self._rpc("expense_budget_status", user_id, {"p_month": month.isoformat()}):
            amount, spent = Decimal(row["amount"]), Decimal(row["spent"])
            percent_used = (spent * 100 / amount).quantize(CENT, rounding=ROUND_HALF_UP) if amount > 0 else Decimal("0.00")
            derived = {
                "amount": amount,
                "spent": spent,
                "remaining": amount - spent,
                "percent_used": percent_used,
                "over_budget": spent > amount,
            }
            statuses.append(BudgetStatus.model_validate({**row, **derived}))
        return statuses

    def delete_budget(self, user_id: int, month: date, category: Category | None) -> Budget:
        """Soft delete a monthly overall or category budget for the user."""
        query = (
            self._client.table(BUDGETS)
            .update({"deleted_at": "now"})
            .eq("user_id", user_id)
            .eq("month", month.isoformat())
            .is_("deleted_at", "null")
        )
        query = query.eq("category_id", category.id) if category else query.is_("category_id", "null")
        rows = _run(query.select("id,month,amount::text"), write=True)
        if not rows:
            which = f"'{category.name}'" if category else "overall"
            raise AppError(ErrorCode.NOT_FOUND, f"No {which} budget for {month:%Y-%m}")
        return Budget.model_validate({**rows[0], "category": category.name if category else None})
