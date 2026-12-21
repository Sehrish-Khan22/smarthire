import os
import sqlite3
import psycopg2
from psycopg2.extras import RealDictCursor

DATABASE_URL = os.getenv("DATABASE_URL")


class DBCursor:
    def __init__(self, cursor, is_postgres):
        self._cursor = cursor
        self._is_postgres = is_postgres

    def _adapt_sql(self, sql):
        if self._is_postgres:
            return sql.replace("?", "%s")
        return sql

    def execute(self, sql, params=()):
        self._cursor.execute(self._adapt_sql(sql), params)
        return self

    def fetchone(self):
        return self._cursor.fetchone()

    def fetchall(self):
        return self._cursor.fetchall()

    @property
    def lastrowid(self):
        if self._is_postgres:
            row = self._cursor.fetchone()
            if isinstance(row, dict):
                return row.get("id")
            return row[0] if row else None
        return self._cursor.lastrowid


class DBConnection:
    def __init__(self):
        if DATABASE_URL:
            url = DATABASE_URL.replace("postgres://", "postgresql://", 1)
            self.is_postgres = True
            self.conn = psycopg2.connect(url, cursor_factory=RealDictCursor)
        else:
            self.is_postgres = False
            self.conn = sqlite3.connect("smarthire.db")
            self.conn.row_factory = sqlite3.Row

    def cursor(self):
        return DBCursor(self.conn.cursor(), self.is_postgres)

    def execute(self, sql, params=()):
        cur = self.cursor()
        return cur.execute(sql, params)

    def commit(self):
        self.conn.commit()

    def rollback(self):
        self.conn.rollback()

    def close(self):
        self.conn.close()


def get_db():
    return DBConnection()


def _ensure_column(cursor, table: str, column: str, col_def: str):
    existing = [row[1] for row in cursor.execute(f"PRAGMA table_info({table})").fetchall()]
    if column not in existing:
        cursor.execute(f"ALTER TABLE {table} ADD COLUMN {column} {col_def}")


def init_db():
    conn = get_db()
    cursor = conn.cursor()
    pk = "SERIAL PRIMARY KEY" if conn.is_postgres else "INTEGER PRIMARY KEY AUTOINCREMENT"

    cursor.execute(f"""
        CREATE TABLE IF NOT EXISTS users (
            id {pk},
            username TEXT NOT NULL,
            email TEXT UNIQUE NOT NULL,
            password TEXT NOT NULL,
            role TEXT NOT NULL
        )
    """)

    cursor.execute(f"""
        CREATE TABLE IF NOT EXISTS jobs (
            id {pk},
            recruiter_id INTEGER NOT NULL,
            title TEXT NOT NULL,
            description TEXT NOT NULL,
            required_skills TEXT NOT NULL,
            min_experience INTEGER NOT NULL,
            status TEXT DEFAULT 'Open',
            FOREIGN KEY (recruiter_id) REFERENCES users (id)
        )
    """)

    cursor.execute(f"""
        CREATE TABLE IF NOT EXISTS applications (
            id {pk},
            job_id INTEGER NOT NULL,
            applicant_id INTEGER NOT NULL,
            filename TEXT NOT NULL,
            extracted_text TEXT NOT NULL,
            status TEXT DEFAULT 'Applied',
            match_score INTEGER,
            ai_summary TEXT,
            interview_questions TEXT,
            resume_feedback TEXT,
            FOREIGN KEY (job_id) REFERENCES jobs (id),
            FOREIGN KEY (applicant_id) REFERENCES users (id)
        )
    """)

    _ensure_column(cursor, "applications", "match_score", "INTEGER")
    _ensure_column(cursor, "applications", "ai_summary", "TEXT")
    _ensure_column(cursor, "applications", "interview_questions", "TEXT")
    _ensure_column(cursor, "applications", "resume_feedback", "TEXT")

    conn.commit()
    conn.close()
    print("Database updated with AI screening columns!")


if __name__ == "__main__":
    init_db()