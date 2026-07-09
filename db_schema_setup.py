import mysql.connector
from mysql.connector import errorcode
import logging
from config import DB_CONFIG     #  Database Configuration
from werkzeug.security import generate_password_hash 

def create_database():
    try:
        temp_config = DB_CONFIG.copy()
        temp_config.pop("database")  # Remove the database name to connect to MySQL server

        conn = mysql.connector.connect(**temp_config)
        cursor = conn.cursor()

        cursor.execute("CREATE DATABASE IF NOT EXISTS base")
        
        cursor.close()
        conn.close()
    except mysql.connector.Error as err:
        print(f"Error creating database: {err}")


# -------------------- Column Definitions --------------------
EMP_INFO_COLUMNS = {
    "emp_code": "VARCHAR(20) PRIMARY KEY",
    "emp_name": "VARCHAR(100) NOT NULL",
    "company": "VARCHAR(100)",
    "doj": "DATE",
    "department": "VARCHAR(50)",
    "manager_code": "VARCHAR(20)",
    "assigned_position": "VARCHAR(50)",
    "custom_position": "VARCHAR(100)",
    "mail": "VARCHAR(100)",
    "contact": "VARCHAR(20)",
    "dob": "DATE",
    "profile_pic": "VARCHAR(255)"
}

USER_REQUEST_COLUMNS = {
    "id": "INT AUTO_INCREMENT PRIMARY KEY",
    "emp_code": "VARCHAR(10) NOT NULL",
    "emp_name": "VARCHAR(100) NOT NULL",
    "request_title": "VARCHAR(255) NOT NULL",
    "request_description": "TEXT NOT NULL",
    "manager_action": "VARCHAR(20) DEFAULT 'Pending'",
    "manager_approved_by": "VARCHAR(100) DEFAULT NULL",
    "manager_remark": "TEXT DEFAULT NULL",
    "admin_action": "VARCHAR(20) DEFAULT 'Pending'",
    "admin_approved_by": "VARCHAR(100) DEFAULT NULL",
    "admin_remark": "TEXT DEFAULT NULL",
    "status": "VARCHAR(20) DEFAULT 'Pending'",
    "action_by": "VARCHAR(100) DEFAULT NULL",
    "action_date": "DATETIME DEFAULT NULL",
    "created_at": "TIMESTAMP NULL DEFAULT CURRENT_TIMESTAMP"
}

def get_emp_info_schema_sql():
    cols = [f"{name} {definition}" for name, definition in EMP_INFO_COLUMNS.items()]
    return f"CREATE TABLE IF NOT EXISTS emp_info ({', '.join(cols)}) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;"

def get_user_requests_schema_sql():
    cols = [f"{name} {definition}" for name, definition in USER_REQUEST_COLUMNS.items()]
    return f"CREATE TABLE IF NOT EXISTS user_requests ({', '.join(cols)}) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;"

