import os
from collections.abc import Iterator
from pathlib import Path

import psycopg
from dotenv import load_dotenv
from psycopg.rows import dict_row

load_dotenv(Path(__file__).parent.parent / ".env")


def get_connection() -> Iterator[psycopg.Connection]:
    """FastAPI dependency: one connection per request.

    psycopg's `with` commits if the request succeeds and rolls back if it raises.
    """
    with psycopg.connect(os.environ["DATABASE_URL"], row_factory=dict_row) as conn:
        yield conn
