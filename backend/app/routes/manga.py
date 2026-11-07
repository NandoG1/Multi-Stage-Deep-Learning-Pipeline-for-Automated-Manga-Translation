from io import BytesIO
from pathlib import Path
from threading import Lock

from sqlalchemy.orm import defer
import pymupdf
from PIL import Image
from flask import Blueprint, current_app, jsonify, request, send_file
from flask_jwt_extended import jwt_required, get_jwt_identity
from app.core import db
from app.models import Manga, MangaStatus

manga_bp = Blueprint('manga', __name__)

ALLOWED_TRANSLATE_EXTENSIONS = {'png', 'jpg', 'jpeg', 'pdf'}
ALLOWED_UPLOAD_EXTENSIONS = {'png', 'jpg', 'jpeg', 'pdf'}
MAX_PAGE_COUNT = 100
MAX_COVER_EDGE = 400
MAX_READER_EDGE = 1800

# YOLO settings.
YOLO_IMAGE_SIZE = 1024
YOLO_CONFIDENCE = 0.25
YOLO_BATCH_SIZE = 4

# FOR CHECKING
DRAW_DETECTIONS = True
DETECTION_COLORS = {
    "body": (0.2, 0.5, 1.0),
    "face": (0.5, 0.2, 0.3),
    "text": (1.0, 0.1, 0.1),
    "frame": (0.1, 0.7, 0.2),
    "onomatopoeia": (1.0, 0.6, 0.0),
}

_yolo_model = None
_yolo_lock = Lock()

def is_allowed_file(filename, allowed_set):
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in allowed_set


def prepare_manga_file(file_bytes, extension):
    try:
        source = pymupdf.open(stream=file_bytes, filetype=extension)
        if source.is_encrypted:
            source.close()
            raise ValueError("Password-protected PDFs are not supported.")

        if extension == "pdf":
            pdf_bytes = file_bytes
            document = source
        else:
            pdf_bytes = source.convert_to_pdf()
            source.close()
            document = pymupdf.open(stream=pdf_bytes, filetype="pdf")

        if document.page_count < 1:
            document.close()
            raise ValueError("The uploaded file does not contain any pages.")

        page = document.load_page(0)
        edge = max(page.rect.width, page.rect.height)
        scale = min(1, MAX_COVER_EDGE / edge) if edge > 0 else 1
        cover_bytes = page.get_pixmap(
            matrix=pymupdf.Matrix(scale, scale),
            alpha=False,
        ).tobytes("jpeg")
        page_count = document.page_count
        document.close()
        return pdf_bytes, cover_bytes, page_count
    except ValueError:
        raise
    except (pymupdf.FileDataError, RuntimeError) as error:
        raise ValueError(
            "Unable to process this file. Upload a valid PDF, PNG, or JPG."
        ) from error


def add_page_watermark(pdf_bytes):
    logo_path = Path(__file__).resolve().parent.parent / "assets" / "kai-logo.svg"
    logo_document = pymupdf.open(stream=logo_path.read_bytes(), filetype="svg")
    logo_pdf = pymupdf.open(stream=logo_document.convert_to_pdf(), filetype="pdf")
    logo_document.close()
    document = pymupdf.open(stream=pdf_bytes, filetype="pdf")
    try:
        for page in document:
            page_rect = page.rect
            size = min(page_rect.width, page_rect.height) * 0.14
            margin = min(page_rect.width, page_rect.height) * 0.035
            logo_rect = pymupdf.Rect(
                page_rect.x1 - size - margin,
                page_rect.y1 - size - margin,
                page_rect.x1 - margin,
                page_rect.y1 - margin,
            )
            page.show_pdf_page(
                logo_rect,
                logo_pdf,
                0,
                keep_proportion=True,
                overlay=True,
            )
        return document.tobytes(garbage=3, deflate=True)
    finally:
        document.close()
        logo_pdf.close()


def populate_legacy_manga_metadata(manga):
    if manga.cover_data and manga.page_count:
        return False

    try:
        pdf_bytes, cover_bytes, page_count = prepare_manga_file(
            manga.pdf_data,
            "pdf",
        )
    except ValueError as error:
        current_app.logger.warning(
            "Could not generate cover metadata for manga %s: %s",
            manga.id,
            error,
        )
        return False

    manga.pdf_data = pdf_bytes
    manga.cover_data = cover_bytes
    manga.page_count = page_count
    manga.file_size_bytes = len(pdf_bytes)
    return True


