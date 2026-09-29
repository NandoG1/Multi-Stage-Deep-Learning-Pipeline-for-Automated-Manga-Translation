from flask import Flask
from app.config import Config
from app.core import db, jwt
from app.routes.health import health_bp
from app.routes.authentication import authentication_bp
from app.routes.manga import manga_bp

def create_app(config_class=Config):
    app_instance = Flask(__name__)
    app_instance.config.from_object(config_class)

    # Initialize extensions
    db.init_app(app_instance)
    jwt.init_app(app_instance)

    # Base API prefix
    API_PREFIX = '/wakarita'

    # Register Blueprints
    app_instance.register_blueprint(health_bp, url_prefix=f'')
    app_instance.register_blueprint(authentication_bp, url_prefix=f'{API_PREFIX}/authentication')
    app_instance.register_blueprint(manga_bp, url_prefix=f'{API_PREFIX}/manga')

    # Create tables automatically
    with app_instance.app_context():
        import app.models
        db.create_all()

    return app_instance