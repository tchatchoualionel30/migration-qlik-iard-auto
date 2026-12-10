"""Référentiel SQLite indépendant, depuis les sources avant la transformation cible."""

import sqlite3
from contextlib import closing
from datetime import date
from pathlib import Path

from model import AMOUNT_FIELDS, CAISSES, GARANTIES
from source import HEADERS


SQL = Path(__file__).with_name('reference.sql').read_text(encoding='utf-8')


def reference(data: dict, snapshots: tuple[date, ...]) -> list[dict]:
    with closing(sqlite3.connect(':memory:')) as db:
        db.row_factory = sqlite3.Row
        for table, rows in data.items():
            fields = HEADERS[table]
            column_types = ','.join(f'{name} ' + ('INTEGER' if name == AMOUNT_FIELDS[table] else 'TEXT') for name in fields)
            db.execute(f'CREATE TABLE {table} ({column_types})')
            params = ','.join('?' for _ in fields)
            db.executemany(f'INSERT INTO {table} VALUES ({params})',
                           [tuple(str(row[name]) for name in fields) for row in rows])
        db.execute('CREATE TABLE caisses(caisse TEXT)')
        db.executemany('INSERT INTO caisses VALUES (?)', [(name,) for name in CAISSES])
        db.execute('CREATE TABLE garanties(garantie TEXT)')
        db.executemany('INSERT INTO garanties VALUES (?)', [(name,) for name in GARANTIES])
        return [dict(row) for as_of in snapshots for row in db.execute(SQL, {'arrete': as_of.isoformat()})]
