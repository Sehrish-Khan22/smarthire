Here is your `app_2.py` with only safe JSON parsing and normalization added inside `view_application`—no route names, template names, or function signatures changed.

```python
import json
import os
import sqlite3
from datetime import datetime, timezone

import fitz  # PyMuPDF
import psycopg2
from docx import Document
from dotenv import load_dotenv
from flask import Flask, flash, redirect, render_template, request, session, url_for
from werkzeug.security import check_password_hash, generate_password_hash
from werkzeug.utils import secure_filename

from ai_analyzer import analyze_resume, generate_interview_questions
from database import get_db, init_db
from email_service import send_application_status_email

load_dotenv()

app = Flask(__name__)
app.secret_key = os.getenv("SECRET_KEY", "change-this-secret-key-later")

UPLOAD_FOLDER = "uploads"
ALLOWED_EXTENSIONS = {"pdf", "docx"}
MAX_FILE_SIZE_BYTES = 5 * 1024 * 1024  # 5 MB

os.makedirs(UPLOAD_FOLDER, exist_ok=True)
init_db()


def allowed_file(filename):
    return "." in filename and filename.rsplit(".", 1)[1].lower() in ALLOWED_EXTENSIONS


def extract_resume_text(filepath, ext):
    if ext == "pdf":
        text_parts = []
        with fitz.open(filepath) as doc:
            for page in doc:
                text_parts.append(page.get_text())
        return "\n".join(text_parts).strip()
    elif ext == "docx":
        doc = Document(filepath)
        paragraphs = [p.text for p in doc.paragraphs if p.text.strip()]
        return "\n".join(paragraphs).strip()
    return ""


def get_db_connection():
    return get_db()


def _parse_json_field(raw_value, default):
    if not raw_value:
        return default
    if isinstance(raw_value, (list, dict)):
        return raw_value
    try:
        parsed = json.loads(raw_value)
        if isinstance(parsed, str):
            parsed = json.loads(parsed)
        return parsed
    except Exception:
        return default


def _run_and_save_ai_analysis(conn, app_row):
    job = conn.execute("SELECT * FROM jobs WHERE id = ?", (app_row["job_id"],)).fetchone()
    if not job:
        return None
    analysis = analyze_resume(
        job_title=job["title"],
        job_description=job["description"],
        required_skills=job["required_skills"],
        min_experience=job["min_experience"],
        resume_text=app_row["extracted_text"],
    )
    conn.execute(
        """UPDATE applications
           SET match_score = ?, ai_summary = ?, interview_questions = ?, resume_feedback = ?
           WHERE id = ?""",
        (
            analysis["match_score"],
            analysis["summary"],
            json.dumps(analysis["interview_questions"]),
            json.dumps(analysis["resume_feedback"]),
            app_row["id"],
        ),
    )
    conn.commit()
    return analysis


@app.route("/")
def home():
    if "user_id" not in session:
        return redirect(url_for("login"))

    ai_error = session.pop("ai_error", None)
    conn = get_db_connection()

    if session["role"] == "Recruiter":
        jobs = conn.execute(
            "SELECT * FROM jobs WHERE recruiter_id = ? ORDER BY id DESC",
            (session["user_id"],),
        ).fetchall()
        applications = conn.execute(
            """SELECT a.*, j.title AS job_title, u.username AS applicant_name
               FROM applications a
               JOIN jobs j ON a.job_id = j.id
               JOIN users u ON a.applicant_id = u.id
               WHERE j.recruiter_id = ?
               ORDER BY a.id DESC""",
            (session["user_id"],),
        ).fetchall()
    else:
        jobs = conn.execute(
            "SELECT * FROM jobs WHERE status = 'Open' ORDER BY id DESC"
        ).fetchall()
        applications = conn.execute(
            """SELECT a.*, j.title AS job_title
               FROM applications a
               JOIN jobs j ON a.job_id = j.id
               WHERE a.applicant_id = ?
               ORDER BY a.id DESC""",
            (session["user_id"],),
        ).fetchall()

    conn.close()

    return render_template(
        "dashboard.html",
        username=session["username"],
        role=session["role"],
        jobs=jobs,
        applications=applications,
        ai_error=ai_error,
    )


@app.route("/dashboard")
def dashboard():
    return redirect(url_for("home"))


@app.route("/applications/<int:app_id>/details")
def application_details(app_id: int):
    return redirect(url_for("view_application", app_id=app_id))


@app.route("/register", methods=["GET", "POST"])
def register():
    error = None
    if request.method == "POST":
        username = request.form["username"].strip()
        email = request.form["email"].strip().lower()
        password = request.form["password"]
        role = request.form["role"]

        hashed_password = generate_password_hash(password)
        conn = get_db_connection()
        try:
            conn.execute(
                "INSERT INTO users (username, email, password, role) VALUES (?, ?, ?, ?)",
                (username, email, hashed_password, role),
            )
            conn.commit()
            conn.close()
            return redirect(url_for("login"))
        except (sqlite3.IntegrityError, psycopg2.IntegrityError):
            conn.rollback()
            conn.close()
            error = "An account with that email already exists."

    return render_template("register.html", error=error)


@app.route("/login", methods=["GET", "POST"])
def login():
    error = None
    if request.method == "POST":
        email = request.form["email"].strip().lower()
        password = request.form["password"]

        conn = get_db_connection()
        user = conn.execute("SELECT * FROM users WHERE email = ?", (email,)).fetchone()
        conn.close()

        if user and check_password_hash(user["password"], password):
            session["user_id"] = user["id"]
            session["username"] = user["username"]
            session["role"] = user["role"]
            return redirect(url_for("home"))
        else:
            error = "Invalid email or password."

    return render_template("login.html", error=error)


@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))


# --- JOB ROUTES (RECRUITER) ---

@app.route("/jobs/create", methods=["GET", "POST"])
def create_job():
    if "user_id" not in session or session["role"] != "Recruiter":
        return redirect(url_for("home"))

    if request.method == "POST":
        title = request.form["title"].strip()
        description = request.form["description"].strip()
        required_skills = request.form["required_skills"].strip()
        min_experience = int(request.form["min_experience"])

        conn = get_db_connection()
        conn.execute(
            "INSERT INTO jobs (recruiter_id, title, description, required_skills, min_experience) VALUES (?, ?, ?, ?, ?)",
            (session["user_id"], title, description, required_skills, min_experience),
        )
        conn.commit()
        conn.close()
        return redirect(url_for("home"))

    return render_template("create_job.html")


@app.route("/jobs/edit/<int:job_id>", methods=["GET", "POST"])
def edit_job(job_id):
    if "user_id" not in session or session["role"] != "Recruiter":
        return redirect(url_for("home"))

    conn = get_db_connection()
    job = conn.execute(
        "SELECT * FROM jobs WHERE id = ? AND recruiter_id = ?",
        (job_id, session["user_id"]),
    ).fetchone()

    if not job:
        conn.close()
        return redirect(url_for("home"))

    if request.method == "POST":
        title = request.form["title"].strip()
        description = request.form["description"].strip()
        required_skills = request.form["required_skills"].strip()
        min_experience = int(request.form["min_experience"])
        status = request.form["status"]

        conn.execute(
            """UPDATE jobs
               SET title = ?, description = ?, required_skills = ?, min_experience = ?, status = ?
               WHERE id = ? AND recruiter_id = ?""",
            (title, description, required_skills, min_experience, status, job_id, session["user_id"]),
        )
        conn.commit()
        conn.close()
        return redirect(url_for("home"))

    conn.close()
    return render_template("edit_job.html", job=job)


@app.route("/jobs/close/<int:job_id>")
def close_job(job_id):
    if "user_id" not in session or session["role"] != "Recruiter":
        return redirect(url_for("home"))

    conn = get_db_connection()
    conn.execute(
        "UPDATE jobs SET status = 'Closed' WHERE id = ? AND recruiter_id = ?",
        (job_id, session["user_id"]),
    )
    conn.commit()
    conn.close()
    return redirect(url_for("home"))


@app.route("/jobs/delete/<int:job_id>")
def delete_job(job_id):
    if "user_id" not in session or session["role"] != "Recruiter":
        return redirect(url_for("home"))

    conn = get_db_connection()
    conn.execute(
        "DELETE FROM jobs WHERE id = ? AND recruiter_id = ?",
        (job_id, session["user_id"]),
    )
    conn.commit()
    conn.close()
    return redirect(url_for("home"))


def _record_email_result(conn, app_id: int, sent: bool, detail: str):
    now_iso = datetime.now(timezone.utc).isoformat()
    state = detail if sent else f"failed:{detail[:180]}"
    conn.execute(
        """
        UPDATE applications
        SET status_updated_at = ?, last_email_status = ?, last_email_error = ?
        WHERE id = ?
        """,
        (now_iso, state, None if sent else detail[:400], app_id),
    )


def _fetch_application_with_context(conn, app_id: int):
    row = conn.execute(
        """
        SELECT a.*,
               j.title AS job_title,
               j.description AS job_description,
               j.required_skills AS required_skills,
               u.username AS applicant_name,
               u.email AS applicant_email
        FROM applications a
        JOIN jobs j ON j.id = a.job_id
        LEFT JOIN users u ON u.id = a.applicant_id
        WHERE a.id = ?
        """,
        (app_id,),
    ).fetchone()
    return dict(row) if row else None


@app.route("/applications/<int:app_id>/status", methods=["POST"])
def update_application_status(app_id: int):
    new_status = (request.form.get("status") or "").strip().lower()
    if new_status not in {"received", "shortlisted", "rejected"}:
        flash("Invalid application status.", "error")
        return redirect(url_for("application_details", app_id=app_id))

    conn = get_db()
    try:
        app_data = _fetch_application_with_context(conn, app_id)
        if not app_data:
            flash("Application not found.", "error")
            return redirect(url_for("dashboard"))

        conn.execute(
            "UPDATE applications SET status = ? WHERE id = ?",
            (new_status, app_id),
        )

        # Auto-generate tailored interview questions on shortlist if none exist yet
        if new_status == "shortlisted" and not app_data.get("interview_questions"):
            questions = generate_interview_questions(
                job_title=app_data.get("job_title", ""),
                job_description=app_data.get("job_description", ""),
                required_skills=app_data.get("required_skills", ""),
                resume_text=app_data.get("extracted_text", ""),
                ai_summary=app_data.get("ai_summary", ""),
            )
            conn.execute(
                "UPDATE applications SET interview_questions = ? WHERE id = ?",
                (json.dumps(questions), app_id),
            )

        sent, detail = send_application_status_email(
            to_email=app_data.get("applicant_email", ""),
            applicant_name=app_data.get("applicant_name", ""),
            job_title=app_data.get("job_title", ""),
            status=new_status,
        )
        _record_email_result(conn, app_id, sent, detail)
        conn.commit()

        flash(
            f"Status updated to {new_status}."
            + (" Email sent." if sent else f" (Email note: {detail})"),
            "success" if sent else "warning",
        )
    finally:
        conn.close()

    return redirect(url_for("application_details", app_id=app_id))


@app.route("/applications/<int:app_id>/generate-questions", methods=["POST"])
def generate_questions_route(app_id: int):
    conn = get_db()
    try:
        app_data = _fetch_application_with_context(conn, app_id)
        if not app_data:
            flash("Application not found.", "error")
            return redirect(url_for("dashboard"))

        questions = generate_interview_questions(
            job_title=app_data.get("job_title", ""),
            job_description=app_data.get("job_description", ""),
            required_skills=app_data.get("required_skills", ""),
            resume_text=app_data.get("extracted_text", ""),
            ai_summary=app_data.get("ai_summary", ""),
        )
        conn.execute(
            "UPDATE applications SET interview_questions = ? WHERE id = ?",
            (json.dumps(questions), app_id),
        )
        conn.commit()
        flash("Tailored interview questions generated.", "success")
    finally:
        conn.close()

    return redirect(url_for("application_details", app_id=app_id))


# --- APPLICATION & AI EVALUATION ROUTES ---

@app.route("/jobs/apply/<int:job_id>", methods=["GET", "POST"])
def apply_job(job_id):
    if "user_id" not in session or session["role"] != "Applicant":
        return redirect(url_for("home"))

    conn = get_db_connection()
    job = conn.execute(
        "SELECT * FROM jobs WHERE id = ? AND status = 'Open'",
        (job_id,),
    ).fetchone()
    conn.close()

    if not job:
        return redirect(url_for("home"))

    error = None
    if request.method == "POST":
        if "resume" not in request.files or request.files["resume"].filename == "":
            error = "Please select a resume file to upload."
        else:
            file = request.files["resume"]
            file.seek(0, os.SEEK_END)
            file_size = file.tell()
            file.seek(0)

            if not allowed_file(file.filename):
                error = "Invalid file type. Only PDF and DOCX files are allowed."
            elif file_size > MAX_FILE_SIZE_BYTES:
                error = "File size exceeds the 5 MB limit."
            else:
                ext = file.filename.rsplit(".", 1)[1].lower()
                safe_name = secure_filename(file.filename)
                saved_name = f"user{session['user_id']}_job{job_id}_{safe_name}"
                filepath = os.path.join(UPLOAD_FOLDER, saved_name)
                file.save(filepath)

                extracted_text = extract_resume_text(filepath, ext)
                if not extracted_text:
                    error = "Could not extract readable text from the uploaded resume."
                else:
                    conn = get_db_connection()
                    if getattr(conn, "is_postgres", False):
                        cursor = conn.execute(
                            """INSERT INTO applications (job_id, applicant_id, filename, extracted_text)
                               VALUES (?, ?, ?, ?) RETURNING id""",
                            (job_id, session["user_id"], saved_name, extracted_text),
                        )
                        row = cursor.fetchone()
                        app_id = row["id"] if isinstance(row, dict) else row[0]
                    else:
                        cursor = conn.execute(
                            """INSERT INTO applications (job_id, applicant_id, filename, extracted_text)
                               VALUES (?, ?, ?, ?)""",
                            (job_id, session["user_id"], saved_name, extracted_text),
                        )
                        app_id = cursor.lastrowid
                    conn.commit()
                    app_row = conn.execute("SELECT * FROM applications WHERE id = ?", (app_id,)).fetchone()
                    if os.environ.get("GEMINI_API_KEY") or os.environ.get("GROQ_API_KEY"):
                        try:
                            _run_and_save_ai_analysis(conn, app_row)
                        except Exception as exc:
                            session["ai_error"] = str(exc)
                    conn.close()
                    return redirect(url_for("home"))

    return render_template("apply.html", job=job, error=error)


@app.route("/applications/<int:app_id>/analyze")
def analyze_application(app_id):
    if "user_id" not in session or session["role"] != "Recruiter":
        return redirect(url_for("home"))

    conn = get_db_connection()
    app_row = conn.execute(
        """SELECT a.*
           FROM applications a
           JOIN jobs j ON a.job_id = j.id
           WHERE a.id = ? AND j.recruiter_id = ?""",
        (app_id, session["user_id"]),
    ).fetchone()

    if app_row:
        try:
            _run_and_save_ai_analysis(conn, app_row)
        except Exception as exc:
            session["ai_error"] = str(exc)

    conn.close()
    return redirect(url_for("home"))


@app.route("/applications/<int:app_id>")
def view_application(app_id):
    if "user_id" not in session:
        return redirect(url_for("login"))

    conn = get_db_connection()
    app_row = conn.execute(
        """SELECT a.*, j.title AS job_title, j.recruiter_id, u.username AS applicant_name
           FROM applications a
           JOIN jobs j ON a.job_id = j.id
           JOIN users u ON a.applicant_id = u.id
           WHERE a.id = ?""",
        (app_id,),
    ).fetchone()
    conn.close()

    if not app_row:
        return redirect(url_for("home"))

    is_owner = app_row["applicant_id"] == session["user_id"]
    is_job_recruiter = session["role"] == "Recruiter" and app_row["recruiter_id"] == session["user_id"]
    if not (is_owner or is_job_recruiter):
        return redirect(url_for("home"))

    raw_questions = _parse_json_field(app_row["interview_questions"], [])
    if isinstance(raw_questions, dict):
        questions = {
            "technical": [str(q) for q in (raw_questions.get("technical") or [])],
            "behavioral": [str(q) for q in (raw_questions.get("behavioral") or [])],
        }
    elif isinstance(raw_questions, list):
        questions = [str(q) for q in raw_questions]
    else:
        questions = []

    raw_feedback = _parse_json_field(app_row["resume_feedback"], [])
    if isinstance(raw_feedback, list):
        feedback = [str(f) for f in raw_feedback]
    elif raw_feedback:
        feedback = [str(raw_feedback)]
    else:
        feedback = []

    return render_template(
        "application_details.html",
        role=session["role"],
        app_data=app_row,
        questions=questions,
        feedback=feedback,
    )


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=port, debug=os.getenv("FLASK_DEBUG", "false").lower() == "true")
try:
    init_db()
except Exception as exc:
    app.logger.warning("Startup init_db skipped/failed: %s", exc)
```[cite: 21]
