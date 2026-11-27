import sqlite3


def _ensure_column(cursor, table: str, column: str, col_def: str):
    existing = [row[1] for row in cursor.execute(f"PRAGMA table_info({table})").fetchall()]
    if column not in existing:
        cursor.execute(f"ALTER TABLE {table} ADD COLUMN {column} {col_def}")


def init_db():
    conn = sqlite3.connect("smarthire.db")
    cursor = conn.cursor()

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT NOT NULL,
            email TEXT UNIQUE NOT NULL,
            password TEXT NOT NULL,
            role TEXT NOT NULL
        )
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS jobs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            recruiter_id INTEGER NOT NULL,
            title TEXT NOT NULL,
            description TEXT NOT NULL,
            required_skills TEXT NOT NULL,
            min_experience INTEGER NOT NULL,
            status TEXT DEFAULT 'Open',
            FOREIGN KEY (recruiter_id) REFERENCES users (id)
        )
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS applications (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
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