def run_yolo(images):
    """Load the model once, then run it. The lock keeps concurrent requests from sharing it at the same time."""
    global _yolo_model
    with _yolo_lock:
        if _yolo_model is None:
            model_path = Path(current_app.config["YOLO_MODEL_PATH"])
            if not model_path.is_file():
                raise FileNotFoundError(f"YOLO model not found at {model_path}")
            from ultralytics import YOLO
            _yolo_model = YOLO(str(model_path))
        return _yolo_model.predict(
            images,
            imgsz=YOLO_IMAGE_SIZE,
            conf=YOLO_CONFIDENCE,
            verbose=False,
        )


def detect_manga_pages(pdf_bytes):
    document = pymupdf.open(stream=pdf_bytes, filetype="pdf")
    try:
        detections = []
        for start in range(0, document.page_count, YOLO_BATCH_SIZE):
            stop = min(start + YOLO_BATCH_SIZE, document.page_count)
            images, scales = [], []
            for page in document.pages(start, stop):
                edge = max(page.rect.width, page.rect.height)
                scale = MAX_READER_EDGE / edge if edge > 0 else 1
                pixmap = page.get_pixmap(matrix=pymupdf.Matrix(scale, scale), alpha=False)
                images.append(Image.frombytes("RGB", (pixmap.width, pixmap.height), pixmap.samples))
                scales.append(scale)

            for result, scale in zip(run_yolo(images), scales):
                boxes = result.boxes
                detections.append([
                    {
                        "label": result.names[int(class_id)],
                        "confidence": round(confidence, 3),
                        "bbox": [round(value / scale, 2) for value in xyxy],
                    }
                    for xyxy, class_id, confidence in zip(
                        boxes.xyxy.tolist(),
                        boxes.cls.tolist(),
                        boxes.conf.tolist(),
                    )
                ])
        return detections
    finally:
        document.close()


def draw_detections(pdf_bytes, detections):
    document = pymupdf.open(stream=pdf_bytes, filetype="pdf")
    try:
        for page, page_boxes in zip(document, detections):
            for box in page_boxes:
                color = DETECTION_COLORS.get(box["label"], (1.0, 0.0, 1.0))
                rect = pymupdf.Rect(box["bbox"])
                page.draw_rect(rect, color=color, width=1.5)
                page.insert_text(
                    (rect.x0 + 2, rect.y0 + 8),
                    f"{box['label']} {box['confidence']:.2f}",
                    fontsize=7,
                    color=color,
                )
        return document.tobytes(garbage=3, deflate=True)
    finally:
        document.close()


@manga_bp.route('/translate', methods=['POST'])
def translate():
    files = request.files.getlist("files") or request.files.getlist("file")
    files = [file for file in files if file.filename]
    if not files:
        return jsonify({"error": "No file uploaded"}), 400

    invalid_files = [
        file.filename for file in files
        if not is_allowed_file(file.filename, ALLOWED_TRANSLATE_EXTENSIONS)
    ]
    if invalid_files:
        allowed_list = ", ".join(sorted(ALLOWED_TRANSLATE_EXTENSIONS))
        return jsonify({"error": f"Invalid file format. Allowed formats: {allowed_list}"}), 400

    extensions = [
        file.filename.rsplit(".", 1)[1].lower()
        for file in files
    ]
    pdf_count = extensions.count("pdf")
    if pdf_count and (pdf_count != 1 or len(files) != 1):
        return jsonify({
            "error": "Upload one PDF or multiple image files, not a combination."
        }), 400

    if not pdf_count and any(
        extension not in {"png", "jpg", "jpeg"} for extension in extensions
    ):
        return jsonify({"error": "Only PNG, JPG, and JPEG images can be combined."}), 400

    if pdf_count:
        try:
            pdf_bytes, _, _ = prepare_manga_file(files[0].read(), "pdf")
        except ValueError as error:
            return jsonify({"error": str(error)}), 400
    else:
        combined_document = pymupdf.open()
        try:
            for file, extension in zip(files, extensions):
                image_pdf, _, _ = prepare_manga_file(file.read(), extension)
                source_document = pymupdf.open(
                    stream=image_pdf,
                    filetype="pdf",
                )
                try:
                    combined_document.insert_pdf(source_document)
                finally:
                    source_document.close()

            if combined_document.page_count < 1:
                return jsonify({
                    "error": "The uploaded images do not contain any pages."
                }), 400
            pdf_bytes = combined_document.tobytes(garbage=3, deflate=True)
        except ValueError as error:
            return jsonify({"error": str(error)}), 400
        except (pymupdf.FileDataError, RuntimeError):
            current_app.logger.exception("Could not compile uploaded manga images.")
            return jsonify({
                "error": "Unable to compile the uploaded manga images."
            }), 400
        finally:
            combined_document.close()

    # YOLO DETECTION
    try:
        detections = detect_manga_pages(pdf_bytes)
    except FileNotFoundError:
        current_app.logger.exception("YOLO model file is missing.")
        return jsonify({"error": "The detection model is not available on the server."}), 500
    current_app.logger.info(
        "YOLO found %s boxes on %s pages.",
        sum(len(page_boxes) for page_boxes in detections),
        len(detections),
    )

    # pake variable "detection"
    """
    detections = [
    [  # halaman 1
        {"label": "frame", "confidence": 0.975, "bbox": [219.22, 239.05, 396.12, 488.93]},
        {"label": "text",  "confidence": 0.84,  "bbox": [281.1, 82.4, 311.5, 151.0]},
        ...
    ],
    [  # halaman 2
        ...
    ],
]

    """

    # TODO: OCR / TAGGER / ...

    if DRAW_DETECTIONS:
        pdf_bytes = draw_detections(pdf_bytes, detections)

    try:
        pdf_bytes = add_page_watermark(pdf_bytes)
    except (pymupdf.FileDataError, RuntimeError):
        current_app.logger.exception("Could not watermark the compiled manga PDF.")
        return jsonify({"error": "Unable to prepare the manga preview."}), 500

    return send_file(
        BytesIO(pdf_bytes),
        mimetype="application/pdf",
        as_attachment=False,
        download_name="manga-preview.pdf",
    )


