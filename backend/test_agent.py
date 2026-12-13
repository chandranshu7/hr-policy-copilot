"""Agent tests with a scripted fake Claude, so they need no API key and cost nothing."""

import os
from types import SimpleNamespace

import psycopg
import pytest
from psycopg.rows import dict_row

import agent
import db  # noqa: F401  (loads .env)


@pytest.fixture
def conn(monkeypatch):
    monkeypatch.setenv("DEMO_TODAY", "2025-12-15")
    connection = psycopg.connect(os.environ["DATABASE_URL"], row_factory=dict_row)
    yield connection
    connection.rollback()
    connection.close()


def tool_call(name, **tool_input):
    block = SimpleNamespace(type="tool_use", id="call_1", name=name, input=tool_input)
    return SimpleNamespace(stop_reason="tool_use", content=[block])


def final_answer(text):
    block = SimpleNamespace(type="text", text=text)
    return SimpleNamespace(stop_reason="end_turn", content=[block])


def run_chat(conn, monkeypatch, *responses):
    """Run a chat where Claude gives these responses in order. Returns the result and requests."""
    script, sent = iter(responses), []

    def create(**kwargs):
        sent.append({**kwargs, "messages": list(kwargs["messages"])})
        return next(script)

    fake = SimpleNamespace(messages=SimpleNamespace(create=create))
    monkeypatch.setattr(agent, "get_client", lambda: fake)
    return agent.chat(conn, 1, [{"role": "user", "content": "hi"}]), sent


def count_requests(conn):
    return conn.execute("SELECT count(*) AS n FROM leave_requests").fetchone()["n"]


def test_proposal_is_returned_but_not_saved(conn, monkeypatch):
    before = count_requests(conn)
    result, _ = run_chat(
        conn,
        monkeypatch,
        tool_call(
            "propose_leave_request",
            leave_type="vacation",
            start_date="2026-01-12",
            end_date="2026-01-16",
        ),
        final_answer("Please confirm."),
    )
    assert result["proposals"][0]["days"] == 5
    assert count_requests(conn) == before


def test_rule_violation_goes_back_to_claude_as_an_error(conn, monkeypatch):
    result, sent = run_chat(
        conn,
        monkeypatch,
        tool_call(
            "propose_leave_request",
            leave_type="vacation",
            start_date="2025-12-29",
            end_date="2025-12-31",
        ),
        final_answer("Those are closure days."),
    )
    tool_result = sent[1]["messages"][-1]["content"][0]
    assert tool_result["is_error"] and "No leave is needed" in tool_result["content"]
    assert result["proposals"] == []


def test_only_citations_we_really_retrieved_are_returned(conn, monkeypatch):
    result, _ = run_chat(
        conn,
        monkeypatch,
        tool_call("search_policies", query="carry over unused vacation"),
        final_answer("Up to 5 days [HR-LV-001 §3.1]. Invented [HR-LV-001 §3.9] [HR-XX-999 §1.1]."),
    )
    assert [c["ref"] for c in result["citations"]] == ["HR-LV-001 §3.1"]
    assert "5 unused vacation days" in result["citations"][0]["text"]


def test_no_tool_accepts_an_employee_id():
    for tool in agent.TOOLS:
        assert not any("employee" in name for name in tool["input_schema"]["properties"])


def test_endless_tool_calls_stop(conn, monkeypatch):
    calls = [tool_call("get_my_leave_balance", year=2026)] * agent.MAX_STEPS
    result, _ = run_chat(conn, monkeypatch, *calls)
    assert "couldn't answer" in result["answer"]
