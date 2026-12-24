"""Current UTC date and time built-in tool."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from pydantic import BaseModel, ConfigDict

from app.tools.schemas import ToolPermission


class CurrentDatetimeArgs(BaseModel):
    """Strict empty input schema for the current_datetime tool."""

    model_config = ConfigDict(extra="forbid")


class CurrentDatetimeTool:
    """Read-only tool returning the server's current UTC date and time."""

    name = "current_datetime"
    description = "Return the server's current date and time in UTC (ISO-8601 format)."
    permission: ToolPermission = "read_only"
    timeout_seconds = 2.0
    args_model = CurrentDatetimeArgs

    async def execute(self, args: BaseModel) -> dict[str, Any]:
        CurrentDatetimeArgs.model_validate(args)
        now = datetime.now(UTC)
        return {
            "utc_iso": now.isoformat(),
            "timezone": "UTC",
            "date": now.date().isoformat(),
            "time": now.time().replace(microsecond=0).isoformat(),
        }
