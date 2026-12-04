#!/usr/bin/env python3
"""Copy Taskify's data between the configured database and an SQLite file.

    python dbtool.py info                      which database is configured
    python dbtool.py export FILE               configured database -> new SQLite file
    python dbtool.py import FILE [--replace]   SQLite file -> configured database

Only Taskify's own tables are read or written. The application itself is not
started, so this also works from cron and while the service is stopped.
"""
import argparse
import os
import sys

from dotenv import load_dotenv

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
load_dotenv(os.path.join(BASE_DIR, '.env'))

from sqlalchemy import column, create_engine, func, inspect, select, table
from sqlalchemy.engine import make_url

from config import Config
from models import PREFIX, TRUNCATABLE, db, fit

BATCH = 500


class CopyError(Exception):
    pass


def configured_url():
    """The configured URL; relative SQLite paths lie in instance/, as in the app."""
    url = make_url(Config.SQLALCHEMY_DATABASE_URI)
    if url.get_backend_name() == 'sqlite' and url.database and not os.path.isabs(url.database):
        url = url.set(database=os.path.join(BASE_DIR, 'instance', url.database))
    return url


def _engine(url):
    return create_engine(url, **({} if str(url).startswith('sqlite') else Config.SQLALCHEMY_ENGINE_OPTIONS))


def _source_prefix(engine):
    names = set(inspect(engine).get_table_names())
    found = [PREFIX]
    if engine.dialect.name == 'sqlite':     # a file may come from a setup with any prefix
        found += [''] + sorted(n[:-len('tickets')] for n in names if n.endswith('tickets'))
    for prefix in found:
        if {prefix + 'tickets', prefix + 'employees'} <= names:
            return prefix, names
    raise CopyError('The source holds no Taskify tables.')


def copy_data(source, target, replace=False):
    """Copy all Taskify rows from the engine source to the engine target, in one
    transaction. Returns {table name without prefix: rows}."""
    prefix, existing = _source_prefix(source)
    tables = db.metadata.sorted_tables
    db.metadata.create_all(target)
    mysql = target.dialect.name in ('mysql', 'mariadb')
    shortened = {_model.__table__.name: keys for _model, keys in TRUNCATABLE.items()}
    counts = {}
    reading = source.connect()
    if source.dialect.name != 'sqlite':
        reading = reading.execution_options(isolation_level='REPEATABLE READ')   # one snapshot
    with reading, target.connect() as writing:
        try:
            with writing.begin():
                if mysql:
                    # SQLite does not enforce references, so old data may contain loose ends
                    writing.exec_driver_sql('SET FOREIGN_KEY_CHECKS=0')
                filled = [t.name for t in tables
                          if writing.execute(select(func.count()).select_from(t)).scalar()]
                if filled and not replace:
                    raise CopyError('The target already holds data (%s). Use --replace to '
                                    'overwrite it.' % ', '.join(filled))
                for t in reversed(tables):
                    writing.execute(t.delete())
                for t in tables:
                    base = t.name[len(PREFIX):]
                    counts[base] = 0
                    if prefix + base not in existing:
                        continue                      # older database without this table
                    have = {c['name'] for c in inspect(source).get_columns(prefix + base)}
                    cols = [c for c in t.columns if c.name in have]
                    old = table(prefix + base, *[column(c.name, c.type) for c in cols])
                    result = reading.execute(select(*old.columns))
                    while rows := result.fetchmany(BATCH):
                        values = [dict(r._mapping) for r in rows]
                        if target.dialect.name != 'sqlite':
                            for row in values:
                                for key in shortened.get(t.name, ()):
                                    if key in row:
                                        row[key] = fit(t.columns[key], row[key])
                        writing.execute(t.insert(), values)
                        counts[base] += len(values)
        finally:
            if mysql:
                writing.exec_driver_sql('SET FOREIGN_KEY_CHECKS=1')
    return counts


def export_file(path):
    if os.path.exists(path):
        raise CopyError(f'{path} already exists.')
    url = configured_url()
    if url.get_backend_name() == 'sqlite' and not os.path.isfile(url.database or ''):
        raise CopyError(f'Database not found: {url.database}')
    partial = path + '.partial'
    if os.path.exists(partial):
        os.remove(partial)
    os.close(os.open(partial, os.O_CREAT | os.O_WRONLY, 0o600))   # holds password hashes
    source, target = _engine(url), _engine(f'sqlite:///{os.path.abspath(partial)}')
    try:
        counts = copy_data(source, target)
        target.dispose()
        os.replace(partial, path)
    finally:
        source.dispose()
        target.dispose()
        if os.path.exists(partial):
            os.remove(partial)
    return counts


def import_file(path, replace=False):
    if not os.path.isfile(path):
        raise CopyError(f'File not found: {path}')
    url = configured_url()
    if url.get_backend_name() == 'postgresql':
        raise CopyError('Import into PostgreSQL is not supported.')
    if url.get_backend_name() == 'sqlite':
        if os.path.abspath(url.database) == os.path.abspath(path):
            raise CopyError('Source and target are the same file.')
        os.makedirs(os.path.dirname(url.database), exist_ok=True)
    source, target = _engine(f'sqlite:///{os.path.abspath(path)}'), _engine(url)
    try:
        return copy_data(source, target, replace)
    finally:
        source.dispose()
        target.dispose()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest='command', required=True)
    commands.add_parser('info')
    commands.add_parser('export').add_argument('file')
    imp = commands.add_parser('import')
    imp.add_argument('file')
    imp.add_argument('--replace', action='store_true')
    args = parser.parse_args(argv)
    url = configured_url()
    if args.command == 'info':
        sqlite = url.get_backend_name() == 'sqlite'
        # First line is read by backup.sh and restore.sh: kind, tab, location
        print('%s\t%s' % (('sqlite', url.database) if sqlite
                          else ('server', url.render_as_string(hide_password=True))))
        print(f'Table prefix: {PREFIX or "(none)"}')
        return 0
    try:
        counts = (export_file(args.file) if args.command == 'export'
                  else import_file(args.file, args.replace))
    except Exception as exc:
        print(f'ERROR {exc}', file=sys.stderr)
        return 1
    for name, rows in counts.items():
        print(f'{name:<18} {rows}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
