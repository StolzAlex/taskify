import os
import re

from sqlalchemy.engine import URL

_DB_DRIVERS = {'mariadb': 'mysql+pymysql', 'mysql': 'mysql+pymysql', 'postgresql': 'postgresql'}


def database_url(env):
    """Taskify's database: DATABASE_URL, else the TASKIFY_DB_* settings, else local SQLite."""
    url = env.get('DATABASE_URL', '').strip()
    if url:
        return url          # explicit, so it also wins over TASKIFY_DB_* from .env
    kind = env.get('TASKIFY_DB_TYPE', '').strip().lower()
    host = env.get('TASKIFY_DB_HOST', '').strip()
    name = env.get('TASKIFY_DB_NAME', '').strip()
    if kind == 'sqlite' or not (kind or host):
        # Its own setting, so that TASKIFY_DB_TYPE alone switches back and forth
        return f'sqlite:///{env.get("TASKIFY_SQLITE_PATH", "").strip() or "taskify.db"}'
    kind = kind or 'mariadb'
    if kind not in _DB_DRIVERS:
        raise RuntimeError(f'TASKIFY_DB_TYPE "{kind}" is unknown; use sqlite, mariadb, mysql or postgresql')
    user = env.get('TASKIFY_DB_USER', '').strip()
    if not (host and name and user):
        raise RuntimeError('TASKIFY_DB_HOST, TASKIFY_DB_NAME and TASKIFY_DB_USER are all required')
    port = env.get('TASKIFY_DB_PORT', '').strip()
    return URL.create(
        _DB_DRIVERS[kind], username=user, password=env.get('TASKIFY_DB_PASS') or None,
        host=host, port=int(port) if port else None, database=name,
        query={'charset': 'utf8mb4'} if kind != 'postgresql' else {},
    ).render_as_string(hide_password=False)


def table_prefix(env, url):
    if url.startswith('sqlite'):
        return ''       # a file of Taskify's own; switching to it finds the existing tables
    prefix = env.get('TASKIFY_TABLE_PREFIX', '').strip()
    if prefix and not re.fullmatch(r'[a-z][a-z0-9_]{0,19}', prefix):
        raise RuntimeError('TASKIFY_TABLE_PREFIX: at most 20 lower-case letters, digits and "_", '
                           'starting with a letter')
    if prefix and prefix == env.get('MANTIS_TABLE_PREFIX', 'mantis_').strip():
        raise RuntimeError('TASKIFY_TABLE_PREFIX must differ from MANTIS_TABLE_PREFIX')
    return prefix


def engine_options(url):
    if url.startswith('sqlite'):
        return {}
    # Database servers drop idle connections: check before use and renew regularly
    options = {'pool_pre_ping': True, 'pool_recycle': 1800}
    if url.startswith(('mysql', 'mariadb')):
        options['isolation_level'] = 'READ COMMITTED'
    return options


def _setting(new, old, default):
    """A setting under its present name; the name used before Taskify spoke of
    contacts still works, so an existing .env needs no change."""
    return os.environ.get(new, os.environ.get(old, default))


