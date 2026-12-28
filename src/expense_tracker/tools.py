"""The MCP tools."""

from decimal import Decimal
from typing import Annotated, Any

from mcp.server import MCPServer
from mcp.types import ToolAnnotations
from pydantic import BeforeValidator, Field

from expense_tracker.config import Settings
from expense_tracker.db import DEFAULT_USER, ExpenseDatabase
from expense_tracker.models import (
    AmountInput,
    Budget,
    BudgetStatus,
    Category,
    CategoryInput,
    DateInput,
    DeletedExpenses,
    DisplayNameInput,
    Expense,
    ExpenseSearch,
    IdInput,
    MonthInput,
    NoteInput,
    OptionalDateInput,
    OptionalMonthInput,
    PaymentMethod,
    User,
    UserInput,
)
from expense_tracker.utils.dates import month_start, today
from expense_tracker.utils.errors import AppError, ErrorCode
from expense_tracker.utils.responses import ApiResponse, ok
from expense_tracker.utils.validation import check_date_range, check_delete_target, reject_bool

MAX_IDS = 500

READ_ONLY = ToolAnnotations(read_only_hint=True, open_world_hint=False)
ADDS = ToolAnnotations(read_only_hint=False, destructive_hint=False, idempotent_hint=False, open_world_hint=False)
CHANGES = ToolAnnotations(read_only_hint=False, destructive_hint=True, idempotent_hint=True, open_world_hint=False)

UserArg = Annotated[
    UserInput,
    Field(description="Username registered via register_user. Defaults to 'local'"),
]
BudgetCategory = Annotated[
    CategoryInput | None,
    Field(description="Existing category. Leave out for the overall budget, which covers all spending"),
]


