from contextlib import contextmanager

from app.core.database import engine


@contextmanager
def community_connection():
    """Use the platform database pool for bounded, read-only analysis queries."""
    connection = engine.raw_connection()
    try:
        with connection.cursor() as cursor:
            cursor.execute("SET TRANSACTION READ ONLY")
            cursor.execute("SET LOCAL statement_timeout = '15s'")
        yield connection
    finally:
        try:
            connection.rollback()
        finally:
            connection.close()
