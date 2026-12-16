"""비용 상한 (서비스화 준비)

LLM 호출은 요청마다 돈이 들기 때문에, Agent API 앞에서 세 가지를 막는다.
  1) 사용자(지금은 IP)별 하루 요청 횟수   AGENT_DAILY_LIMIT_PER_USER  (기본 30)
  2) 서비스 전체 하루 요청 횟수          AGENT_DAILY_LIMIT_GLOBAL    (기본 500)
  3) 서비스 전체 하루 토큰 예산          AGENT_DAILY_TOKEN_BUDGET    (기본 2,000,000)
  + 동시에 실행 중인 Agent 수            AGENT_MAX_CONCURRENCY       (기본 4, 프로세스당)

카운트는 MongoDB usage_daily 컬렉션에 날짜(한국 시간)별로 쌓는다.
  _id = "2026-12-15:ip:1.2.3.4"  /  "2026-12-15:__global__"
"""
import os
import threading
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone

from pymongo import ReturnDocument

KST = timezone(timedelta(hours=9))
GLOBAL_KEY = "__global__"


def _env_int(name, default):
    return int(os.getenv(name, str(default)))


class LimitExceeded(Exception):
    """한도 초과. code / message / HTTP status / Retry-After(초)를 담는다."""

    def __init__(self, code, message, status=429, retry_after=None):
        super().__init__(message)
        self.code = code
        self.message = message
        self.status = status
        self.retry_after = retry_after


def today():
    return datetime.now(KST).strftime("%Y-%m-%d")


def seconds_until_reset():
    now = datetime.now(KST)
    tomorrow = (now + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
    return int((tomorrow - now).total_seconds()) + 1


def check_and_count(collection, user_key):
    """한도를 확인하고, 통과하면 오늘 요청 수를 1 올린다. 넘으면 LimitExceeded."""
    per_user = _env_int("AGENT_DAILY_LIMIT_PER_USER", 30)
    global_limit = _env_int("AGENT_DAILY_LIMIT_GLOBAL", 500)
    token_budget = _env_int("AGENT_DAILY_TOKEN_BUDGET", 2_000_000)
    day = today()
    reset = seconds_until_reset()

    g = collection.find_one({"_id": f"{day}:{GLOBAL_KEY}"}) or {}
    if g.get("tokens", 0) >= token_budget:
        raise LimitExceeded("TOKEN_BUDGET", "오늘 AI 사용량 한도에 도달했습니다. 내일 다시 이용해 주세요.",
                            retry_after=reset)
    if g.get("count", 0) >= global_limit:
        raise LimitExceeded("GLOBAL_LIMIT", "오늘 AI 요청이 많아 한도에 도달했습니다. 내일 다시 이용해 주세요.",
                            retry_after=reset)

    doc = collection.find_one_and_update(
        {"_id": f"{day}:{user_key}"},
        {"$inc": {"count": 1}, "$setOnInsert": {"day": day, "user": user_key, "tokens": 0}},
        upsert=True, return_document=ReturnDocument.AFTER,
    )
    if doc["count"] > per_user:
        # 거절된 요청은 사용량에서 빼 둔다 (실제로 LLM을 부르지 않았으므로).
        collection.update_one({"_id": f"{day}:{user_key}"}, {"$inc": {"count": -1}})
        raise LimitExceeded("USER_LIMIT",
                            f"오늘 사용할 수 있는 AI 요청 {per_user}회를 모두 사용했습니다. 내일 다시 이용해 주세요.",
                            retry_after=reset)
    collection.update_one(
        {"_id": f"{day}:{GLOBAL_KEY}"},
        {"$inc": {"count": 1}, "$setOnInsert": {"day": day, "user": GLOBAL_KEY, "tokens": 0}},
        upsert=True,
    )
    return {"used": doc["count"], "limit": per_user, "remaining": max(per_user - doc["count"], 0)}


def add_tokens(collection, user_key, tokens):
    """실행이 끝난 뒤 실제로 쓴 토큰 수를 사용자·전체 합계에 더한다."""
    if not tokens:
        return
    day = today()
    for key in (user_key, GLOBAL_KEY):
        collection.update_one({"_id": f"{day}:{key}"}, {"$inc": {"tokens": int(tokens)}}, upsert=True)


_slots = None
_slots_size = None
_slots_lock = threading.Lock()


@contextmanager
def concurrency_slot():
    """동시에 실행 중인 Agent 수를 제한한다. 자리가 없으면 기다리지 않고 바로 503."""
    global _slots, _slots_size
    size = _env_int("AGENT_MAX_CONCURRENCY", 4)
    with _slots_lock:
        if _slots is None or _slots_size != size:
            _slots, _slots_size = threading.BoundedSemaphore(size), size
        slots = _slots
    if not slots.acquire(blocking=False):
        raise LimitExceeded("BUSY", "지금 AI 요청이 몰려 있습니다. 잠시 후 다시 시도해 주세요.",
                            status=503, retry_after=5)
    try:
        yield
    finally:
        slots.release()
