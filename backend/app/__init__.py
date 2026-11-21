import logging
import os

from flask import Flask, jsonify
from sqlalchemy import inspect, text
from app.config import Config
from app.core import db, jwt
from app.routes.health import health_bp
from app.routes.authentication import authentication_bp
from app.routes.manga import manga_bp


def apply_cpu_affinity():
    """Pin the process to the CPUs in CPU_AFFINITY (e.g. "0-11"), if set.

    On hybrid Intel laptops (P- and E-cores) Windows sometimes runs the Python
    thread on an E-core: local LLM generation, bound by one thread launching
    GPU kernels, then took 2x longer from one page to the next (5.7 vs 12
    tokens/s on an i7-12650H; 0-11 are its P-core threads).
    """
    spec = os.getenv("CPU_AFFINITY", "").strip()
    if not spec:
        return
    try:
        import psutil

        cpus = sorted({cpu for part in spec.split(",") for cpu in (
            range(int(part.split("-")[0]), int(part.split("-")[1]) + 1) if "-" in part else [int(part)])})
        psutil.Process().cpu_affinity(cpus)
    except (ImportError, ValueError, OSError) as error:
        logging.getLogger(__name__).warning("CPU_AFFINITY=%s not applied: %s", spec, error)


def create_app(config_class=Config):
    apply_cpu_affinity()
    app_instance = Flask(__name__)
    app_instance.config.from_object(config_class)

    # Global 413 error handler for uploads exceeding MAX_CONTENT_LENGTH
    @app_instance.errorhandler(413)
    def request_entity_too_large(error):
        return jsonify({
            "error": "File size exceeds the maximum allowed limit of 100 MB."
        }), 413

    # Initialize extensions
    db.init_app(app_instance)
    jwt.init_app(app_instance)

    # Base API prefix
    API_PREFIX = '/kai'

    # Register Blueprints
    app_instance.register_blueprint(health_bp, url_prefix=f'')
    app_instance.register_blueprint(authentication_bp, url_prefix=f'{API_PREFIX}/authentication')
    app_instance.register_blueprint(manga_bp, url_prefix=f'{API_PREFIX}/manga')

    # Create tables automatically
    with app_instance.app_context():
        import app.models
        db.create_all()
        from app.models import Manga

        columns = {column["name"] for column in inspect(db.engine).get_columns("mangas")}
        for old_name, new_name in (
            ("created_at", "created_date"),
            ("updated_at", "last_updated_date"),
        ):
            if old_name in columns and new_name not in columns:
                db.session.execute(text(
                    f"ALTER TABLE mangas RENAME COLUMN {old_name} TO {new_name}"
                ))
                columns.remove(old_name)
                columns.add(new_name)
            elif old_name in columns and new_name in columns:
                db.session.execute(text(
                    f"UPDATE mangas SET {new_name} = {old_name} "
                    f"WHERE {new_name} IS NULL"
                ))
                db.session.execute(text(
                    f"ALTER TABLE mangas DROP COLUMN {old_name}"
                ))
                columns.remove(old_name)

        for name, column in (
            ("cover_data", Manga.cover_data),
            ("page_count", Manga.page_count),
            ("file_size_bytes", Manga.file_size_bytes),
            ("last_read_page", Manga.last_read_page),
            ("has_started_reading", Manga.has_started_reading),
        ):
            if name not in columns:
                column_type = column.type.compile(dialect=db.engine.dialect)
                default = (
                    " DEFAULT 1"
                    if name == "last_read_page"
                    else " DEFAULT FALSE"
                    if name == "has_started_reading"
                    else ""
                )
                db.session.execute(text(
                    f"ALTER TABLE mangas ADD COLUMN {name} {column_type}{default}"
                ))
                columns.add(name)
                if name == "has_started_reading":
                    db.session.execute(text(
                        "UPDATE mangas SET has_started_reading = TRUE "
                        "WHERE last_read_page > 1"
                    ))

        if "created_date" not in columns:
            column_type = Manga.created_date.type.compile(dialect=db.engine.dialect)
            db.session.execute(text(
                f"ALTER TABLE mangas ADD COLUMN created_date {column_type}"
            ))
        if "last_updated_date" not in columns:
            column_type = Manga.last_updated_date.type.compile(dialect=db.engine.dialect)
            db.session.execute(text(
                f"ALTER TABLE mangas ADD COLUMN last_updated_date {column_type}"
            ))
        db.session.commit()

    return app_instance