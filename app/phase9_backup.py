"""Create and restore-check a Phase 9 backup of the selected development database."""

import json
import os
import socket
import subprocess
import tempfile
from datetime import datetime
from pathlib import Path

from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import make_url

from app.core.config import get_settings


def development_url(expected):
    settings = get_settings()
    url = make_url(settings.database_url.get_secret_value())
    if settings.app_env != 'development' or url.host not in {'localhost', '127.0.0.1', '::1'}:
        raise SystemExit('Phase 9 requires a loopback development database.')
    if not url.database or url.database != expected:
        raise SystemExit('Pass the exact development database name as --database.')
    return url


def snapshot(connection):
    quote = connection.dialect.identifier_preparer.quote
    counts = {
        table: connection.scalar(text(f'SELECT count(*) FROM {quote(table)}'))
        for table in sorted(inspect(connection).get_table_names())
    }
    revision = connection.scalar(text('SELECT version_num FROM alembic_version'))
    return {'revision': revision, 'counts': counts}


def backup_and_verify(database):
    url = development_url(database)
    directory = Path('backups')
    directory.mkdir(exist_ok=True)
    base = directory / f'phase9-{datetime.now():%Y%m%d-%H%M%S-%f}'
    dump = base.with_suffix('.dump').resolve()
    binary = Path(os.environ.get('POSTGRES_BIN', r'C:\Program Files\PostgreSQL\18\bin'))
    suffix = '.exe' if os.name == 'nt' else ''
    pg_env = {k: v for k, v in os.environ.items() if not k.startswith('PG')}

    def run(program, args, env=pg_env):
        with tempfile.TemporaryFile() as log:
            result = subprocess.run([str(binary / (program + suffix)), *map(str, args)],
                                    env=env, stdin=subprocess.DEVNULL, stdout=log,
                                    stderr=subprocess.STDOUT, timeout=120)
        if result.returncode:
            raise RuntimeError(f'{program} exited with {result.returncode}.')

    source = create_engine(url, hide_parameters=True)
    with source.begin() as connection:
        connection.execute(text('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY'))
        exporter = connection.scalar(text('SELECT pg_export_snapshot()'))
        before = snapshot(connection)
        run('pg_dump', ['-Fc', '-f', dump, '-h', url.host, '-p', url.port or 5432,
                        '-U', url.username, '--snapshot', exporter, database],
            dict(pg_env, PGPASSWORD=url.password or ''))
    source.dispose()

    with tempfile.TemporaryDirectory(prefix='stayops-phase9-restore-') as temporary:
        data = Path(temporary) / 'data'
        with socket.socket() as sock:
            sock.bind(('127.0.0.1', 0))
            port = sock.getsockname()[1]
        run('initdb', ['-D', data, '-A', 'trust', '-U', 'phase9_restore', '--encoding=UTF8', '--no-locale'])
        run('pg_ctl', ['-D', data, '-l', Path(temporary) / 'restore.log', '-o', f'-h 127.0.0.1 -p {port}', '-w', 'start'])
        try:
            run('pg_restore', ['-h', '127.0.0.1', '-p', port, '-U', 'phase9_restore', '-d', 'postgres',
                               '--no-owner', '--no-privileges', '--exit-on-error', dump])
            restore = create_engine(f'postgresql+psycopg://phase9_restore@127.0.0.1:{port}/postgres')
            try:
                with restore.connect() as connection:
                    if snapshot(connection) != before:
                        raise RuntimeError('Restored revision or row counts differ from source snapshot.')
            finally:
                restore.dispose()
        finally:
            run('pg_ctl', ['-D', data, '-m', 'fast', '-w', 'stop'])
    report = dict(before, database=database, dump=str(dump), restore_verified=True)
    base.with_suffix('.json').write_text(json.dumps(report, indent=2), encoding='utf-8')
    return report
