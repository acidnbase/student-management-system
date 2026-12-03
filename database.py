"""Database tier for the Student Management System (NeonDB / PostgreSQL)."""

from __future__ import annotations

import os
from contextlib import contextmanager
from typing import Any, Iterator
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

import psycopg
from psycopg.rows import dict_row


class DatabaseConfigurationError(RuntimeError):
    """Raised when required database configuration is missing or invalid."""


class DuplicateEmailError(ValueError):
    """Raised when attempting to store a student email that already exists."""


def _normalize_database_url(raw_url: str) -> str:
    """Normalize PostgreSQL URL and enforce SSL for remote NeonDB hosts."""
    url = raw_url.strip()
    if url.startswith("postgres://"):
        url = "postgresql://" + url[len("postgres://") :]

    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()
    is_local = host in {"localhost", "127.0.0.1", "::1"}

    query_params = dict(parse_qsl(parsed.query, keep_blank_values=True))
    if not is_local and "sslmode" not in query_params:
        query_params["sslmode"] = "require"

    return urlunparse(parsed._replace(query=urlencode(query_params)))


def get_database_url() -> str:
    """Return the configured NeonDB connection string or raise a clear error."""
    raw_url = os.getenv("DATABASE_URL", "").strip()
    if not raw_url:
        raise DatabaseConfigurationError(
            "DATABASE_URL is not set. Add your NeonDB connection string to .env "
            "or export DATABASE_URL in your environment."
        )
    return _normalize_database_url(raw_url)


@contextmanager
def get_connection() -> Iterator[psycopg.Connection[dict[str, Any]]]:
    """Yield a transactional PostgreSQL connection with dictionary rows."""
    conn = psycopg.connect(
        get_database_url(),
        row_factory=dict_row,
        connect_timeout=10,
    )
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db() -> None:
    """Create the students table and search index if they do not yet exist."""
    ddl = """
    CREATE TABLE IF NOT EXISTS students (
        id SERIAL PRIMARY KEY,
        name VARCHAR(120) NOT NULL,
        email VARCHAR(150) NOT NULL UNIQUE,
        course VARCHAR(100) NOT NULL,
        age INTEGER NOT NULL CHECK (age >= 10 AND age <= 120),
        created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
    );

    CREATE INDEX IF NOT EXISTS idx_students_name_lower
        ON students (LOWER(name));
    """
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(ddl)


def get_all_students(search_query: str | None = None) -> list[dict[str, Any]]:
    """Return all students ordered newest-first, optionally filtered by name."""
    cleaned = (search_query or "").strip()
    with get_connection() as conn:
        with conn.cursor() as cur:
            if cleaned:
                cur.execute(
                    """
                    SELECT id, name, email, course, age, created_at, updated_at
                    FROM students
                    WHERE name ILIKE %s
                    ORDER BY id DESC;
                    """,
                    (f"%{cleaned}%",),
                )
            else:
                cur.execute(
                    """
                    SELECT id, name, email, course, age, created_at, updated_at
                    FROM students
                    ORDER BY id DESC;
                    """
                )
            return list(cur.fetchall())


def get_student_by_id(student_id: int) -> dict[str, Any] | None:
    """Fetch a single student record by primary key, or None if not found."""
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT id, name, email, course, age, created_at, updated_at
                FROM students
                WHERE id = %s;
                """,
                (student_id,),
            )
            return cur.fetchone()


def create_student(name: str, email: str, course: str, age: int) -> dict[str, Any]:
    """Insert a new student record and return the created row."""
    try:
        with get_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO students (name, email, course, age)
                    VALUES (%s, %s, %s, %s)
                    RETURNING id, name, email, course, age, created_at, updated_at;
                    """,
                    (name, email.lower(), course, age),
                )
                row = cur.fetchone()
                if row is None:
                    raise RuntimeError("Student insert succeeded but returned no row.")
                return row
    except psycopg.errors.UniqueViolation as exc:
        raise DuplicateEmailError(
            f"A student with email '{email.lower()}' already exists."
        ) from exc


def update_student(
    student_id: int,
    name: str,
    email: str,
    course: str,
    age: int,
) -> dict[str, Any] | None:
    """Update an existing student record and return the updated row, or None."""
    try:
        with get_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    UPDATE students
                    SET name = %s,
                        email = %s,
                        course = %s,
                        age = %s,
                        updated_at = NOW()
                    WHERE id = %s
                    RETURNING id, name, email, course, age, created_at, updated_at;
                    """,
                    (name, email.lower(), course, age, student_id),
                )
                return cur.fetchone()
    except psycopg.errors.UniqueViolation as exc:
        raise DuplicateEmailError(
            f"A student with email '{email.lower()}' already exists."
        ) from exc


def delete_student(student_id: int) -> bool:
    """Delete a student by ID; returns True if a record was removed."""
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "DELETE FROM students WHERE id = %s RETURNING id;",
                (student_id,),
            )
            return cur.fetchone() is not None


def check_db_health() -> tuple[bool, str]:
    """Verify NeonDB connectivity for readiness/health probes."""
    try:
        with get_connection() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT 1;")
                cur.fetchone()
        return True, "connected"
    except Exception as exc:
        return False, str(exc)
