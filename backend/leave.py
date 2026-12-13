"""Leave rules. Both the REST API and the LLM's tools go through this file."""

import os
from datetime import date, timedelta
from typing import Literal

import holidays
import psycopg
from pydantic import BaseModel, ConfigDict

# Assumption: the policy says "Canada" without a province, so we use Ontario's holidays.
STATUTORY_HOLIDAYS = holidays.Canada(subdiv="ON")
SICK_DAYS = 10  # HR-LV-001 §4.1
PERSONAL_DAYS = 3  # HR-LV-001 §5.1

LeaveType = Literal["vacation", "sick", "personal"]


class LeaveError(Exception):
    """The request breaks a leave rule. The message is safe to show to the user."""


class LeaveRequestIn(BaseModel):
    """Body of POST /leave-requests, and also the input schema of the LLM's tool."""

    model_config = ConfigDict(extra="forbid")

    leave_type: LeaveType
    start_date: date
    end_date: date


def get_today() -> date:
    """Today's date, or DEMO_TODAY if set, so evals give the same result on any day."""
    demo_today = os.environ.get("DEMO_TODAY")
    return date.fromisoformat(demo_today) if demo_today else date.today()


def is_closure_day(day: date) -> bool:
    """Offices close December 25 to January 1 inclusive (HR-LV-001 §6.1)."""
    return (day.month == 12 and day.day >= 25) or (day.month == 1 and day.day == 1)


def working_days(start: date, end: date) -> list[date]:
    """Days in the range that need leave: no weekends, holidays or closure days."""
    all_days = [start + timedelta(days=i) for i in range((end - start).days + 1)]
    return [
        day
        for day in all_days
        if day.weekday() < 5 and day not in STATUTORY_HOLIDAYS and not is_closure_day(day)
    ]


def vacation_entitlement(hire_date: date, year: int) -> int:
    """Vacation days per year, by completed years of service on January 1 (HR-LV-001 §2.1)."""
    years_of_service = year - hire_date.year
    if (hire_date.month, hire_date.day) > (1, 1):
        years_of_service -= 1  # this year's work anniversary is after January 1
    if years_of_service < 3:
        return 15
    if years_of_service < 8:
        return 20
    return 25


def get_balance(conn: psycopg.Connection, employee_id: int, year: int) -> dict:
    """Balance is calculated, never stored, so it can't drift from the requests table."""
    employee = conn.execute(
        "SELECT hire_date FROM employees WHERE id = %s", (employee_id,)
    ).fetchone()
    rows = conn.execute(
        """
        SELECT leave_type, SUM(days) AS used
        FROM leave_requests
        WHERE employee_id = %s
          AND status IN ('pending', 'approved')
          AND EXTRACT(YEAR FROM start_date) = %s
        GROUP BY leave_type
        """,
        (employee_id, year),
    ).fetchall()
    used = {row["leave_type"]: row["used"] for row in rows}
    entitlement = {
        "vacation": vacation_entitlement(employee["hire_date"], year),
        "sick": SICK_DAYS,
        "personal": PERSONAL_DAYS,
    }
    return {
        "year": year,
        **{
            leave_type: {
                "entitled": total,
                "used": used.get(leave_type, 0),
                "remaining": total - used.get(leave_type, 0),
            }
            for leave_type, total in entitlement.items()
        },
    }


def list_requests(conn: psycopg.Connection, employee_id: int) -> list[dict]:
    return conn.execute(
        """
        SELECT id, leave_type, start_date, end_date, days, status
        FROM leave_requests
        WHERE employee_id = %s
        ORDER BY start_date DESC
        """,
        (employee_id,),
    ).fetchall()


def check_request(conn: psycopg.Connection, employee_id: int, request: LeaveRequestIn) -> dict:
    """Apply every rule without saving. Returns a preview or raises LeaveError."""
    start, end, today = request.start_date, request.end_date, get_today()

    if end < start:
        raise LeaveError("The end date is before the start date.")
    if start.year != end.year:
        raise LeaveError("Balances are per calendar year. Submit one request for each year.")
    # People report sick days after the fact (HR-LV-001 §4.2), so sick leave can be in the past.
    if start < today and request.leave_type != "sick":
        raise LeaveError("The start date is in the past.")

    days = working_days(start, end)
    if not days:
        raise LeaveError(
            "No leave is needed: every day in this range is a weekend, a statutory holiday, "
            "or part of the December 25 to January 1 paid closure (HR-LV-001 §5.4 and §6.1)."
        )

    if request.leave_type == "vacation":
        check_notice(days, today)

    overlap = conn.execute(
        """
        SELECT start_date, end_date FROM leave_requests
        WHERE employee_id = %s
          AND status IN ('pending', 'approved')
          AND start_date <= %s AND end_date >= %s
        LIMIT 1
        """,
        (employee_id, end, start),
    ).fetchone()
    if overlap:
        raise LeaveError(
            f"This overlaps your request for {overlap['start_date']} to {overlap['end_date']}."
        )

    remaining = get_balance(conn, employee_id, start.year)[request.leave_type]["remaining"]
    if len(days) > remaining:
        raise LeaveError(
            f"This needs {len(days)} {request.leave_type} days, "
            f"but you have {remaining} left for {start.year}."
        )

    return {
        **request.model_dump(mode="json"),
        "days": len(days),
        "remaining_after": remaining - len(days),
    }


def check_notice(days: list[date], today: date) -> None:
    """3 or more days need 10 business days' notice, 1-2 days need 2 (HR-LV-001 §2.4)."""
    required = 10 if len(days) >= 3 else 2
    notice = len(working_days(today + timedelta(days=1), days[0]))
    if notice < required:
        raise LeaveError(
            f"This request needs {required} business days' notice, "
            f"but the first day off is only {notice} away (HR-LV-001 §2.4)."
        )


def create_request(conn: psycopg.Connection, employee_id: int, request: LeaveRequestIn) -> dict:
    # Lock the employee row first. Otherwise two requests sent at the same moment could both
    # pass the balance check and together overspend it.
    conn.execute("SELECT 1 FROM employees WHERE id = %s FOR UPDATE", (employee_id,))
    preview = check_request(conn, employee_id, request)
    return conn.execute(
        """
        INSERT INTO leave_requests (employee_id, leave_type, start_date, end_date, days)
        VALUES (%s, %s, %s, %s, %s)
        RETURNING id, leave_type, start_date, end_date, days, status
        """,
        (employee_id, request.leave_type, request.start_date, request.end_date, preview["days"]),
    ).fetchone()
