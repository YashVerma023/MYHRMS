import os


def init_db():
    """Create/upgrade the schema and seed default accounts.

    This is heavy: it runs schema migrations, drops/recreates triggers, and
    hashes passwords (generate_password_hash is deliberately slow). It must NOT
    run on every web-container boot -- on Cloud Run that executed on every cold
    start and made the first request time out with 503s.

    Run it only when the schema/seed actually needs to change:
      * automatically in local dev via `python run.py`, or
      * in production on demand by setting RUN_DB_INIT=1 (e.g. a one-off
        Cloud Run Job or a deploy step) -- NOT on the request-serving container.
    """
    from db_schema_setup import (
        create_database,
        create_tables,
        create_triggers,
        insert_default_users,
        update_user_passwords,
        insert_manager_credentials,
    )
    create_database()
    create_tables()
    create_triggers()
    insert_default_users()
    update_user_passwords()
    insert_manager_credentials()


# Under gunicorn (production) importing this module must stay cheap so cold
# starts are fast. Only bootstrap the DB when explicitly asked to.
if os.getenv("RUN_DB_INIT", "").strip().lower() in ("1", "true", "yes"):
    init_db()

from app import app

if __name__ == '__main__':
    # Local development: make sure the schema/seed exists, then serve.
    init_db()
    app.run(debug=True, port=8080)
