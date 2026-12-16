"""같은 에이전트를 LangGraph로 다시 짠 버전 (agent.py와 비교용).

agent.py의 for/if 루프 한 덩어리를,
  classify_node -> (unknown_node | setup_node) -> llm_node <-> tool_node -> finalize_node
라는 노드/엣지 그래프로 쪼갠 것이다. 판단 로직(classify, tool 실행, 최종 답변 생성)은
agent.py의 것을 그대로 재사용해서 "같은 두뇌, 다른 뼈대"로 공정 비교한다.

관측은 LangSmith를 쓴다: LANGCHAIN_TRACING_V2=true, LANGCHAIN_API_KEY를 .env에 넣으면
자동으로 이 그래프 구조 자체가 LangSmith에 그려지고, 이번 실행이 어느 노드를 거쳐갔는지
하이라이트된다 (agent.py 쪽은 Langfuse로 같은 역할을 한다).
"""
import os
import json
import time
from datetime import datetime, timezone
from typing import TypedDict, Optional, Any, List, Dict

from google.genai import types
from langgraph.graph import StateGraph, END

from database import agent_runs_collection
from mcp_tools import CURRENT_RUN_ID, CURRENT_USAGE, CURRENT_DEADLINE, new_usage, time_left, gemini_generate
from agent import (
    classify, execute_tool_call, _config, _collect_sources, _summarize_result, _json_safe,
    _finalize, _metrics, _save, _clean_citations, observe, get_client,
    INTENTS, SYSTEM_BASE, UNKNOWN_ANSWER, MAX_STEPS, FINALIZE_RESERVE_SEC, AGENT_DEADLINE_SEC,
)

# --------------------------------------------------
# 상태: agent.py의 _run() 안에 흩어져 있던 지역변수들을 스키마로 선언
# --------------------------------------------------
class AgentState(TypedDict, total=False):
    request_text: str
    run_id: Any
    started: Any
    max_steps: int

    intent: str
    classify_method: str
    system: str
    allowed: List[str]
    contents: List[Any]
    seen: set
    used: List[str]
    failures: List[Dict]
    steps: List[Dict]
    sources: Dict[str, str]
    answer: Optional[str]
    stopped_by: str
    iteration: int
    pending_calls: List[Any]
    final_result: Dict


# --------------------------------------------------
# 노드: agent.py의 코드 조각을 그대로 옮겨 담음
# --------------------------------------------------
def classify_node(state: AgentState) -> dict:
    intent, method = classify(state["request_text"])
    return {"intent": intent, "classify_method": method}


def route_after_classify(state: AgentState) -> str:
    return "unknown_node" if state["intent"] == "unknown" else "setup_node"


def unknown_node(state: AgentState) -> dict:
    result = {
        "run_id": str(state["run_id"]), "intent": "unknown", "intent_label": "분류 불가",
        "classify_method": state["classify_method"], "answer": UNKNOWN_ANSWER,
        "used_tools": [], "failures": [], "sources": [], "iterations": 0,
        "stopped_by": "unknown_intent", "steps": [],
        "answer_text": UNKNOWN_ANSWER, "cited_sources": [], "metrics": _metrics(state["started"]),
        "engine": "langgraph",
    }
    _save(state["run_id"], state["started"], {**result, "status": "done"})
    return {"final_result": result}


def setup_node(state: AgentState) -> dict:
    spec = INTENTS[state["intent"]]
    system = f"{SYSTEM_BASE}\n\n[요청 유형: {spec['label']}]\n{spec['guide']}"
    contents = [types.Content(role="user", parts=[types.Part(text=state["request_text"])])]
    return {
        "allowed": spec["tools"], "system": system, "contents": contents,
        "seen": set(), "used": [], "failures": [], "steps": [], "sources": {},
        "answer": None, "stopped_by": "answered", "iteration": 0, "pending_calls": [],
    }


