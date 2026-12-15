"""Slim streaming ReAct turn orchestrator & stream cancellation registry for Non-Motor Copilot."""

from __future__ import annotations

import json, logging, queue, tempfile, threading, time
from pathlib import Path
from typing import Any, Generator

from sqlalchemy import desc, select
from sqlalchemy.orm import sessionmaker

from app.core.config import Settings
from app.non_motor.copilot.artifact_service import NM_ARTIFACT_ROOT
from app.non_motor.copilot.threads_service import build_brain_block, serialize_message, serialize_thread
from app.non_motor.copilot.tool_declarations import NM_SYSTEM_PROMPT, build_nm_tool_declarations
from app.non_motor.copilot.tool_executor import NmToolContext, execute_nm_tool
from app.non_motor.db import get_nonmotor_engine
from app.non_motor.models import NonMotorCopilotMessage, NonMotorCopilotThread, new_nm_id, utcnow
from app.services.ai_fleet_gateway import QuotaExhaustedError, get_fleet_gateway
from app.shared.gemini_parts import extract_non_thought_text

logger = logging.getLogger(__name__)
_NM_STREAM_LOCK = threading.Lock()
_NM_ACTIVE_BY_USER: dict[str, threading.Event] = {}
_NM_ACTIVE_BY_THREAD: dict[str, threading.Event] = {}


def _register_nm_stream(user_id: str, thread_id: str | None = None) -> threading.Event:
    ev = threading.Event()
    with _NM_STREAM_LOCK:
        for reg, key in ((_NM_ACTIVE_BY_USER, user_id), (_NM_ACTIVE_BY_THREAD, thread_id)):
            if key:
                if (prev := reg.get(key)) is not None:
                    prev.set()
                reg[key] = ev
    return ev


def _clear_nm_stream(user_id: str, ev: threading.Event, thread_id: str | None = None) -> None:
    with _NM_STREAM_LOCK:
        for reg, key in ((_NM_ACTIVE_BY_USER, user_id), (_NM_ACTIVE_BY_THREAD, thread_id)):
            if key and reg.get(key) is ev:
                reg.pop(key, None)


def cancel_nm_stream(user_id: str, thread_id: str | None = None) -> bool:
    with _NM_STREAM_LOCK:
        ev = (_NM_ACTIVE_BY_THREAD.get(thread_id) if thread_id else None) or _NM_ACTIVE_BY_USER.get(user_id)
        if ev is not None:
            ev.set()
            return True
    return False


def _prepare_turn_context(
    factory: sessionmaker, *, thread_id: str, user_id: str, cleaned_query: str, page_context: dict[str, Any] | None
) -> tuple[dict[str, Any] | None, str, list[dict[str, Any]]]:
    with factory() as db:
        thread = db.scalar(select(NonMotorCopilotThread).where(NonMotorCopilotThread.id == thread_id, NonMotorCopilotThread.user_id == str(user_id), NonMotorCopilotThread.deleted_at.is_(None)))
        if thread is None:
            return None, "", []
        db.add(NonMotorCopilotMessage(thread_id=thread.id, role="user", content_markdown=cleaned_query))
        if thread.title == "New Non-Motor Chat":
            thread.title = cleaned_query[:70].strip() or "Non-Motor Chat"
        if page_context and page_context.get("session_id") and not thread.linked_session_id:
            thread.linked_session_id = str(page_context["session_id"])
        thread.updated_at = utcnow()
        db.commit()
        brain = build_brain_block(db, str(user_id))
        sys_prompt = NM_SYSTEM_PROMPT + (f"\n\n{brain}" if brain else "")
        recent = list(db.scalars(select(NonMotorCopilotMessage).where(NonMotorCopilotMessage.thread_id == thread.id).order_by(desc(NonMotorCopilotMessage.created_at)).limit(18)).all())
        recent.reverse()
        contents = [{"role": "user" if rm.role == "user" else "model", "parts": [{"text": (rm.content_markdown or "")[:14_000]}]} for rm in recent[:-1]]
        ctx_str = f"[ACTIVE SCREEN CONTEXT: route={page_context.get('pathname') or '/non-motor'}, session_id={page_context.get('session_id') or 'none'}, policy_no={page_context.get('policy_no') or 'none'}]\n\n" if page_context else ""
        contents.append({"role": "user", "parts": [{"text": f"{ctx_str}{cleaned_query}"}]})
        return serialize_thread(thread), sys_prompt, contents


