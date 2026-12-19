import getpass
import os
import time
from functools import wraps
from pathlib import Path

import psycopg
from dotenv import load_dotenv
from psycopg import IsolationLevel
from psycopg.errors import DeadlockDetected, SerializationFailure
from psycopg.rows import dict_row


# Load the repository-level .env for the web app, CLI, and scripts that import
# this module. Existing process environment variables take precedence.
load_dotenv(Path(__file__).resolve().parent.parent / ".env", override=False)


def retry_transaction_conflicts(max_attempts=3):
    """Retry a complete operation after PostgreSQL aborts it for a deadlock/conflict."""
    def decorate(func):
        @wraps(func)
        def wrapped(*args, **kwargs):
            for attempt in range(max_attempts):
                try:
                    return func(*args, **kwargs)
                except (DeadlockDetected, SerializationFailure):
                    if attempt + 1 == max_attempts:
                        raise
                    time.sleep(0.05 * (2 ** attempt))
        return wrapped
    return decorate


def get_connection(*, prompt_password=True):
    """Connect to PostgreSQL, using environment settings when provided."""
    user = os.getenv("DB_USER", "choidasom")
    password = os.getenv("DB_PASSWORD")
    if password is None:
        if not prompt_password:
            raise RuntimeError("웹 앱 실행 전 DB_PASSWORD 환경 변수를 설정하세요.")
        password = getpass.getpass(f"PostgreSQL password for user '{user}': ")

    conn = psycopg.connect(
        host=os.getenv("DB_HOST", "127.0.0.1"),
        port=int(os.getenv("DB_PORT", "5433")),
        user=user,
        dbname=os.getenv("DB_NAME", "choidasom"),
        password=password,
        row_factory=dict_row,
    )
    # Use READ COMMITTED deliberately: row locks and database constraints protect
    # concurrent writes, while each statement sees the latest committed data.
    conn.isolation_level = IsolationLevel.READ_COMMITTED
    return conn


