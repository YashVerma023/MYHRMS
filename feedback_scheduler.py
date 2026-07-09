"""
feedback_scheduler.py
=====================
Feedback-mail scheduling engine driven by each employee's Date of Joining (DOJ).

Milestones
----------
    * 2 months  after DOJ
    * 3 months  after DOJ
    * 6 months  after DOJ
    * every subsequent 6 months (12, 18, 24, ...) -- recurring forever.

For every milestone a reminder mail is triggered **exactly 10 working days**
(Monday-Friday; Saturdays and Sundays excluded) before the milestone date.

Recipients (per employee that is due on the run date)
-----------------------------------------------------
    1. The employee's reporting manager (resolved via manager_code).
    2. The employee themselves (official email).
    3. Admin(s) -- a single consolidated summary listing every due employee.

Schema mapping (spec name -> actual table/column in this codebase)
------------------------------------------------------------------
    employee.employee_code   -> emp_info.emp_code
    employee.employee_name   -> emp_info.emp_name
    employee.official_email  -> emp_info.mail
    employee.manager_code    -> emp_info.manager_code
    employee.date_of_joining -> emp_info.doj
    employee.status          -> status.status / status.is_deleted (joined)
    manager.manager_code     -> user.emp_code
    manager.manager_name     -> user.emp_name
    manager.manager_email    -> user.pmail
    admin.admin_email        -> feedback_mail.mail_id  (role = 'Admin'),
                                falling back to app.HR_EMAIL

This module is intentionally free of Flask request context so it can be invoked
from an HTTP cron route (see /cron/feedback-mails in app.py), an OS cron entry
(`python feedback_scheduler.py`), or a unit test.
"""

import logging
from datetime import date, datetime, timedelta

import mysql.connector
from dateutil.relativedelta import relativedelta

from config import DB_CONFIG
from login import send_email

logger = logging.getLogger(__name__)

# -------------------- Tunables --------------------
WORKING_DAYS_BEFORE = 10          # working days before milestone to trigger the mail
LOOKAHEAD_DAYS = 40               # only generate milestones within this near-future window
MAX_MILESTONE_MONTHS = 1200       # 100-year hard cap so the generator always terminates


# ==================================================================
#  Date calculation helpers (pure functions -- easy to unit test)
# ==================================================================
def _to_date(value):
    """Coerce a datetime/date to a plain date (None-safe)."""
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.date()
    return value


def _milestone_months_sequence():
    """Yield milestone month-offsets: 2, 3, 6, 12, 18, 24, ... (cap-bounded)."""
    yield 2
    yield 3
    months = 6
    while months <= MAX_MILESTONE_MONTHS:
        yield months
        months += 6


def cycle_label(months):
    """Human-readable cycle label, e.g. 2 -> '2 Months'."""
    return f"{months} Months"


def calculate_feedback_dates(doj, until=None):
    """
    Generate every feedback milestone for a given Date of Joining.

    Returns a list of dicts: {'months', 'label', 'milestone_date'}.

    `relativedelta(months=n)` handles leap years and month-end dates correctly,
    e.g. 31-Jan + 1 month -> 28/29-Feb, 30-Nov + 3 months -> 28/29-Feb.

    If `until` (a date) is supplied, generation stops as soon as a milestone
    falls after it. Milestone dates are strictly increasing, so this is a safe
    early exit and keeps the daily job cheap.
    """
    doj = _to_date(doj)
    if doj is None:
        return []

    milestones = []
    for months in _milestone_months_sequence():
        milestone_date = doj + relativedelta(months=months)
        if until is not None and milestone_date > until:
            break
        milestones.append({
            'months': months,
            'label': cycle_label(months),
            'milestone_date': milestone_date,
        })
    return milestones


def get_trigger_date(target_date, working_days=WORKING_DAYS_BEFORE):
    """
    Return the date that is `working_days` working days before `target_date`,
    skipping Saturdays and Sundays.

    Example: 10 working days before a Monday milestone lands two weekends back.
    """
    current = _to_date(target_date)
    remaining = working_days
    while remaining > 0:
        current -= timedelta(days=1)
        if current.weekday() < 5:          # Mon=0 .. Fri=4  (Sat=5, Sun=6 skipped)
            remaining -= 1
    return current


