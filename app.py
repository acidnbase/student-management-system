"""Application tier (Flask) for the 3-Tier Student Management System."""

from __future__ import annotations

import logging
import os
import re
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


def _validate_student_form(form_data: dict[str, Any]) -> tuple[dict[str, Any], dict[str, str]]:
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


def create_app(*, init_database: bool = True) -> Flask:
    """Create and configure the Flask application instance."""
    app = Flask(__name__)
    app.config["SECRET_KEY"] = os.getenv(
        "FLASK_SECRET_KEY",
        "dev-only-secret-key-change-before-production",
    )

    logging.basicConfig(
        level=os.getenv("LOG_LEVEL", "INFO").upper(),
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )

    if init_database and os.getenv("AUTO_INIT_DB", "true").lower() == "true":
        try:
            database.init_db()
            app.logger.info("Database schema verified successfully.")
        except database.DatabaseConfigurationError as exc:
            app.logger.warning("Skipping auto schema init: %s", exc)
        except Exception as exc:  # noqa: BLE001
            app.logger.error("Could not initialize database schema at startup: %s", exc)

    @app.cli.command("init-db")
    def init_db_command() -> None:
        """Initialize database tables and indexes."""
        database.init_db()
        print("Database initialized successfully.")

    @app.get("/")
    def index():
        search_query = request.args.get("q", "").strip()
        db_error: str | None = None
        students: list[dict[str, Any]] = []

        try:
            students = database.get_all_students(search_query=search_query or None)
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

    @app.route("/add", methods=["GET", "POST"])
    def add_student():
        form_data: dict[str, Any] = {"name": "", "email": "", "course": "", "age": ""}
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
                    app.logger.exception("Failed to update student %s", student_id)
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

    @app.post("/delete/<int:student_id>")
    def delete_student(student_id: int):
        search_query = request.form.get("q", "").strip()
        try:
            deleted = database.delete_student(student_id)
            if deleted:
                flash("Student record deleted.", "success")
            else:
                flash("Student record was not found or already deleted.", "warning")
        except Exception as exc:  # noqa: BLE001
            app.logger.exception("Failed to delete student %s", student_id)
            flash(f"Could not delete student: {exc}", "error")

        if search_query:
            return redirect(url_for("index", q=search_query))
        return redirect(url_for("index"))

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

    @app.errorhandler(404)
    def not_found(_error):
        flash("The requested student record or page was not found.", "warning")
        return redirect(url_for("index"))

    return app


app = create_app()


if __name__ == "__main__":
    port = int(os.getenv("PORT", "5000"))
    debug = os.getenv("FLASK_DEBUG", "true").lower() == "true"
    app.run(host="0.0.0.0", port=port, debug=debug)
