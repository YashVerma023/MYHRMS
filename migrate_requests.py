from db_schema_setup import create_tables
import logging

logging.basicConfig(level=logging.INFO)

if __name__ == "__main__":
    print("Starting schema migration...")
    try:
        create_tables()
        print("Schema migration completed successfully.")
    except Exception as e:
        print(f"Schema migration failed: {e}")
