# Expense Tracker MCP server

Records expenses, categories and monthly budgets in Supabase, using the official
MCP Python SDK (`mcp` v2).

## Setup

1. Install [uv](https://docs.astral.sh/uv/).
2. In the Supabase dashboard, open **SQL Editor**, paste [../queries.txt](../queries.txt)
   and run it. It is safe to run again.
3. Copy `.env.example` to `.env` and fill in the two required values. The secret key
   is under **Project Settings > API Keys** and starts with `sb_secret_`.
4. Run `uv sync`, then `uv run expense-tracker`. The server waits silently for a client
   on stdin. Press Ctrl+C to stop it.

| Variable | Default | Purpose |
|---|---|---|
| `SUPABASE_URL` | required | `https://<project-ref>.supabase.co` |
| `SUPABASE_SECRET_KEY` | required | The `sb_secret_...` key. It bypasses Row Level Security, so keep it private |
| `TIMEZONE` | `Asia/Kolkata` | Decides what "today" and "this month" mean |
| `REQUEST_TIMEOUT_SECONDS` | `15` | Limit for one Supabase request |
| `LOG_LEVEL` | `INFO` | Logs are JSON lines on stderr |
| `MCP_AUTH_TOKEN` | none | Required for `--http`, at least 32 characters |
| `MCP_HTTP_PORT` | `8000` | Port for `--http` |

## Connect a client

Replace `/path/to` with the real path.

**Claude Code**

    claude mcp add expense-tracker -- uv --directory /path/to/expense_tracker run expense-tracker

**Claude Desktop**: add this to `claude_desktop_config.json` (Settings > Developer >
Edit Config), then restart the app. If it cannot find `uv`, use its full path.

    {
      "mcpServers": {
        "expense-tracker": {
          "command": "uv",
          "args": ["--directory", "/path/to/expense_tracker", "run", "expense-tracker"]
        }
      }
    }

**MCP Inspector**

    npx @modelcontextprotocol/inspector uv --directory /path/to/expense_tracker run expense-tracker

## What it offers

| Tool | What it does |
|---|---|
| `list_users` | List all registered users |
| `register_user` | Register a new user with isolated expenses, categories, and budgets |
| `add_expense` | Add one expense. The date defaults to today |
| `get_recent_expenses` | Get the most recent expenses with their ids |
| `search_expenses` | Expenses from `from_date` to `to_date`, with the total |
| `update_expense` | Change the fields you pass |
| `delete_expenses` | Soft delete by `ids`, or by `from_date` and `to_date`, never both |
| `add_category` | Create a new expense category |
| `set_monthly_budget`, `check_monthly_budget`, `delete_monthly_budget` | A budget for one month, overall or per category |

- **Resources:** `expenses://users`, `expenses://user/{user}/categories`, `expenses://user/{user}/summary/current-month`,
  `expenses://user/{user}/recent`
- **Prompts:** `server_guide`, `user_guide`, `code_review`, `monthly_spending_review`, `budget_planning`, `find_unusual_expenses`

Dates can be given as `YYYY-MM-DD` or `DD-MM-YYYY`, and months as `YYYY-MM`.

### Response shape

Every tool and resource returns this JSON, for errors too:

    {"success": true, "data": {"id": 7, "date": "2026-12-05", "amount": "250.50", ...}, "count": 1, "error": null}
    {"success": false, "data": null, "count": 0, "error": {"code": "NOT_FOUND", "message": "No expense with id 99"}}

Money is a decimal string and dates are `YYYY-MM-DD`. Codes: `VALIDATION_ERROR`,
`NOT_FOUND`, `CONFLICT`, `DATABASE_NOT_READY` (run `queries.txt`), `DATABASE_AUTH`
(check the key), `DATABASE_UNAVAILABLE`, `DATABASE_ERROR`, `INTERNAL_ERROR`.

### Example requests

- "I spent 250 on lunch today, paid by UPI."
- "What did I spend between 1 and 15 December?"
- "Set a food budget of 8000 for this month. How much is left?"
- "Delete expenses 12 and 14." Then: "Undo that."

## Good to know

- A search returns every match, so a very long date range gives a long reply.
- Deleted rows stay in the database with `deleted_at` set.
- Restoring an expense also restores its category if that was deleted. If there is an
  active category with the same name, the expense uses that one.
- Reads are retried after a network failure. Writes never are, because the first try may
  have been saved. The error says so when that is possible.

## Streamable HTTP

    uv run expense-tracker --http

Serves `http://127.0.0.1:8000/mcp`, on this machine only. It does not start without
`MCP_AUTH_TOKEN`, and clients must send `Authorization: Bearer <token>`. To make a token:

    python3 -c "import secrets; print(secrets.token_urlsafe(32))"

## Development

    uv run pytest

The tests replace Supabase with a fake, so they need no `.env` or network. The SQL has its
own tests in [../db_tests/](../db_tests/README.md).

| File | Contents |
|---|---|
| `server.py` | Entry point |
| `config.py` | Settings |
| `db.py` | Supabase client and queries |
| `models.py` | Pydantic types for arguments and results |
| `tools.py`, `resources.py`, `prompts.py` | What the client sees |
| `utils/` | Dates, validation, errors, JSON responses, HTTP token, logging |
