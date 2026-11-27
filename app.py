import json
import os
import sqlite3
import fitz  # PyMuPDF
from docx import Document
from flask import Flask, render_template, request, redirect, url_for, session
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename
from ai_analyzer import analyze_resume
from database import init_db
from dotenv import load_dotenv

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
    conn = sqlite3.connect("smarthire.db")
    conn.row_factory = sqlite3.Row
    return conn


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
        except sqlite3.IntegrityError:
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

    questions = json.loads(app_row["interview_questions"]) if app_row["interview_questions"] else []
    feedback = json.loads(app_row["resume_feedback"]) if app_row["resume_feedback"] else []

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