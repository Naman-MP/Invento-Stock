"""Initialize the schema without overwriting an existing catalog."""
import sys
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect
from sqlalchemy.exc import SQLAlchemyError
from .config import BACKEND_ROOT, get_settings
from .database import SessionLocal, sqlalchemy_url
from .seed import seed_database


def prepare_database():
    settings = get_settings()
    url = settings.database_url_unpooled or settings.database_url
    args = {} if url.startswith("sqlite") else {"connect_timeout": 8}
    engine = create_engine(sqlalchemy_url(url), connect_args=args)
    try:
        tables = set(inspect(engine).get_table_names())
        if "alembic_version" not in tables and tables & {"products", "stock_movements", "inventory_requests"}:
            raise RuntimeError("Existing inventory tables have no migration history. Schema adoption needs review; no existing data was changed.")
        config = Config(str(BACKEND_ROOT / "alembic.ini"))
        config.set_main_option("script_location", str(BACKEND_ROOT / "migrations"))
        command.upgrade(config, "head")
        with SessionLocal() as session:
            seed_database(session)
        print("Inventory schema ready; existing stock preserved.", flush=True)
    except SQLAlchemyError:
        raise RuntimeError("Cannot prepare inventory database. Check DATABASE_URL, DATABASE_URL_UNPOOLED and network access. Credentials were not logged.") from None
    finally:
        engine.dispose()


if __name__ == "__main__":
    try:
        prepare_database()
    except RuntimeError as error:
        print(str(error), file=sys.stderr)
        sys.exit(1)
