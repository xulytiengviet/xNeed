"""Read-only local MCP tools for xNeed Protocol."""
from __future__ import annotations

from typing import Any, Literal

from .protocol import handle, profile


def main() -> None:
    try:
        from mcp.server.fastmcp import FastMCP
        from mcp.types import ToolAnnotations
    except ModuleNotFoundError as exc:
        if exc.name == "mcp":
            raise SystemExit('Install the extra with python -m pip install ".[mcp]"') from exc
        raise
    from . import _same

    server = FastMCP("xNeed Protocol", instructions=(
        "Use opaque identifiers. Start with xneed_profile, call xneed_decide after each "
        "trusted observation and stop on DONE or HOLD. Only the host may approve spending."
    ))
    hints = ToolAnnotations(readOnlyHint=True, destructiveHint=False,
                            openWorldHint=False, idempotentHint=True)

    @server.tool(annotations=hints)
    def xneed_profile(name: Literal["paid-api", "search", "rag", "data"],
                      request_id: str, input_ref: str, scope: str,
                      budget: int | None = None) -> dict[str, Any]:
        """Build a sample request with empty history and illustrative integer credits."""
        return dict(request=profile(name, request_id=request_id, input_ref=input_ref,
                                    scope=scope, budget=budget), history=[])

    @server.tool(annotations=hints)
    def xneed_decide(message: dict[str, Any]) -> dict[str, Any]:
        """Compute the next ASK, DONE or HOLD. Does not execute any provider."""
        return handle(message)

    @server.tool(annotations=hints)
    def xneed_verify(message: dict[str, Any], packet: dict[str, Any]) -> dict[str, bool]:
        """Recompute a recommendation from a trusted message and compare every field."""
        return {"matches": _same(packet, handle(message))}

    server.run(transport="stdio")


if __name__ == "__main__":
    main()