def _run_gemini_stream_hop(
    payload: dict[str, Any], *, user_id: str, cancel_ev: threading.Event, prior_chunks: bool
) -> Generator[dict[str, Any], None, tuple[dict[str, Any], list[str], list[dict[str, Any]]]]:
    gw, est_tok = get_fleet_gateway(), max(400, len(json.dumps(payload, default=str)) // 4)
    hop_telemetry: list[dict[str, Any]] = []
    status_q: queue.Queue[dict[str, Any]] = queue.Queue()
    worker_res: dict[str, Any] = {}
    hop_chunks: list[str] = []

    def _on_delta(txt: str) -> None:
        if not txt:
            return
        if not hop_chunks and prior_chunks:
            status_q.put({"type": "delta", "text": "\n\n"})
        hop_chunks.append(txt)
        status_q.put({"type": "delta", "text": txt})

    def _worker() -> None:
        try:
            if hasattr(gw, "execute_gemini_stream_request"):
                worker_res["resp"] = gw.execute_gemini_stream_request(payload=payload, estimated_tokens=est_tok, timeout_seconds=120.0, max_attempts=3, max_wait_seconds=90.0, purpose="non_motor_copilot", actor_user_id=user_id, priority=10, telemetry_log=hop_telemetry, allow_quota_raise=True, on_delta_cb=_on_delta, cancel_event=cancel_ev)
            else:
                worker_res["resp"] = gw.execute_gemini_request(payload=payload, estimated_tokens=est_tok, timeout_seconds=60.0, max_attempts=3, max_wait_seconds=90.0, purpose="non_motor_copilot", actor_user_id=user_id, telemetry_log=hop_telemetry, parse_fn=lambda d: d if (d.get("candidates") or []) else None)
        except BaseException as exc:
            worker_res["exc"] = exc
        finally:
            status_q.put({"type": "_done"})

    t_hop = threading.Thread(target=_worker, daemon=True)
    t_hop.start()
    while not cancel_ev.is_set():
        try:
            evt = status_q.get(timeout=0.25)
        except queue.Empty:
            if not t_hop.is_alive():
                break
            continue
        if evt.get("type") == "_done":
            break
        yield evt
    t_hop.join(timeout=1.0)
    if "exc" in worker_res:
        raise worker_res["exc"]
    return (worker_res.get("resp") or {}), hop_chunks, hop_telemetry


def _execute_hop_tools(fn_calls: list[dict[str, Any]], *, factory: sessionmaker, settings: Settings, thread_id: str, user_id: str, state: dict[str, Any], scratch_dir: Path) -> Generator[dict[str, Any], None, list[dict[str, Any]]]:
    tool_resp_parts: list[dict[str, Any]] = []
    with factory() as tool_db:
        ctx = NmToolContext(tool_db, settings, thread_id, user_id, state["links"], state["artifacts"], scratch_dir)
        for fc in fn_calls:
            t_name, t_args, step_id = str(fc.get("name") or ""), fc.get("args") if isinstance(fc.get("args"), dict) else {}, new_nm_id()[:8]
            yield {"type": "step", "step_id": step_id, "status": "running", "tool": t_name, "label": f"Running {t_name}"}
            t0, prev_len = time.perf_counter(), len(state["artifacts"])
            result_obj = execute_nm_tool(t_name, t_args, ctx)
            for new_art in state["artifacts"][prev_len:]:
                yield {"type": "artifact", "artifact": new_art}
            trace_item = {"step_id": step_id, "status": "done", "tool": t_name, "label": f"Completed {t_name}", "elapsed_ms": int((time.perf_counter() - t0) * 1000)}
            state["trace"].append(trace_item)
            yield {"type": "step", **trace_item}
            tool_resp_parts.append({"functionResponse": {"name": t_name, "response": {"result": result_obj}}})
    return tool_resp_parts


def _run_react_hops(factory: sessionmaker, settings: Settings, *, thread_id: str, user_id: str, sys_prompt: str, contents: list[dict[str, Any]], tools_spec: list[dict[str, Any]], cancel_ev: threading.Event, state: dict[str, Any], scratch_dir: Path) -> Generator[dict[str, Any], None, bool]:
    for hop in range(8):
        if cancel_ev.is_set():
            yield {"type": "error", "code": "cancelled", "message": "Stopped."}
            return False
        payload: dict[str, Any] = {"system_instruction": {"parts": [{"text": sys_prompt}]}, "contents": contents, "generationConfig": {"temperature": 0.25, "maxOutputTokens": 32_768}}
        if hop < 7:
            payload["tools"] = tools_spec
        raw_resp, hop_chunks, telemetry = yield from _run_gemini_stream_hop(payload, user_id=user_id, cancel_ev=cancel_ev, prior_chunks=bool(state["chunks"]))
        if cancel_ev.is_set():
            yield {"type": "error", "code": "cancelled", "message": "Stopped."}
            return False
        for t_item in telemetry:
            state["tokens"] += int(t_item.get("total_tokens") or 0)
            state["model"] = str(t_item["model"]) if t_item.get("model") else state["model"]
        parts = (((raw_resp.get("candidates") or [None])[0] or {}).get("content") or {}).get("parts") or []
        fn_calls = [p["functionCall"] for p in parts if isinstance(p, dict) and p.get("functionCall")]
        if hop_chunks:
            state["chunks"].extend(hop_chunks)
        elif not fn_calls and (txt := extract_non_thought_text(raw_resp)):
            state["chunks"].append(txt)
            yield {"type": "delta", "text": txt}
        if not fn_calls:
            state["final_md"] = "".join(state["chunks"]).strip() or extract_non_thought_text(raw_resp)
            return True
        contents.append({"role": "model", "parts": [p for p in parts if isinstance(p, dict) and not p.get("thought")]})
        tool_parts = yield from _execute_hop_tools(fn_calls, factory=factory, settings=settings, thread_id=thread_id, user_id=user_id, state=state, scratch_dir=scratch_dir)
        contents.append({"role": "user", "parts": tool_parts})
    return True


def _persist_assistant_message(factory: sessionmaker, *, thread_id: str, state: dict[str, Any], dedup_links: list[dict[str, Any]]) -> dict[str, Any]:
    with factory() as save_db:
        a_msg = NonMotorCopilotMessage(thread_id=thread_id, role="assistant", content_markdown=state["final_md"] or "Done.", tool_trace=state["trace"], verified_links=dedup_links, artifacts_json=state["artifacts"], model_used=state["model"], total_tokens=state["tokens"])
        save_db.add(a_msg)
        if (th := save_db.get(NonMotorCopilotThread, thread_id)) is not None:
            th.updated_at = utcnow()
        save_db.commit()
        save_db.refresh(a_msg)
        return serialize_message(a_msg)


def stream_nonmotor_copilot_turn(
    settings: Settings, *, thread_id: str, user_id: str, user_email: str | None,
    query: str, page_context: dict[str, Any] | None = None, enable_web_research: bool = False,
) -> Generator[dict[str, Any], None, None]:
    """Run a streaming multi-hop Non-Motor Copilot turn against `rl_nonmotor`."""
    cleaned_query = (query or "").strip()
    if not cleaned_query:
        yield {"type": "error", "code": "empty", "message": "Please enter a message."}
        return
    engine = get_nonmotor_engine(settings)
    if engine is None:
        yield {"type": "error", "code": "db_unavailable", "message": "Non-Motor database is not configured."}
        return
    factory, cancel_ev = sessionmaker(bind=engine, autocommit=False, autoflush=False), _register_nm_stream(str(user_id), thread_id=thread_id)
    state: dict[str, Any] = {"links": [], "artifacts": [], "trace": [], "chunks": [], "tokens": 0, "model": "gemini-3.1-flash-lite", "final_md": ""}
    with tempfile.TemporaryDirectory(prefix="nm_scratch_", dir=NM_ARTIFACT_ROOT) as scratch_str:
        try:
            thread_ser, sys_prompt, contents = _prepare_turn_context(factory, thread_id=thread_id, user_id=str(user_id), cleaned_query=cleaned_query, page_context=page_context)
            if thread_ser is None:
                yield {"type": "error", "code": "not_found", "message": "Thread not found."}
                return
            yield {"type": "thread", "thread": thread_ser}
            completed = yield from _run_react_hops(factory, settings, thread_id=thread_id, user_id=str(user_id), sys_prompt=sys_prompt, contents=contents, tools_spec=build_nm_tool_declarations(include_web=enable_web_research), cancel_ev=cancel_ev, state=state, scratch_dir=Path(scratch_str))
            if not completed:
                return
            dedup_links = list({str(lnk["href"]): lnk for lnk in state["links"] if lnk.get("href")}.values())
            if dedup_links:
                yield {"type": "verified_links", "links": dedup_links}
            yield {"type": "done", "message": _persist_assistant_message(factory, thread_id=thread_id, state=state, dedup_links=dedup_links)}
        except QuotaExhaustedError as exc:
            yield {"type": "error", "code": "quota_exhausted", "message": f"AI key quota reached: {exc}"}
        except Exception as exc:
            logger.exception("Non-Motor Copilot stream error")
            yield {"type": "error", "code": "internal_error", "message": str(exc) or "Non-Motor Copilot failed."}
        finally:
            _clear_nm_stream(str(user_id), cancel_ev, thread_id=thread_id)
