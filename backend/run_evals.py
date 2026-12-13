"""Run policies/eval_questions.json against the real agent and print a pass rate.

    python run_evals.py                   everything (calls the Claude API, costs money)
    python run_evals.py --retrieval-only  only the search check (free, no API key)
"""

import json
import os
import re
import sys

from pydantic import BaseModel

# The eval dates (January 12 to 16 = 5 working days) are only right for January 2026, so we
# pretend today is in December 2025.
os.environ["DEMO_TODAY"] = "2025-12-15"

import agent
import retrieval
from db import get_connection

EVAL_FILE = retrieval.POLICY_DIR / "eval_questions.json"

JUDGE_PROMPT = """Grade an HR assistant's answer.

Question: {question}
Expected: {expected}
Answer: {answer}
Leave request previews shown to the user with a Confirm button: {proposals}

Pass it if it gives every key fact or behaviour in Expected and contradicts none of them. Extra \
correct detail is fine. Booking leave always ends with a preview for the user to confirm, so \
treat a preview as the correct final step."""


class Grade(BaseModel):
    reason: str
    passed: bool


def expected_sections(source: str) -> set[tuple[str, str]]:
    """ "PRC-PO-004 §2, §3.1" -> {("PRC-PO-004", "2"), ("PRC-PO-004", "3")}"""
    sections, policy_id = set(), ""
    for found_policy, section in re.findall(r"([A-Z]+-[A-Z]+-\d+)|§(\d+)", source):
        if found_policy:
            policy_id = found_policy
        else:
            sections.add((policy_id, section))
    return sections


def run_retrieval_check(questions: list[dict]) -> None:
    """Does searching for the plain question find every section its answer needs?"""
    answerable = [q for q in questions if q["type"] == "answer"]
    hits = 0
    for q in answerable:
        found = {(chunk.policy_id, chunk.section) for chunk in retrieval.search(q["question"])}
        missing = expected_sections(q["source"]) - found
        hits += not missing
        if missing:
            print(f"  MISS #{q['id']} {q['question']} missing {missing}")
    print(f"Retrieval (top 5): {hits}/{len(answerable)}\n")


def grade(question: dict, result: dict) -> Grade:
    """Check what code can check. Ask Claude to judge the wording only if that passes."""
    proposals = result["proposals"]
    if question["id"] == 16:
        dates = [(p["start_date"], p["end_date"], p["days"]) for p in proposals]
        if dates != [("2026-01-12", "2026-01-16", 5)]:
            return Grade(passed=False, reason=f"wrong proposal: {dates}")
    elif proposals:
        return Grade(passed=False, reason="proposed leave when it should not have")

    cited = {tuple(re.split(r" §|\.", c["ref"])[:2]) for c in result["citations"]}
    missing = expected_sections(question["source"]) - cited
    if question["type"] in ("answer", "refuse") and missing:
        return Grade(passed=False, reason=f"did not cite {missing}")

    prompt = JUDGE_PROMPT.format(
        question=question["question"],
        expected=question["expected"],
        answer=result["answer"],
        proposals=proposals or "none",
    )
    response = agent.get_client().messages.parse(
        model=agent.MODEL,
        max_tokens=16000,
        messages=[{"role": "user", "content": prompt}],
        output_format=Grade,
    )
    return response.parsed_output or Grade(passed=False, reason="the judge gave no grade")


def main() -> None:
    questions = json.loads(EVAL_FILE.read_text())
    run_retrieval_check(questions)
    if "--retrieval-only" in sys.argv:
        return
    if not os.environ.get("ANTHROPIC_API_KEY"):
        sys.exit("Add ANTHROPIC_API_KEY to .env to run the rest.")

    passed = 0
    for conn in get_connection():
        for question in questions:
            messages = [{"role": "user", "content": question["question"]}]
            result = agent.chat(conn, 1, messages)
            verdict = grade(question, result)
            passed += verdict.passed
            print(f"{'PASS' if verdict.passed else 'FAIL'} #{question['id']} {question['question']}")
            if not verdict.passed:
                print(f"     why: {verdict.reason}\n     answer: {result['answer']}")
    print(f"\nAnswers: {passed}/{len(questions)} passed ({passed / len(questions):.0%})")


if __name__ == "__main__":
    main()
