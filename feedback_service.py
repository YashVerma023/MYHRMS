"""
feedback_service.py
===================
Business logic for the feedback-tracking workflow that sits on top of the
DOJ-based feedback scheduler (see feedback_scheduler.py).

Responsibilities
----------------
    * Insert a Pending tracking record when a feedback mail is generated
      (duplicate-safe via the UNIQUE key on employee_code+cycle+due_date).
    * Query pending / completed feedback for the manager and admin dashboards
      and the REST APIs.
    * Complete a feedback (dashboard button or signed email-link), with
      duplicate-submission and role-based-access protection.
    * Maintain the audit trail (completed_by / completed_on live on the
      tracking row itself, which is never deleted -- status just flips).
    * Produce reports and the consolidated daily reminder email bodies.

Stays free of Flask request context so it can be used by routes, the scheduler,
the CLI and tests alike. Tokens are signed with the app SECRET_KEY directly
(itsdangerous) so completion links can be built without an app context.
"""

import os
import logging
from datetime import datetime

import mysql.connector
from itsdangerous import URLSafeTimedSerializer, BadSignature, SignatureExpired

from config import DB_CONFIG, APP_CONFIG

logger = logging.getLogger(__name__)

# Base URL used to build absolute "Feedback Done" links inside emails.
APP_BASE_URL = os.getenv('APP_BASE_URL', 'https://megaserve.tech').rstrip('/')

# Signed-token validity for email completion links (7 days, matching leave links).
COMPLETE_TOKEN_MAX_AGE = 7 * 24 * 3600


def _connect():
    return mysql.connector.connect(**DB_CONFIG)


# ==================================================================
#  Signed tokens for email "Feedback Done" links
# ==================================================================
def _ts():
    return URLSafeTimedSerializer(APP_CONFIG['SECRET_KEY'], salt='feedback-complete')


def make_complete_token(feedback_id):
    return _ts().dumps({'id': int(feedback_id)})


def verify_complete_token(token, max_age=COMPLETE_TOKEN_MAX_AGE):
    """Return the feedback id from a token, or None if invalid/expired."""
    try:
        data = _ts().loads(token, max_age=max_age)
        return int(data.get('id') or 0) or None
    except (BadSignature, SignatureExpired, ValueError, TypeError):
        return None


def complete_url(feedback_id):
    """Absolute URL for the email completion button."""
    return f"{APP_BASE_URL}/feedback/complete/{make_complete_token(feedback_id)}"


# ==================================================================
#  Tracking record creation (called by the scheduler)
# ==================================================================
def insert_tracking(cursor, employee_code, employee_name, manager_code,
                    feedback_cycle, due_date, trigger_date):
    """
    Insert a Pending tracking record. Idempotent: the UNIQUE key on
    (employee_code, feedback_cycle, due_date) means re-runs are no-ops.
    Returns True if a new row was created.
    """
    cursor.execute(
        """
        INSERT IGNORE INTO feedback_tracking
            (employee_code, employee_name, manager_code,
             feedback_cycle, due_date, trigger_date, status)
        VALUES (%s, %s, %s, %s, %s, %s, 'Pending')
        """,
        (employee_code, employee_name, manager_code,
         feedback_cycle, due_date, trigger_date),
    )
    return cursor.rowcount > 0


# ==================================================================
#  Queries -- dashboards & APIs
# ==================================================================
def list_pending_for_manager(manager_code, cursor=None):
    """Pending feedback rows for a single manager (their team only)."""
    own_conn = cursor is None
    conn = None
    if own_conn:
        conn = _connect()
        cursor = conn.cursor(dictionary=True, buffered=True)
    try:
        cursor.execute(
            """
            SELECT id, employee_code, employee_name, feedback_cycle,
                   due_date, trigger_date, status
            FROM feedback_tracking
            WHERE manager_code = %s AND status = 'Pending'
            ORDER BY due_date ASC, employee_code ASC
            """,
            (manager_code,),
        )
        return cursor.fetchall()
    finally:
        if own_conn:
            cursor.close()
            conn.close()