# -------------------- Table Schemas --------------------
TABLE_SCHEMAS = {
    "emp_info": get_emp_info_schema_sql(),
    "doj": """
        CREATE TABLE IF NOT EXISTS doj (
            emp_code VARCHAR(20) PRIMARY KEY,
            emp_name VARCHAR(100),
            doj DATE,
            c_doj DATE,
            ins_start DATE,
            algo_start DATE,
            current_algo_allocation INT DEFAULT 200000,
            last_algo_paid_date DATE DEFAULT NULL
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
    """,
    "leave_application": """
        CREATE TABLE IF NOT EXISTS leave_application (
            id INT AUTO_INCREMENT PRIMARY KEY,
            emp_code VARCHAR(10) NOT NULL,
            emp_name VARCHAR(100) NOT NULL,
            month_year VARCHAR(7) NOT NULL,
            leave_count DECIMAL(5,1) NOT NULL,
            from_date DATE NOT NULL,
            to_date DATE NOT NULL,
            leave_type VARCHAR(50) NOT NULL,
            day_type VARCHAR(50) NOT NULL,
            reason TEXT,
            manager_action ENUM('Pending', 'Approved', 'Rejected', 'Cancelled') DEFAULT 'Pending',
            admin_action ENUM('Pending', 'Approved', 'Rejected', 'Cancelled') DEFAULT 'Pending',
            status ENUM('Pending', 'Approved', 'Rejected', 'Cancelled') DEFAULT 'Pending',
            manager_approved_by VARCHAR(20) DEFAULT NULL,
            admin_approved_by VARCHAR(20) DEFAULT NULL,
            applied_on TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            is_cancelled INT DEFAULT 0
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
    """,
    "leave_summary": """
        CREATE TABLE IF NOT EXISTS leave_summary (
            id INT AUTO_INCREMENT PRIMARY KEY,
            emp_code VARCHAR(10) NOT NULL,
            emp_name VARCHAR(100) NOT NULL,
            month_year VARCHAR(7) NOT NULL, -- Format: YYYY-MM
            leaves_taken DECIMAL(5,1) NOT NULL,
            leaves_accrued DECIMAL(5,1) NOT NULL,
            opening_balance DECIMAL(5,1) NOT NULL,
            closing_balance DECIMAL(5,1) NOT NULL,
            lwp FLOAT NOT NULL,
            opening_pl DECIMAL(5,1) DEFAULT 0,
            opening_cl DECIMAL(5,1) DEFAULT 0,
            accrued_pl DECIMAL(5,1) DEFAULT 0,
            accrued_cl DECIMAL(5,1) DEFAULT 0,
            closing_pl DECIMAL(5,1) DEFAULT 0,
            closing_cl DECIMAL(5,1) DEFAULT 0,
            manual_override TINYINT(1) DEFAULT 0,
            manual_fields TEXT NULL,
            last_updated TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            UNIQUE (emp_code, month_year)
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
    """,
    "algo": """
        CREATE TABLE IF NOT EXISTS algo (
            emp_code VARCHAR(20),
            emp_name VARCHAR(100),
            company VARCHAR(100),
            year INT,
            month VARCHAR(10),
            amount_allocated FLOAT,
            return_amt FLOAT,
            remark TEXT
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
    """,
    "attendance": """
        CREATE TABLE IF NOT EXISTS attendance (
            id BIGINT NOT NULL AUTO_INCREMENT PRIMARY KEY,
            emp_code VARCHAR(20),
            emp_name VARCHAR(100),
            Date DATE,
            Status VARCHAR(20),
            Month VARCHAR(10),
            Year INT,
            UNIQUE KEY uq_attendance_emp_date (emp_code, Date)
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
    """,
    "b_salary": """
        CREATE TABLE IF NOT EXISTS b_salary (
            emp_code VARCHAR(10) PRIMARY KEY,
            emp_name VARCHAR(100) NOT NULL,
            base_salary FLOAT DEFAULT 25000.0
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
    """,
    "incentive": """
        CREATE TABLE IF NOT EXISTS incentive (
            emp_code VARCHAR(20),
            emp_name VARCHAR(100),
            company VARCHAR(100),
            year INT,
            month VARCHAR(10),
            bonus_average FLOAT,
            bonus_amount FLOAT,
            red_dot DECIMAL(6,2) DEFAULT 0,
            policy TEXT,
            red_dot_deduction FLOAT,
            nism_certificate TEXT,
            nism_amount FLOAT,
            final_amount FLOAT,
            remark TEXT
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
    """,
    "incentive_detailed_log": """
        CREATE TABLE IF NOT EXISTS incentive_detailed_log (
            id INT AUTO_INCREMENT PRIMARY KEY,
            emp_code VARCHAR(20) NOT NULL,
            emp_name VARCHAR(100) NOT NULL,
            year INT NOT NULL,
            month VARCHAR(10) NOT NULL,
            policy TEXT,
            incentive_amount FLOAT DEFAULT 0,
            red_dot_month VARCHAR(100) DEFAULT NULL,
            red_dot_deduction_amount FLOAT DEFAULT 0,
            absent_days FLOAT DEFAULT 0,
            absent_days_gt_1_5 FLOAT DEFAULT 0,
            working_days FLOAT DEFAULT 0,
            incentive_deduction_excess_leave FLOAT DEFAULT 0,
            previous_incentive_carry_forward FLOAT DEFAULT 0,
            final_bonus_amount FLOAT DEFAULT 0,
            remarks TEXT,
            nism_certificate TEXT,
            amount_to_disburse FLOAT DEFAULT 0,
            carry_forward_for_month FLOAT DEFAULT 0,
            UNIQUE KEY uq_incentive_detailed_log_emp_period (emp_code, year, month),
            KEY idx_incentive_detailed_log_period (year, month)
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
    """,
    "incentive_pending": """
        CREATE TABLE IF NOT EXISTS incentive_pending (
            id INT AUTO_INCREMENT PRIMARY KEY,
            emp_code VARCHAR(10),
            amount FLOAT,
            reason VARCHAR(255) DEFAULT 'NISM certificate missing',
            date_added DATE,
            FOREIGN KEY (emp_code) REFERENCES emp_info(emp_code)
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
    """,
    "status": """
        CREATE TABLE IF NOT EXISTS status (
            emp_code VARCHAR(20) PRIMARY KEY,
            emp_name VARCHAR(100),
            doj DATE,
            c_doj DATE,
            l_doj DATE,
            status ENUM('Active','Inactive') DEFAULT 'Active',
            is_deleted INT DEFAULT 0,
            deleted_at DATETIME NULL
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
    """,
    "profile_picture_store": """
        CREATE TABLE IF NOT EXISTS profile_picture_store (
            emp_code VARCHAR(20) PRIMARY KEY,
            filename VARCHAR(255) DEFAULT NULL,
            content_type VARCHAR(100) DEFAULT NULL,
            image_data LONGBLOB NOT NULL,
            updated_at TIMESTAMP NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
    """,

    "salary": """
        CREATE TABLE IF NOT EXISTS salary (
            emp_code VARCHAR(10) NOT NULL,
            emp_name VARCHAR(100) NOT NULL,
            company VARCHAR(100),
            year INT,
            month VARCHAR(20),
            incentive FLOAT,
            ins_desc TEXT,
            algo FLOAT,
            algo_desc TEXT,
            base_salary FLOAT,
            final_salary FLOAT
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
    """,
    "mistake": """
        CREATE TABLE IF NOT EXISTS mistake (
            id INT PRIMARY KEY AUTO_INCREMENT,
            emp_name VARCHAR(20),
            emp_code VARCHAR(10),
            date DATE,
            month VARCHAR(10),
            year INT,
            mistake ENUM('Red Dot', 'Algo') NOT NULL,
            impact DECIMAL(6,2) DEFAULT 0,
            remark TEXT
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
    """,
    "reddot": """
        CREATE TABLE IF NOT EXISTS reddot (
            id INT AUTO_INCREMENT PRIMARY KEY,
            mistake_id INT NOT NULL,                
            emp_code   VARCHAR(50)  NOT NULL,
            emp_name   VARCHAR(150) NOT NULL,
            date       DATE NOT NULL,               
            month      VARCHAR(20)  NOT NULL,       
            year       INT          NOT NULL,       
            red_dot    DECIMAL(6,2) NOT NULL DEFAULT 0,  
            remark     TEXT NULL,                   
            UNIQUE KEY uq_reddot_mistake (mistake_id),
            KEY idx_reddot_emp_period (emp_code, year, month),
            KEY idx_reddot_date (date)
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
    """,


    "user": """
        CREATE TABLE IF NOT EXISTS user (
            emp_code VARCHAR(20) PRIMARY KEY,
            emp_name VARCHAR(100) NOT NULL,
            pmail VARCHAR(100),
            Role VARCHAR(100),
            password VARCHAR(250)
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
    """,

    "manager_credentials": """
        CREATE TABLE IF NOT EXISTS manager_credentials (
            manager_code VARCHAR(20) PRIMARY KEY,
            password VARCHAR(250) NOT NULL
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
    """,

    "odte": """
        CREATE TABLE IF NOT EXISTS odte (
            id INT AUTO_INCREMENT PRIMARY KEY,
            date DATE NOT NULL,
            index_value VARCHAR(50) NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
    """,
    "feedback_mail": """
        CREATE TABLE IF NOT EXISTS feedback_mail (
            id INT AUTO_INCREMENT PRIMARY KEY,
            mail_id VARCHAR(150) NOT NULL,
            role VARCHAR(50) NOT NULL,
            emp_code VARCHAR(50) NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
            UNIQUE KEY uq_feedback_mail (mail_id, role, emp_code)
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
    """,

    "feedback_tracking": """
        CREATE TABLE IF NOT EXISTS feedback_tracking (
            id INT AUTO_INCREMENT PRIMARY KEY,
            employee_code VARCHAR(50) NOT NULL,
            employee_name VARCHAR(150) NOT NULL,
            manager_code VARCHAR(50) DEFAULT NULL,
            feedback_cycle VARCHAR(50) NOT NULL,
            due_date DATE NOT NULL,
            trigger_date DATE NOT NULL,
            status ENUM('Pending','Completed') NOT NULL DEFAULT 'Pending',
            completed_by VARCHAR(50) DEFAULT NULL,
            completed_on DATETIME DEFAULT NULL,
            remarks TEXT DEFAULT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            UNIQUE KEY uq_feedback_tracking (employee_code, feedback_cycle, due_date),
            KEY idx_ft_manager_status (manager_code, status),
            KEY idx_ft_status (status),
            KEY idx_ft_due (due_date)
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
    """,

    "feedback_mail_log": """
        CREATE TABLE IF NOT EXISTS feedback_mail_log (
            id INT AUTO_INCREMENT PRIMARY KEY,
            emp_code VARCHAR(50) NOT NULL,
            cycle_label VARCHAR(50) NOT NULL,
            milestone_date DATE NOT NULL,
            trigger_date DATE NOT NULL,
            sent_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            UNIQUE KEY uq_feedback_log (emp_code, cycle_label, milestone_date),
            KEY idx_feedback_log_trigger (trigger_date)
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
    """,

    "user_requests": get_user_requests_schema_sql()
}

