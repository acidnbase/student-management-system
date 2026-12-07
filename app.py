"""Application tier (Flask) for the 3-Tier Student Management System."""

from __future__ import annotations

import logging
import os
import re
import time
from typing import Any

from dotenv import load_dotenv
from flask import (
    Flask,
    abort,
    flash,
    jsonify,
    redirect,
    render_template,
    request,
    url_for,
)
from prometheus_flask_exporter import PrometheusMetrics

import database

load_dotenv()

EMAIL_REGEX = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
COURSE_SUGGESTIONS = (
    "Computer Science",
    "Data Science",
    "Information Technology",
    "Software Engineering",
    "Cybersecurity",
    "Business Administration",
    "Electrical Engineering",
    "Mechanical Engineering",
)


def _validate_config(testing: bool = False) -> dict[str, str]:
    """Validate required environment variables on startup (12-Factor Fail-Fast)."""
    app_env = os.getenv("APP_ENV", "production").lower()
    is_testing = testing or app_env == "testing"

    secret_key = os.getenv("SECRET_KEY") or os.getenv("FLASK_SECRET_KEY")
    database_url = os.getenv("DATABASE_URL")

    if is_testing:
        return {
            "APP_ENV": "testing",
            "SECRET_KEY": secret_key or "test-secret-key",
            "DATABASE_URL": database_url or "",
        }

    missing = []
    if not database_url:
        missing.append("DATABASE_URL")
    if not secret_key:
        missing.append("SECRET_KEY")

    if missing:
        raise RuntimeError(
            f"Startup aborted: missing required environment variables: {', '.join(missing)}"
        )

    insecure_defaults = {
        "change-me-to-a-random-secret-key",
        "dev-only-secret-key-change-before-production",
        "dev",
    }

    if app_env == "production" and secret_key in insecure_defaults:
        raise RuntimeError(
            "Startup aborted: insecure default SECRET_KEY detected in production."
        )

    return {
        "APP_ENV": app_env,
        "SECRET_KEY": secret_key,
        "DATABASE_URL": database_url,
    }


def _validate_student_form(
    form_data: dict[str, Any],
) -> tuple[dict[str, Any], dict[str, str]]:
    """Validate and normalize student form inputs shared across add and edit."""
    name = str(form_data.get("name", "")).strip()
    email = str(form_data.get("email", "")).strip().lower()
    course = str(form_data.get("course", "")).strip()
    age_raw = str(form_data.get("age", "")).strip()

    errors: dict[str, str] = {}

    if not name:
        errors["name"] = "Full name is required."
    elif len(name) < 2 or len(name) > 120:
        errors["name"] = "Full name must be between 2 and 120 characters."

    if not email:
        errors["email"] = "Email address is required."
    elif len(email) > 150 or not EMAIL_REGEX.match(email):
        errors["email"] = "Enter a valid email address."

    if not course:
        errors["course"] = "Course / program is required."
    elif len(course) < 2 or len(course) > 100:
        errors["course"] = "Course must be between 2 and 100 characters."

    age: int | None = None

    if not age_raw:
        errors["age"] = "Age is required."
    else:
        try:
            age = int(age_raw)
            if age < 10 or age > 120:
                errors["age"] = "Age must be between 10 and 120."
        except ValueError:
            errors["age"] = "Age must be a whole number."

    cleaned = {
        "name": name,
        "email": email,
        "course": course,
        "age": age if age is not None else age_raw,
    }

    return cleaned, errors


