from flask import Blueprint, render_template, request, redirect, url_for, session, flash
import smtplib
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from random import randint
from werkzeug.security import check_password_hash, generate_password_hash
from config import DB_CONFIG, EMAIL_CONFIG
import mysql.connector

# Blueprint setup
auth_bp = Blueprint('auth', __name__)

ROLE_ALIASES = {
    'admin': 'admin',
    'administrator': 'admin',
    'admin portal': 'admin',
    'super admin': 'admin',
    'superadmin': 'admin',
    'super admin portal': 'admin',
    'manager': 'manager',
    'manager portal': 'manager',
    'mgr': 'manager',
    'datateam': 'manager',
    'data team': 'manager',
    'backteam': 'manager',
    'back team': 'manager',
    'techteam': 'manager',
    'tech team': 'manager',
    'user': 'user',
    'employee': 'user',
    'user portal': 'user',
}


def normalize_role(raw_role):
    value = str(raw_role or '').strip().lower()
    if not value:
        return 'user'

    cleaned = ' '.join(value.replace('_', ' ').replace('-', ' ').split())
    if cleaned in ROLE_ALIASES:
        return ROLE_ALIASES[cleaned]

    # Treat Super Admin as admin for permissions
    if 'super' in cleaned and 'admin' in cleaned:
        return 'admin'

    if 'admin' in cleaned:
        return 'admin'

    if cleaned in {'team'} or cleaned.endswith(' team') or cleaned.endswith('team'):
        if any(token in cleaned for token in ('tech', 'data', 'back')):
            return 'manager'

    if 'manager' in cleaned:
        return 'manager'

    if 'user' in cleaned or 'employee' in cleaned:
        return 'user'

    return cleaned


def canonical_storage_role(raw_role):
    """Return the role string to PERSIST in the `user` table.

    normalize_role() collapses Super Admin to 'admin' (correct for permission
    checks), but the DB must keep 'super_admin' verbatim so that login can flag
    the account as a Super Admin and unlock cross-company access and the company
    dropdown. Every other role stores its normalized value.
    """
    cleaned = ' '.join(str(raw_role or '').replace('_', ' ').replace('-', ' ').split()).lower()
    if 'super' in cleaned and 'admin' in cleaned:
        return 'super_admin'
    return normalize_role(raw_role)


def row_value(row, *names, default=None):
    """Read a DB row key without depending on column-name casing."""
    if not row:
        return default

    for name in names:
        if name in row:
            return row.get(name)

    lowered = {str(key).lower(): value for key, value in row.items()}
    for name in names:
        key = str(name).lower()
        if key in lowered:
            return lowered[key]

    return default

# -------------------- Helper: Send Email --------------------
def send_email(to_email, subject, body):
    smtp_server = "smtp.gmail.com"
    smtp_port = 587
    sender_email = EMAIL_CONFIG['ADDRESS']
    sender_password = EMAIL_CONFIG['PASSWORD']

    # allow str or list
    if isinstance(to_email, str):
        recipients = [to_email]
    else:
        recipients = list(to_email)

    msg = MIMEMultipart()
    msg['Subject'] = subject
    msg['From'] = sender_email
    msg['To'] = ", ".join(recipients)
    msg.attach(MIMEText(body, 'html'))

    try:
        server = smtplib.SMTP(smtp_server, smtp_port)
        server.starttls()
        server.login(sender_email, sender_password)
        server.sendmail(sender_email, recipients, msg.as_string())
        server.quit()
        print(f"✅ Email sent to {recipients}")
        return True
    except Exception as e:
        print(f"❌ Email sending failed: {e}")
        return False

