import base64
from datetime import datetime
import enum

from zoneinfo import ZoneInfo
from flask import current_app
from app.core import db
from werkzeug.security import generate_password_hash, check_password_hash

class User(db.Model):
    __tablename__ = 'users'

    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), unique=True, nullable=False)
    email = db.Column(db.String(120), unique=True, nullable=False)
    password_hash = db.Column(db.String(256), nullable=False)

    def set_password(self, password):
        method = current_app.config.get('HASH_METHOD')
        salt_length = current_app.config.get('HASH_SALT_LENGTH')

        self.password_hash = generate_password_hash(password, method=method, salt_length=salt_length)

    def check_password(self, password):
        return check_password_hash(self.password_hash, password)

class MangaStatus(str, enum.Enum):
    READING = "Reading"
    ON_HOLD = "On-Hold"
    DROPPED = "Dropped"
    PLAN_TO_READ = "Plan to Read"
    COMPLETED = "Completed"

class Manga(db.Model):
    __tablename__ = 'mangas'

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)

    title = db.Column(db.String(150), nullable=False)

    pdf_data = db.Column(db.LargeBinary, nullable=False)
    cover_data = db.Column(db.LargeBinary, nullable=True)
    page_count = db.Column(db.Integer, nullable=True)
    file_size_bytes = db.Column(db.Integer, nullable=True)
    last_read_page = db.Column(db.Integer, nullable=False, default=1)
    has_started_reading = db.Column(db.Boolean, nullable=False, default=False)

    status = db.Column(
        db.Enum(MangaStatus, name="manga_status_enum"),
        default=MangaStatus.PLAN_TO_READ,
        nullable=False
    )

    created_date = db.Column(
        db.DateTime(timezone=True),
        default=lambda: datetime.now(ZoneInfo("Asia/Jakarta")),
    )
    last_updated_date = db.Column(
        db.DateTime(timezone=True),
        default=lambda: datetime.now(ZoneInfo("Asia/Jakarta")),
        onupdate=lambda: datetime.now(ZoneInfo("Asia/Jakarta")),
    )

    user = db.relationship('User', backref=db.backref('mangas', lazy=True))

    def to_dict(self, include_cover=False):
        wib_tz = ZoneInfo("Asia/Jakarta")
        created_date = self.created_date.astimezone(wib_tz) if self.created_date else None
        last_updated_date = (
            self.last_updated_date.astimezone(wib_tz)
            if self.last_updated_date
            else None
        )

        data = {
            "id": self.id,
            "user_id": self.user_id,
            "title": self.title,
            "status": self.status.value,
            "page_count": self.page_count,
            "file_size_bytes": self.file_size_bytes or 0,
            "last_read_page": self.last_read_page or 1,
            "has_started_reading": self.has_started_reading
            or (self.last_read_page or 1) > 1,
            "created_date": f"{created_date.isoformat()}" if created_date else None,
            "last_updated_date": (
                f"{last_updated_date.isoformat()}" if last_updated_date else None
            )
        }

        if include_cover and self.cover_data:
            data["cover_image"] = (
                "data:image/jpeg;base64,"
                + base64.b64encode(self.cover_data).decode("ascii")
            )

        return data