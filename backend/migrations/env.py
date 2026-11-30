from logging.config import fileConfig

from alembic import context
from sqlalchemy import create_engine, pool

from app.config import get_settings
from app.database import Base, sqlalchemy_url
from app import models  # noqa: F401 - register model metadata

config = context.config
if config.config_file_name and config.get_section(config.config_ini_section).get("loggers"):
    fileConfig(config.config_file_name)

target_metadata = Base.metadata
settings = get_settings()
url = settings.database_url_unpooled or settings.database_url
if url.startswith(("postgres://", "postgresql://", "postgresql+psycopg://")):
    from urllib.parse import urlparse

    if "-pooler" in (urlparse(url).hostname or ""):
        raise RuntimeError("Migrations require DATABASE_URL_UNPOOLED with a direct Neon connection")
url = sqlalchemy_url(url)


def run_migrations_offline() -> None:
    context.configure(url=url, target_metadata=target_metadata, literal_binds=True, compare_type=True)
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    engine = create_engine(url, poolclass=pool.NullPool)
    with engine.connect() as connection:
        context.configure(connection=connection, target_metadata=target_metadata, compare_type=True)
        with context.begin_transaction():
            context.run_migrations()
    engine.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