def count_pending_for_manager(manager_code, cursor=None):
    own_conn = cursor is None
    conn = None
    if own_conn:
        conn = _connect()
        cursor = conn.cursor(dictionary=True, buffered=True)
    try:
        cursor.execute(
            "SELECT COUNT(*) AS c FROM feedback_tracking WHERE manager_code = %s AND status = 'Pending'",
            (manager_code,),
        )
        return int(cursor.fetchone()['c'])
    finally:
        if own_conn:
            cursor.close()
            conn.close()


def list_all(status=None, manager_code=None, month=None, cursor=None):
    """
    Admin listing with optional filters.

    Args:
        status:       'Pending' | 'Completed' | None (all)
        manager_code: restrict to one manager
        month:        'YYYY-MM' to filter by due_date month
    """
    own_conn = cursor is None
    conn = None
    if own_conn:
        conn = _connect()
        cursor = conn.cursor(dictionary=True, buffered=True)
    try:
        where = ["1=1"]
        params = []
        if status in ('Pending', 'Completed'):
            where.append("t.status = %s")
            params.append(status)
        if manager_code:
            where.append("t.manager_code = %s")
            params.append(manager_code)
        if month:
            # %% escapes the literal percent so mysql-connector does not treat
            # it as a parameter marker when bind params are supplied.
            where.append("DATE_FORMAT(t.due_date, '%%Y-%%m') = %s")
            params.append(month)

        cursor.execute(
            f"""
            SELECT t.id, t.employee_code, t.employee_name, t.manager_code,
                   COALESCE(NULLIF(TRIM(u.emp_name), ''), t.manager_code) AS manager_name,
                   u.pmail AS manager_email,
                   t.feedback_cycle, t.due_date, t.trigger_date, t.status,
                   t.completed_by, t.completed_on, t.remarks, t.created_at
            FROM feedback_tracking t
            LEFT JOIN user u ON u.emp_code = t.manager_code
            WHERE {' AND '.join(where)}
            ORDER BY t.status ASC, t.due_date DESC, t.employee_code ASC
            """,
            params or None,
        )
        return cursor.fetchall()
    finally:
        if own_conn:
            cursor.close()
            conn.close()


def count_pending_total(cursor=None):
    own_conn = cursor is None
    conn = None
    if own_conn:
        conn = _connect()
        cursor = conn.cursor(dictionary=True, buffered=True)
    try:
        cursor.execute("SELECT COUNT(*) AS c FROM feedback_tracking WHERE status = 'Pending'")
        return int(cursor.fetchone()['c'])
    finally:
        if own_conn:
            cursor.close()
            conn.close()


def get_history(employee_code, cursor=None):
    """Full feedback history (all cycles, any status) for one employee."""
    own_conn = cursor is None
    conn = None
    if own_conn:
        conn = _connect()
        cursor = conn.cursor(dictionary=True, buffered=True)
    try:
        cursor.execute(
            """
            SELECT t.id, t.employee_code, t.employee_name, t.manager_code,
                   COALESCE(NULLIF(TRIM(u.emp_name), ''), t.manager_code) AS manager_name,
                   t.feedback_cycle, t.due_date, t.trigger_date, t.status,
                   t.completed_by, t.completed_on, t.remarks, t.created_at
            FROM feedback_tracking t
            LEFT JOIN user u ON u.emp_code = t.manager_code
            WHERE t.employee_code = %s
            ORDER BY t.due_date ASC
            """,
            (employee_code,),
        )
        return cursor.fetchall()
    finally:
        if own_conn:
            cursor.close()
            conn.close()


def get_tracking(feedback_id, cursor=None):
    own_conn = cursor is None
    conn = None
    if own_conn:
        conn = _connect()
        cursor = conn.cursor(dictionary=True, buffered=True)
    try:
        cursor.execute("SELECT * FROM feedback_tracking WHERE id = %s", (feedback_id,))
        return cursor.fetchone()
    finally:
        if own_conn:
            cursor.close()
            conn.close()


