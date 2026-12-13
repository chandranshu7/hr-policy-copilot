import logging
import os
from typing import Annotated, Literal

import anthropic
import psycopg
from fastapi import Depends, FastAPI, HTTPException
from pydantic import BaseModel, Field

import agent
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


class ChatMessage(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=8000)


class ChatIn(BaseModel):
    messages: list[ChatMessage] = Field(min_length=1, max_length=100)


@app.post("/chat")
def chat(body: ChatIn, conn: Connection) -> dict:
    if not os.environ.get("ANTHROPIC_API_KEY"):
        raise HTTPException(503, "Add ANTHROPIC_API_KEY to the .env file and restart the server.")
    messages = [message.model_dump() for message in body.messages]
    try:
        return agent.chat(conn, CURRENT_EMPLOYEE_ID, messages)
    except anthropic.RateLimitError:
        raise HTTPException(429, "The assistant is busy. Try again in a minute.")
    except anthropic.AnthropicError:
        # The details go to our log, not to the user.
        logging.exception("Claude API call failed")
        raise HTTPException(502, "The assistant is unavailable. Check the server log.")