class Config:
    SECRET_KEY = os.environ.get('SECRET_KEY', 'dev-secret-change-in-production')
    SQLALCHEMY_DATABASE_URI = database_url(os.environ)
    SQLALCHEMY_ENGINE_OPTIONS = engine_options(SQLALCHEMY_DATABASE_URI)
    TABLE_PREFIX = table_prefix(os.environ, SQLALCHEMY_DATABASE_URI)
    SQLALCHEMY_TRACK_MODIFICATIONS = False

    MAIL_SERVER = os.environ.get('MAIL_SERVER', 'localhost')
    MAIL_PORT = int(os.environ.get('MAIL_PORT', 1025))
    MAIL_USE_TLS = os.environ.get('MAIL_USE_TLS', 'false').lower() == 'true'
    MAIL_USE_SSL = os.environ.get('MAIL_USE_SSL', 'false').lower() == 'true'
    MAIL_USERNAME = os.environ.get('MAIL_USERNAME')
    MAIL_PASSWORD = os.environ.get('MAIL_PASSWORD')
    MAIL_DEFAULT_SENDER = os.environ.get('MAIL_DEFAULT_SENDER', 'noreply@taskify.local')
    # Display name of the sender; empty: name from "Name <address>", else APP_NAME
    MAIL_SENDER_NAME = os.environ.get('MAIL_SENDER_NAME', '')
    MAIL_SUPPRESS_SEND = os.environ.get('MAIL_SUPPRESS_SEND', 'false').lower() == 'true'

    BABEL_DEFAULT_LOCALE = os.environ.get('BABEL_DEFAULT_LOCALE', 'en')
    BABEL_SUPPORTED_LOCALES = ['en', 'de']

    UPLOAD_FOLDER = os.path.join(os.path.dirname(__file__), 'uploads')
    MAX_CONTENT_LENGTH = 16 * 1024 * 1024  # 16 MB

    # Session cookies are not sent with cross-site POSTs (basic CSRF protection)
    SESSION_COOKIE_SAMESITE  = 'Lax'
    REMEMBER_COOKIE_SAMESITE = 'Lax'
    # Cookies only over HTTPS; set SESSION_COOKIE_SECURE=false for plain-HTTP local use
    SESSION_COOKIE_SECURE  = os.environ.get('SESSION_COOKIE_SECURE', 'true').lower() == 'true'
    REMEMBER_COOKIE_SECURE = SESSION_COOKIE_SECURE

    # Optional: when set, the first-admin setup page needs ?token=<this value>
    SETUP_TOKEN = os.environ.get('SETUP_TOKEN', '').strip()

    # Link to the privacy policy (https://...), shown in the footer and under the submit form; empty: no link
    PRIVACY_URL = os.environ.get('PRIVACY_URL', '').strip()

    # Public address, used for links in mails sent outside a web request
    APP_BASE_URL = os.environ.get('APP_BASE_URL', '')

    # Further addresses that lead into the support mailbox (aliases), comma separated
    MAIL_OWN_ADDRESSES = os.environ.get('MAIL_OWN_ADDRESSES', '')
    # Told about every ticket created with the web form (comma separated); may be
    # the support mailbox itself. Empty: nobody besides the responsible employees
    NEW_TICKET_NOTIFY = os.environ.get('NEW_TICKET_NOTIFY', '')
    # Anonymous ticket submissions per IP address (counted per Gunicorn worker)
    SUBMIT_RATE_LIMIT = os.environ.get('SUBMIT_RATE_LIMIT', '5 per minute;20 per hour')
    # Put a copy of employees' answers into "Sent Items" of the mailbox (Microsoft Graph)
    MAIL_SENT_COPY = os.environ.get('MAIL_SENT_COPY', 'true').lower() == 'true'
    # false: no confirmations and status mails to contacts; answers that employees
    # write for them and password mails are still sent
    CONTACT_AUTO_MAILS = _setting('CONTACT_AUTO_MAILS', 'CUSTOMER_AUTO_MAILS', 'true').strip().lower() != 'false'
    # Beyond this many tickets per sender and hour, no more confirmations are sent
    CONFIRMATION_LIMIT_PER_HOUR = int(os.environ.get('CONFIRMATION_LIMIT_PER_HOUR', 5))

    PUBLIC_TICKETS = os.environ.get('PUBLIC_TICKETS', 'true').lower() == 'true'
    APP_NAME = os.environ.get('APP_NAME', 'Taskify')

    GITHUB_CLIENT_ID = os.environ.get('GITHUB_CLIENT_ID', '')
    GITHUB_CLIENT_SECRET = os.environ.get('GITHUB_CLIENT_SECRET', '')
    GITHUB_ORG = os.environ.get('GITHUB_ORG', '')
    GITHUB_TOKEN = os.environ.get('GITHUB_TOKEN', '')

    # ── Inbound e-mail (IMAP polling) ────────────────────────────────────────
    IMAP_HOST          = os.environ.get('IMAP_HOST', '')
    IMAP_PORT          = int(os.environ.get('IMAP_PORT', 993))
    IMAP_USER          = os.environ.get('IMAP_USER', '')
    IMAP_PASSWORD      = os.environ.get('IMAP_PASSWORD', '')
    IMAP_USE_SSL       = os.environ.get('IMAP_USE_SSL', 'true').lower() == 'true'
    IMAP_POLL_INTERVAL = int(os.environ.get('IMAP_POLL_INTERVAL', 60))

    # ── Inbound e-mail via Microsoft Graph API (Microsoft 365) ───────────────
    AZURE_TENANT_ID     = os.environ.get('AZURE_TENANT_ID', '')
    AZURE_CLIENT_ID     = os.environ.get('AZURE_CLIENT_ID', '')
    AZURE_CLIENT_SECRET = os.environ.get('AZURE_CLIENT_SECRET', '')
    GRAPH_MAILBOX       = os.environ.get('GRAPH_MAILBOX', '')   # e.g. support@example.com
    GRAPH_POLL_INTERVAL = int(os.environ.get('GRAPH_POLL_INTERVAL', 60))

    # Also fetch mails already read in the mailbox, from this date on (YYYY-MM-DD)
    GRAPH_SYNC_SINCE         = os.environ.get('GRAPH_SYNC_SINCE', '').strip()
    # ... but each poll looks back no further than this many days
    GRAPH_SYNC_LOOKBACK_DAYS = int(os.environ.get('GRAPH_SYNC_LOOKBACK_DAYS', 7))
    # Only mails from active contact accounts open new tickets
    INBOUND_CONTACTS_ONLY   = _setting('INBOUND_CONTACTS_ONLY', 'INBOUND_CUSTOMERS_ONLY', 'false').lower() == 'true'

    # ── MantisBT synchronisation ─────────────────────────────────────────────
    MANTIS_DB_HOST   = os.environ.get('MANTIS_DB_HOST', '')
    MANTIS_DB_PORT   = int(os.environ.get('MANTIS_DB_PORT', 3306))
    MANTIS_DB_NAME   = os.environ.get('MANTIS_DB_NAME', 'bugtracker')
    MANTIS_DB_USER   = os.environ.get('MANTIS_DB_USER', '')
    MANTIS_DB_PASS   = os.environ.get('MANTIS_DB_PASS', '')
    MANTIS_TABLE_PREFIX = os.environ.get('MANTIS_TABLE_PREFIX', 'mantis_')
    MANTIS_UPLOAD_PATH  = os.environ.get('MANTIS_UPLOAD_PATH', '')

    # ── AI features ───────────────────────────────────────────────────────────
    AI_ENABLED      = os.environ.get('AI_ENABLED', 'false').lower() == 'true'
    AI_PROVIDER     = os.environ.get('AI_PROVIDER', 'ollama').strip().lower()  # ollama | bedrock
    # AWS Bedrock; credentials come from the usual AWS chain (IAM role, env, API key)
    BEDROCK_REGION      = os.environ.get('BEDROCK_REGION') or os.environ.get('AWS_REGION', '')
    BEDROCK_MODEL_ID    = os.environ.get('BEDROCK_MODEL_ID', '')
    # Upper limit for reasoning plus answer: Claude 5.x thinks before it answers
    BEDROCK_MAX_TOKENS  = int(os.environ.get('BEDROCK_MAX_TOKENS', 16000))
    BEDROCK_EFFORT      = os.environ.get('BEDROCK_EFFORT', '')  # Claude: low…max; empty: model default
    BEDROCK_TEMPERATURE = os.environ.get('BEDROCK_TEMPERATURE', '')  # empty: model default
    # Embedded images go along with reply suggestions and briefings (Bedrock only)
    AI_IMAGES           = os.environ.get('AI_IMAGES', 'true').lower() == 'true'

    # Local models via Ollama
    AI_BASE_URL     = os.environ.get('AI_BASE_URL', 'http://localhost:11434')
    AI_MODEL        = os.environ.get('AI_MODEL', 'gemma3:270m')
    AI_TIMEOUT      = int(os.environ.get('AI_TIMEOUT', 300))
    AI_TEMPERATURE  = float(os.environ.get('AI_TEMPERATURE', 0.2))
