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