@manga_bp.route('/upload', methods=['POST'])
@jwt_required()
def upload():
    current_user_id = int(get_jwt_identity())

    files = request.files.getlist("files") or request.files.getlist("file")
    files = [file for file in files if file.filename]
    if not files:
        return jsonify({"error": "No file provided"}), 400

    title = request.form.get('title')
    status_input = request.form.get('status', MangaStatus.PLAN_TO_READ.value)

    if not title or not title.strip():
        return jsonify({"error": "Title is required"}), 400

    invalid_files = [
        file.filename for file in files
        if not is_allowed_file(file.filename, ALLOWED_UPLOAD_EXTENSIONS)
    ]
    if invalid_files:
        allowed_list = ", ".join(sorted(ALLOWED_UPLOAD_EXTENSIONS))
        return jsonify({"error": f"Invalid file format. Allowed formats: {allowed_list}"}), 400

    try:
        status_enum = MangaStatus(status_input)
    except ValueError:
        return jsonify({"error": f"Invalid status. Allowed values: {[e.value for e in MangaStatus]}"}), 400

    combined_document = pymupdf.open()
    try:
        for file in files:
            extension = file.filename.rsplit('.', 1)[1].lower()
            pdf_bytes, _, _ = prepare_manga_file(file.read(), extension)
            source_document = pymupdf.open(stream=pdf_bytes, filetype="pdf")
            combined_document.insert_pdf(source_document)
            source_document.close()

        if combined_document.page_count < 1:
            return jsonify({"error": "The uploaded files do not contain any pages."}), 400

        combined_pdf = combined_document.tobytes(garbage=3, deflate=True)
    except ValueError as error:
        return jsonify({"error": str(error)}), 400
    except (pymupdf.FileDataError, RuntimeError) as error:
        current_app.logger.exception("Could not combine uploaded manga pages.")
        return jsonify({"error": "Unable to combine the uploaded manga files."}), 400
    finally:
        combined_document.close()

    try:
        pdf_bytes, cover_bytes, page_count = prepare_manga_file(combined_pdf, "pdf")
    except ValueError as error:
        return jsonify({"error": str(error)}), 400

    new_manga = Manga(
        user_id=current_user_id,
        title=title.strip(),
        pdf_data=pdf_bytes,
        cover_data=cover_bytes,
        page_count=page_count,
        file_size_bytes=len(pdf_bytes),
        status=status_enum
    )

    db.session.add(new_manga)
    db.session.commit()

    return jsonify({
        "message": "Manga saved to your library successfully.",
        "manga": new_manga.to_dict(include_cover=True)
    }), 201