# -------------------- Utility Function --------------------
def check_if_table_exists(cursor, table_name):
    cursor.execute(f"SHOW TABLES LIKE '{table_name}'")
    return cursor.fetchone() is not None


def check_if_column_exists(cursor, table_name, column_name):
    cursor.execute(f"SHOW COLUMNS FROM {table_name} LIKE %s", (column_name,))
    return cursor.fetchone() is not None


def get_existing_columns(cursor, table_name):
    cursor.execute(f"SHOW COLUMNS FROM {table_name}")
    columns = {}
    for row in cursor.fetchall():
        field_name = row.get('Field') if isinstance(row, dict) else row[0]
        columns[str(field_name).lower()] = row
    return columns


def _extract_sql_base_type(text):
    """
    Extract the bare SQL type signature for comparison.

    e.g. 'DECIMAL(5,1) NOT NULL DEFAULT 0'              -> 'decimal(5,1)'
         "ENUM('Pending','Approved') DEFAULT 'Pending'" -> "enum('pending','approved')"
         'varchar(50)'                                  -> 'varchar(50)'
    """
    text = (text or '').strip().lower()
    depth = 0
    for i, ch in enumerate(text):
        if ch == '(':
            depth += 1
        elif ch == ')':
            depth -= 1
        elif ch == ' ' and depth == 0:
            return text[:i]
    return text