# ==================================================================
#  Database access helpers
# ==================================================================
def _connect():
    return mysql.connector.connect(**DB_CONFIG)


def fetch_active_employees(cursor):
    """
    Active employees holding a valid DOJ.

    "Active" = present in emp_info and not flagged Inactive/deleted in `status`
    (employees with no status row are treated as Active).

    The official email is resolved as user.pmail (the canonical login email used
    elsewhere in the app) falling back to emp_info.mail. We deliberately do NOT
    exclude employees whose email is missing: their manager and the admin summary
    must still be notified even if the employee mail cannot be delivered.
    """
    cursor.execute(
        """
        SELECT e.emp_code,
               e.emp_name,
               COALESCE(NULLIF(TRIM(u.pmail), ''), NULLIF(TRIM(e.mail), '')) AS official_email,
               e.manager_code,
               e.doj
        FROM emp_info e
        LEFT JOIN status s
               ON LOWER(TRIM(s.emp_code)) = LOWER(TRIM(e.emp_code))
        LEFT JOIN user u
               ON LOWER(TRIM(u.emp_code)) = LOWER(TRIM(e.emp_code))
        WHERE e.doj IS NOT NULL
          AND COALESCE(s.is_deleted, 0) = 0
          AND COALESCE(s.status, 'Active') = 'Active'
        ORDER BY e.emp_code
        """
    )
    return cursor.fetchall()


def fetch_manager(cursor, manager_code):
    """
    Resolve a manager's name + email for a given manager_code.

    Email source order:
        1. feedback_mail config rows (role='Manager', emp_code=manager_code) --
           this is the directory admins maintain, and is the only place many
           managers' emails live (they may not be login users).
        2. user.pmail (when the manager is also a login user).

    Name comes from the user table when available, else the manager_code.
    Always returns a dict (email may be None) so callers can decide whether to
    send. Returns None only when manager_code is empty.
    """
    if not manager_code:
        return None

    # Name + (fallback) email from the user table, if the manager is a user.
    cursor.execute(
        "SELECT emp_name AS manager_name, pmail FROM user WHERE emp_code = %s",
        (manager_code,),
    )
    urow = cursor.fetchone() or {}

    # Preferred email from the feedback_mail config directory.
    cursor.execute(
        """
        SELECT mail_id
        FROM feedback_mail
        WHERE emp_code = %s AND LOWER(role) = 'manager'
          AND mail_id IS NOT NULL AND TRIM(mail_id) <> ''
        ORDER BY id
        LIMIT 1
        """,
        (manager_code,),
    )
    frow = cursor.fetchone()

    config_email = frow['mail_id'].strip() if frow and frow.get('mail_id') else None
    user_email = (urow.get('pmail') or '').strip() or None

    return {
        'manager_code': manager_code,
        'manager_name': (urow.get('manager_name') or '').strip() or manager_code,
        'manager_email': config_email or user_email,
    }


def get_admin_recipients(cursor):
    """
    Admin recipients for the consolidated summary mail.

    Primary source: rows in the `feedback_mail` config table where role='Admin'.
    Fallback: the application's existing HR_EMAIL distribution list.
    """
    cursor.execute(
        """
        SELECT DISTINCT mail_id
        FROM feedback_mail
        WHERE LOWER(role) = 'admin'
          AND mail_id IS NOT NULL
          AND TRIM(mail_id) <> ''
        """
    )
    emails = [r['mail_id'].strip() for r in cursor.fetchall() if r.get('mail_id')]
    if emails:
        return emails

    # Lazy import avoids a circular import (app imports this module).
    try:
        from app import HR_EMAIL
        return [HR_EMAIL] if isinstance(HR_EMAIL, str) else list(HR_EMAIL)
    except Exception:
        return []


