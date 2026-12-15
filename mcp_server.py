from mcp.server import MCPServer
from mcp_tools import (
    search_posts as search_posts_impl,
    get_post as get_post_impl,
    suggest_tags as suggest_tags_impl,
    detect_duplicate as detect_duplicate_impl,
    summarize_thread as summarize_thread_impl,
    rag_search as rag_search_impl,
)

mcp = MCPServer("ai-board")


@mcp.tool()
def rag_search(question: str, limit: int = 5) -> dict:
    """질문과 의미가 비슷한 게시글을 임베딩으로 찾아 ID, 제목, 점수, 관련 문장을 돌려준다."""
    return rag_search_impl(question, limit)


@mcp.tool()
def search_posts(keyword: str, limit: int = 5) -> dict:
    """키워드가 제목·본문·태그에 들어 있는 게시글을 검색한다."""
    return search_posts_impl(keyword, limit)


@mcp.tool()
def get_post(post_id: str) -> dict:
    """게시글 ID로 상세 정보를 조회한다."""
    return get_post_impl(post_id)


@mcp.tool()
def summarize_thread(post_id: str) -> dict:
    """게시글과 댓글 흐름을 요약한다."""
    return summarize_thread_impl(post_id)


@mcp.tool()
def suggest_tags(content: str, title: str = "") -> dict:
    """Gemini를 사용해 게시글 태그를 추천한다."""
    return suggest_tags_impl(content, title)


@mcp.tool()
def detect_duplicate(title: str, body: str, limit: int = 5) -> dict:
    """기존 게시글과 제목 및 본문의 유사도를 비교한다."""
    return detect_duplicate_impl(title, body, limit)


if __name__ == "__main__":
    mcp.run(transport="stdio")