def llm_node(state: AgentState) -> dict:
    """에이전트 LLM 한 번 호출: tool을 더 요청하는지, 최종 답변인지 판단."""
    iteration = state["iteration"] + 1

    if iteration > 1 and time_left() < FINALIZE_RESERVE_SEC + 5:
        return {"iteration": iteration - 1, "stopped_by": "deadline", "pending_calls": []}

    declarations, tool_config = _config(state["allowed"], force_tool=(iteration == 1))
    try:
        response = gemini_generate(
            model=os.getenv("GEMINI_MODEL"),
            contents=state["contents"],
            config=types.GenerateContentConfig(
                system_instruction=state["system"],
                tools=[types.Tool(function_declarations=declarations)],
                tool_config=tool_config,
                automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
            ),
        )
    except Exception as exc:
        from agent import describe_llm_error
        failures = state["failures"] + [{"tool": "(LLM)", "error_code": "LLM_ERROR",
                         "reason": f"Agent LLM 호출 실패 ({describe_llm_error(exc)})"}]
        return {"iteration": iteration, "failures": failures, "stopped_by": "llm_error", "pending_calls": []}

    candidate = (response.candidates or [None])[0]
    parts = (candidate.content.parts if candidate and candidate.content else None) or []
    calls = [p.function_call for p in parts if p.function_call]

    if not calls:
        try:
            answer = (response.text or "").strip() or None
        except Exception:
            answer = None
        stopped_by = state["stopped_by"] if answer is not None else "empty_answer"
        return {"iteration": iteration, "answer": answer, "stopped_by": stopped_by, "pending_calls": []}

    contents = state["contents"] + [candidate.content]
    return {"iteration": iteration, "contents": contents, "pending_calls": calls}


def route_after_llm(state: AgentState) -> str:
    """판단 결과에 따라 갈라지는 지점: tool이 더 필요하면 tool_node, 아니면 finalize_node."""
    if state.get("pending_calls"):
        return "tool_node"
    return "finalize_node"


def tool_node(state: AgentState) -> dict:
    seen = state["seen"]
    used = list(state["used"])
    failures = list(state["failures"])
    steps = list(state["steps"])
    sources = dict(state["sources"])
    reply_parts = []

    for fc in state.get("pending_calls") or []:
        args = dict(fc.args or {})
        result, executed = execute_tool_call(fc.name, args, state["allowed"], seen)
        if executed:
            used.append(fc.name)
        if not result.get("success"):
            failures.append({"tool": fc.name, "error_code": result.get("error_code"),
                             "reason": result.get("error")})
        _collect_sources(result, sources)
        steps.append({
            "step": state["iteration"], "tool": fc.name, "input": _json_safe(args),
            "executed": executed, "success": bool(result.get("success")),
            "result_summary": _summarize_result(result),
        })
        reply_parts.append(types.Part.from_function_response(name=fc.name, response=result))

    contents = state["contents"] + [types.Content(role="user", parts=reply_parts)]
    return {"contents": contents, "seen": seen, "used": used, "failures": failures,
            "steps": steps, "sources": sources, "pending_calls": []}


def route_after_tool(state: AgentState) -> str:
    """agent.py의 for-else와 같은 효과: max_steps에 닿았으면 더 안 묻고 마무리."""
    if state["iteration"] >= state["max_steps"]:
        return "finalize_node"
    return "llm_node"


def finalize_node(state: AgentState) -> dict:
    stopped_by = "max_steps" if state["iteration"] >= state["max_steps"] and state["stopped_by"] == "answered" \
        and state.get("pending_calls") == [] and state.get("answer") is None else state["stopped_by"]
    used = list(state["used"])
    failures = list(state["failures"])
    steps = list(state["steps"])
    sources = dict(state["sources"])
    contents = state["contents"]
    seen = state["seen"]
    answer = state.get("answer")

    # agent.py와 동일한 안전장치: tool을 하나도 못 썼으면 rag_search로 근거라도 남긴다.
    if not used and "rag_search" in state["allowed"]:
        args = {"question": state["request_text"][:300]}
        result, executed = execute_tool_call("rag_search", args, state["allowed"], seen)
        if executed:
            used.append("rag_search")
        if not result.get("success"):
            failures.append({"tool": "rag_search", "error_code": result.get("error_code"),
                             "reason": result.get("error")})
        _collect_sources(result, sources)
        steps.append({"step": state["iteration"], "tool": "rag_search", "input": args, "executed": executed,
                      "success": bool(result.get("success")), "fallback": True,
                      "result_summary": _summarize_result(result)})
        contents = contents + [types.Content(role="user", parts=[types.Part(
            text="[rag_search 결과]\n" + json.dumps(result, ensure_ascii=False)[:4000])])]

    if answer is None:
        answer = _finalize(contents, state["system"], stopped_by, sources)
    answer = _clean_citations(answer)

    tool_names = list(dict.fromkeys(used))
    footer = "\n\n---\n사용한 tool: " + (", ".join(tool_names) if tool_names else "없음")
    if failures:
        footer += "\n실패한 tool: " + "; ".join(
            f"{f['tool']} [{f['error_code']}] {f['reason']}" for f in failures)
    if stopped_by == "max_steps":
        footer += f"\n(최대 반복 횟수 {state['max_steps']}회에 도달해 지금까지의 정보로 답변했습니다.)"
    if stopped_by == "deadline":
        footer += f"\n(시간 제한 {AGENT_DEADLINE_SEC:.0f}초에 가까워져 지금까지의 정보로 답변했습니다.)"
    all_sources = [{"post_id": k, "title": v} for k, v in sources.items()]

    result = {
        "run_id": str(state["run_id"]),
        "intent": state["intent"],
        "intent_label": INTENTS[state["intent"]]["label"],
        "classify_method": state["classify_method"],
        "answer": answer + footer,
        "used_tools": tool_names,
        "failures": failures,
        "sources": all_sources,
        "iterations": state["iteration"],
        "stopped_by": stopped_by,
        "steps": steps,
        "answer_text": answer,
        "cited_sources": [x for x in all_sources if x["post_id"] in answer] or all_sources[:3],
        "metrics": _metrics(state["started"]),
        "engine": "langgraph",
    }
    _save(state["run_id"], state["started"], {**result, "status": "done"})
    return {"final_result": result}


