from typing import Annotated

import psycopg
from fastapi import Depends, FastAPI, HTTPException

import leave
from db import get_connection

# No login in this demo. The id is fixed here, on the server, and is never read from the
# request or from the LLM, so nobody can ask for another employee's data.
CURRENT_EMPLOYEE_ID = 1

Connection = Annotated[psycopg.Connection, Depends(get_connection)]

app = FastAPI(title="HR Policy Copilot")


@app.get("/health")
def health(conn: Connection) -> dict:
    conn.execute("SELECT 1")
    return {"status": "ok"}


@app.get("/employees/me/leave-balance")
def read_leave_balance(conn: Connection, year: int | None = None) -> dict:
    return leave.get_balance(conn, CURRENT_EMPLOYEE_ID, year or leave.get_today().year)


@app.get("/employees/me/leave-requests")
def read_leave_requests(conn: Connection) -> list[dict]:
    return leave.list_requests(conn, CURRENT_EMPLOYEE_ID)


@app.post("/employees/me/leave-requests", status_code=201)
def create_leave_request(request: leave.LeaveRequestIn, conn: Connection) -> dict:
    try:
        return leave.create_request(conn, CURRENT_EMPLOYEE_ID, request)
    except leave.LeaveError as error:
        raise HTTPException(status_code=422, detail=str(error))
