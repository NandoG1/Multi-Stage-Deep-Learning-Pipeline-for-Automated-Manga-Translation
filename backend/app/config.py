import os
from datetime import timedelta
from dotenv import load_dotenv
from sqlalchemy.engine import URL, make_url

load_dotenv('.env')

if os.path.exists('.env.local'):
    load_dotenv('.env.local', override=True)


def database_uri():
    """DATABASE_URL (hosted Postgres) when set, otherwise the POSTGRES_* variables."""
    url = os.getenv('DATABASE_URL')
    if url:
        return make_url(url).set(drivername="postgresql+psycopg")
    return URL.create(
        drivername="postgresql+psycopg",
        username=os.getenv('POSTGRES_USER'),
        password=os.getenv('POSTGRES_PASSWORD'),
        host=os.getenv('POSTGRES_HOST'),
        port=int(os.getenv('POSTGRES_PORT', '5432')),
        database=os.getenv('POSTGRES_NAME')
    )


class Config:
    SECRET_KEY = os.getenv('SECRET_KEY')
    JWT_SECRET_KEY = os.getenv('JWT_SECRET_KEY')

    HASH_METHOD = os.getenv('HASH_METHOD')
    HASH_SALT_LENGTH = int(os.getenv('HASH_SALT_LENGTH'))

    MAX_CONTENT_LENGTH = 100 * 1024 * 1024

    SQLALCHEMY_DATABASE_URI = database_uri()
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    # Hosted Postgres closes idle connections
    SQLALCHEMY_ENGINE_OPTIONS = {"pool_pre_ping": True}

    JWT_ACCESS_TOKEN_EXPIRES = timedelta(hours=1)
