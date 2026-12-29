"""The MCP prompts."""

from datetime import date, timedelta

from mcp.server import MCPServer
from mcp.shared.exceptions import MCPError
from mcp.types import INVALID_PARAMS

from expense_tracker.config import Settings
from expense_tracker.utils.dates import month_end, month_start, parse_month, today


def register_prompts(mcp: MCPServer, settings: Settings) -> None:
    """Register all MCP prompts."""

    def month_or_current(month: str) -> date:
        """Parse a YYYY-MM month or default to the current month."""
        if not month.strip():
            return month_start(today(settings.timezone))
        try:
            return parse_month(month)
        except ValueError as exc:
            raise MCPError(code=INVALID_PARAMS, message=str(exc)) from exc

    @mcp.prompt()
    def server_guide() -> str:
        """Complete overview of the Expense Tracker MCP server, its tools, resources, and error-recovery workflows."""
        return (
            f"Today is {today(settings.timezone)} (timezone: {settings.timezone}).\n"
            "You are connected to the Expense Tracker MCP server. Every tool and resource returns JSON with:\n"
            '  {"success": bool, "data": ..., "count": int, "error": {"code": str, "message": str} | null}\n\n'
            "## Tools\n"
            "- list_users(): List all registered users and their usernames.\n"
            "- register_user(username, display_name?): Register a new user with isolated data.\n"
            "- add_expense(user, amount, category, date?, payment_method?, note?): Record an expense.\n"
            "- get_recent_expenses(user, limit=10): Get the latest expenses with their ids.\n"
            "- search_expenses(user, from_date, to_date): Get all expenses in a date range and their total.\n"
            "- update_expense(user, expense_id, amount?, category?, date?, payment_method?, note?): Update fields.\n"
            "- delete_expenses(user, ids?, from_date?, to_date?): Soft-delete by ids OR by date range.\n"
            "- add_category(user, name): Create a new category for the user.\n"
            "- set_monthly_budget(user, amount, month?, category?): Set or replace a monthly budget.\n"
            "- check_monthly_budget(user, month?): View budgets, spent, remaining, and whether exceeded.\n"
            "- delete_monthly_budget(user, month, category?): Delete a month's overall or category budget.\n\n"
            "## Resources\n"
            "- expenses://users: List all registered users.\n"
            "- expenses://user/{user}/categories: List available categories for the given user.\n"
            "- expenses://user/{user}/recent: Last 10 expenses for the given user.\n"
            "- expenses://user/{user}/summary/current-month: Current month total and per-category breakdown for the given user.\n\n"
            "## Workflows & Error Recovery\n"
            "0. Missing user (NOT_FOUND on any tool when passing user=...):\n"
            "   - Call list_users() to check existing usernames, or register_user(username=..., display_name=...) "
            "first, then retry the original tool.\n"
            "1. Missing category (NOT_FOUND on add_expense / update_expense / set_monthly_budget):\n"
            "   - The error lists existing categories. Either pick a matching existing category (case-insensitive) "
            "or call add_category(name=...) first, then retry the original tool.\n"
            "2. Duplicate category (CONFLICT on add_category):\n"
            "   - The category already exists; proceed directly with add_expense or set_monthly_budget.\n"
            "3. Finding an expense_id before update_expense or delete_expenses:\n"
            "   - Never guess an id. Call get_recent_expenses() for recent items, or search_expenses(from_date, to_date) "
            "for a date range, then pass the returned id.\n"
            "4. Deleting by date range (delete_expenses):\n"
            "   - Pass either ids OR both from_date and to_date, never both. Call search_expenses first to confirm "
            "which expenses will be deleted.\n"
            "5. Validation rules (VALIDATION_ERROR):\n"
            "   - Dates: YYYY-MM-DD, DD-MM-YYYY, YYYY/MM/DD, or DD/MM/YYYY. Months: YYYY-MM or MM-YYYY.\n"
            "   - Amounts must be > 0 with at most 2 decimal places. Do not pass currency (not used).\n"
            "   - payment_method must be one of: cash, upi, credit_card, debit_card, net_banking, wallet, other.\n"
            "   - update_expense requires at least one field to change besides expense_id.\n"
            "6. Budget not found (NOT_FOUND on delete_monthly_budget):\n"
            "   - Call check_monthly_budget(month=...) to see existing overall and category budgets for that month.\n"
            "7. Network/timeout on a write (DATABASE_UNAVAILABLE):\n"
            "   - If the error says the change may have been saved, call get_recent_expenses() or search_expenses() "
            "before retrying to avoid duplicate entries."
        )

    @mcp.prompt()
    def monthly_spending_review(user: str, month: str = "") -> str:
        """Review a user's spending for a month against the month before. month is YYYY-MM, default this month."""
        start = month_or_current(month)
        previous_end = start - timedelta(days=1)
        return (
            f"Today is {today(settings.timezone)}. Review spending for user '{user}' for {start:%Y-%m} "
            f"(pass user='{user}' to all tool calls).\n"
            f"1. Call search_expenses from {start} to {month_end(start)}, and again from "
            f"{month_start(previous_end)} to {previous_end} for comparison.\n"
            f"2. Call check_monthly_budget for {start:%Y-%m}.\n"
            "3. Show the total and breakdown per category, what changed most since the month before, "
            "and any budget that is exceeded or close to it.\n"
            "4. Suggest up to three realistic ways to save. "
            "If the month is not over yet, say so when comparing."
        )

    @mcp.prompt()
    def budget_planning(user: str, month: str = "") -> str:
        """Plan budgets for a user's month from recent spending. month is YYYY-MM, default this month."""
        start = month_or_current(month)
        history_end = start - timedelta(days=1)
        history_start = month_start(month_start(month_start(history_end) - timedelta(days=1)) - timedelta(days=1))
        return (
            f"Today is {today(settings.timezone)}. Help plan the budget for user '{user}' for {start:%Y-%m} "
            f"(pass user='{user}' to all tool calls).\n"
            f"1. Call search_expenses from {history_start} to {history_end} (the three months before) and "
            "work out the monthly average per category.\n"
            f"2. Call check_monthly_budget for {start:%Y-%m} to see the budgets already set.\n"
            "3. Propose an overall budget and one per main category, with a short reason for each.\n"
            "4. Ask me to confirm or adjust. Only then call set_monthly_budget for each one."
        )

    @mcp.prompt()
    def find_unusual_expenses(user: str, month: str = "") -> str:
        """Look for unusual expenses for a user in a month. month is YYYY-MM, default this month."""
        start = month_or_current(month)
        history_start = month_start(month_start(start - timedelta(days=1)) - timedelta(days=1))
        return (
            f"Today is {today(settings.timezone)}. Look for unusual expenses for user '{user}' in {start:%Y-%m} "
            f"(pass user='{user}' to all tool calls).\n"
            f"1. Call search_expenses from {history_start} to {month_end(start)}. Treat the months before "
            f"{start:%Y-%m} as what is normal.\n"
            "2. Point out amounts far above normal for their category, possible duplicates (same amount and "
            "category on the same or next day), and likely mistakes such as an extra zero.\n"
            "3. List each with its id, date, amount and the reason. If nothing stands out, say so.\n"
            "4. Do not change or delete anything unless I ask."
        )

    @mcp.prompt()
    def code_review() -> str:
        """Production code review checklist for the Expense Tracker MCP server."""
        return (
            "Review the Expense Tracker MCP codebase for production readiness across these areas:\n"
            "1. Multi-user isolation: Every query, insert, update, delete, and RPC must scope by user_id "
            "resolved from expense_users so separate clients cannot read or modify each other's data.\n"
            "2. Error handling: All expected failures (missing user, missing category, duplicate name, "
            "invalid date/amount/range, missing record, DB errors) must raise AppError and return ApiResponse.\n"
            "3. Input validation: Reject unknown arguments, booleans as IDs/limits, blank optional dates, "
            "and invalid date ranges.\n"
            "4. Code hygiene: No unused files, imports, functions, or redundant inline comments; concise "
            "docstrings on all classes and functions.\n"
            "5. Schema alignment: Python queries and RPC signatures must match the live Supabase tables and functions."
        )

    @mcp.prompt()
    def user_guide(username: str = "") -> str:
        """How to list, register, and use user-scoped expenses, categories, and budgets."""
        target = username.strip() or "<username>"
        return (
            "Follow this workflow to manage user-specific data in Expense Tracker:\n"
            "1. Check existing users: Call list_users() or read the expenses://users resource.\n"
            f"2. Create a user (if '{target}' is not listed): Call register_user(username='{target}', "
            "display_name='...'). This creates the user and seeds their default categories.\n"
            f"3. Record & manage data for that user: Pass user='{target}' to any tool:\n"
            f"   - add_expense(amount=..., category=..., user='{target}')\n"
            f"   - add_category(name=..., user='{target}')\n"
            f"   - set_monthly_budget(amount=..., month=..., category=..., user='{target}')\n"
            f"   - update_expense(expense_id=..., ..., user='{target}')\n"
            f"   - delete_expenses(ids=[...], user='{target}')\n"
            f"4. Get details for that user:\n"
            f"   - Recent expenses & IDs: get_recent_expenses(limit=10, user='{target}')\n"
            f"   - Date-range expenses & total: search_expenses(from_date=..., to_date=..., user='{target}')\n"
            f"   - Monthly budgets & spend: check_monthly_budget(month=..., user='{target}')"
        )
