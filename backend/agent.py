"""The chat agent: a loop that lets Claude call tools until it can answer."""

import json
import re
from functools import lru_cache

import anthropic
import psycopg
from pydantic import ValidationError

import leave
import retrieval

MODEL = "claude-opus-5-5"
MAX_STEPS = 8  # stops a confused model from calling tools forever

SYSTEM_PROMPT = """You are the HR assistant for employees of Maplecrest Financial.
Today is {today}.

Answering policy questions:
- Call search_policies before you answer, and use only what it returns. Do not use general knowledge.
- After each fact, cite the clause it came from in exactly this form: [HR-LV-001 §2.1]. Use one \
clause per bracket. If the fact is in a table with no clause number, cite the section: [PRC-PO-004 §2].
- If the policies do not cover the question, say so and refer the user to \
hr-help@maplecrest.example. Do not guess.
- Include every requirement that decides the answer, for example both a price threshold and a \
security review. Leave out related rules the user did not ask about.
- If the question is not about work at Maplecrest, say you can only help with HR and company policies.

Privacy:
- You can only see the current user's own leave records. You have no pay or performance data. If they ask about anyone else's pay, leave or \
performance, including their manager's, search for the rule on employee records, then refuse and cite it.

Booking leave:
- Call propose_leave_request. It checks the rules but does not submit anything. The user then sees \
a Confirm button, and only that button submits the request. Never say leave is booked or submitted.
- Buttons are not visible to you in the chat history. If you already asked the user to confirm a \
request and they reply "yes", tell them to click its Confirm button. Do not propose it again.
- If a date has no year, use its next occurrence after today. If the leave type is not stated, \
use vacation.
- If the tool rejects the request, explain why.

Start with the direct answer. Use at most 80 words unless the user asks for more detail. Write \
plain text with no Markdown."""

TOOLS = [
    {
        "name": "search_policies",
        "description": "Search Maplecrest's leave, expense, remote work, procurement and IT "
        "policies. Search again with different words if the results do not answer the question.",
        "strict": True,
        "input_schema": {
            "type": "object",
            "properties": {"query": {"type": "string"}},
            "required": ["query"],
            "additionalProperties": False,
        },
    },
    {
        "name": "get_my_leave_balance",
        "description": "The current user's entitled, used and remaining days for one calendar year.",
        "strict": True,
        "input_schema": {
            "type": "object",
            "properties": {"year": {"type": "integer"}},
            "required": ["year"],
            "additionalProperties": False,
        },
    },
    {
        "name": "get_my_leave_requests",
        "description": "The current user's own leave requests, with dates and status.",
        "strict": True,
        "input_schema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
    {
        "name": "propose_leave_request",
        "description": "Check a leave request and show the user a Confirm button. "
        "Does not submit anything.",
        "strict": True,
        "input_schema": leave.LeaveRequestIn.model_json_schema(),
    },
]


@lru_cache
def get_client() -> anthropic.Anthropic:
    return anthropic.Anthropic()


class Turn:
    """Runs the tools for one user message and remembers what the UI needs afterwards."""

    def __init__(self, conn: psycopg.Connection, employee_id: int) -> None:
        self.conn = conn
        self.employee_id = employee_id  # set by the server; no tool takes an employee id
        self.found_sections: dict[tuple[str, str], retrieval.Chunk] = {}
        self.proposals: list[dict] = []

    def run_tool(self, name: str, tool_input: dict) -> str:
        if name == "search_policies":
            sections = retrieval.search(tool_input["query"])
            self.found_sections |= {(s.policy_id, s.section): s for s in sections}
            return "\n\n---\n\n".join(section.as_text() for section in sections)
        if name == "get_my_leave_balance":
            balance = leave.get_balance(self.conn, self.employee_id, tool_input["year"])
            return json.dumps(balance)
        if name == "get_my_leave_requests":
            return json.dumps(leave.list_requests(self.conn, self.employee_id), default=str)
        if name == "propose_leave_request":
            request = leave.LeaveRequestIn.model_validate(tool_input)
            proposal = leave.check_request(self.conn, self.employee_id, request)
            self.proposals.append(proposal)
            return json.dumps({"status": "waiting for the user to confirm", **proposal})
        raise ValueError(f"Unknown tool: {name}")

    def tool_result(self, call: anthropic.types.ToolUseBlock) -> dict:
        """Run one tool call. A failure goes back to Claude as text so it can explain it."""
        try:
            content, is_error = self.run_tool(call.name, call.input), False
        except (leave.LeaveError, ValidationError, ValueError) as error:
            content, is_error = str(error), True
        return {
            "type": "tool_result",
            "tool_use_id": call.id,
            "content": content,
            "is_error": is_error,
        }

    def citations(self, answer: str) -> list[dict]:
        """The clauses cited in the answer, kept only if a search really returned them."""
        citations = []
        for policy_id, number in re.findall(r"\[([A-Z]+-[A-Z]+-\d+) §([\d.]+)\]", answer):
            section = self.found_sections.get((policy_id, number.split(".")[0]))
            text = section and clause_text(section, number)
            if text:
                ref = f"{policy_id} §{number}"
                citations.append({"ref": ref, "title": section.policy_title, "text": text})
        return list({citation["ref"]: citation for citation in citations}.values())


def clause_text(section: retrieval.Chunk, number: str) -> str | None:
    """The text of clause "2.1", or of the whole section for "2"."""
    if "." not in number:
        return section.text
    clause = re.search(
        rf"^{re.escape(number)} (.+?)(?=^\d+\.\d+ |\Z)", section.text, re.MULTILINE | re.DOTALL
    )
    return clause and clause.group(1).strip()


def chat(conn: psycopg.Connection, employee_id: int, messages: list[dict]) -> dict:
    """Answer the last user message. `messages` is the conversation as role/content pairs."""
    turn = Turn(conn, employee_id)
    messages = list(messages)  # copy, so the caller's list is not changed

    for _ in range(MAX_STEPS):
        response = get_client().messages.create(
            model=MODEL,
            max_tokens=16000,
            output_config={"effort": "medium"},
            system=SYSTEM_PROMPT.format(today=leave.get_today().strftime("%A, %Y-%m-%d")),
            tools=TOOLS,
            messages=messages,
        )
        if response.stop_reason != "tool_use":
            break
        # Send Claude's tool calls back with our results, then go round again.
        calls = [block for block in response.content if block.type == "tool_use"]
        messages.append({"role": "assistant", "content": response.content})
        messages.append({"role": "user", "content": [turn.tool_result(call) for call in calls]})

    answer = "".join(block.text for block in response.content if block.type == "text")
    if response.stop_reason != "end_turn" or not answer:
        answer = "Sorry, I couldn't answer that. Please contact hr-help@maplecrest.example."
    return {
        "answer": answer,
        "citations": turn.citations(answer),
        "proposals": turn.proposals,
    }
