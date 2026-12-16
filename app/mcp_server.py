"""게시판 MCP 서버입니다. Claude 같은 MCP 클라이언트가 게시판 글을 찾고 읽을 수 있게 도구를 내줍니다.

실행: python app/mcp_server.py
클라이언트가 이 명령으로 서버를 하위 프로세스로 띄우고 stdin/stdout으로 JSON-RPC를 주고받습니다(stdio).
그래서 stdout에는 아무것도 print하면 안 됩니다. 로그는 모두 stderr로 보냅니다.
"""

import logging
import time
from datetime import date
from typing import Annotated

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations
from pydantic import Field

from services import ai, posts
from services.rag import DUPLICATE_DISTANCE, find_similar_posts

# logging은 기본으로 stderr에 씁니다. 클라이언트가 이 로그를 따로 보여 주거나 파일로 남깁니다.
logging.basicConfig(level=logging.INFO, format="%(asctime)s [board-mcp] %(message)s")
log = logging.getLogger("board-mcp")

PREVIEW_LENGTH = 200  # 검색 결과에 보여 줄 본문 앞부분 글자 수. 전체 본문은 get_post로 읽습니다.
READ_ONLY = ToolAnnotations(readOnlyHint=True)  # 모든 도구가 게시판을 바꾸지 않는다고 클라이언트에 알립니다.

mcp = MCPServer(
    "jungle-board",
    instructions=(
        "크래프톤 정글 생활을 다루는 게시판입니다. "
        "글자, 태그, 기간으로 글을 찾을 때는 search_posts, 궁금한 내용을 뜻으로 찾을 때는 semantic_search, "
        "글 전체와 댓글을 읽을 때는 get_post, "
        "글을 요약하거나 댓글을 정리할 때는 summarize_thread, "
        "새 글을 쓰기 전에 비슷한 글이 있는지 볼 때는 detect_duplicate, "
        "글에 붙일 태그를 고를 때는 list_tags, "
        "댓글이 많은 글을 찾을 때는 most_commented_posts를 쓰세요."
    ),
)


def log_call(name, started, **details):
    # 어떤 도구를 어떤 값으로 불렀고 얼마나 걸렸는지 남깁니다.
    values = " ".join(f"{key}={value}" for key, value in details.items())
    log.info("%s %s (%.0fms)", name, values, (time.perf_counter() - started) * 1000)


def load_post(post_id):
    # get_post와 summarize_thread가 같이 씁니다. 모델이 고칠 수 있도록 무엇이 틀렸는지 알려 줍니다.
    if posts.to_object_id(post_id) is None:
        raise ToolError(f"post_id '{post_id}'는 형식이 틀렸습니다. search_posts 결과의 post_id(24자리 16진수)를 그대로 넣으세요.")
    post = posts.get_post(post_id)
    if post is None:
        raise ToolError(f"post_id '{post_id}'인 글이 없습니다. 지워졌을 수 있으니 search_posts로 다시 찾으세요.")
    return post


@mcp.tool(annotations=READ_ONLY)
def search_posts(
    keyword: Annotated[str | None, Field(description="제목이나 본문에 들어 있는 글자. 대소문자는 구분하지 않습니다.")] = None,
    tags: Annotated[list[str] | None, Field(description="이 태그를 모두 가진 글만 찾습니다. 예: [\"코칭실\", \"예약\"]")] = None,
    start_date: Annotated[date | None, Field(description="이 날짜부터 쓴 글 (YYYY-MM-DD, 그날 포함)")] = None,
    end_date: Annotated[date | None, Field(description="이 날짜까지 쓴 글 (YYYY-MM-DD, 그날 포함)")] = None,
    limit: Annotated[int, Field(ge=1, le=posts.SEARCH_LIMIT, description="돌려받을 최대 글 개수")] = 10,
) -> dict:
    """키워드, 태그, 기간으로 게시글을 찾아 최신 글부터 돌려줍니다.

    준 조건만 쓰고, 여러 조건을 주면 모두 맞는 글만 찾습니다. 조건을 하나도 주지 않으면 최신 글 목록입니다.
    키워드는 글자가 그대로 들어 있어야 찾습니다. 결과의 본문은 앞부분만 있으니 전체는 get_post로 읽으세요.
    """
    started = time.perf_counter()
    keyword = keyword.strip() if keyword else None
    tags = [tag.strip() for tag in tags or [] if tag.strip()]
    if start_date and end_date and start_date > end_date:
        raise ToolError(f"start_date({start_date})가 end_date({end_date})보다 늦습니다. 두 날짜를 바꿔서 다시 호출하세요.")

    found = posts.search_posts(keyword, tags, start_date, end_date, limit)
    log_call("search_posts", started, keyword=keyword, tags=tags, start=start_date, end=end_date, found=len(found))
    return {
        "count": len(found),
        "posts": [
            {
                "post_id": post["_id"],
                "title": post["title"],
                "author": post["author"],
                "tags": post["tags"],
                "created_at": post["created_at"],
                "preview": post["content"][:PREVIEW_LENGTH],
            }
            for post in found
        ],
    }