def create_app(
    test_config: dict[str, Any] | None = None,
    *,
    init_database: bool = True,
) -> Flask:
    """Create and configure the Flask application instance."""
    app = Flask(__name__)

    is_testing = bool(test_config and test_config.get("TESTING"))
    validated = _validate_config(testing=is_testing)

    app.config["SECRET_KEY"] = validated["SECRET_KEY"]
    app.config["APP_ENV"] = validated["APP_ENV"]

    if test_config:
        app.config.update(test_config)

    # --------------------------------------------------
    # PROMETHEUS METRICS CONFIGURATION
    # --------------------------------------------------
    # Expose /metrics for Prometheus scraping while avoiding
    # duplicate registry collisions during pytest runs.
    if validated["APP_ENV"] != "testing" and not app.config.get("TESTING", False):
        PrometheusMetrics(app, group_by="endpoint")

    # --------------------------------------------------
    # LOGGING CONFIGURATION
    # --------------------------------------------------
    logging.basicConfig(
        level=os.getenv("LOG_LEVEL", "INFO").upper(),
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )

    # --------------------------------------------------
    # DATABASE INITIALIZATION
    # --------------------------------------------------
    if init_database and os.getenv("AUTO_INIT_DB", "true").lower() == "true":
        try:
            database.init_db()
            app.logger.info("Database schema verified successfully.")
        except database.DatabaseConfigurationError as exc:
            app.logger.warning("Skipping auto schema init: %s", exc)
        except Exception as exc:  # noqa: BLE001
            app.logger.error(
                "Could not initialize database schema at startup: %s", exc
            )

    @app.cli.command("init-db")
    def init_db_command() -> None:
        """Initialize database tables and indexes."""
        database.init_db()
        print("Database initialized successfully.")

    # --------------------------------------------------
    # SRE: REQUEST LATENCY MONITORING HOOKS
    # --------------------------------------------------
    @app.before_request
    def _start_timer() -> None:
        """Record request start time."""
        request._start_time = time.perf_counter()

    @app.after_request
    def _log_request(response):
        """Log HTTP request details and processing latency."""
        if request.path != "/metrics":
            start = getattr(request, "_start_time", time.perf_counter())
            elapsed_ms = (time.perf_counter() - start) * 1000
            app.logger.info(
                "method=%s path=%s status=%s duration_ms=%.2f",
                request.method,
                request.path,
                response.status_code,
                elapsed_ms,
            )
        return response

    # --------------------------------------------------
    # HOME / STUDENT LIST ROUTE
    # --------------------------------------------------
    @app.get("/")
    def index():
        search_query = request.args.get("q", "").strip()
        db_error: str | None = None
        students: list[dict[str, Any]] = []

        try:
            students = database.get_all_students(
                search_query=search_query or None
            )
        except database.DatabaseConfigurationError as exc:
            db_error = str(exc)
        except Exception as exc:  # noqa: BLE001
            app.logger.exception("Failed to fetch students")
            db_error = f"Database error: {exc}"

        return render_template(
            "index.html",
            students=students,
            search_query=search_query,
            student_count=len(students),
            db_error=db_error,
        )

    # --------------------------------------------------
    # ADD STUDENT ROUTE
    # --------------------------------------------------
    @app.route("/add", methods=["GET", "POST"])
    def add_student():
        form_data: dict[str, Any] = {
            "name": "",
            "email": "",
            "course": "",
            "age": "",
        }
        errors: dict[str, str] = {}

        if request.method == "POST":
            cleaned, errors = _validate_student_form(request.form)
            form_data = cleaned

            if not errors:
                try:
                    student = database.create_student(
                        name=cleaned["name"],
                        email=cleaned["email"],
                        course=cleaned["course"],
                        age=int(cleaned["age"]),
                    )
                    flash(
                        f"Student '{student['name']}' was added successfully.",
                        "success",
                    )
                    return redirect(url_for("index"))
                except database.DuplicateEmailError as exc:
                    errors["email"] = str(exc)
                    return (
                        render_template(
                            "add_student.html",
                            form_data=form_data,
                            errors=errors,
                            course_suggestions=COURSE_SUGGESTIONS,
                        ),
                        409,
                    )
                except database.DatabaseConfigurationError as exc:
                    flash(str(exc), "error")
                except Exception as exc:  # noqa: BLE001
                    app.logger.exception("Failed to create student")
                    flash(f"Could not save student: {exc}", "error")

            return (
                render_template(
                    "add_student.html",
                    form_data=form_data,
                    errors=errors,
                    course_suggestions=COURSE_SUGGESTIONS,
                ),
                400,
            )

        return render_template(
            "add_student.html",
            form_data=form_data,
            errors=errors,
            course_suggestions=COURSE_SUGGESTIONS,
        )

    # --------------------------------------------------
    # EDIT STUDENT ROUTE
    # --------------------------------------------------
    @app.route("/edit/<int:student_id>", methods=["GET", "POST"])
    def edit_student(student_id: int):
        try:
            student = database.get_student_by_id(student_id)
        except database.DatabaseConfigurationError as exc:
            flash(str(exc), "error")
            return redirect(url_for("index"))
        except Exception as exc:  # noqa: BLE001
            app.logger.exception("Failed to load student %s", student_id)
            flash(f"Database error: {exc}", "error")
            return redirect(url_for("index"))

        if student is None:
            abort(404)

        errors: dict[str, str] = {}
        form_data: dict[str, Any] = dict(student)

        if request.method == "POST":
            cleaned, errors = _validate_student_form(request.form)
            form_data = {**student, **cleaned}

            if not errors:
                try:
                    updated = database.update_student(
                        student_id=student_id,
                        name=cleaned["name"],
                        email=cleaned["email"],
                        course=cleaned["course"],
                        age=int(cleaned["age"]),
                    )
                    if updated is None:
                        abort(404)
                    flash(
                        f"Updated details for '{updated['name']}'.",
                        "success",
                    )
                    return redirect(url_for("index"))
                except database.DuplicateEmailError as exc:
                    errors["email"] = str(exc)
                    return (
                        render_template(
                            "edit_student.html",
                            student=student,
                            form_data=form_data,
                            errors=errors,
                            course_suggestions=COURSE_SUGGESTIONS,
                        ),
                        409,
                    )
                except Exception as exc:  # noqa: BLE001
                    app.logger.exception(
                        "Failed to update student %s", student_id
                    )
                    flash(f"Could not update student: {exc}", "error")

            return (
                render_template(
                    "edit_student.html",
                    student=student,
                    form_data=form_data,
                    errors=errors,
                    course_suggestions=COURSE_SUGGESTIONS,
                ),
                400,
            )

        return render_template(
            "edit_student.html",
            student=student,
            form_data=form_data,
            errors=errors,
            course_suggestions=COURSE_SUGGESTIONS,
        )

    # --------------------------------------------------
    # DELETE STUDENT ROUTE
    # --------------------------------------------------
    @app.post("/delete/<int:student_id>")
    def delete_student(student_id: int):
        search_query = request.form.get("q", "").strip()

        try:
            deleted = database.delete_student(student_id)
            if deleted:
                flash("Student record deleted.", "success")
            else:
                flash(
                    "Student record was not found or already deleted.",
                    "warning",
                )
        except Exception as exc:  # noqa: BLE001
            app.logger.exception("Failed to delete student %s", student_id)
            flash(f"Could not delete student: {exc}", "error")

        if search_query:
            return redirect(url_for("index", q=search_query))

        return redirect(url_for("index"))

    # --------------------------------------------------
    # HEALTH CHECK ROUTE
    # --------------------------------------------------
    @app.get("/health")
    def health():
        ok, detail = database.check_db_health()
        status_code = 200 if ok else 503

        return (
            jsonify(
                {
                    "status": "healthy" if ok else "unhealthy",
                    "database": detail if ok else "disconnected",
                    **({} if ok else {"detail": detail}),
                }
            ),
            status_code,
        )

    # --------------------------------------------------
    # ERROR HANDLER
    # --------------------------------------------------
    @app.errorhandler(404)
    def not_found(_error):
        flash(
            "The requested student record or page was not found.",
            "warning",
        )
        return redirect(url_for("index"))

    return app


# --------------------------------------------------
# APPLICATION ENTRY POINT
# --------------------------------------------------
if __name__ == "__main__":
    application = create_app()

    port = int(os.getenv("PORT", "5000"))
    debug = os.getenv("FLASK_DEBUG", "true").lower() == "true"

    application.run(
        host="0.0.0.0",
        port=port,
        debug=debug,
    )