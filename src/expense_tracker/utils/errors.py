"""Errors whose message is safe to show to the client."""

from enum import StrEnum

from mcp.server.mcpserver.exceptions import ToolError
from pydantic import ValidationError


class ErrorCode(StrEnum):
    """Machine-readable error codes returned in ApiResponse."""

    VALIDATION_ERROR = "VALIDATION_ERROR"
    NOT_FOUND = "NOT_FOUND"
    CONFLICT = "CONFLICT"
    DATABASE_NOT_READY = "DATABASE_NOT_READY"
    DATABASE_AUTH = "DATABASE_AUTH"
    DATABASE_UNAVAILABLE = "DATABASE_UNAVAILABLE"
    DATABASE_ERROR = "DATABASE_ERROR"
    INTERNAL_ERROR = "INTERNAL_ERROR"


class ConfigError(Exception):
    """The environment is missing a setting or has a bad one."""


class AppError(ToolError):
    """An expected failure, reported to the client with a code and a message."""

    def __init__(self, code: ErrorCode, message: str) -> None:
        """Initialize an AppError with an error code and client-safe message."""
        super().__init__(message)
        self.code = code
        self.message = message


def validation_message(exc: ValidationError) -> str:
    """Describe a Pydantic error in one line, without echoing the input."""
    problems = []
    for error in exc.errors(include_url=False, include_input=False):
        field = ".".join(str(part) for part in error["loc"])
        message = error["msg"].removeprefix("Value error, ")
        problems.append(f"{field}: {message}" if field else message)
    return "; ".join(problems)
