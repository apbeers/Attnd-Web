"""Database connection settings by process (docs/web/performance.md → Database connections), read by settings.py.

    role(sys.argv)                 'web' (gunicorn, runserver, tests), 'migrate' or 'command' (any other manage.py)
    pool(role, os.environ)         the psycopg_pool options for Django's pool
    timeouts(role, os.environ)     {statement_timeout, lock_timeout, idle_in_transaction_session_timeout} in ms
    options(role, os.environ)      the same as libpq start-up options ('-c statement_timeout=30000 …')

Sized for Heroku essential-0's 20 connections with one web dyno: the web process takes up to 12 (its request threads
plus the background threads), every manage.py process up to 3. Timeouts are start-up options, so a pooled connection
never carries another process's setting and nothing has to SET them per request.
"""
import os

WEB_COMMANDS = ('test', 'runserver')


def role(argv):
    command = argv[1] if len(argv) > 1 and os.path.basename(argv[0]) == 'manage.py' else ''
    if not command or command in WEB_COMMANDS:
        return 'web'
    return 'migrate' if command == 'migrate' else 'command'


def pool(role_name, env):
    """Opening a connection to essential-0 stalls for seconds at times (measured Dec 28, 2026: p50 ~100 ms, bursts of
    1-7 s, while queries on an open connection stayed ~1 ms), so the web process keeps one open connection per request
    thread (`WEB_THREADS`, `DB_POOL_MIN`): a request never opens one itself, the pool replaces them in the background.
    A manage.py process (the scheduler, a one-off) has no one waiting on it and waits out a stall (30 s) instead of
    failing after the request's 10 s."""
    from psycopg_pool import ConnectionPool
    web = role_name == 'web'
    max_size = int(env.get('DB_POOL_MAX' if web else 'DB_POOL_MAX_COMMAND') or (12 if web else 3))
    min_size = int(env.get('DB_POOL_MIN') or env.get('WEB_THREADS') or 4) if web else 1
    timeout = env.get('DB_POOL_TIMEOUT' if web else 'DB_POOL_TIMEOUT_COMMAND')
    return {
        'min_size': max(1, min(min_size, max_size)),
        'max_size': max_size,
        'timeout': float(timeout or (10 if web else 30)),  # seconds a request / command waits for a free connection
        'max_idle': 1800, 'max_lifetime': 3600,  # extra ones closed after 30 idle minutes, each replaced after an hour
        'check': ConnectionPool.check_connection,  # a connection the server dropped is replaced, not handed out
    }


def _ms(env, name, default):
    value = env.get(name)
    return int(value) if value not in (None, '') else default


def timeouts(role_name, env):
    """Web: a statement 30 s. Commands (jobs, the scheduler, one-offs): 5 min. `migrate` (the release phase): no
    statement limit, but at most 10 s waiting for a lock, so a migration that would queue behind live traffic (and
    block every request behind it) fails the release instead. Idle in a transaction: 60 s everywhere. 0 = none."""
    if role_name == 'migrate':
        statement, lock = 0, _ms(env, 'DB_MIGRATE_LOCK_TIMEOUT_MS', 10_000)
    elif role_name == 'web':
        statement, lock = _ms(env, 'DB_STATEMENT_TIMEOUT_MS', 30_000), 0
    else:
        statement, lock = _ms(env, 'DB_JOB_STATEMENT_TIMEOUT_MS', 300_000), 0
    return {'statement_timeout': statement, 'lock_timeout': lock,
            'idle_in_transaction_session_timeout': _ms(env, 'DB_IDLE_IN_TRANSACTION_TIMEOUT_MS', 60_000)}


def options(role_name, env):
    return ' '.join(f'-c {name}={value}' for name, value in timeouts(role_name, env).items())
