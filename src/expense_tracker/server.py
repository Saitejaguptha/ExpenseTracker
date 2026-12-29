"""Entry point: builds the server and runs it."""

import logging
import sys

from mcp.server import MCPServer

from expense_tracker.config import Settings, load_settings
from expense_tracker.db import ExpenseDatabase, create_supabase_client
from expense_tracker.prompts import register_prompts
from expense_tracker.resources import register_resources
from expense_tracker.tools import register_tools
from expense_tracker.utils.auth import http_auth
from expense_tracker.utils.errors import ConfigError
from expense_tracker.utils.logging import configure_logging
from expense_tracker.utils.responses import JsonMCPServer

HTTP_HOST = "0.0.0.0"

INSTRUCTIONS = (
    "Record and search personal expenses per user, and manage their categories and monthly budgets. "
    "Every result is JSON: success, data, count, error. Amounts are decimal text. "
    "Pass the user's username as 'user' to expense, category, and budget tools "
    "(create the user first with register_user if needed). "
    "Use get_recent_expenses or search_expenses to find the id of an expense."
)

logger = logging.getLogger(__name__)


def create_server(settings: Settings, db: ExpenseDatabase, *, http: bool = True) -> MCPServer:
    """Build and configure the Expense Tracker MCP server."""
    auth, verifier = http_auth(settings, HTTP_HOST) if http else (None, None)
    mcp = JsonMCPServer(
        "Expense Tracker",
        instructions=INSTRUCTIONS,
        auth=auth,
        token_verifier=verifier,
        log_level=None,
    )
    register_tools(mcp, db, settings)
    register_resources(mcp, db, settings)
    register_prompts(mcp, settings)
    return mcp


def main() -> None:
    """Load settings, initialize dependencies, and run the MCP server."""
    http = "--stdio" not in sys.argv[1:]
    try:
        settings = load_settings()
        configure_logging(settings.log_level)
        mcp = create_server(settings, ExpenseDatabase(create_supabase_client(settings)), http=http)
    except ConfigError as exc:
        sys.exit(str(exc))

    logger.info("starting", extra={"fields": {"transport": "streamable-http" if http else "stdio"}})
    if http:
        mcp.run(transport="streamable-http", host=HTTP_HOST, port=settings.mcp_http_port)
    else:
        mcp.run()


def _build_entrypoint() -> MCPServer | None:
    """Create a module-level server instance when environment settings are available."""
    try:
        settings = load_settings()
    except ConfigError:
        return None
    return create_server(settings, ExpenseDatabase(create_supabase_client(settings)), http=False)


mcp = _build_entrypoint()
