from db import db


def make_document(post):
    # 글 하나와 댓글을 임베딩할 문자열 하나로 합칩니다. Q&A는 답이 댓글에 있어서 댓글도 넣습니다.
    lines = [f"제목: {post['title']}"]
    if post.get("tags"):
        lines.append(f"태그: {', '.join(post['tags'])}")
    lines.append(f"본문: {post['content']}")

    # 댓글은 먼저 쓴 것부터 넣습니다.
    comments = list(db.comments.find({"post_id": post["_id"]}).sort("_id", 1))
    if comments:
        lines.append("댓글:")
        lines.extend(f"- {comment['content']}" for comment in comments)
    return "\n".join(lines)
