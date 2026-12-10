"""Base Repository — eliminates connection boilerplate across all repos.

Provides query_one(), query_all(), execute(), execute_many() that handle
get_db()/get_cursor()/release_db() and try/finally automatically.

Usage:
    class MyRepo(BaseRepository):
        def get_thing(self, id):
            return self.query_one('SELECT * FROM things WHERE id = %s', (id,))

        def get_all_things(self):
            return self.query_all('SELECT * FROM things ORDER BY name')

        def save_thing(self, name):
            return self.execute(
                'INSERT INTO things (name) VALUES (%s) RETURNING id',
                (name,), returning=True
            )

        def complex_op(self):
            def _work(cursor):
                cursor.execute('UPDATE ...')
                cursor.execute('INSERT ...')
                return cursor.fetchone()
            return self.execute_many(_work)
"""

import logging
import os
import time as _time

# database is imported lazily: database.py runs init_db() at import time, and
# the schema sync it triggers imports packages (e.g. core.notifications) whose
# repositories import this module — a module-level `from database import ...`
# here is therefore a circular import. These wrappers keep the same call-time
# behavior and remain patchable as core.base_repository.get_db etc. in tests.


def get_db():
    """Lazy pass-through to database.get_db (see note above)."""
    from database import get_db as _get_db
    return _get_db()


def get_cursor(conn):
    """Lazy pass-through to database.get_cursor (see note above)."""
    from database import get_cursor as _get_cursor
    return _get_cursor(conn)


def release_db(conn):
    """Lazy pass-through to database.release_db (see note above)."""
    from database import release_db as _release_db
    return _release_db(conn)


def dict_from_row(row):
    """Lazy pass-through to database.dict_from_row (see note above)."""
    from database import dict_from_row as _dict_from_row
    return _dict_from_row(row)


_logger = logging.getLogger('jarvis.db')
_SLOW_MS = int(os.environ.get('SLOW_QUERY_MS', '200'))


def _warn_slow(elapsed_ms: float, sql: str):
    if elapsed_ms > _SLOW_MS:
        _logger.warning(f'Slow query {elapsed_ms:.0f}ms: {sql[:120]}')


class BaseRepository:

    def query_one(self, sql, params=None):
        """Execute a SELECT and return a single row as dict, or None."""
        conn = get_db()
        try:
            cursor = get_cursor(conn)
            t0 = _time.perf_counter()
            cursor.execute(sql, params or ())
            row = cursor.fetchone()
            _warn_slow((_time.perf_counter() - t0) * 1000, sql)
            return dict_from_row(row) if row else None
        finally:
            release_db(conn)

    def query_all(self, sql, params=None):
        """Execute a SELECT and return all rows as list of dicts."""
        conn = get_db()
        try:
            cursor = get_cursor(conn)
            t0 = _time.perf_counter()
            cursor.execute(sql, params or ())
            rows = cursor.fetchall()
            _warn_slow((_time.perf_counter() - t0) * 1000, sql)
            return [dict_from_row(r) for r in rows]
        finally:
            release_db(conn)

    def execute(self, sql, params=None, returning=False):
        """Execute an INSERT/UPDATE/DELETE with auto-commit.

        Args:
            sql: SQL statement
            params: Query parameters
            returning: If True, fetchone() and return dict. If False, return rowcount.

        Returns:
            dict if returning=True, else int (rowcount)
        """
        conn = get_db()
        try:
            cursor = get_cursor(conn)
            t0 = _time.perf_counter()
            cursor.execute(sql, params or ())
            _warn_slow((_time.perf_counter() - t0) * 1000, sql)
            if returning:
                result = cursor.fetchone()
                conn.commit()
                return dict_from_row(result) if result else None
            conn.commit()
            return cursor.rowcount
        except Exception:
            conn.rollback()
            raise
        finally:
            release_db(conn)

    def execute_many(self, callback):
        """Execute multiple statements in a single transaction.

        Args:
            callback: Function that receives (cursor) and returns a result.
                      All statements within callback share one connection/transaction.

        Returns:
            Whatever callback returns
        """
        conn = get_db()
        try:
            # Disable autocommit so commit/rollback actually work
            conn.autocommit = False
            cursor = get_cursor(conn)
            result = callback(cursor)
            conn.commit()
            return result
        except Exception:
            conn.rollback()
            raise
        finally:
            release_db(conn)

    def _execute_on_cursor(self, cursor, sql, params=None, returning=False):
        """Run one statement on an already-open shared cursor (inside an
        execute_many() transaction). Unlike execute(), this neither commits
        nor releases — the execute_many() owner does both once, so several
        repo writes can share one atomic transaction. Mirrors execute()'s
        return contract: a dict (the RETURNING row) when returning=True,
        else the rowcount.
        """
        cursor.execute(sql, params or ())
        if returning:
            row = cursor.fetchone()
            return dict_from_row(row) if row else None
        return cursor.rowcount
