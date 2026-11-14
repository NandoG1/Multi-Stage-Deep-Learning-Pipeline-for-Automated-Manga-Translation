import os
from datetime import timedelta
from pathlib import Path
from dotenv import load_dotenv
from sqlalchemy.engine import URL

# 1. Load default .env file
load_dotenv('.env')

# 2. Override with .env.local if present
if os.path.exists('.env.local'):
    load_dotenv('.env.local', override=True)


class Config:
    # App Secret
    SECRET_KEY = os.getenv('SECRET_KEY')

    # JWT Secret
    JWT_SECRET_KEY = os.getenv('JWT_SECRET_KEY')

    HASH_METHOD = os.getenv('HASH_METHOD')
    HASH_SALT_LENGTH = int(os.getenv('HASH_SALT_LENGTH'))

    # Max upload limit: 100 MB
    MAX_CONTENT_LENGTH = 100 * 1024 * 1024

    # Database Construction
    SQLALCHEMY_DATABASE_URI = URL.create(
        drivername="postgresql+psycopg",
        username=os.getenv('POSTGRES_USER'),
        password=os.getenv('POSTGRES_PASSWORD'),
        host=os.getenv('POSTGRES_HOST'),
        port=int(os.getenv('POSTGRES_PORT')),
        database=os.getenv('POSTGRES_NAME')
    )
    SQLALCHEMY_TRACK_MODIFICATIONS = False

    YOLO_MODEL_PATH = os.getenv(
        'YOLO_MODEL_PATH',
        str(Path(__file__).resolve().parent.parent / 'models' / 'best.pt'),
    )
    GATV2_MODEL_PATH = os.getenv(
        'GATV2_MODEL_PATH',
        str(
            Path(__file__).resolve().parent.parent
            / 'models'
            / 'manga_gatv2_speaker_attributor.pt'
        ),
    )

    # JWT Settings
    JWT_ACCESS_TOKEN_EXPIRES = timedelta(hours=1)