@manga_bp.route('/list', methods=['GET'])
@jwt_required()
def list_manga():
    current_user_id = int(get_jwt_identity())

    page = request.args.get('page', 1, type=int)
    per_page = request.args.get('per_page', 10, type=int)
    status_filter = request.args.get('status', type=str)
    search = request.args.get('search', type=str)
    sort_by = request.args.get('sort_by', 'created_date', type=str)
    order = request.args.get('order', 'desc', type=str)

    if page < 1 or per_page < 1 or per_page > MAX_PAGE_COUNT:
        return jsonify({"error": f"Page must be positive and per_page must be between 1 and {MAX_PAGE_COUNT}."}), 400

    query = Manga.query.options(defer(Manga.pdf_data)).filter_by(user_id=current_user_id)

    if status_filter:
        try:
            valid_status = MangaStatus(status_filter)
            query = query.filter_by(status=valid_status)
        except ValueError:
            return jsonify({"error": f"Invalid status filter. Allowed values: {[e.value for e in MangaStatus]}"}), 400

    if search:
        query = query.filter(Manga.title.ilike(f"%{search}%"))

    ALLOWED_SORT_FIELDS = {
        'created_date': Manga.created_date,
        'last_updated_date': Manga.last_updated_date,
        'created_at': Manga.created_date,
        'updated_at': Manga.last_updated_date,
        'title': Manga.title,
        'id': Manga.id,
        'page_count': Manga.page_count,
    }

    if sort_by not in ALLOWED_SORT_FIELDS:
        return jsonify({"error": "Invalid sort field."}), 400
    if order.lower() not in {'asc', 'desc'}:
        return jsonify({"error": "Order must be either 'asc' or 'desc'."}), 400

    sort_column = ALLOWED_SORT_FIELDS[sort_by]

    if order.lower() == 'asc':
        query = query.order_by(sort_column.asc(), Manga.id.asc())
    else:
        query = query.order_by(sort_column.desc(), Manga.id.desc())

    pagination = query.paginate(page=page, per_page=per_page, error_out=False)
    metadata_updated = False
    for manga in pagination.items:
        if populate_legacy_manga_metadata(manga):
            metadata_updated = True
    if metadata_updated:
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
    current_user_id = int(get_jwt_identity())
    manga = Manga.query.filter_by(id=manga_id, user_id=current_user_id).first()

    if not manga:
        return jsonify({"error": "Manga not found or unauthorized access"}), 404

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
    current_user_id = int(get_jwt_identity())
    manga = Manga.query.filter_by(id=manga_id, user_id=current_user_id).first()

    if not manga:
        return jsonify({"error": "Manga not found or unauthorized access"}), 404
    if page_number < 1 or (manga.page_count and page_number > manga.page_count):
        return jsonify({"error": "Page number is outside this manga."}), 404

    try:
        document = pymupdf.open(stream=manga.pdf_data, filetype="pdf")
        if page_number > document.page_count:
            document.close()
            return jsonify({"error": "Page number is outside this manga."}), 404
        page = document.load_page(page_number - 1)
        edge = max(page.rect.width, page.rect.height)
        scale = min(2, MAX_READER_EDGE / edge) if edge > 0 else 1
        image_bytes = page.get_pixmap(
            matrix=pymupdf.Matrix(scale, scale),
            alpha=False,
        ).tobytes("jpeg")
        document.close()
    except (pymupdf.FileDataError, RuntimeError) as error:
        current_app.logger.exception("Could not render page %s of manga %s", page_number, manga_id)
        return jsonify({"error": "This manga page could not be rendered."}), 422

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
    current_user_id = int(get_jwt_identity())
    manga = Manga.query.filter_by(id=manga_id, user_id=current_user_id).first()

    if not manga:
        return jsonify({"error": "Manga not found or unauthorized access"}), 404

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
    current_user_id = int(get_jwt_identity())

    manga = Manga.query.filter_by(id=manga_id, user_id=current_user_id).first()

    if not manga:
        return jsonify({"error": "Manga not found or unauthorized access"}), 404

    db.session.delete(manga)
    db.session.commit()

    return jsonify({"message": f"Manga ID {manga_id} deleted successfully."}), 200

@manga_bp.route('/edit/<int:manga_id>', methods=['PUT'])
@jwt_required()
def edit(manga_id):
    current_user_id = int(get_jwt_identity())
    data = request.form.to_dict() if request.mimetype == "multipart/form-data" else (request.get_json(silent=True) or {})

    manga = Manga.query.filter_by(id=manga_id, user_id=current_user_id).first()

    if not manga:
        return jsonify({"error": "Manga not found or unauthorized access"}), 404

    if 'title' in data:
        if not isinstance(data['title'], str) or not data['title'].strip():
            return jsonify({"error": "Title cannot be empty"}), 400
        manga.title = data['title'].strip()

    if 'status' in data:
        try:
            manga.status = MangaStatus(data['status'])
        except ValueError:
            return jsonify({
                "error": f"Invalid status. Allowed values are: {[e.value for e in MangaStatus]}"
            }), 400

    cover_file = request.files.get("cover")
    if cover_file:
        if cover_file.filename == "" or not is_allowed_file(cover_file.filename, {"png", "jpg", "jpeg"}):
            return jsonify({"error": "Choose a PNG or JPG cover image."}), 400
        try:
            _, cover_bytes, _ = prepare_manga_file(
                cover_file.read(),
                cover_file.filename.rsplit(".", 1)[1].lower(),
            )
        except ValueError as error:
            return jsonify({"error": str(error)}), 400
        manga.cover_data = cover_bytes

    db.session.commit()

    return jsonify({
        "message": "Manga metadata updated successfully.",
        "manga": manga.to_dict(include_cover=True)
    }), 200