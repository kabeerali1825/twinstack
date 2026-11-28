"""Offline checks for app/llm.py (no network, no spend)."""
import pytest
from pydantic import BaseModel

from app import llm


class Thing(BaseModel):
    name: str


@pytest.fixture
def fake(monkeypatch):
    replies = []
    monkeypatch.setenv("MODEL_FAST", "fast-model")
    monkeypatch.setattr(llm, "_create", lambda **kw: (replies.pop(0), 0.01))
    return replies


def test_json_with_fences_and_spend(fake):
    fake.append('Sure:\n```json\n{"name": "aks"}\n```')
    u = llm.Usage()
    assert llm.chat_json([], Thing, u).name == "aks"
    assert u.llm_calls == 1 and u.ai_cost_usd == pytest.approx(0.01)


def test_retries_once_then_succeeds(fake):
    fake += ['{"nope": 1}', '{"name": "sql"}']
    u = llm.Usage()
    assert llm.chat_json([], Thing, u).name == "sql"
    assert u.llm_calls == 2


@pytest.mark.parametrize("tail", [', "}', ', "}"]}', ', "}": ""}'])
def test_stray_key_at_end_is_dropped_without_retry(fake, tail):
    fake.append('{"name": "redis"' + tail)  # Haiku glitches seen in production
    u = llm.Usage()
    assert llm.chat_json([], Thing, u).name == "redis"
    assert u.llm_calls == 1


def test_thinking_switch_when_another_request_switched_first(monkeypatch):
    """Seen with parallel runs: a request sent with 'disabled' got the 400 after another request had already
    switched the shared setting, and gave up instead of retrying."""
    monkeypatch.setenv("MODEL_FAST", "sonnet-like")
    monkeypatch.setattr(llm, "_thinking_off", {})
    sent = []

    def create(**kw):
        sent.append(kw["extra_body"]["thinking"]["type"])
        if kw["extra_body"]["thinking"]["type"] == "disabled":
            llm._thinking_off["sonnet-like"] = "between_tools"  # the parallel request got there first
            raise llm.BadRequestError("send between_tools instead", response=httpx_response(), body=None)
        return "ok", 0.0

    monkeypatch.setattr(llm, "_create", create)
    assert llm.chat([], llm.Usage()) == "ok" and sent == ["disabled", "between_tools"]


def httpx_response():
    import httpx2  # the HTTP library this openai SDK version uses
    return httpx2.Response(400, request=httpx2.Request("POST", "https://gateway.test"))


def test_call_cap(fake):
    u = llm.Usage(llm_calls=llm.MAX_CALLS_PER_RUN)
    with pytest.raises(llm.BudgetExceeded):
        llm.chat([], u)
