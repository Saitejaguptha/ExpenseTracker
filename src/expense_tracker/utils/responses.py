"""The one JSON shape every tool and resource returns."""

import functools
import logging
import time
from collections.abc import Callable
from typing import Any, Generic, ParamSpec, TypeVar

from mcp.server import MCPServer
from mcp.server.mcpserver import Context
from mcp.server.mcpserver.exceptions import ToolError, UnexpectedToolError
from mcp.shared.exceptions import MCPError
from mcp.types import CallToolResult, InputRequiredResult, TextContent
from pydantic import BaseModel, ValidationError

from expense_tracker.utils.errors import AppError, ErrorCode, validation_message

logger = logging.getLogger(__name__)

T = TypeVar("T")
P = ParamSpec("P")

INTERNAL_MESSAGE = "Something went wrong in the server. See its log for details."


class ErrorInfo(BaseModel):
    """Structured error payload in ApiResponse."""

    code: ErrorCode
    message: str


class ApiResponse(BaseModel, Generic[T]):
    """Standard JSON response envelope for all tools and resources."""

    success: bool
    data: T | None
    count: int
    error: ErrorInfo | None


def ok(data: T, count: int | None = None) -> ApiResponse[T]:
    """Wrap a result. count defaults to the length of a list, or 1."""
    if count is None:
        count = len(data) if isinstance(data, list) else 1
    return ApiResponse(success=True, data=data, count=count, error=None)


def failure(code: ErrorCode, message: str) -> ApiResponse[Any]:
    """Build an error ApiResponse."""
    return ApiResponse(success=False, data=None, count=0, error=ErrorInfo(code=code, message=message))


class JsonMCPServer(MCPServer):
    """An MCPServer whose tool errors use ApiResponse too.

    By default the SDK reports a failed call, including arguments that do not
    match the schema, as plain text. It also ignores unknown arguments, which is
    unsafe here: a misspelled filter on a delete would delete too much.
    """

    async def call_tool(
        self, name: str, arguments: dict[str, Any], context: Context[Any, Any] | None = None
    ) -> CallToolResult | InputRequiredResult:
        """Validate arguments, invoke the tool, and wrap errors in ApiResponse."""
        started = time.monotonic()
        error: ApiResponse[Any] | None = None
        try:
            await self._reject_unknown_arguments(name, arguments)
            return await super().call_tool(name, arguments, context)
        except MCPError:
            raise
        except Exception as exc:
            error = _describe(name, exc)
            return CallToolResult(
                content=[TextContent(type="text", text=error.model_dump_json(indent=2))],
                structured_content=error.model_dump(mode="json"),
                is_error=True,
            )
        finally:
            logger.info(
                "tool call",
                extra={
                    "fields": {
                        "tool": name,
                        "duration_ms": round((time.monotonic() - started) * 1000),
                        "error_code": error.error.code if error and error.error else None,
                    }
                },
            )

    async def _reject_unknown_arguments(self, name: str, arguments: dict[str, Any]) -> None:
        """Raise VALIDATION_ERROR if any argument is not in the tool's schema."""
        for tool in await self.list_tools():
            if tool.name == name:
                allowed = tool.input_schema.get("properties", {})
                unknown = sorted(set(arguments) - set(allowed))
                if unknown:
                    raise AppError(
                        ErrorCode.VALIDATION_ERROR,
                        f"Unknown argument: {', '.join(unknown)}. Allowed: {', '.join(allowed) or 'none'}",
                    )


def _describe(name: str, exc: Exception) -> ApiResponse[Any]:
    """Convert an exception raised during tool execution into an ApiResponse."""
    cause = exc if isinstance(exc, AppError) else exc.__cause__
    if isinstance(exc, ToolError) and not isinstance(exc, UnexpectedToolError):
        if isinstance(cause, AppError):
            return failure(cause.code, cause.message)
        if isinstance(cause, ValidationError):
            return failure(ErrorCode.VALIDATION_ERROR, validation_message(cause))
        return failure(ErrorCode.NOT_FOUND, f"Unknown tool: {name}")
    logger.error("tool crashed", exc_info=exc, extra={"fields": {"tool": name}})
    return failure(ErrorCode.INTERNAL_ERROR, INTERNAL_MESSAGE)


def json_resource(function: Callable[P, ApiResponse[Any]]) -> Callable[P, str]:
    """Return a resource's ApiResponse as JSON text, and its errors the same way."""

    @functools.wraps(function)
    def wrapper(*args: P.args, **kwargs: P.kwargs) -> str:
        try:
            response = function(*args, **kwargs)
        except AppError as exc:
            response = failure(exc.code, exc.message)
        except Exception:
            logger.exception("resource crashed", extra={"fields": {"resource": function.__name__}})
            response = failure(ErrorCode.INTERNAL_ERROR, INTERNAL_MESSAGE)
        return response.model_dump_json(indent=2)

    wrapper.__annotations__ = {**function.__annotations__, "return": str}
    return wrapper