def ensure_column(cursor, table_name, column_name, target_definition, add_definition=None):
    """
    Idempotent column synchroniser for production-safe schema migrations.

    Behaviour:
      - Column missing  -> ADD COLUMN using `add_definition` (falls back to `target_definition`).
      - Column present, base type matches target -> no-op.
      - Column present, base type differs        -> MODIFY COLUMN to `target_definition`.

    `add_definition` lets callers add the column in a forgiving form first
    (e.g. NULL with a DEFAULT) so existing rows do not violate NOT NULL constraints.
    Callers can then backfill and re-run with the strict `target_definition`
    to enforce NOT NULL.

    Returns one of: 'added', 'modified', 'unchanged'.
    """
    cursor.execute(f"SHOW COLUMNS FROM {table_name} LIKE %s", (column_name,))
    row = cursor.fetchone()

    if row is None:
        definition_to_use = add_definition or target_definition
        cursor.execute(
            f"ALTER TABLE {table_name} ADD COLUMN {column_name} {definition_to_use}"
        )
        logging.info(
            f"Added column '{column_name}' to '{table_name}' as {definition_to_use}."
        )
        return 'added'

    current_type = str(row[1])
    if _extract_sql_base_type(current_type) == _extract_sql_base_type(target_definition):
        return 'unchanged'

    cursor.execute(
        f"ALTER TABLE {table_name} MODIFY COLUMN {column_name} {target_definition}"
    )
    logging.info(
        f"Modified column '{column_name}' in '{table_name}' to {target_definition}."
    )
    return 'modified'


def safe_execute(cursor, sql, params=None, context=''):
    """
    Run a single ALTER/UPDATE inside its own guard so one failure does not
    cascade through the migration block. Returns True on success.
    """
    try:
        if params is None:
            cursor.execute(sql)
        else:
            cursor.execute(sql, params)
        return True
    except mysql.connector.Error as err:
        logging.error(
            f"Migration step failed [{context or sql[:80]}]: {err}"
        )
        return False


def ensure_table_columns(cursor, table_name, expected_columns, skip_columns=None):
    existing_columns = get_existing_columns(cursor, table_name)
    skip_columns = {col.lower() for col in (skip_columns or [])}

    for column_name, definition in expected_columns.items():
        if column_name.lower() in skip_columns or column_name.lower() in existing_columns:
            continue

        safe_definition = definition
        if table_name == 'user_requests':
            # Production may already contain rows from the older request table.
            # Adding NOT NULL columns without defaults can fail before workflow
            # columns such as admin_action are created.
            safe_user_request_definitions = {
                'emp_code': 'VARCHAR(10) NULL',
                'emp_name': 'VARCHAR(100) NULL',
                'request_title': 'VARCHAR(255) NULL',
                'request_description': 'TEXT NULL',
            }
            safe_definition = safe_user_request_definitions.get(column_name.lower(), definition)

        cursor.execute(f"ALTER TABLE {table_name} ADD COLUMN {column_name} {safe_definition}")

# -------------------- Auto-Migration Helper Functions --------------------
def auto_migrate_emp_info_columns(cursor, conn):
    """
    Synchronizes the database schema for emp_info with the EMP_INFO_COLUMNS dictionary.
    1. Adds missing columns found in code but not in DB.
    2. Drops extra columns found in DB but not in code (except primary key).
    """
    print("Checking for schema sync updates on emp_info...")
    try:
        # Get existing columns from database
        cursor.execute("SHOW COLUMNS FROM emp_info")
        # Format of row: (Field, Type, Null, Key, Default, Extra)
        db_cols = {row[0].lower(): row[0] for row in cursor.fetchall()}
        
        # Get defined columns from dictionary
        code_cols = {k.lower(): (k, v) for k, v in EMP_INFO_COLUMNS.items()}
        
        # ---------------- 0. MANUAL MIGRATION: RENAME position TO assigned_position ----------------
        if 'position' in db_cols and 'assigned_position' not in db_cols:
            print("Migrating column 'position' to 'assigned_position'...")
            cursor.execute("ALTER TABLE emp_info CHANGE COLUMN position assigned_position VARCHAR(50)")
            db_cols['assigned_position'] = 'assigned_position'
            del db_cols['position']
            logging.info("✅ Renamed 'position' to 'assigned_position' in emp_info")
        
        # ---------------- 1. AUTO ADD MISSING COLUMNS ----------------
        for col_lower, (original_name, col_def) in code_cols.items():
            if col_lower not in db_cols:
                # Remove PRIMARY KEY from definition for ALTER statement
                definition_for_alter = col_def.replace("PRIMARY KEY", "").strip()
                
                alter_query = f"ALTER TABLE emp_info ADD COLUMN {original_name} {definition_for_alter}"
                print(f"Adding new column: {original_name} ({definition_for_alter})")
                cursor.execute(alter_query)
                logging.info(f"✅ Auto-added column '{original_name}' to emp_info")
        
        # ---------------- 2. AUTO DROP EXTRA COLUMNS ----------------
        # Strict sync: if it's in DB but not in code dictionary -> DROP IT.
        for col_lower, db_original_name in db_cols.items():
            if col_lower not in code_cols:
                # SAFETY RULE: Never drop the primary key 'emp_code'
                if col_lower == 'emp_code':
                    continue
                    
                print(f"⚠️  Found extra column '{db_original_name}' in DB (not in code). Dropping it...")
                try:
                    cursor.execute(f"ALTER TABLE emp_info DROP COLUMN {db_original_name}")
                    logging.info(f"🔥 Auto-dropped column '{db_original_name}' from emp_info")
                    print(f"🔥 Auto-dropped column '{db_original_name}'")
                except mysql.connector.Error as e:
                    logging.error(f"Failed to drop column '{db_original_name}': {e}")
                    print(f"Failed to drop column '{db_original_name}': {e}")
        
        conn.commit()
        print("Schema sync complete.")

    except mysql.connector.Error as err:
        conn.rollback()
        print(f"Error during schema sync: {err}")
        logging.error(f"Schema sync error: {err}")

