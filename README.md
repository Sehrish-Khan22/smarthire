# smarthire
SmartHire is a Flask-based recruited web application that support user registration and login,Job posting and management,resume and AI-powered candidate-Job fit evaluation, feedback generation and intreview questions[cite:1,4].

# Features
-**Authentication & Roles:**User registration and flows for recruiters and applications.
-**Job Management:**Create,view, and edit Job posting (`/jobs/create`, dashboard, and applicatio view)[cite:4].
-**Resume Parsing & Analysis:** Extracts text from uploaded resumes and evaluates candidate fit using the Gemnini API (with Groq fallback support).
-**Cloud Deployment:** Configured for Gunicorn on Render with environment secret management.

# Tech Stack 
-**Backend:** Python ,Flask,Gunicorn
-**Database:** SQLite (`smarthire.db` locally; ephemeral storage on Render free instances)
-**AI Integration:** Google Gemini API (with Groq fallback)
-**Frontend:** Jinja2 HTML templates (`templates/`)

# Live Demo
-**Render URL:** https://smarthire-wsft.onrender.com

# Local Setup
1. **Clone the repository:**
```blash
git clone [https://github.com/Sehrish-Khan22/smarthire.git](https://github.com/Sehrish-Khan22/smart.git)
cd smarthire