# ==================================================================
#  Completion workflow (dashboard button + email link)
# ==================================================================
def complete_feedback(feedback_id, completed_by, allowed_manager_code=None, remarks=None):
    """
    Mark a feedback Completed. Atomic and duplicate-safe.

    Args:
        feedback_id:          tracking row id.
        completed_by:         code recorded as the completer (manager/admin).
        allowed_manager_code: if set (manager acting), the row must belong to
                              this manager; otherwise access is denied.
        remarks:              optional remarks to store.

    Returns one of:
        'completed' | 'already' | 'forbidden' | 'notfound'
    """
    conn = _connect()
    cursor = conn.cursor(dictionary=True, buffered=True)
    try:
        cursor.execute(
            "SELECT id, status, manager_code FROM feedback_tracking WHERE id = %s",
            (feedback_id,),
        )
        row = cursor.fetchone()
        if not row:
            return 'notfound'

        if allowed_manager_code is not None and row['manager_code'] != allowed_manager_code:
            return 'forbidden'

        if row['status'] == 'Completed':
            return 'already'

        # Atomic guard: only flips a still-Pending row, so concurrent/double
        # submissions cannot both succeed.
        cursor.execute(
            """
            UPDATE feedback_tracking
            SET status = 'Completed',
                completed_by = %s,
                completed_on = %s,
                remarks = COALESCE(%s, remarks)
            WHERE id = %s AND status = 'Pending'
            """,
            (completed_by, datetime.now(), remarks, feedback_id),
        )
        conn.commit()
        return 'completed' if cursor.rowcount > 0 else 'already'
    except Exception:
        conn.rollback()
        logger.exception("complete_feedback failed for id=%s", feedback_id)
        raise
    finally:
        cursor.close()
        conn.close()


# ==================================================================
#  Reports
# ==================================================================
def report_pending_by_manager(cursor=None):
    own_conn = cursor is None
    conn = None
    if own_conn:
        conn = _connect()
        cursor = conn.cursor(dictionary=True, buffered=True)
    try:
        cursor.execute(
            """
            SELECT t.manager_code,
                   COALESCE(NULLIF(TRIM(u.emp_name), ''), t.manager_code) AS manager_name,
                   COUNT(*) AS pending_count
            FROM feedback_tracking t
            LEFT JOIN user u ON u.emp_code = t.manager_code
            WHERE t.status = 'Pending'
            GROUP BY t.manager_code, manager_name
            ORDER BY pending_count DESC
            """
        )
        return cursor.fetchall()
    finally:
        if own_conn:
            cursor.close()
            conn.close()


def report_completed_by_manager(cursor=None):
    own_conn = cursor is None
    conn = None
    if own_conn:
        conn = _connect()
        cursor = conn.cursor(dictionary=True, buffered=True)
    try:
        cursor.execute(
            """
            SELECT t.manager_code,
                   COALESCE(NULLIF(TRIM(u.emp_name), ''), t.manager_code) AS manager_name,
                   COUNT(*) AS completed_count
            FROM feedback_tracking t
            LEFT JOIN user u ON u.emp_code = t.manager_code
            WHERE t.status = 'Completed'
            GROUP BY t.manager_code, manager_name
            ORDER BY completed_count DESC
            """
        )
        return cursor.fetchall()
    finally:
        if own_conn:
            cursor.close()
            conn.close()


def report_monthly_completion(cursor=None):
    """Per due-month counts of total / completed / pending."""
    own_conn = cursor is None
    conn = None
    if own_conn:
        conn = _connect()
        cursor = conn.cursor(dictionary=True, buffered=True)
    try:
        cursor.execute(
            """
            SELECT DATE_FORMAT(due_date, '%Y-%m') AS month,
                   COUNT(*) AS total,
                   SUM(status = 'Completed') AS completed,
                   SUM(status = 'Pending')   AS pending
            FROM feedback_tracking
            GROUP BY month
            ORDER BY month DESC
            """
        )
        return cursor.fetchall()
    finally:
        if own_conn:
            cursor.close()
            conn.close()