# -------------------- Login --------------------
@auth_bp.route('/login', methods=['POST'])
def login():
    from flask import Blueprint, render_template, request, redirect, url_for, session, flash
    
    email = (request.form.get('email') or request.form.get('username') or '').strip().lower()
    password = (request.form.get('password') or '').strip()

    # Validate required fields
    if not email or not password:
        flash("Email and password are required.", "error")
        return render_template('login.html')

    try:
        # Regular user authentication
        conn = mysql.connector.connect(**DB_CONFIG)
        cursor = conn.cursor(dictionary=True, buffered=True)
        
        # Fetch user by email (case-insensitive)
        cursor.execute("SELECT * FROM user WHERE LOWER(pmail) = %s", (email,))
        user = cursor.fetchone()
        cursor.close()
        conn.close()

        # Check if user exists
        if not user:
            flash("Invalid email or password.", "error")
            return render_template('login.html')
        
        # Verify password (checks both hashed and plain for robustness during transition)
        stored_password = user['password']
        if not check_password_hash(stored_password, password) and stored_password != password:
            flash("Invalid email or password.", "error")
            return render_template('login.html')

        # Successful login - set session
        # Ensure role is cleaned and standardized
        role = normalize_role(row_value(user, 'role', 'Role'))
        
        session['emp_code'] = user['emp_code']
        session['role'] = role
        session['emp_name'] = user['emp_name']
        session['pmail'] = user.get('pmail')
        # Preserve a flag to indicate Super Admin (based on stored DB role string)
        raw_role = str(row_value(user, 'role', 'Role') or '').strip().lower()
        session['is_super_admin'] = ('super' in raw_role and 'admin' in raw_role) or (raw_role == 'super_admin')
        
        # For managers, set manager_code (their own emp_code)
        if role == 'manager':
            session['manager_code'] = user['emp_code']
        elif role == 'admin':
            # Admins usually don't have a manager_code, but we ensure it's None
            session['manager_code'] = None
        session.permanent = bool(request.form.get('remember'))
        
        print(f"[LOGIN_SUCCESS] User: {user['emp_code']}, Role: {role}")
        return redirect(url_for('dashboard'))

    except mysql.connector.Error as db_err:
        print(f"[LOGIN_DB_ERROR] {db_err}")
        flash("Database connection error. Please try again.", "error")
        return render_template('login.html')
    except Exception as err:
        print(f"[LOGIN_ERROR] {err}")
        flash("Login failed. Please try again.", "error")
        return render_template('login.html')

# -------------------- Reset Password --------------------
@auth_bp.route('/reset-password', methods=['GET', 'POST'])
def reset_password():
    if request.method == 'POST':
        email = request.form.get('email')
        otp_input = request.form.get('otp')
        new_password = request.form.get('new_password')

        if 'otp_sent' in session and otp_input and new_password:
            if session.get('otp_code') == otp_input and session.get('otp_email') == session.get('verified_email'):
                conn = mysql.connector.connect(**DB_CONFIG)
                cursor = conn.cursor()
                cursor.execute("UPDATE user SET password = %s WHERE pmail = %s", (new_password, session['verified_email']))
                conn.commit()
                cursor.close()
                conn.close()

                session.pop('otp_code', None)
                session.pop('otp_email', None)
                session.pop('otp_sent', None)
                session.pop('verified_email', None)

                flash("Password reset successful.", "success")
                return redirect(url_for('home'))
            else:
                flash("Invalid OTP or session expired.", "error")
                return redirect(url_for('auth.reset_password'))

        elif email:
            conn = mysql.connector.connect(**DB_CONFIG)
            cursor = conn.cursor()
            cursor.execute("SELECT emp_code FROM user WHERE pmail = %s", (email,))
            result = cursor.fetchone()
            cursor.close()
            conn.close()

            if result:
                otp = str(randint(100000, 999999))
                session['otp_code'] = otp
                session['otp_email'] = email
                session['verified_email'] = email
                session['otp_sent'] = True

                subject = "Your OTP for Password Reset"
                body = f"Dear user,<br><br>Your OTP for password reset is: <strong>{otp}</strong><br><br>Do not share it with anyone."
                send_email(email, subject, body)

                flash("OTP sent to your email.", "success")
            else:
                flash("Email not found in the system.", "error")

    return render_template('reset_password.html')