def already_sent(cursor, emp_code, label, milestone_date):
    """True if this employee+cycle+milestone mail was already logged as sent."""
    cursor.execute(
        """
        SELECT 1 FROM feedback_mail_log
        WHERE emp_code = %s AND cycle_label = %s AND milestone_date = %s
        LIMIT 1
        """,
        (emp_code, label, milestone_date),
    )
    return cursor.fetchone() is not None


def record_sent(cursor, emp_code, label, milestone_date, trigger_date):
    """Persist a sent-record (idempotent via the UNIQUE key)."""
    cursor.execute(
        """
        INSERT IGNORE INTO feedback_mail_log
            (emp_code, cycle_label, milestone_date, trigger_date)
        VALUES (%s, %s, %s, %s)
        """,
        (emp_code, label, milestone_date, trigger_date),
    )


# ==================================================================
#  Mail composition
# ==================================================================
def _fmt(d):
    """Format a date as e.g. 15-Jan-2026 (empty string when None)."""
    d = _to_date(d)
    return d.strftime('%d-%b-%Y') if d else ''


def compose_manager_mail(emp, cycle):
    """Build (subject, html_body) for the reporting manager."""
    subject = f"Employee Feedback Due – {emp['emp_name']}"
    body = f"""
    <p>Hi,</p>
    <p>A feedback review is due for the following employee reporting to you.
       Please submit the feedback before the due date.</p>
    <table cellpadding="6" cellspacing="0"
           style="border-collapse:collapse;border:1px solid #e5e7eb;font-family:Arial,sans-serif;font-size:14px;">
      <tr><td style="border:1px solid #e5e7eb;font-weight:bold;">Employee Name</td>
          <td style="border:1px solid #e5e7eb;">{emp['emp_name']}</td></tr>
      <tr><td style="border:1px solid #e5e7eb;font-weight:bold;">Employee Code</td>
          <td style="border:1px solid #e5e7eb;">{emp['emp_code']}</td></tr>
      <tr><td style="border:1px solid #e5e7eb;font-weight:bold;">Date of Joining</td>
          <td style="border:1px solid #e5e7eb;">{_fmt(emp['doj'])}</td></tr>
      <tr><td style="border:1px solid #e5e7eb;font-weight:bold;">Feedback Cycle</td>
          <td style="border:1px solid #e5e7eb;">{cycle['label']}</td></tr>
      <tr><td style="border:1px solid #e5e7eb;font-weight:bold;">Feedback Due Date</td>
          <td style="border:1px solid #e5e7eb;">{_fmt(cycle['milestone_date'])}</td></tr>
    </table>
    <p>Kindly complete and submit the feedback for this employee.</p>
    <p>Best Regards,<br>HR Team</p>
    """
    return subject, body


def compose_employee_mail(emp, cycle):
    """Build (subject, html_body) for the employee."""
    subject = "Feedback Review Scheduled"
    body = f"""
    <p>Dear {emp['emp_name']},</p>
    <p>Your feedback review cycle corresponding to <b>{cycle['label']}</b> is approaching.</p>
    <p>Please coordinate with your reporting manager for the feedback process.</p>
    <p>Regards,<br>HR Team</p>
    """
    return subject, body


def compose_admin_mail(due_rows):
    """Build (subject, html_body) consolidating all employees due today."""
    subject = "Employees Due for Feedback"
    rows_html = "".join(
        f"""
        <tr>
          <td style="border:1px solid #e5e7eb;padding:6px;">{r['emp_code']}</td>
          <td style="border:1px solid #e5e7eb;padding:6px;">{r['emp_name']}</td>
          <td style="border:1px solid #e5e7eb;padding:6px;">{r['manager_name']}</td>
          <td style="border:1px solid #e5e7eb;padding:6px;">{r['manager_email']}</td>
          <td style="border:1px solid #e5e7eb;padding:6px;">{_fmt(r['doj'])}</td>
          <td style="border:1px solid #e5e7eb;padding:6px;">{r['cycle']}</td>
          <td style="border:1px solid #e5e7eb;padding:6px;">{_fmt(r['due_date'])}</td>
        </tr>
        """
        for r in due_rows
    )
    body = f"""
    <p>Hi Team,</p>
    <p>The following employee(s) have a feedback review being triggered today:</p>
    <table cellpadding="0" cellspacing="0"
           style="border-collapse:collapse;border:1px solid #e5e7eb;font-family:Arial,sans-serif;font-size:13px;">
      <thead>
        <tr style="background:#f3f4f6;">
          <th style="border:1px solid #e5e7eb;padding:6px;">Employee Code</th>
          <th style="border:1px solid #e5e7eb;padding:6px;">Employee Name</th>
          <th style="border:1px solid #e5e7eb;padding:6px;">Manager Name</th>
          <th style="border:1px solid #e5e7eb;padding:6px;">Manager Email</th>
          <th style="border:1px solid #e5e7eb;padding:6px;">DOJ</th>
          <th style="border:1px solid #e5e7eb;padding:6px;">Feedback Cycle</th>
          <th style="border:1px solid #e5e7eb;padding:6px;">Feedback Due Date</th>
        </tr>
      </thead>
      <tbody>{rows_html}</tbody>
    </table>
    <p>Best Regards,<br>MegaServe HRMS</p>
    """
    return subject, body