# -------------------- Table Creation --------------------
def create_tables():
    try:
        conn = mysql.connector.connect(**DB_CONFIG)
        cursor = conn.cursor()

        for table_name, schema in TABLE_SCHEMAS.items():
            if not check_if_table_exists(cursor, table_name):
                cursor.execute(schema)
                logging.info(f"Table '{table_name}' created successfully.")
                
                # Run auto-migration for newly created emp_info table
                if table_name == 'emp_info':
                    conn.commit()  # Commit table creation first
                    auto_migrate_emp_info_columns(cursor, conn)
            else:
                logging.info(f"Table '{table_name}' already exists.")
                
                # AUTO-MIGRATE emp_info columns
                if table_name == 'emp_info':
                    auto_migrate_emp_info_columns(cursor, conn)
                
                # Ensure `manager_code` column exists in emp_info for existing databases (legacy migration)
                if table_name == 'emp_info':
                    try:
                        if not check_if_column_exists(cursor, 'emp_info', 'manager_code'):
                            cursor.execute("ALTER TABLE emp_info ADD COLUMN manager_code VARCHAR(20);")
                            logging.info("Added 'manager_code' column to 'emp_info'.")
                    except Exception as e:
                        logging.error(f"Failed to ensure manager_code column: {e}")
                
                # Ensure two-level approval columns exist in leave_application
                # Strategy: each step is independently guarded so one failure does not
                # cascade and silently skip the rest. Idempotent on every startup.
                if table_name == 'leave_application':
                    # ---- Step 1: leave_type ENUM -> VARCHAR(50) ----
                    try:
                        cursor.execute("SHOW COLUMNS FROM leave_application LIKE 'leave_type'")
                        col = cursor.fetchone()
                        if col and 'enum' in str(col[1]).lower():
                            cursor.execute(
                                "ALTER TABLE leave_application MODIFY COLUMN leave_type VARCHAR(50) NOT NULL"
                            )
                            logging.info("Migrated 'leave_type' from ENUM to VARCHAR(50).")
                            print("Migrated 'leave_type' from ENUM to VARCHAR(50).")
                    except mysql.connector.Error as e:
                        logging.error(f"leave_application.leave_type migration failed: {e}")

                    # ---- Step 2: leave_count - ADD if missing, backfill, enforce NOT NULL ----
                    # Production legacy databases may not have this column at all.
                    # We add it nullable with a DEFAULT first, backfill from from_date / to_date
                    # / day_type, then tighten to NOT NULL.
                    try:
                        result = ensure_column(
                            cursor,
                            'leave_application',
                            'leave_count',
                            target_definition='DECIMAL(5,1) NOT NULL',
                            add_definition='DECIMAL(5,1) NULL DEFAULT 0',
                        )
                        if result == 'added':
                            safe_execute(
                                cursor,
                                """
                                UPDATE leave_application
                                SET leave_count = CASE
                                    WHEN day_type IN ('First Half', 'Second Half') THEN 0.5
                                    ELSE GREATEST(DATEDIFF(to_date, from_date) + 1, 0)
                                END
                                WHERE leave_count IS NULL OR leave_count = 0
                                """,
                                context='leave_application.leave_count backfill',
                            )
                            safe_execute(
                                cursor,
                                "ALTER TABLE leave_application MODIFY COLUMN leave_count DECIMAL(5,1) NOT NULL",
                                context='leave_application.leave_count enforce NOT NULL',
                            )
                    except mysql.connector.Error as e:
                        logging.error(f"leave_application.leave_count migration failed: {e}")

                    # ---- Step 3: day_type VARCHAR(50) NOT NULL (ADD or MODIFY) ----
                    try:
                        ensure_column(
                            cursor,
                            'leave_application',
                            'day_type',
                            target_definition='VARCHAR(50) NOT NULL',
                            add_definition="VARCHAR(50) NULL DEFAULT 'Full Day'",
                        )
                    except mysql.connector.Error as e:
                        logging.error(f"leave_application.day_type migration failed: {e}")

                    # ---- Step 4: workflow columns (ADD if missing, MODIFY if type drift) ----
                    workflow_columns = [
                        ('manager_action',      "ENUM('Pending', 'Approved', 'Rejected', 'Cancelled') DEFAULT 'Pending'"),
                        ('admin_action',        "ENUM('Pending', 'Approved', 'Rejected', 'Cancelled') DEFAULT 'Pending'"),
                        ('status',              "ENUM('Pending', 'Approved', 'Rejected', 'Cancelled') DEFAULT 'Pending'"),
                        ('manager_approved_by', 'VARCHAR(20) DEFAULT NULL'),
                        ('admin_approved_by',   'VARCHAR(20) DEFAULT NULL'),
                        ('manager_remark',      'TEXT DEFAULT NULL'),
                        ('admin_remark',        'TEXT DEFAULT NULL'),
                        ('is_cancelled',        'INT DEFAULT 0'),
                    ]
                    for col_name, col_def in workflow_columns:
                        try:
                            ensure_column(cursor, 'leave_application', col_name, col_def)
                        except mysql.connector.Error as e:
                            logging.error(f"leave_application.{col_name} migration failed: {e}")

                    # ---- Step 5: migrate legacy approved_by data into new two-level columns ----
                    try:
                        if check_if_column_exists(cursor, 'leave_application', 'approved_by'):
                            cursor.execute(
                                """
                                UPDATE leave_application
                                SET admin_approved_by = approved_by,
                                    admin_action = status
                                WHERE approved_by IS NOT NULL AND status != 'Pending'
                                """
                            )
                            logging.info("Migrated existing 'approved_by' data to new columns.")
                    except mysql.connector.Error as e:
                        logging.error(f"leave_application.approved_by data migration failed: {e}")

                    # ---- Step 6: reconcile statuses corrupted by the old email-link bug ----
                    # The old /leave/email-action endpoint set status='Approved'/'Rejected'
                    # directly WITHOUT recording manager_action/admin_action, leaving rows
                    # that read "Status: Approved | Manager: Pending | Admin: Pending".
                    # Overall status must never be final while both sides are still Pending,
                    # so reset those rows back to Pending. This is idempotent and only
                    # touches the clearly-inconsistent rows (both actions Pending).
                    try:
                        cursor.execute(
                            """
                            UPDATE leave_application
                            SET status = 'Pending'
                            WHERE LOWER(status) IN ('approved', 'rejected')
                              AND (manager_action IS NULL OR manager_action = 'Pending')
                              AND (admin_action IS NULL OR admin_action = 'Pending')
                              AND (is_cancelled IS NULL OR is_cancelled = 0)
                            """
                        )
                        if cursor.rowcount:
                            logging.info(
                                f"Reconciled {cursor.rowcount} leave row(s) with finalized "
                                "status but no recorded approval back to 'Pending'."
                            )
                    except mysql.connector.Error as e:
                        logging.error(f"leave_application status reconciliation failed: {e}")

                    # ---- Step 7: admin holds the final decision ----
                    # Rows where the Admin already approved/rejected must reflect that
                    # in the overall status (admin is authoritative). This repairs rows
                    # left as 'Pending' even though the Admin had acted.
                    try:
                        cursor.execute(
                            """
                            UPDATE leave_application
                            SET status = admin_action
                            WHERE LOWER(status) = 'pending'
                              AND admin_action IN ('Approved', 'Rejected')
                              AND (is_cancelled IS NULL OR is_cancelled = 0)
                            """
                        )
                        if cursor.rowcount:
                            logging.info(
                                f"Finalized {cursor.rowcount} leave row(s) to match the "
                                "Admin's authoritative decision."
                            )
                    except mysql.connector.Error as e:
                        logging.error(f"leave_application admin-final reconciliation failed: {e}")

                # Ensure leave_summary columns are typed correctly and have PL/CL fields.
                # Moved out of the leave_application branch (where it was previously
                # nested and silently skipped whenever the leave_application try
                # block raised an early exception).
                if table_name == 'leave_summary':
                    decimal_cols = ['leaves_taken', 'leaves_accrued', 'opening_balance', 'closing_balance']
                    for col_name in decimal_cols:
                        try:
                            ensure_column(
                                cursor,
                                'leave_summary',
                                col_name,
                                target_definition='DECIMAL(5,1) NOT NULL',
                                add_definition='DECIMAL(5,1) NULL DEFAULT 0',
                            )
                        except mysql.connector.Error as e:
                            logging.error(f"leave_summary.{col_name} migration failed: {e}")

                    pl_cl_cols = ['opening_pl', 'opening_cl', 'accrued_pl', 'accrued_cl', 'closing_pl', 'closing_cl']
                    for col_name in pl_cl_cols:
                        try:
                            ensure_column(cursor, 'leave_summary', col_name, 'DECIMAL(5,1) DEFAULT 0')
                        except mysql.connector.Error as e:
                            logging.error(f"leave_summary.{col_name} migration failed: {e}")

                    for col_name, col_def in (
                        ('manual_override', 'TINYINT(1) DEFAULT 0'),
                        ('manual_fields',   'TEXT NULL'),
                    ):
                        try:
                            ensure_column(cursor, 'leave_summary', col_name, col_def)
                        except mysql.connector.Error as e:
                            logging.error(f"leave_summary.{col_name} migration failed: {e}")

                # Ensure two-level approval columns exist in user_requests
                if table_name == 'user_requests':
                    try:
                        ensure_table_columns(cursor, 'user_requests', USER_REQUEST_COLUMNS, skip_columns={'id'})

                        cursor.execute(
                            "ALTER TABLE user_requests MODIFY COLUMN manager_action "
                            "VARCHAR(20) DEFAULT 'Pending'"
                        )
                        cursor.execute(
                            "ALTER TABLE user_requests MODIFY COLUMN admin_action "
                            "VARCHAR(20) DEFAULT 'Pending'"
                        )
                        cursor.execute(
                            "ALTER TABLE user_requests MODIFY COLUMN status "
                            "VARCHAR(20) DEFAULT 'Pending'"
                        )
                        cursor.execute(
                            "ALTER TABLE user_requests MODIFY COLUMN manager_approved_by "
                            "VARCHAR(100) DEFAULT NULL"
                        )
                        cursor.execute(
                            "ALTER TABLE user_requests MODIFY COLUMN manager_remark TEXT DEFAULT NULL"
                        )
                        cursor.execute(
                            "ALTER TABLE user_requests MODIFY COLUMN admin_approved_by "
                            "VARCHAR(100) DEFAULT NULL"
                        )
                        cursor.execute(
                            "ALTER TABLE user_requests MODIFY COLUMN action_by "
                            "VARCHAR(100) DEFAULT NULL"
                        )
                        cursor.execute(
                            "ALTER TABLE user_requests MODIFY COLUMN action_date DATETIME DEFAULT NULL"
                        )
                        cursor.execute(
                            "ALTER TABLE user_requests MODIFY COLUMN created_at "
                            "TIMESTAMP NULL DEFAULT CURRENT_TIMESTAMP"
                        )

                        # Preserve legacy Accepted rows after the status column
                        # can accept the normalized Approved value.
                        cursor.execute("UPDATE user_requests SET status = 'Approved' WHERE status = 'Accepted'")

                        cursor.execute("""
                            UPDATE user_requests
                            SET request_title = COALESCE(NULLIF(TRIM(request_title), ''), 'Untitled Request'),
                                request_description = COALESCE(request_description, ''),
                                manager_action = CASE
                                    WHEN manager_action = 'Accepted' THEN 'Approved'
                                    WHEN manager_action IN ('Approved', 'Rejected', 'Pending') THEN manager_action
                                    ELSE 'Pending'
                                END,
                                admin_action = CASE
                                    WHEN admin_action = 'Accepted' THEN 'Approved'
                                    WHEN admin_action IN ('Approved', 'Rejected', 'Pending') THEN admin_action
                                    ELSE 'Pending'
                                END,
                                status = CASE
                                    WHEN status = 'Accepted' THEN 'Approved'
                                    WHEN status IN ('Approved', 'Rejected', 'Pending') THEN status
                                    ELSE 'Pending'
                                END,
                                created_at = COALESCE(created_at, action_date, NOW())
                        """)
                            
                    except Exception as e:
                        logging.error(f"Failed to migrate user_requests columns: {e}")

                if table_name == 'incentive_detailed_log':
                    try:
                        if not check_if_column_exists(cursor, 'incentive_detailed_log', 'working_days'):
                            cursor.execute("ALTER TABLE incentive_detailed_log ADD COLUMN working_days FLOAT DEFAULT 0 AFTER absent_days_gt_1_5")
                            logging.info("Added 'working_days' column to 'incentive_detailed_log'.")
                    except Exception as e:
                        logging.error(f"Failed to ensure incentive_detailed_log working_days column: {e}")

                if table_name in ('algo', 'incentive', 'salary'):
                    try:
                        if check_if_column_exists(cursor, table_name, 'company'):
                            cursor.execute(f"ALTER TABLE {table_name} MODIFY COLUMN company VARCHAR(100)")
                            logging.info(f"Widened '{table_name}.company' to VARCHAR(100).")
                    except Exception as e:
                        logging.error(f"Failed to widen {table_name}.company column: {e}")

                # Ensure soft delete columns exist in status table
                if table_name == 'status':
                    try:
                        if not check_if_column_exists(cursor, 'status', 'is_deleted'):
                            cursor.execute("ALTER TABLE status ADD COLUMN is_deleted INT DEFAULT 0;")
                            logging.info("Added 'is_deleted' column to 'status'.")
                        
                        if not check_if_column_exists(cursor, 'status', 'deleted_at'):
                            cursor.execute("ALTER TABLE status ADD COLUMN deleted_at DATETIME NULL;")
                            logging.info("Added 'deleted_at' column to 'status'.")
                    except Exception as e:
                        logging.error(f"Failed to add soft delete columns to status table: {e}")
        conn.commit()

    except mysql.connector.Error as err:
        logging.error(f"create_tables: {str(err)}")
        raise

    finally:
        if 'cursor' in locals():
            cursor.close()
        if 'conn' in locals():
            conn.close()
            
            