@mcp.tool(annotations=READ_ONLY)
def semantic_search(
    question: Annotated[str, Field(min_length=1, description="찾고 싶은 내용을 쓴 질문. 예: 코칭실은 어떻게 예약해?")],
    count: Annotated[int, Field(ge=1, le=10, description="돌려받을 최대 결과 개수")] = 5,
) -> dict:
    """질문과 뜻이 가까운 게시글을 찾아 본문과 댓글까지 돌려줍니다. 같은 단어가 없어도 찾습니다.

    distance는 0에 가까울수록 비슷합니다. 관련 글이 없어도 항상 결과가 나오니,
    document를 읽고 질문과 관련 있는지 판단하세요. 관련 글이 없으면 찾지 못했다고 답하세요.
    """
    started = time.perf_counter()
    if not question.strip():
        raise ToolError("question에 공백이 아닌 글자를 넣어 주세요.")
    try:
        # 웹 채팅의 기본 설정처럼 질문을 고치지 않고 검색합니다. 검색어는 모델이 바꿔서 다시 부를 수 있습니다.
        chunks, _ = ai.find_chunks(question.strip(), count, rewrite=False, strip=False)
    except Exception as error:
        # Gemini 임베딩 호출이나 Chroma 검색 실패입니다. 자세한 내용은 서버 로그에만 남깁니다.
        log.exception("semantic_search 검색 실패")
        raise ToolError("지금은 뜻으로 검색할 수 없습니다. 잠시 후 다시 시도하거나 search_posts로 찾으세요.") from error
    log_call("semantic_search", started, question=question[:30], found=len(chunks))
    return {
        "count": len(chunks),
        "results": [{**chunk, "distance": round(chunk["distance"], 3)} for chunk in chunks],
    }


@mcp.tool(annotations=READ_ONLY)
def get_post(
    post_id: Annotated[str, Field(description="search_posts, semantic_search, detect_duplicate 결과에 있는 post_id (24자리)")],
) -> dict:
    """게시글 ID로 글의 본문 전체와 댓글을 돌려줍니다. 댓글은 먼저 쓴 것부터 옵니다."""
    started = time.perf_counter()
    post = load_post(post_id)
    log_call("get_post", started, post_id=post_id, comments=len(post["comments"]))
    post["post_id"] = post.pop("_id")  # 다른 도구와 같은 이름으로 맞춥니다.
    return post


@mcp.tool(annotations=READ_ONLY)
def summarize_thread(
    post_id: Annotated[str, Field(description="요약할 글의 post_id (24자리). 이미 알고 있으면 그대로 쓰고, 모르면 검색 도구로 찾으세요.")],
) -> dict:
    """글 하나의 본문과 댓글 전체를 읽고 요약, 핵심 정보, 아직 풀리지 않은 질문을 돌려줍니다.

    글을 요약하거나 댓글을 정리할 때 쓰세요. 댓글이 적거나 없어도 됩니다.
    본문과 댓글을 모두 읽은 결과이므로, 요약하려고 get_post를 함께 부를 필요가 없습니다.
    """
    started = time.perf_counter()
    post = load_post(post_id)
    try:
        summary = ai.summarize_thread(post)
    except Exception as error:
        # Gemini 호출 실패(키 오류, 한도 초과, 시간 초과 등)입니다. 자세한 내용은 서버 로그에만 남깁니다.
        log.exception("summarize_thread 요약 실패")
        raise ToolError("지금은 글을 요약할 수 없습니다(AI API 오류). 잠시 후 다시 시도하거나 get_post로 원문을 읽으세요.") from error
    log_call("summarize_thread", started, post_id=post_id, comments=len(post["comments"]))
    return {
        "post_id": post_id,
        "title": post["title"],
        "comment_count": len(post["comments"]),
        **summary,
    }


