import json
from io import BytesIO

import pymupdf
from flask import Blueprint, current_app, jsonify, request, send_file
from flask_jwt_extended import get_jwt_identity, jwt_required
from sqlalchemy.orm import defer

from app.core import db
from app.ml.manga_pdf import combine_manga_files, prepare_manga_file, render_page_jpeg
from app.ml.pipeline import PipelineError, translate_manga
from app.models import Manga, MangaStatus

manga_bp = Blueprint('manga', __name__)

IMAGE_EXTENSIONS = {'png', 'jpg', 'jpeg'}
ALLOWED_EXTENSIONS = IMAGE_EXTENSIONS | {'pdf'}
MAX_ROWS_PER_PAGE = 100
SORT_FIELDS = {
    'created_date': Manga.created_date,
    'last_updated_date': Manga.last_updated_date,
    'created_at': Manga.created_date,
    'updated_at': Manga.last_updated_date,
    'title': Manga.title,
    'id': Manga.id,
    'page_count': Manga.page_count,
}


def _extension(filename):
    return filename.rsplit('.', 1)[1].lower() if '.' in filename else ''


def _uploaded_files():
    files = request.files.getlist("files") or request.files.getlist("file")
    files = [file for file in files if file.filename]
    if not files:
        raise ValueError("No file uploaded")
    if any(_extension(file.filename) not in ALLOWED_EXTENSIONS for file in files):
        raise ValueError(f"Invalid file format. Allowed formats: {', '.join(sorted(ALLOWED_EXTENSIONS))}")
    return files


def _combine(files):
    return combine_manga_files([(file.read(), _extension(file.filename)) for file in files])


def _own_manga(manga_id):
    return Manga.query.filter_by(id=manga_id, user_id=int(get_jwt_identity())).first()


def _manga_not_found():
    return jsonify({"error": "Manga not found or unauthorized access"}), 404


def _fill_missing_metadata(manga):
    """Create the cover and page count of manga saved before those columns existed."""
    if manga.cover_data and manga.page_count:
        return False
    try:
        manga.pdf_data, manga.cover_data, manga.page_count = prepare_manga_file(manga.pdf_data, "pdf")
    except ValueError as error:
        current_app.logger.warning("Could not generate cover metadata for manga %s: %s", manga.id, error)
        return False
    manga.file_size_bytes = len(manga.pdf_data)
    return True


def read_translation_upload():
    """The uploaded pages as one PDF; a ValueError carries the message for the client."""
    files = _uploaded_files()
    if len(files) > 1 and any(_extension(file.filename) == "pdf" for file in files):
        raise ValueError("Upload one PDF or multiple image files, not a combination.")
    if _extension(files[0].filename) == "pdf":
        return prepare_manga_file(files[0].read(), "pdf")[0]
    return _combine(files)


def translated_pdf_response(result):
    response = send_file(
        BytesIO(result.pdf_bytes),
        mimetype="application/pdf",
        as_attachment=False,
        download_name="manga-preview.pdf",
    )
    if result.untranslated_pages:
        response.headers["X-Untranslated-Pages"] = ",".join(map(str, result.untranslated_pages))
    response.headers["X-Stage-Timings"] = json.dumps(result.timings)
    return response


@manga_bp.route('/translate', methods=['POST'])
def translate():
    try:
        pdf_bytes = read_translation_upload()
    except ValueError as error:
        return jsonify({"error": str(error)}), 400

    as_json = request.args.get("format") == "json"
    try:
        result = translate_manga(pdf_bytes, render=not as_json)
    except PipelineError as error:
        return jsonify({"error": str(error)}), error.status

    if not as_json:
        return translated_pdf_response(result)
    response = jsonify({
        "pages": result.pages,
        "llm_pages": result.llm_pages,
        "untranslated_pages": result.untranslated_pages,
        "timings": [{"stage": stage, "seconds": seconds} for stage, seconds in result.timings.items()],
    })
    response.headers["X-Stage-Timings"] = json.dumps(result.timings)
    return response


@manga_bp.route('/upload', methods=['POST'])
@jwt_required()
def upload():
    title = request.form.get('title')
    try:
        files = _uploaded_files()
        if not title or not title.strip():
            raise ValueError("Title is required")
        try:
            status = MangaStatus(request.form.get('status', MangaStatus.PLAN_TO_READ.value))
        except ValueError:
            raise ValueError(f"Invalid status. Allowed values: {[e.value for e in MangaStatus]}") from None
        pdf_bytes, cover_bytes, page_count = prepare_manga_file(_combine(files), "pdf")
    except ValueError as error:
        return jsonify({"error": str(error)}), 400

    manga = Manga(
        user_id=int(get_jwt_identity()),
        title=title.strip(),
        pdf_data=pdf_bytes,
        cover_data=cover_bytes,
        page_count=page_count,
        file_size_bytes=len(pdf_bytes),
        status=status,
    )
    db.session.add(manga)
    db.session.commit()
    return jsonify({
        "message": "Manga saved to your library successfully.",
        "manga": manga.to_dict(include_cover=True)
    }), 201