# -------------------- Default User Insertion --------------------
def insert_default_users():
    try:
        conn = mysql.connector.connect(**DB_CONFIG)
        cursor = conn.cursor()

        default_users = [
            ("admin", "HR Admin", "admin@gmail.com", "admin", "admin987"),
            # ("VTY00003", "Yash Verma", "yash.verma@megaserve.tech", "user", "user123"),
           
            # ("manager01", "Manager User", "manager01@example.com", "manager", "managerpass")
        ]

        for emp_code, emp_name, pmail, role, password in default_users:
            cursor.execute("SELECT emp_code FROM user WHERE emp_code = %s", (emp_code,))
            if cursor.fetchone() is None:
                hashed_password = generate_password_hash(password)
                hashed_password = generate_password_hash(password)
                cursor.execute(
                    "INSERT INTO user (emp_code, emp_name, pmail, Role, password) VALUES (%s, %s, %s, %s, %s)",
                    (emp_code, emp_name, pmail, role, hashed_password)
                )
                print(f"✅ Created user: {emp_code} ({pmail}) with role: {role}")
            else:
                print(f"⚠️  User already exists: {emp_code}")

        conn.commit()
        print("✅ Default users setup completed.")
    except Exception as e:
        print(f"Error inserting default users: {e}")
    finally:
        if 'cursor' in locals():
            cursor.close()
        if 'conn' in locals():
            conn.close()