# ==================================================================
#  Main daily runner
# ==================================================================
def run_feedback_scheduler(today=None, dry_run=False):
    """
    Daily entry point.

    For every active employee, computes their feedback milestones and -- where
    today equals a milestone's 10-working-day trigger date and the mail has not
    already been sent -- mails the employee and their manager, then accumulates
    the employee into the admin summary. Finally sends ONE consolidated admin
    mail covering everyone due today.

    Args:
        today:   override "today" (date/datetime) -- handy for testing/backfill.
        dry_run: when True, compute and log but send no mail / write no rows.

    Returns:
        dict summary of the run.
    """
    today = _to_date(today) or date.today()
    horizon = today + timedelta(days=LOOKAHEAD_DAYS)

    conn = _connect()
    cursor = conn.cursor(dictionary=True, buffered=True)

    admin_summary = []          # rows for the consolidated admin mail
    employees_processed = 0
    mails_sent = 0
    errors = []

    try:
        employees = fetch_active_employees(cursor)

        for emp in employees:
            employees_processed += 1
            for cycle in calculate_feedback_dates(emp['doj'], until=horizon):
                trigger_date = get_trigger_date(cycle['milestone_date'])

                # Catch-up window: fire once the trigger date has arrived and up
                # until the milestone itself. This makes the job resilient to a
                # missed/late daily run (server down, cron added later, etc.) --
                # the next run still delivers, and the dedup log below guarantees
                # the mail is sent exactly once. The earliest send is still
                # 10 working days before the milestone.
                if not (trigger_date <= today < cycle['milestone_date']):
                    continue

                # Ensure a Pending tracking record exists for this feedback
                # obligation (idempotent) -- created regardless of whether the
                # notification mail is (re)sent, so dashboards/reminders stay
                # correct even for milestones whose mail already went out.
                if not dry_run:
                    import feedback_service
                    feedback_service.insert_tracking(
                        cursor,
                        emp['emp_code'], emp['emp_name'], emp.get('manager_code'),
                        cycle['label'], cycle['milestone_date'], trigger_date,
                    )
                    conn.commit()

                # Duplicate guard: never re-send the same employee+cycle+milestone.
                if already_sent(cursor, emp['emp_code'], cycle['label'], cycle['milestone_date']):
                    continue

                manager = fetch_manager(cursor, emp.get('manager_code')) or {}

                try:
                    # 1) Employee mail
                    subj_e, body_e = compose_employee_mail(emp, cycle)
                    if emp.get('official_email') and not dry_run:
                        send_email(emp['official_email'], subj_e, body_e)

                    # 2) Manager mail (only to the matched manager)
                    subj_m, body_m = compose_manager_mail(emp, cycle)
                    if manager.get('manager_email') and not dry_run:
                        send_email(manager['manager_email'], subj_m, body_m)

                    # 3) Record send (dedup) + queue for the consolidated admin mail
                    if not dry_run:
                        record_sent(
                            cursor, emp['emp_code'], cycle['label'],
                            cycle['milestone_date'], trigger_date,
                        )
                        conn.commit()

                    admin_summary.append({
                        'emp_code': emp['emp_code'],
                        'emp_name': emp['emp_name'],
                        'manager_name': manager.get('manager_name', '') or '',
                        'manager_email': manager.get('manager_email', '') or '',
                        'doj': emp['doj'],
                        'cycle': cycle['label'],
                        'due_date': cycle['milestone_date'],
                    })
                    mails_sent += 1

                except Exception as exc:   # noqa: BLE001 -- one employee must not break the run
                    conn.rollback()
                    msg = f"{emp['emp_code']} / {cycle['label']}: {exc}"
                    errors.append(msg)
                    logger.exception("Feedback mail failed for %s", msg)

        # 4) Single consolidated admin mail
        admin_mail_sent = False
        if admin_summary:
            admins = get_admin_recipients(cursor)
            if admins:
                subj_a, body_a = compose_admin_mail(admin_summary)
                if not dry_run:
                    send_email(admins, subj_a, body_a)
                admin_mail_sent = True
            else:
                logger.warning("Employees are due but no admin recipients configured.")
    finally:
        cursor.close()
        conn.close()

    summary = {
        'run_date': today.isoformat(),
        'dry_run': dry_run,
        'employees_processed': employees_processed,
        'employees_due': len(admin_summary),
        'mails_sent': mails_sent,
        'admin_mail_sent': admin_mail_sent if admin_summary else False,
        'errors': errors,
    }
    logger.info("Feedback scheduler summary: %s", summary)
    return summary