@manga_bp.route('/list', methods=['GET'])
@jwt_required()
def list_manga():
    page = request.args.get('page', 1, type=int)
    per_page = request.args.get('per_page', 10, type=int)
    status_filter = request.args.get('status', type=str)
    search = request.args.get('search', type=str)
    sort_by = request.args.get('sort_by', 'created_date', type=str)
    order = request.args.get('order', 'desc', type=str).lower()

    if page < 1 or per_page < 1 or per_page > MAX_ROWS_PER_PAGE:
        return jsonify({"error": f"Page must be positive and per_page must be between 1 and {MAX_ROWS_PER_PAGE}."}), 400
    if sort_by not in SORT_FIELDS:
        return jsonify({"error": "Invalid sort field."}), 400
    if order not in {'asc', 'desc'}:
        return jsonify({"error": "Order must be either 'asc' or 'desc'."}), 400

    query = Manga.query.options(defer(Manga.pdf_data)).filter_by(user_id=int(get_jwt_identity()))
    if status_filter:
        try:
            query = query.filter_by(status=MangaStatus(status_filter))
        except ValueError:
            return jsonify({"error": f"Invalid status filter. Allowed values: {[e.value for e in MangaStatus]}"}), 400
    if search:
        query = query.filter(Manga.title.ilike(f"%{search}%"))

    sort_column = SORT_FIELDS[sort_by]
    if order == 'asc':
        query = query.order_by(sort_column.asc(), Manga.id.asc())
    else:
        query = query.order_by(sort_column.desc(), Manga.id.desc())

    pagination = query.paginate(page=page, per_page=per_page, error_out=False)
    if any([_fill_missing_metadata(manga) for manga in pagination.items]):
        db.session.commit()

    return jsonify({
        "mangas": [manga.to_dict(include_cover=True) for manga in pagination.items],
        "pagination": {
            "total_items": pagination.total,
            "total_pages": pagination.pages,
            "current_page": pagination.page,
            "per_page": pagination.per_page,
            "has_next": pagination.has_next,
            "has_prev": pagination.has_prev
        }
    }), 200


@manga_bp.route('/get/<int:manga_id>', methods=['GET'])
@jwt_required()
def get_manga_file(manga_id):
    manga = _own_manga(manga_id)
    if not manga:
        return _manga_not_found()

    response = send_file(
        BytesIO(manga.pdf_data),
        mimetype="application/pdf",
        as_attachment=False,
        download_name=f"{manga.title}.pdf",
    )
    response.headers["Cache-Control"] = "private, no-store"
    return response


@manga_bp.route('/page/<int:manga_id>/<int:page_number>', methods=['GET'])
@jwt_required()
def get_manga_page(manga_id, page_number):
    manga = _own_manga(manga_id)
    if not manga:
        return _manga_not_found()

    try:
        in_range = page_number >= 1 and not (manga.page_count and page_number > manga.page_count)
        image_bytes = render_page_jpeg(manga.pdf_data, page_number) if in_range else None
    except (pymupdf.FileDataError, RuntimeError):
        current_app.logger.exception("Could not render page %s of manga %s", page_number, manga_id)
        return jsonify({"error": "This manga page could not be rendered."}), 422
    if image_bytes is None:
        return jsonify({"error": "Page number is outside this manga."}), 404

    response = send_file(
        BytesIO(image_bytes),
        mimetype="image/jpeg",
        download_name=f"manga-{manga_id}-page-{page_number}.jpg",
    )
    response.headers["Cache-Control"] = "private, no-store"
    response.headers["X-Page-Number"] = str(page_number)
    return response


@manga_bp.route('/progress/<int:manga_id>', methods=['PUT'])
@jwt_required()
def update_read_progress(manga_id):
    manga = _own_manga(manga_id)
    if not manga:
        return _manga_not_found()

    data = request.get_json(silent=True)
    page_number = data.get("last_read_page") if isinstance(data, dict) else None
    if (
        not isinstance(page_number, int)
        or isinstance(page_number, bool)
        or page_number < 1
        or (manga.page_count and page_number > manga.page_count)
    ):
        return jsonify({"error": "last_read_page must be a valid page in this manga."}), 400

    manga.last_read_page = page_number
    manga.has_started_reading = True
    db.session.commit()
    return jsonify({
        "message": "Reading progress updated.",
        "last_read_page": manga.last_read_page,
        "has_started_reading": manga.has_started_reading,
    }), 200


@manga_bp.route('/delete/<int:manga_id>', methods=['DELETE'])
@jwt_required()
def delete(manga_id):
    manga = _own_manga(manga_id)
    if not manga:
        return _manga_not_found()

    db.session.delete(manga)
    db.session.commit()
    return jsonify({"message": f"Manga ID {manga_id} deleted successfully."}), 200


@manga_bp.route('/edit/<int:manga_id>', methods=['PUT'])
@jwt_required()
def edit(manga_id):
    data = request.form.to_dict() if request.mimetype == "multipart/form-data" else (request.get_json(silent=True) or {})
    manga = _own_manga(manga_id)
    if not manga:
        return _manga_not_found()

    if 'title' in data:
        if not isinstance(data['title'], str) or not data['title'].strip():
            return jsonify({"error": "Title cannot be empty"}), 400
        manga.title = data['title'].strip()

    if 'status' in data:
        try:
            manga.status = MangaStatus(data['status'])
        except ValueError:
            return jsonify({"error": f"Invalid status. Allowed values are: {[e.value for e in MangaStatus]}"}), 400

    cover_file = request.files.get("cover")
    if cover_file:
        extension = _extension(cover_file.filename)
        if extension not in IMAGE_EXTENSIONS:
            return jsonify({"error": "Choose a PNG or JPG cover image."}), 400
        try:
            _, manga.cover_data, _ = prepare_manga_file(cover_file.read(), extension)
        except ValueError as error:
            return jsonify({"error": str(error)}), 400

    db.session.commit()
    return jsonify({
        "message": "Manga metadata updated successfully.",
        "manga": manga.to_dict(include_cover=True)
    }), 200