@mcp.tool(annotations=READ_ONLY)
def detect_duplicate(
    title: Annotated[str, Field(min_length=1, description="새로 쓰려는 글의 제목")],
    content: Annotated[str, Field(min_length=1, description="새로 쓰려는 글의 본문")],
    count: Annotated[int, Field(ge=1, le=10, description="돌려받을 비슷한 글 개수")] = 3,
    exclude_post_id: Annotated[str | None, Field(description="결과에서 뺄 글의 post_id. 이미 올린 글을 수정하는 중이면 그 글의 ID를 넣으세요.")] = None,
) -> dict:
    """새로 쓰려는 글과 뜻이 비슷한 기존 게시글을 찾아 중복인지 알려 줍니다.

    distance는 0에 가까울수록 비슷합니다. duplicate가 true인 글은 같은 내용일 가능성이 높으니,
    새 글을 쓰기 전에 get_post로 읽어 보고 그 글에 댓글을 다는 편이 나은지 판단하세요.
    """
    started = time.perf_counter()
    if not title.strip() or not content.strip():
        raise ToolError("title과 content에 공백이 아닌 글자를 넣어 주세요.")
    try:
        similar = find_similar_posts(title.strip(), content.strip(), count, exclude_post_id)
    except Exception as error:
        # Gemini 임베딩 호출 실패(키 오류, 한도 초과 등)입니다. 자세한 내용은 서버 로그에만 남깁니다.
        log.exception("detect_duplicate 임베딩 실패")
        raise ToolError("지금은 글을 비교할 수 없습니다(임베딩 API 오류). 잠시 후 다시 시도하세요.") from error
    log_call("detect_duplicate", started, title=title[:30], duplicates=sum(post["duplicate"] for post in similar))
    return {
        "has_duplicate": any(post["duplicate"] for post in similar),
        "threshold": DUPLICATE_DISTANCE,  # distance가 이보다 작으면 중복으로 봅니다.
        "similar_posts": [{**post, "distance": round(post["distance"], 3)} for post in similar],
    }


@mcp.tool(annotations=READ_ONLY)
def list_tags() -> dict:
    """게시판에서 쓰는 모든 태그와 그 태그를 단 글 수를 많이 쓴 것부터 돌려줍니다.

    글에 붙일 태그를 추천할 때 쓰세요. 같은 뜻의 태그가 이미 있으면 새로 만들지 말고 목록의 글자를 그대로 쓰세요.
    """
    started = time.perf_counter()
    tags = posts.list_tags()
    log_call("list_tags", started, found=len(tags))
    return {"count": len(tags), "tags": tags}


@mcp.tool(annotations=READ_ONLY)
def most_commented_posts(
    limit: Annotated[int, Field(ge=1, le=posts.SEARCH_LIMIT, description="돌려받을 최대 글 개수")] = 5,
) -> dict:
    """게시판 전체에서 댓글이 많은 글부터 댓글 수와 함께 돌려줍니다.

    댓글 수가 같으면 최신 글이 먼저 옵니다. 1위와 comment_count가 같은 글은 모두 공동 1위입니다.
    댓글을 직접 세려고 글마다 get_post를 부를 필요가 없습니다.
    """
    started = time.perf_counter()
    found = posts.most_commented_posts(limit)
    log_call("most_commented_posts", started, limit=limit, found=len(found))
    return {
        "count": len(found),
        "posts": [
            {
                "post_id": post["_id"],
                "title": post["title"],
                "author": post["author"],
                "created_at": post["created_at"],
                "comment_count": post["comment_count"],
            }
            for post in found
        ],
    }


if __name__ == "__main__":
    mcp.run()  # 기본 전송 방식은 stdio입니다.
