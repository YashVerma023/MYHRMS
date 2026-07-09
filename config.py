import os
from dotenv import load_dotenv
from urllib.parse import urlparse

# Load environment variables from .env file
load_dotenv()

# Try Cloud SQL connection via socket first
db_user = os.getenv("DB_USER")
db_pass = os.getenv("DB_PASS")
db_name = os.getenv("DB_NAME")
instance_connection_name = os.getenv("INSTANCE_CONNECTION_NAME")

# Configuration dictionary for the connector
if instance_connection_name and db_user and db_pass and db_name:
    unix_socket_path = f"/cloudsql/{instance_connection_name}"
    DB_CONFIG = {
        'user': db_user,
        'password': db_pass,
        'database': db_name,
        'unix_socket': unix_socket_path
    }
else:
    # Fallback to TCP using DATABASE_URL
    database_url = os.getenv("DATABASE_URL")
    if not database_url:
        raise ValueError("Missing required environment variable: DATABASE_URL")

    url = urlparse(database_url)
    DB_CONFIG = {
        'host': url.hostname,
        'user': url.username,
        'password': url.password,
        'database': url.path.lstrip('/'),
        'port': url.port or 3306
    }

APP_CONFIG = {
    'PORT': int(os.getenv('FLASK_PORT', 8080)),
    'HOST': os.getenv('FLASK_HOST', '0.0.0.0'),
    'DEBUG': os.getenv('FLASK_DEBUG', 'True').lower() == 'true',
    'SECRET_KEY': os.getenv('FLASK_SECRET_KEY', 'your-secure-secret-key-1234567890'),
    'DATABASE_URL': os.getenv('DATABASE_URL')
}

# ---------------------------------------------------------------------------
# Email / SMTP configuration -- SINGLE SOURCE OF TRUTH
# ---------------------------------------------------------------------------
# Read from the environment (.env in dev, injected env vars in prod). The
# fallbacks preserve the previously-hardcoded live values so any deploy that
# has not yet set these env vars keeps sending mail exactly as before -- this
# is what stops the change from breaking the deployed flow.
#
# TODO (security, do in Phase 0 of system_design.md): once EMAIL_* env vars are
# confirmed set in production, DELETE the fallbacks below, then ROTATE the Gmail
# app password (it is exposed in git history) and untrack .env.
EMAIL_CONFIG = {
    'ADDRESS': os.getenv('EMAIL_ADDRESS', 'hradmin@megaserve.tech'),
    'PASSWORD': os.getenv('EMAIL_PASSWORD', 'rtpr bpeg caok tzpe'),
    'HR_RECIPIENTS': [
        addr.strip()
        for addr in os.getenv('HR_EMAIL', 'vivekthebaria@gmail.com,hr@mernplus.com').split(',')
        if addr.strip()
    ],
}
