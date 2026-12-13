"""Leave rule tests. They use the real database and roll back, so nothing is saved."""

import os
from datetime import date

import psycopg
import pytest
from psycopg.rows import dict_row

import db  # noqa: F401  (loads .env)
import leave


@pytest.fixture
def conn(monkeypatch):
    monkeypatch.setenv("DEMO_TODAY", "2025-12-15")  # a Monday
    connection = psycopg.connect(os.environ["DATABASE_URL"], row_factory=dict_row)
    connection.execute("DELETE FROM leave_requests")
    yield connection
    connection.rollback()
    connection.close()


def vacation(start: str, end: str) -> leave.LeaveRequestIn:
    return leave.LeaveRequestIn(leave_type="vacation", start_date=start, end_date=end)


@pytest.mark.parametrize(
    ("hire_date", "expected"),
    [
        (date(2023, 1, 2), 15),  # one day short of 3 years on January 1, 2026
        (date(2023, 1, 1), 20),
        (date(2018, 1, 2), 20),
        (date(2018, 1, 1), 25),
    ],
)
def test_vacation_entitlement_boundaries(hire_date, expected):
    assert leave.vacation_entitlement(hire_date, 2026) == expected


def test_working_days_skip_weekends_holidays_and_closure():
    assert len(leave.working_days(date(2026, 1, 12), date(2026, 1, 16))) == 5
    assert len(leave.working_days(date(2026, 4, 2), date(2026, 4, 6))) == 2  # Good Friday
    assert leave.working_days(date(2025, 12, 29), date(2025, 12, 31)) == []


def test_create_reduces_balance_for_that_employee_only(conn):
    created = leave.create_request(conn, 1, vacation("2026-01-12", "2026-01-16"))
    assert (created["days"], created["status"]) == (5, "pending")
    assert leave.get_balance(conn, 1, 2026)["vacation"]["remaining"] == 15
    assert leave.get_balance(conn, 2, 2026)["vacation"]["used"] == 0
    assert leave.list_requests(conn, 2) == []


@pytest.mark.parametrize(
    ("start", "end", "message"),
    [
        ("2026-01-16", "2026-01-12", "before the start"),
        ("2025-12-01", "2025-12-02", "in the past"),
        ("2025-12-29", "2025-12-31", "No leave is needed"),
        ("2025-12-22", "2026-01-09", "calendar year"),
        ("2025-12-17", "2025-12-19", "10 business days"),
        ("2025-12-16", "2025-12-16", "2 business days"),
        ("2026-02-02", "2026-03-31", "you have 20 left"),
    ],
)
def test_rejected_requests(conn, start, end, message):
    with pytest.raises(leave.LeaveError, match=message):
        leave.check_request(conn, 1, vacation(start, end))


def test_notice_boundary(conn):
    # December 25 to January 1 is not business time, so the 10th business day is January 6.
    with pytest.raises(leave.LeaveError, match="notice"):
        leave.check_request(conn, 1, vacation("2026-01-05", "2026-01-07"))
    leave.check_request(conn, 1, vacation("2026-01-06", "2026-01-08"))


def test_overlap_is_rejected(conn):
    leave.create_request(conn, 1, vacation("2026-01-12", "2026-01-16"))
    with pytest.raises(leave.LeaveError, match="overlaps"):
        leave.check_request(conn, 1, vacation("2026-01-16", "2026-01-19"))