# -------------------- Update Existing User Passwords -------------------- 
def update_user_passwords():
    try:
        conn = mysql.connector.connect(**DB_CONFIG)
        cursor = conn.cursor()

        # Password mapping for existing users
        password_updates = {
            "admin": "admin987",
            "VTY00003": "user123", 
            # "manager01": "managerpass"
        }

        for emp_code, plain_password in password_updates.items():
            hashed_password = generate_password_hash(plain_password)
            cursor.execute(
                "UPDATE user SET password = %s WHERE emp_code = %s",
                (hashed_password, emp_code)
            )
            print(f"Updated password for {emp_code}")

        conn.commit()
    except Exception as e:
        print(f"Error updating user passwords: {e}")
    finally:
        if 'cursor' in locals():
            cursor.close()
        if 'conn' in locals():
            conn.close()


# -------------------- Default Manager Credentials Insertion --------------------
def insert_manager_credentials():
    try:
        conn = mysql.connector.connect(**DB_CONFIG)
        cursor = conn.cursor()

        # Manager codes and their passwords (OPS001, DT001, TECH001, BT001)
        manager_data = [
            ("OPS001", "ops123"),
            ("DT001", "dt123"),
            ("TECH001", "tech123"),
            ("BT001", "bt123")
        ]

        for manager_code, password in manager_data:
            cursor.execute("SELECT * FROM manager_credentials WHERE manager_code = %s", (manager_code,))
            if cursor.fetchone() is None:
                hashed_password = generate_password_hash(password)
                cursor.execute(
                    "INSERT INTO manager_credentials (manager_code, password) VALUES (%s, %s)",
                    (manager_code, hashed_password)
                )
                print(f"Inserted manager credential for {manager_code}")

        conn.commit()
    except Exception as e:
        print(f"Error inserting manager credentials: {e}")
    finally:
        if 'cursor' in locals():
            cursor.close()
        if 'conn' in locals():
            conn.close()