def report_overall_completion(cursor=None):
    """Overall completion percentage across all tracked feedbacks."""
    own_conn = cursor is None
    conn = None
    if own_conn:
        conn = _connect()
        cursor = conn.cursor(dictionary=True, buffered=True)
    try:
        cursor.execute(
            """
            SELECT COUNT(*) AS total,
                   SUM(status = 'Completed') AS completed,
                   SUM(status = 'Pending')   AS pending
            FROM feedback_tracking
            """
        )
        row = cursor.fetchone() or {}
        total = int(row.get('total') or 0)
        completed = int(row.get('completed') or 0)
        pending = int(row.get('pending') or 0)
        pct = round((completed / total) * 100, 2) if total else 0.0
        return {'total': total, 'completed': completed, 'pending': pending,
                'completion_percentage': pct}
    finally:
        if own_conn:
            cursor.close()
            conn.close()


# ==================================================================
#  Email bodies -- daily pending reminders
# ==================================================================
def _fmt(d):
    if not d:
        return ''
    if isinstance(d, datetime):
        d = d.date()
    return d.strftime('%d-%b-%Y')


def _pending_rows_table(rows, include_manager=False, include_action=False):
    head = (
        "<th style='border:1px solid #e5e7eb;padding:6px;'>Employee Code</th>"
        "<th style='border:1px solid #e5e7eb;padding:6px;'>Employee Name</th>"
    )
    if include_manager:
        head += "<th style='border:1px solid #e5e7eb;padding:6px;'>Manager</th>"
    head += (
        "<th style='border:1px solid #e5e7eb;padding:6px;'>Feedback Cycle</th>"
        "<th style='border:1px solid #e5e7eb;padding:6px;'>Due Date</th>"
    )
    if include_action:
        head += "<th style='border:1px solid #e5e7eb;padding:6px;'>Action</th>"

    body_rows = ""
    for r in rows:
        body_rows += "<tr>"
        body_rows += f"<td style='border:1px solid #e5e7eb;padding:6px;'>{r['employee_code']}</td>"
        body_rows += f"<td style='border:1px solid #e5e7eb;padding:6px;'>{r['employee_name']}</td>"
        if include_manager:
            body_rows += f"<td style='border:1px solid #e5e7eb;padding:6px;'>{r.get('manager_name','')}</td>"
        body_rows += f"<td style='border:1px solid #e5e7eb;padding:6px;'>{r['feedback_cycle']}</td>"
        body_rows += f"<td style='border:1px solid #e5e7eb;padding:6px;'>{_fmt(r['due_date'])}</td>"
        if include_action:
            link = complete_url(r['id'])
            body_rows += (
                "<td style='border:1px solid #e5e7eb;padding:6px;'>"
                f"<a href='{link}' "
                "style='background:#10b981;color:#fff;text-decoration:none;"
                "padding:6px 12px;border-radius:6px;font-size:12px;'>Feedback Done</a></td>"
            )
        body_rows += "</tr>"

    return (
        "<table cellpadding='0' cellspacing='0' "
        "style='border-collapse:collapse;border:1px solid #e5e7eb;"
        "font-family:Arial,sans-serif;font-size:13px;'>"
        f"<thead><tr style='background:#f3f4f6;'>{head}</tr></thead>"
        f"<tbody>{body_rows}</tbody></table>"
    )


def compose_manager_reminder(manager_name, pending_rows):
    """(subject, html_body) consolidated reminder for one manager."""
    count = len(pending_rows)
    subject = f"Pending Feedback Summary - {count}"
    body = f"""
    <p>Dear {manager_name or 'Manager'},</p>
    <p>You currently have <b>{count} pending feedback{'s' if count != 1 else ''}</b>.</p>
    {_pending_rows_table(pending_rows, include_manager=False, include_action=True)}
    <p style="margin-top:12px;">Click <b>Feedback Done</b> against an employee once
       you have submitted their feedback, or use the manager dashboard.</p>
    <p>Regards,<br>HR Team</p>
    """
    return subject, body


def compose_admin_reminder(all_pending_rows):
    """(subject, html_body) overall reminder for admin."""
    count = len(all_pending_rows)
    subject = "Overall Pending Feedback Summary"
    body = f"""
    <p>Hi Team,</p>
    <p>Total pending feedback count: <b>{count}</b>.</p>
    {_pending_rows_table(all_pending_rows, include_manager=True, include_action=False)}
    <p>Regards,<br>MegaServe HRMS</p>
    """
    return subject, body
