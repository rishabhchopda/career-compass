"""Pytest configuration and database isolation setup for CareerCompass.

Ensures all standard pytest runs use a dedicated, isolated test database
(instance/test_careercompass.db) and NEVER modify the real development database
(PostgreSQL / Supabase or instance/careercompass.db).
"""

import os
import sys
from pathlib import Path
import pytest

# Ensure root workspace directory is on sys.path
ROOT_DIR = Path(__file__).resolve().parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

# Mark pytest running immediately before any modules are loaded
os.environ["PYTEST_RUNNING"] = "true"

# Isolate standard pytest runs from the real production/development database
if not os.environ.get("CAREERCOMPASS_TEST_DATABASE_URL"):
    os.environ.pop("DATABASE_URL", None)
    os.environ["DATABASE_BACKEND"] = "sqlite"

TEST_DB_PATH = str(ROOT_DIR / "instance" / "test_careercompass.db")
os.environ["TEST_DB_PATH"] = TEST_DB_PATH


@pytest.fixture(scope="session", autouse=True)
def setup_isolated_test_database():
    """Session-level fixture that prepares and initializes the isolated test database."""
    test_db_file = Path(TEST_DB_PATH)
    test_db_file.parent.mkdir(parents=True, exist_ok=True)

    # Clean start for the test database file
    if test_db_file.exists():
        try:
            test_db_file.unlink()
        except Exception:
            pass

    import database as db

    # Point database module to test database
    db.DATABASE_BACKEND = "sqlite"
    db.DB_PATH = TEST_DB_PATH

    # Initialize all database tables in the isolated test DB
    db.init_db()

    yield

    # Clean up test database file after session completes
    if test_db_file.exists():
        try:
            test_db_file.unlink()
        except Exception:
            pass
