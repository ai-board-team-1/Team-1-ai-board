import sys
from contextlib import asynccontextmanager
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

# 지금 쓰는 Python으로 게시판 MCP 서버를 실행합니다.
SERVER = StdioServerParameters(
    command=sys.executable,
    args=[str(Path(__file__).parents[1] / "mcp_server.py")],
)


@asynccontextmanager
async def connect():
    # MCP 서버를 하위 프로세스로 띄우고 연결합니다. async with 블록을 벗어나면 서버도 꺼집니다.
    # 서버를 새로 띄울 때마다 Chroma를 다시 읽으므로, 웹에서 방금 쓴 글도 검색됩니다.
    async with stdio_client(SERVER) as (read, write), ClientSession(read, write) as session:
        await session.initialize()
        yield session


async def list_tools(session):
    return (await session.list_tools()).tools


async def call_tool(session, name, arguments):
    # (결과 글자, 실패 여부)를 돌려줍니다. 도구가 실패해도 예외가 아니라 is_error로 옵니다.
    result = await session.call_tool(name, arguments)
    text = "\n".join(content.text for content in result.content if content.type == "text")
    return text, bool(result.is_error)