# --------------------------------------------------
# 그래프 조립: 노드/엣지를 코드 구조로 선언 (이 부분이 LangSmith가 그려주는 그림의 재료)
# --------------------------------------------------
def build_graph():
    g = StateGraph(AgentState)
    g.add_node("classify_node", classify_node)
    g.add_node("unknown_node", unknown_node)
    g.add_node("setup_node", setup_node)
    g.add_node("llm_node", llm_node)
    g.add_node("tool_node", tool_node)
    g.add_node("finalize_node", finalize_node)

    g.set_entry_point("classify_node")
    g.add_conditional_edges("classify_node", route_after_classify,
                            {"unknown_node": "unknown_node", "setup_node": "setup_node"})
    g.add_edge("unknown_node", END)
    g.add_edge("setup_node", "llm_node")
    g.add_conditional_edges("llm_node", route_after_llm,
                            {"tool_node": "tool_node", "finalize_node": "finalize_node"})
    g.add_conditional_edges("tool_node", route_after_tool,
                            {"llm_node": "llm_node", "finalize_node": "finalize_node"})
    g.add_edge("finalize_node", END)
    return g.compile()


_GRAPH = None


def get_graph():
    global _GRAPH
    if _GRAPH is None:
        _GRAPH = build_graph()
    return _GRAPH


# --------------------------------------------------
# 외부에서 부르는 진입점: agent.run_agent()와 같은 모양
# --------------------------------------------------
@observe(name="agent_run_langgraph")
def run_agent_langgraph(request_text, max_steps=None):
    max_steps = max_steps or MAX_STEPS
    started = datetime.now(timezone.utc)
    run_id = agent_runs_collection.insert_one({
        "request": request_text, "status": "running", "started_at": started, "engine": "langgraph",
    }).inserted_id
    token = CURRENT_RUN_ID.set(str(run_id))
    usage_token = CURRENT_USAGE.set(new_usage())
    deadline_token = CURRENT_DEADLINE.set(time.monotonic() + AGENT_DEADLINE_SEC)
    if get_client:
        try:
            get_client().update_current_trace(metadata={"run_id": str(run_id)}, tags=["ai-board", "langgraph"])
        except Exception:
            pass
    try:
        graph = get_graph()
        init_state = {
            "request_text": request_text, "run_id": run_id, "started": started,
            "max_steps": max_steps, "iteration": 0, "pending_calls": [],
        }
        final_state = graph.invoke(init_state, config={
            "recursion_limit": max_steps * 3 + 10,
            # LangSmith 트레이스에서 이 실행을 구분하기 쉽게 이름/태그를 붙인다.
            "run_name": f"agent_run_langgraph ({request_text[:40]})",
            "tags": ["ai-board", "langgraph"],
            "metadata": {"run_id": str(run_id)},
        })
        return final_state["final_result"]
    except Exception as exc:
        _save(run_id, started, {"status": "error", "error": f"{type(exc).__name__}: {exc}"})
        raise
    finally:
        CURRENT_DEADLINE.reset(deadline_token)
        CURRENT_USAGE.reset(usage_token)
        CURRENT_RUN_ID.reset(token)


if __name__ == "__main__":
    import sys
    import tracing_phoenix
    tracing_phoenix.setup()
    q = " ".join(sys.argv[1:]) or "Flask와 MongoDB를 연동하는 방법을 알려줘"
    r = run_agent_langgraph(q)
    print(json.dumps({k: v for k, v in r.items() if k != "answer"}, ensure_ascii=False, indent=2))
    print("\n--- 답변 ---\n", r["answer"])
