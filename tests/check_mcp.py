"""Smoke-test a real child process using the optional MCP SDK."""
import asyncio
import sys

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from xneed.protocol import PROFILES, handle


async def check():
    params = StdioServerParameters(command=sys.executable, args=["-m", "xneed.mcp_server"])
    async with stdio_client(params) as (rx, tx):
        async with ClientSession(rx, tx) as session:
            await session.initialize()
            tools = (await session.list_tools()).tools
            assert {t.name for t in tools} == {"xneed_profile", "xneed_decide", "xneed_verify"}
            assert all(t.annotations.readOnlyHint and not t.annotations.openWorldHint for t in tools)

            async def call(method, **args):
                result = await session.call_tool(method, args)
                assert not result.isError, result.content
                return result.structuredContent

            for name in PROFILES:
                msg = await call("xneed_profile", name=name, request_id="job-1",
                                 scope="demo", input_ref="item-1")
                packet = await call("xneed_decide", message=msg)
                assert packet == handle(msg)
                assert await call("xneed_verify", message=msg, packet=packet) == {"matches": True}
                packet["price"] += 1
                assert await call("xneed_verify", message=msg, packet=packet) == {"matches": False}
            print("Verified MCP stdio, 3 tools and 4 profiles")


if __name__ == "__main__":
    asyncio.run(asyncio.wait_for(check(), timeout=45))
