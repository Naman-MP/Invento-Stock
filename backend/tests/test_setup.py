import os
import sqlite3
import subprocess
import sys
from pathlib import Path


def test_setup_migrates_and_preserves_existing_stock(tmp_path):
    database = tmp_path / "inventory.db"
    env = {**os.environ, "DATABASE_URL": f"sqlite:///{database}", "DATABASE_URL_UNPOOLED": "", "GEMINI_API_KEY": ""}
    backend = Path(__file__).resolve().parents[1]
    def setup():
        return subprocess.run([sys.executable, "-m", "app.setup"], cwd=backend,
                              env=env, capture_output=True, text=True, timeout=20)
    result = setup()
    assert result.returncode == 0, result.stderr
    with sqlite3.connect(database) as connection:
        assert connection.execute("select count(*) from products").fetchone()[0] == 20
        connection.execute("update products set quantity=17 where id='sugar'")
    result = setup()
    assert result.returncode == 0, result.stderr
    with sqlite3.connect(database) as connection:
        assert connection.execute("select quantity from products where id='sugar'").fetchone()[0] == 17