# ==================================================================
#  Daily pending-feedback reminders
# ==================================================================
def run_pending_reminders(dry_run=False):
    """
    Daily reminder job: emails every manager a consolidated list of their still
    -Pending feedbacks (each row carrying a signed "Feedback Done" link), and
    emails admin one overall pending summary.

    Separate from run_feedback_scheduler (which fires the initial milestone
    mail); this keeps nagging until each feedback is marked Completed.
    """
    import feedback_service

    conn = _connect()
    cursor = conn.cursor(dictionary=True, buffered=True)

    managers_notified = 0
    admin_notified = False
    errors = []

    try:
        all_pending = feedback_service.list_all(status='Pending', cursor=cursor)

        # Group pending rows by manager.
        by_manager = {}
        for row in all_pending:
            by_manager.setdefault(row['manager_code'], []).append(row)

        for manager_code, rows in by_manager.items():
            if not manager_code:
                continue
            manager = fetch_manager(cursor, manager_code) or {}
            manager_email = manager.get('manager_email')
            if not manager_email:
                logger.warning("No email for manager %s; skipping reminder.", manager_code)
                continue
            try:
                subject, body = feedback_service.compose_manager_reminder(
                    manager.get('manager_name') or manager_code, rows
                )
                if not dry_run:
                    send_email(manager_email, subject, body)
                managers_notified += 1
            except Exception as exc:   # noqa: BLE001
                errors.append(f"manager {manager_code}: {exc}")
                logger.exception("Manager reminder failed for %s", manager_code)

        # One overall admin summary.
        if all_pending:
            admins = get_admin_recipients(cursor)
            if admins:
                subject, body = feedback_service.compose_admin_reminder(all_pending)
                if not dry_run:
                    send_email(admins, subject, body)
                admin_notified = True
    finally:
        cursor.close()
        conn.close()

    summary = {
        'dry_run': dry_run,
        'total_pending': len(all_pending),
        'managers_notified': managers_notified,
        'admin_notified': admin_notified,
        'errors': errors,
    }
    logger.info("Pending reminder summary: %s", summary)
    return summary


# Allow OS-cron usage:
#   python feedback_scheduler.py [--dry-run]            -> milestone trigger job
#   python feedback_scheduler.py reminders [--dry-run]  -> pending reminder job
if __name__ == '__main__':
    import sys
    logging.basicConfig(level=logging.INFO)
    is_dry = '--dry-run' in sys.argv
    if 'reminders' in sys.argv:
        print(run_pending_reminders(dry_run=is_dry))
    else:
        print(run_feedback_scheduler(dry_run=is_dry))
