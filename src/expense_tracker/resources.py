"""The MCP resources. Each returns the same JSON shape as the tools."""

from decimal import Decimal

from mcp.server import MCPServer

from expense_tracker.config import Settings
from expense_tracker.db import ExpenseDatabase
from expense_tracker.models import Category, Expense, MonthSummary, User
from expense_tracker.utils.dates import month_end, month_start, today
from expense_tracker.utils.responses import ApiResponse, json_resource, ok

RECENT_LIMIT = 10
JSON = "application/json"


def register_resources(mcp: MCPServer, db: ExpenseDatabase, settings: Settings) -> None:
    """Register all read-only MCP resources."""
    @mcp.resource("expenses://users", mime_type=JSON)
    @json_resource
    def users() -> ApiResponse[list[User]]:
        """All registered users."""
        return ok(db.list_users())

    @mcp.resource("expenses://user/{user}/categories", mime_type=JSON)
    @json_resource
    def categories(user: str) -> ApiResponse[list[Category]]:
        """The given user's expense categories."""
        return ok(db.list_categories(db.resolve_user(user).id))

    @mcp.resource("expenses://user/{user}/summary/current-month", mime_type=JSON)
    @json_resource
    def current_month_summary(user: str) -> ApiResponse[MonthSummary]:
        """This month's spending for the given user: total and breakdown per category."""
        month = month_start(today(settings.timezone))
        by_category = db.summarize(db.resolve_user(user).id, month, month_end(month))
        total = sum((row.total for row in by_category), Decimal(0))
        count = sum(row.count for row in by_category)
        summary = MonthSummary(month=month, total=total, by_category=by_category)
        return ok(summary, count=count)

    @mcp.resource("expenses://user/{user}/recent", mime_type=JSON)
    @json_resource
    def recent_expenses(user: str) -> ApiResponse[list[Expense]]:
        """The 10 most recent expenses for the given user."""
        return ok(db.recent_expenses(db.resolve_user(user).id, RECENT_LIMIT))
