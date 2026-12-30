import os
import smtplib
from email.message import EmailMessage


def _parse_bool(env_name: str, default: bool = False) -> bool:
    raw = os.getenv(env_name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _parse_port(default: int) -> int:
    raw = (os.getenv("MAIL_PORT") or "").strip()
    if not raw:
        return default
    try:
        return int(raw)
    except ValueError:
        return default


def _build_message_content(applicant_name: str, job_title: str, status: str) -> tuple[str, str, str]:
    status_key = (status or "").strip().lower()
    name = (applicant_name or "").strip() or "Applicant"
    role = (job_title or "").strip() or "the position"

    if status_key == "shortlisted":
        subject = f"Shortlisted: {role} — SmartHire"
        text_body = (
            f"Hi {name},\n\n"
            f"Good news! Your application for {role} has been shortlisted.\n"
            f"Our hiring team is preparing your interview stages and will share next steps soon.\n\n"
            f"Best regards,\nSmartHire Team"
        )
        html_body = (
            f"<p>Hi {name},</p>"
            f"<p>Good news! Your application for <strong>{role}</strong> has been <strong>shortlisted</strong>.</p>"
            f"<p>Our hiring team is preparing your interview stages and will share next steps soon.</p>"
            f"<p>Best regards,<br>SmartHire Team</p>"
        )
    elif status_key == "rejected":
        subject = f"Update on your application for {role} — SmartHire"
        text_body = (
            f"Hi {name},\n\n"
            f"Thank you for applying for {role}. After careful review, we will not be "
            f"moving your application forward at this time.\n\n"
            f"Best regards,\nSmartHire Team"
        )
        html_body = (
            f"<p>Hi {name},</p>"
            f"<p>Thank you for applying for <strong>{role}</strong>. After careful review, we will not be "
            f"moving your application forward at this time.</p>"
            f"<p>Best regards,<br>SmartHire Team</p>"
        )
    else:
        status_key = "received"
        subject = f"Application Received: {role} — SmartHire"
        text_body = (
            f"Hi {name},\n\n"
            f"We have received your application for {role} and our team is reviewing it.\n\n"
            f"Best regards,\nSmartHire Team"
        )
        html_body = (
            f"<p>Hi {name},</p>"
            f"<p>We have received your application for <strong>{role}</strong> and our team is reviewing it.</p>"
            f"<p>Best regards,<br>SmartHire Team</p>"
        )

    return status_key, subject, text_body + "\n\n<!--HTML-->\n" + html_body


def send_application_status_email(
    to_email: str,
    applicant_name: str,
    job_title: str,
    status: str,
) -> tuple[bool, str]:
    """
    status: 'received' | 'shortlisted' | 'rejected'
    Returns (sent_bool, status_or_error_message).
    """
    recipient = (to_email or "").strip()
    if not recipient:
        return False, "missing_recipient_email"

    smtp_host = (os.getenv("MAIL_SERVER") or "").strip()
    smtp_user = (os.getenv("MAIL_USERNAME") or "").strip()
    smtp_pass = (os.getenv("MAIL_PASSWORD") or "").strip()
    use_ssl = _parse_bool("MAIL_USE_SSL", default=False)
    use_tls = _parse_bool("MAIL_USE_TLS", default=not use_ssl)
    default_port = 465 if use_ssl else 587
    smtp_port = _parse_port(default_port)

    mail_from = (os.getenv("MAIL_FROM") or smtp_user or "noreply@smarthire.local").strip()
    status_key, subject, combined = _build_message_content(applicant_name, job_title, status)
    text_body, html_body = combined.split("\n\n<!--HTML-->\n", 1)

    if not smtp_host:
        return False, f"skipped_no_mail_server ({status_key})"

    if smtp_pass and not smtp_user:
        return False, f"error:missing_mail_username ({status_key})"

    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = mail_from
    msg["To"] = recipient
    msg.set_content(text_body)
    msg.add_alternative(html_body, subtype="html")

    timeout = float((os.getenv("MAIL_TIMEOUT") or "15").strip() or "15")

    try:
        if use_ssl:
            with smtplib.SMTP_SSL(smtp_host, smtp_port, timeout=timeout) as server:
                if smtp_user and smtp_pass:
                    server.login(smtp_user, smtp_pass)
                server.send_message(msg)
        else:
            with smtplib.SMTP(smtp_host, smtp_port, timeout=timeout) as server:
                server.ehlo()
                if use_tls:
                    server.starttls()
                    server.ehlo()
                if smtp_user and smtp_pass:
                    server.login(smtp_user, smtp_pass)
                server.send_message(msg)
        return True, f"sent:{status_key}"
    except Exception as exc:
        return False, f"error:{type(exc).__name__}: {exc}"