def register_tools(mcp: MCPServer, db: ExpenseDatabase, settings: Settings) -> None:
    """Register all user, expense, category, and budget MCP tools."""

    def find_budget_category(user_id: int, name: str | None) -> Category | None:
        """Resolve an optional category name for a user, or return None for overall budgets."""
        return db.find_category(user_id, name) if name is not None else None

    @mcp.tool(annotations=READ_ONLY)
    def list_users() -> ApiResponse[list[User]]:
        """List all registered users. Pass a username as 'user' in other tools to scope data to that user."""
        return ok(db.list_users())

    @mcp.tool(annotations=ADDS)
    def register_user(
        username: Annotated[UserInput, Field(description="Unique username (letters, digits, _, ., -)")],
        display_name: Annotated[DisplayNameInput, Field(description="Optional display name")] = "",
    ) -> ApiResponse[User]:
        """Register a new user with isolated expenses, categories, and budgets."""
        return ok(db.register_user(username, display_name))

    @mcp.tool(annotations=ADDS)
    def add_expense(
        amount: Annotated[AmountInput, Field(description="Positive amount, at most 2 decimal places")],
        category: Annotated[CategoryInput, Field(description="Existing category name, any case")],
        date: Annotated[OptionalDateInput, Field(description="YYYY-MM-DD or DD-MM-YYYY. Defaults to today")] = None,
        payment_method: Annotated[PaymentMethod | None, Field(description="How it was paid, if known")] = None,
        note: Annotated[NoteInput, Field(description="What it was for")] = "",
        user: UserArg = DEFAULT_USER,
    ) -> ApiResponse[Expense]:
        """Record one new expense. If the category does not exist the error lists the ones that do."""
        user_id = db.resolve_user(user).id
        expense = db.add_expense(
            user_id=user_id,
            day=date or today(settings.timezone),
            amount=amount,
            category_id=db.find_category(user_id, category).id,
            payment_method=payment_method,
            note=note,
        )
        return ok(expense)

    @mcp.tool(annotations=READ_ONLY)
    def get_recent_expenses(
        limit: Annotated[
            int,
            Field(ge=1, le=100, description="Number of recent expenses to return (1-100)"),
            BeforeValidator(reject_bool),
        ] = 10,
        user: UserArg = DEFAULT_USER,
    ) -> ApiResponse[list[Expense]]:
        """Get the most recent expenses with their ids. Use this to find an expense's id before updating or deleting."""
        user_id = db.resolve_user(user).id
        return ok(db.recent_expenses(user_id, limit))

    @mcp.tool(annotations=READ_ONLY)
    def search_expenses(
        from_date: Annotated[DateInput, Field(description="First day, YYYY-MM-DD or DD-MM-YYYY")],
        to_date: Annotated[DateInput, Field(description="Last day, included. YYYY-MM-DD or DD-MM-YYYY")],
        user: UserArg = DEFAULT_USER,
    ) -> ApiResponse[ExpenseSearch]:
        """Get every expense between two dates, both included, newest first, with the total."""
        check_date_range(from_date, to_date)
        user_id = db.resolve_user(user).id
        expenses = db.search_expenses(user_id, from_date, to_date)
        total = sum((expense.amount for expense in expenses), Decimal(0))
        result = ExpenseSearch(from_date=from_date, to_date=to_date, expenses=expenses, total=total)
        return ok(result, count=len(expenses))

    @mcp.tool(annotations=CHANGES)
    def update_expense(
        expense_id: Annotated[IdInput, Field(description="Id from get_recent_expenses or search_expenses")],
        amount: Annotated[AmountInput | None, Field(description="New amount")] = None,
        category: Annotated[CategoryInput | None, Field(description="New category, must exist")] = None,
        date: Annotated[OptionalDateInput, Field(description="New date, YYYY-MM-DD or DD-MM-YYYY")] = None,
        payment_method: Annotated[PaymentMethod | None, Field(description="New payment method")] = None,
        note: Annotated[NoteInput | None, Field(description="New note. An empty string clears it")] = None,
        user: UserArg = DEFAULT_USER,
    ) -> ApiResponse[Expense]:
        """Change an existing expense. Only the fields you pass are changed."""
        user_id = db.resolve_user(user).id
        fields: dict[str, Any] = {
            "amount": str(amount) if amount is not None else None,
            "expense_date": date.isoformat() if date is not None else None,
            "payment_method": payment_method,
            "note": note,
        }
        changes = {name: value for name, value in fields.items() if value is not None}
        if category is not None:
            changes["category_id"] = db.find_category(user_id, category).id
        if not changes:
            raise AppError(ErrorCode.VALIDATION_ERROR, "Nothing to update: pass at least one field to change")
        return ok(db.update_expense(user_id, expense_id, changes))

    @mcp.tool(annotations=CHANGES)
    def delete_expenses(
        ids: Annotated[
            list[IdInput] | None, Field(max_length=MAX_IDS, description="Ids of the expenses to delete")
        ] = None,
        from_date: Annotated[OptionalDateInput, Field(description="First day to delete. Needs to_date")] = None,
        to_date: Annotated[OptionalDateInput, Field(description="Last day to delete, included. Needs from_date")] = None,
        user: UserArg = DEFAULT_USER,
    ) -> ApiResponse[DeletedExpenses]:
        """Delete expenses, chosen EITHER by ids OR by a date range (from_date and to_date), never both."""
        check_delete_target(ids, from_date, to_date)
        user_id = db.resolve_user(user).id
        deleted = db.delete_expenses(user_id, ids, from_date, to_date)
        missing = sorted(set(ids or []) - set(deleted))
        if ids and not deleted:
            raise AppError(ErrorCode.NOT_FOUND, f"No expense with id {', '.join(map(str, missing))}")
        return ok(DeletedExpenses(deleted_ids=deleted, not_found_ids=missing), count=len(deleted))

    @mcp.tool(annotations=ADDS)
    def add_category(
        name: Annotated[CategoryInput, Field(description="Name of the new category")],
        user: UserArg = DEFAULT_USER,
    ) -> ApiResponse[Category]:
        """Create an expense category for the user."""
        user_id = db.resolve_user(user).id
        return ok(db.add_category(user_id, name))

    @mcp.tool(annotations=CHANGES)
    def set_monthly_budget(
        amount: Annotated[AmountInput, Field(description="Spending limit for the month")],
        month: Annotated[OptionalMonthInput, Field(description="YYYY-MM. Defaults to this month")] = None,
        category: BudgetCategory = None,
        user: UserArg = DEFAULT_USER,
    ) -> ApiResponse[Budget]:
        """Set the budget for one month, or replace it if there is one. It does not repeat in later months."""
        user_id = db.resolve_user(user).id
        budget = db.set_budget(
            user_id=user_id,
            month=month or month_start(today(settings.timezone)),
            category=find_budget_category(user_id, category),
            amount=amount,
        )
        return ok(budget)

    @mcp.tool(annotations=READ_ONLY)
    def check_monthly_budget(
        month: Annotated[OptionalMonthInput, Field(description="YYYY-MM. Defaults to this month")] = None,
        user: UserArg = DEFAULT_USER,
    ) -> ApiResponse[list[BudgetStatus]]:
        """Show each budget of a month with the amount spent, the amount left and whether it is exceeded."""
        user_id = db.resolve_user(user).id
        return ok(db.budget_status(user_id, month or month_start(today(settings.timezone))))

    @mcp.tool(annotations=CHANGES)
    def delete_monthly_budget(
        month: Annotated[MonthInput, Field(description="Month of the budget, YYYY-MM")],
        category: BudgetCategory = None,
        user: UserArg = DEFAULT_USER,
    ) -> ApiResponse[Budget]:
        """Delete one month's budget. The expenses stay. To undo, set the returned amount again."""
        user_id = db.resolve_user(user).id
        budget = db.delete_budget(user_id, month, find_budget_category(user_id, category))
        return ok(budget)