TRIGGERS = {
    # drop & create triggers (emp_info + doj auto-sync)
    "drop_trg_emp_info_ai_status": "DROP TRIGGER IF EXISTS trg_emp_info_ai_status;",
    "drop_trg_emp_info_au_status": "DROP TRIGGER IF EXISTS trg_emp_info_au_status;",
    "drop_trg_doj_ai_status":      "DROP TRIGGER IF EXISTS trg_doj_ai_status;",
    "drop_trg_doj_au_status":      "DROP TRIGGER IF EXISTS trg_doj_au_status;",

    "trg_emp_info_ai_status": """
        CREATE TRIGGER trg_emp_info_ai_status
        AFTER INSERT ON emp_info
        FOR EACH ROW
        INSERT INTO status (emp_code, emp_name, doj, status)
        VALUES (NEW.emp_code, NEW.emp_name, NEW.doj, 'Active')
        ON DUPLICATE KEY UPDATE
            emp_name = VALUES(emp_name),
            doj      = VALUES(doj);
    """,

    "trg_emp_info_au_status": """
        CREATE TRIGGER trg_emp_info_au_status
        AFTER UPDATE ON emp_info
        FOR EACH ROW
        INSERT INTO status (emp_code, emp_name, doj, status)
        VALUES (NEW.emp_code, NEW.emp_name, NEW.doj,
                COALESCE((SELECT s.status FROM status s WHERE s.emp_code=NEW.emp_code),'Active'))
        ON DUPLICATE KEY UPDATE
            emp_name = VALUES(emp_name),
            doj      = VALUES(doj);
    """,

    "trg_doj_ai_status": """
        CREATE TRIGGER trg_doj_ai_status
        AFTER INSERT ON doj
        FOR EACH ROW
        INSERT INTO status (emp_code, emp_name, c_doj, l_doj, status)
        VALUES (NEW.emp_code, NEW.emp_name, NEW.c_doj, NEW.c_doj, 'Active')
        ON DUPLICATE KEY UPDATE
            emp_name = VALUES(emp_name),
            c_doj    = VALUES(c_doj),
            l_doj    = VALUES(l_doj);
    """,

    "trg_doj_au_status": """
        CREATE TRIGGER trg_doj_au_status
        AFTER UPDATE ON doj
        FOR EACH ROW
        INSERT INTO status (emp_code, emp_name, c_doj, l_doj, status)
        VALUES (NEW.emp_code, NEW.emp_name, NEW.c_doj, NEW.c_doj,
                COALESCE((SELECT s.status FROM status s WHERE s.emp_code=NEW.emp_code),'Active'))
        ON DUPLICATE KEY UPDATE
            emp_name = VALUES(emp_name),
            c_doj    = VALUES(c_doj),
            l_doj    = VALUES(l_doj);
    """,
}

def create_triggers():
    conn = mysql.connector.connect(**DB_CONFIG)
    cursor = conn.cursor()
    try:
        # First, drop all possible triggers to clear the way
        for name in TRIGGERS.keys():
            if not name.startswith("drop_"):
                cursor.execute(f"DROP TRIGGER IF EXISTS {name}")
        
        # Now create them
        for name, sql in TRIGGERS.items():
            if not name.startswith("drop_"):
                try:
                    cursor.execute(sql)
                except mysql.connector.Error as err:
                    print(f"Error creating trigger {name}: {err}")
        conn.commit()
    finally:
        cursor.close()
        conn.close()
