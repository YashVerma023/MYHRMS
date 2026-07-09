from flask import Flask, render_template, request, redirect, url_for, session, flash, jsonify, send_file, current_app
import json
import smtplib
from calendar import month_name, Calendar   
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
import mysql.connector
from datetime import datetime,timedelta
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
import calendar
from calendar import month_name
import os
import io
import re
import mimetypes
from pathlib import Path
from random import randint
from werkzeug.security import generate_password_hash
from werkzeug.utils import secure_filename
import traceback
import hmac, hashlib
import pandas as pd
from urllib.parse import urlparse, urljoin
from dateutil.relativedelta import relativedelta
import subprocess
from itsdangerous import URLSafeSerializer
from werkzeug.security import check_password_hash
from contextlib import contextmanager
import calendar
from datetime import timedelta, datetime, date
import traceback
from itsdangerous import URLSafeTimedSerializer, BadSignature, SignatureExpired
from functools import wraps
from typing import Optional
from mysql.connector import connect, errorcode
from config import DB_CONFIG       # Database Configuration
from login import auth_bp, send_email, normalize_role, canonical_storage_role
from db_schema_setup import (
    EMP_INFO_COLUMNS,
    USER_REQUEST_COLUMNS,
    check_if_table_exists,
    create_tables,
    ensure_table_columns,
    get_existing_columns,
    get_user_requests_schema_sql,
)
from flask import jsonify, session
from config import APP_CONFIG, EMAIL_CONFIG

@contextmanager
def get_db_connection():
    conn = mysql.connector.connect(**DB_CONFIG)

    try:
        yield conn
    finally:
        conn.close()


def _normalize_sheet_header(value):
    return re.sub(r'[^a-z0-9]+', '_', str(value).strip().lower()).strip('_')


def _normalize_month_label(value):
    text = str(value).strip()
    if not text or text == '-':
        return '-'
    try:
        month_num = int(float(text))
        if 1 <= month_num <= 12:
            return month_name[month_num]
    except Exception:
        pass

    for idx in range(1, 13):
        if month_name[idx].lower() == text.lower():
            return month_name[idx]
    return text


def _coerce_to_date(value):
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    text = str(value or '').strip()
    if not text or text == '-':
        return None
    for fmt in ('%Y-%m-%d', '%d-%b-%y', '%d-%b-%Y', '%d/%m/%Y', '%Y/%m/%d'):
        try:
            return datetime.strptime(text, fmt).date()
        except Exception:
            continue
    return None


def _compute_incentive_policy(doj_value, year_value, month_value):
    doj_date = _coerce_to_date(doj_value)
    if not doj_date:
        return None

    month_num = month_num_from_label(month_value, doj_date.month)
    months_since_doj = ((int(year_value) - doj_date.year) * 12) + (month_num - doj_date.month)

    if months_since_doj < 3:
        return '3 months is not completed'
    if months_since_doj < 6:
        return '50% Policy'
    return ''


INCENTIVE_AMOUNT_BY_PERCENTAGE = {
    1: 1000.0,
    2: 3000.0,
    3: 6000.0,
    4: 10000.0,
}

RED_DOT_DEDUCTION_PER_COUNT = 1000.0

INCENTIVE_PERCENTAGE_COLUMNS = (
    'percentage',
    'percentage_number',
    'percent',
    'incentive_percentage',
    'incentive_percent',
    'bonus_percentage',
    'bonus_average',
)


def _coerce_decimal(value):
    if value is None:
        return None

    text = str(value).strip().replace(',', '')
    if not text or text == '-' or text.lower() in {'nan', 'none'}:
        return None
    if text.endswith('%'):
        text = text[:-1].strip()

    try:
        return Decimal(text)
    except (InvalidOperation, ValueError):
        return None


def _round_incentive_percentage(value):
    percentage = _coerce_decimal(value)
    if percentage is None:
        return None
    return int(percentage.quantize(Decimal('1'), rounding=ROUND_HALF_UP))


def _incentive_amount_from_percentage(value):
    rounded_percentage = _round_incentive_percentage(value)
    if rounded_percentage is None or rounded_percentage <= 0:
        return 0.0
    if rounded_percentage >= 5:
        return 15000.0
    return INCENTIVE_AMOUNT_BY_PERCENTAGE.get(rounded_percentage, 0.0)


def _incentive_policy_multiplier(policy):
    policy_text = str(policy or '').strip().lower()
    if '3 months is not completed' in policy_text:
        return Decimal('0')
    if '50%' in policy_text:
        return Decimal('0.5')
    return Decimal('1')


def _apply_incentive_policy_amount(incentive_amount, policy):
    amount = Decimal(str(_numeric_or_zero(incentive_amount))) * _incentive_policy_multiplier(policy)
    return float(amount.quantize(Decimal('0.01'), rounding=ROUND_HALF_UP))


def _coerce_red_dot_decimal(value):
    if value is None:
        return None

    text = str(value).strip()
    if not text or text == '-' or text.lower() in {'nan', 'none'}:
        return None

    text = text.replace(' ', '')
    if ',' in text and '.' not in text:
        comma_parts = text.split(',')
        if len(comma_parts) == 2 and len(comma_parts[1]) <= 2:
            text = '.'.join(comma_parts)
        else:
            text = ''.join(comma_parts)
    else:
        text = text.replace(',', '')

    try:
        return Decimal(text)
    except (InvalidOperation, ValueError):
        return None


def _red_dot_count_from_value(value):
    count = _coerce_red_dot_decimal(value)
    if count is None:
        return None
    return max(float(count), 0.0)


def _format_red_dot_count(count):
    red_dot_count = _red_dot_count_from_value(count)
    if red_dot_count is None:
        return 0
    if red_dot_count.is_integer():
        return int(red_dot_count)
    return red_dot_count


def _first_red_dot_count(*values):
    for value in values:
        count = _red_dot_count_from_value(value)
        if count is not None:
            return count
    return None


def _alpha_sequence_label(index):
    number = int(index)
    label = ""
    while True:
        number, remainder = divmod(number, 26)
        label = chr(65 + remainder) + label
        if number == 0:
            return label
        number -= 1


def _build_sequenced_red_dot_remarks(mistake_rows):
    entries = []
    for row in mistake_rows:
        if isinstance(row, dict):
            remark_text = (row.get('remark') or '').strip()
            date_value = row.get('date')
        else:
            remark_text = str(row[0] if row else '').strip()
            date_value = None
        if not remark_text:
            if date_value and hasattr(date_value, 'strftime'):
                remark_text = f"Red Dot logged on {date_value.strftime('%d/%m/%Y')}"
            else:
                remark_text = "Red Dot logged"
        entries.append(f"{_alpha_sequence_label(len(entries))}. {remark_text}")
    return "\n".join(entries)


def _red_dot_remark_texts(mistake_rows):
    texts = []
    for row in mistake_rows:
        if isinstance(row, dict):
            remark_text = (row.get('remark') or '').strip()
            date_value = row.get('date')
        else:
            remark_text = str(row[0] if row else '').strip()
            date_value = None
        if not remark_text:
            if date_value and hasattr(date_value, 'strftime'):
                remark_text = f"Red Dot logged on {date_value.strftime('%d/%m/%Y')}"
            else:
                remark_text = "Red Dot logged"
        texts.append(remark_text)
    return texts


def _normalized_mistake_impact(mistake_type, impact_value):
    normalized_type = str(mistake_type or '').strip().lower()
    parsed_impact = _red_dot_count_from_value(impact_value) if impact_value not in ('', None, '-') else None
    if normalized_type == 'red dot':
        if parsed_impact is None or parsed_impact <= 0:
            return 1.0
    if parsed_impact is None:
        return 0.0
    return parsed_impact


def _merge_red_dot_remarks(base_remark, sequenced_remarks):
    base_text = str(base_remark or '').strip()
    sequenced_text = str(sequenced_remarks or '').strip()
    if base_text and sequenced_text:
        return f"{base_text}\n{sequenced_text}"
    return base_text or sequenced_text


# Matches a sequence label ("A.", "B.", "AA." ...) at the start of the string or after
# whitespace, followed by at least one space. Used to split remarks that were stored or
# imported as a single concatenated line (e.g. "A. First B. Second C. Third") back into
# one remark per line. The trailing "\s+" avoids matching abbreviations like "U.S.".
_INLINE_REMARK_LABEL_RE = re.compile(r'(?:(?<=\s)|^)[A-Z]{1,2}\.\s+')


def _split_inline_remark_labels(text):
    """Split one string that concatenates several sequence-labelled remarks into the
    individual remark texts. Returns None when fewer than two labels are present, so a
    normal single remark (labelled or not) is left untouched."""
    matches = list(_INLINE_REMARK_LABEL_RE.finditer(text))
    if len(matches) < 2:
        return None
    segments = []
    prefix = text[:matches[0].start()].strip()
    if prefix:
        segments.append(prefix)
    for index, match in enumerate(matches):
        start = match.end()
        end = matches[index + 1].start() if index + 1 < len(matches) else len(text)
        segment = text[start:end].strip()
        if segment:
            segments.append(segment)
    return segments


def _extract_alpha_remark_lines(value):
    lines = []
    for raw_line in str(value or '').splitlines():
        line = raw_line.strip()
        if not line:
            continue
        # Break apart remarks that were concatenated onto a single line so each one
        # ends up on its own line with the correct A./B./C. sequence downstream.
        inline_segments = _split_inline_remark_labels(line)
        if inline_segments is not None:
            lines.extend(inline_segments)
            continue
        match = re.match(r'^[A-Z]+\.\s*(.+)$', line)
        lines.append((match.group(1) if match else line).strip())
    return lines


# -------------------- Incentive Remark Generation --------------------
# Regex used to recognise auto-generated "Incentive Amount is ..." remark lines so
# they can be de-duplicated and refreshed (never blindly duplicated) on every
# recalculation. The captured group is the "Mon-YYYY" period the line belongs to.
_INCENTIVE_AMOUNT_REMARK_RE = re.compile(
    r'^incentive amount is\s*₹?\s*[\d,]+(?:\.\d+)?\s*for\s*([a-z]{3,})-(\d{4})\.?$',
    re.IGNORECASE,
)


def _format_indian_currency(amount):
    """Format a whole-rupee amount with Indian digit grouping (e.g. 100000 -> 1,00,000)."""
    whole = int(_round_amount_to_whole(amount))
    negative = whole < 0
    digits = str(abs(whole))
    if len(digits) <= 3:
        grouped = digits
    else:
        last_three = digits[-3:]
        rest = digits[:-3]
        parts = []
        while len(rest) > 2:
            parts.insert(0, rest[-2:])
            rest = rest[:-2]
        if rest:
            parts.insert(0, rest)
        grouped = ','.join(parts) + ',' + last_three
    return ('-' if negative else '') + grouped


def _month_year_short_label(year, month):
    """Return a compact "Mon-YYYY" label (e.g. Apr-2026) for remark text."""
    month_label = _normalize_month_label(month)
    month_number = month_num_from_label(month_label, 0)
    short_month = month_name[month_number][:3] if month_number else str(month_label)[:3]
    try:
        year_text = str(int(year))
    except (TypeError, ValueError):
        year_text = str(year)
    return f"{short_month}-{year_text}"


def _incentive_amount_remark_text(incentive_amount, year, month):
    """Build the auto remark line for a positive incentive, or None when amount <= 0."""
    amount = _round_amount_to_whole(incentive_amount)
    if amount <= 0:
        return None
    return (
        f"Incentive Amount is ₹{_format_indian_currency(amount)} "
        f"for {_month_year_short_label(year, month)}."
    )


def _incentive_remark_period(text):
    """Return the normalized "mon-yyyy" period of an incentive remark line, else None."""
    match = _INCENTIVE_AMOUNT_REMARK_RE.match(str(text or '').strip())
    if not match:
        return None
    return f"{match.group(1)[:3].lower()}-{match.group(2)}"


def _sequence_remark_lines(lines):
    """Label an ordered list of remark texts as A. / B. / C. ... preserving order."""
    return "\n".join(
        f"{_alpha_sequence_label(index)}. {text}"
        for index, text in enumerate(lines)
    )


def _finalize_incentive_remarks(existing_remarks, incentive_amount, year, month):
    """Compose the definitive remark string for a month.

    Existing remarks (red dot, mistake, admin, manual, carried-forward) are kept in
    their original order and never overwritten; any stale auto-generated incentive
    line for THIS period is dropped and, when the incentive is positive, a freshly
    calculated incentive line is appended at the end. Exact duplicates are removed
    and the whole list is re-sequenced (A., B., C. ...) so numbering stays correct.
    The result is deterministic and idempotent across repeated recalculations.
    """
    target_period = _incentive_remark_period(
        _incentive_amount_remark_text(1, year, month) or ''
    )
    ordered_lines = []
    seen = set()
    for text in _extract_alpha_remark_lines(existing_remarks):
        cleaned = text.strip()
        if not cleaned:
            continue
        # Drop any previously generated incentive line for the current period so a
        # recalculated amount replaces it instead of stacking a duplicate.
        if target_period and _incentive_remark_period(cleaned) == target_period:
            continue
        dedupe_key = cleaned.lower()
        if dedupe_key in seen:
            continue
        seen.add(dedupe_key)
        ordered_lines.append(cleaned)

    incentive_line = _incentive_amount_remark_text(incentive_amount, year, month)
    if incentive_line and incentive_line.strip().lower() not in seen:
        ordered_lines.append(incentive_line)

    return _sequence_remark_lines(ordered_lines)


def _carry_forward_remarks_for_month(previous_remarks, previous_nism, previous_incentive_amount):
    """Base remarks carried into a month from the previous month.

    While NISM = No the full previous remarks accumulate month by month. Once an
    employee is NISM = Yes, a month whose incentive was actually paid (> 0) does not
    carry its temporary remarks forward - the next month starts fresh unless it
    generates its own remarks. Months with no paid incentive still carry forward.
    """
    effective = _effective_incentive_remark(previous_remarks)
    if not effective:
        return ''
    if (
        _normalize_nism_certificate(previous_nism) == 'Yes'
        and _numeric_or_zero(previous_incentive_amount) > 0
    ):
        return ''
    return effective


def _ensure_incentive_red_dot_baseline_table(cursor):
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS incentive_red_dot_baseline (
            emp_code VARCHAR(100) NOT NULL,
            year INT NOT NULL,
            month VARCHAR(20) NOT NULL,
            base_red_dot DECIMAL(6,2) NOT NULL DEFAULT 0,
            base_detail_remarks TEXT NULL,
            base_summary_remark TEXT NULL,
            baseline_source VARCHAR(20) NOT NULL DEFAULT 'inferred',
            PRIMARY KEY (emp_code, year, month)
        )
    """)
    cursor.execute("SHOW COLUMNS FROM incentive_red_dot_baseline LIKE 'baseline_source'")
    if not cursor.fetchone():
        cursor.execute("""
            ALTER TABLE incentive_red_dot_baseline
            ADD COLUMN baseline_source VARCHAR(20) NOT NULL DEFAULT 'inferred'
        """)


def _sheet_matches_incentive_period(sheet_name, year, month_label):
    text = str(sheet_name or '').strip().lower()
    if not text:
        return False
    month_text = _normalize_month_label(month_label)
    month_short = month_text[:3].lower()
    year_text = str(year)
    year_short = year_text[-2:]
    return month_short in text and (year_text in text or year_short in text)


def _find_uploaded_incentive_baseline(conn, emp_code, year, month):
    month_label = _normalize_month_label(month)
    try:
        year_value = int(year)
    except (TypeError, ValueError):
        return None

    cursor = conn.cursor(dictionary=True, buffered=True)
    try:
        cursor.execute("""
            SELECT emp_name, company, doj
            FROM emp_info
            WHERE LOWER(TRIM(emp_code)) = LOWER(TRIM(%s))
        """, (emp_code,))
        employee = cursor.fetchone() or {}
    finally:
        cursor.close()

    target_name = re.sub(r'\s+', ' ', str(employee.get('emp_name') or '').strip().lower())
    target_company = re.sub(r'\s+', ' ', str(employee.get('company') or '').strip().lower())
    target_doj = str(employee.get('doj').isoformat()) if employee.get('doj') else None
    if not target_name:
        return None

    uploads_dir = Path('uploads')
    if not uploads_dir.exists():
        return None

    for workbook_path in sorted(uploads_dir.glob('*.xlsx'), key=lambda path: path.stat().st_mtime, reverse=True):
        try:
            workbook = pd.ExcelFile(workbook_path)
        except Exception:
            continue

        for sheet_name in workbook.sheet_names:
            if not _sheet_matches_incentive_period(sheet_name, year_value, month_label):
                continue
            try:
                raw_df = workbook.parse(sheet_name, header=None)
            except Exception:
                continue
            if raw_df.shape[0] < 3:
                continue

            header_row = raw_df.iloc[1].tolist()
            normalized_headers = []
            for header_value in header_row:
                header_text = str(header_value or '').strip()
                normalized = _normalize_sheet_header(header_text)
                if 'red' in normalized and 'dot' in normalized and 'deduction' not in normalized:
                    normalized = 'red_dot_month'
                elif normalized in {'remark', 'remarks'}:
                    normalized = 'remarks'
                elif normalized == 'name':
                    normalized = 'emp_name'
                elif normalized == 'payroll':
                    normalized = 'company'
                normalized_headers.append(normalized or f'col_{len(normalized_headers)}')

            sheet_df = raw_df.iloc[2:].copy()
            sheet_df.columns = normalized_headers
            sheet_df = sheet_df.fillna('')

            if 'emp_name' not in sheet_df.columns:
                continue

            matches = sheet_df[
                sheet_df['emp_name'].apply(lambda value: re.sub(r'\s+', ' ', str(value or '').strip().lower()) == target_name)
            ]
            if matches.empty:
                continue
            if len(matches) > 1 and 'company' in matches.columns and target_company:
                company_matches = matches[
                    matches['company'].apply(lambda value: re.sub(r'\s+', ' ', str(value or '').strip().lower()) == target_company)
                ]
                if not company_matches.empty:
                    matches = company_matches
            if len(matches) > 1 and 'doj' in matches.columns and target_doj:
                doj_matches = matches[
                    matches['doj'].apply(
                        lambda value: (
                            pd.to_datetime(value, errors='coerce').date().isoformat()
                            if not pd.isna(pd.to_datetime(value, errors='coerce'))
                            else None
                        ) == target_doj
                    )
                ]
                if not doj_matches.empty:
                    matches = doj_matches

            row = matches.iloc[0].to_dict()
            red_dot_count = _first_red_dot_count(row.get('red_dot_month'), row.get('red_dot'))
            remarks = str(row.get('remarks') or '').strip()
            return {
                'base_red_dot': _format_red_dot_count(red_dot_count or 0),
                'base_detail_remarks': remarks,
                'base_summary_remark': remarks,
                'baseline_source': 'upload',
            }

    return None


def _red_dot_deduction_from_count(count):
    red_dot_count = _red_dot_count_from_value(count)
    if red_dot_count is None:
        return 0.0
    return float(red_dot_count * RED_DOT_DEDUCTION_PER_COUNT)


def _fetch_red_dot_counts(cursor, year, month):
    year_value = int(year)
    month_label = _normalize_month_label(month)
    cursor.execute("""
        SELECT LOWER(TRIM(emp_code)) AS emp_code_key,
               COALESCE(SUM(red_dot), 0) AS red_dot_count
        FROM reddot
        WHERE year = %s
          AND month = %s
        GROUP BY LOWER(TRIM(emp_code))
    """, (year_value, month_label))

    counts = {}
    for row in cursor.fetchall():
        if isinstance(row, dict):
            emp_code_key = row.get('emp_code_key')
            red_dot_count = row.get('red_dot_count')
        else:
            emp_code_key = row[0] if len(row) > 0 else None
            red_dot_count = row[1] if len(row) > 1 else 0
        if emp_code_key:
            counts[str(emp_code_key).strip().lower()] = _red_dot_count_from_value(red_dot_count) or 0
    return counts


def _red_dot_count_for_employee(red_dot_counts, emp_code):
    return red_dot_counts.get(str(emp_code or '').strip().lower(), 0)


def _format_count_value(count):
    value = _f(count, 0.0)
    if float(value).is_integer():
        return int(value)
    return value


def _absent_days_over_one_point_five(absent_days):
    return _format_count_value(max(_f(absent_days, 0.0) - 1.5, 0.0))


def _round_amount_to_whole(value):
    amount = _coerce_decimal(value)
    if amount is None:
        return 0.0
    return float(amount.quantize(Decimal('1'), rounding=ROUND_HALF_UP))


def _incentive_deduction_on_excess_leave(incentive_amount, absent_days_gt_1_5, working_days):
    working_days_decimal = _coerce_decimal(working_days)
    if working_days_decimal is None or working_days_decimal <= 0:
        return 0.0
    incentive_decimal = Decimal(str(_numeric_or_zero(incentive_amount)))
    excess_absent_days_decimal = Decimal(str(_numeric_or_zero(absent_days_gt_1_5)))
    if excess_absent_days_decimal <= 0:
        return 0.0
    deduction = (incentive_decimal / working_days_decimal) * excess_absent_days_decimal
    return _round_amount_to_whole(deduction)


def _fetch_attendance_leave_counts(cursor, year, month):
    year_value = int(year)
    month_num = month_num_from_label(_normalize_month_label(month), datetime.now().month)
    status_sql = _attendance_status_sql('a.Status')
    cursor.execute(f"""
        SELECT LOWER(TRIM(a.emp_code)) AS emp_code_key,
               COALESCE(SUM(
                   CASE
                       WHEN {status_sql} = 'L' THEN 1
                       WHEN {status_sql} = 'HD' THEN 0.5
                       ELSE 0
                   END
               ), 0) AS leave_count
        FROM attendance a
        WHERE YEAR(a.Date) = %s
          AND MONTH(a.Date) = %s
        GROUP BY LOWER(TRIM(a.emp_code))
    """, (year_value, month_num))

    counts = {}
    for row in cursor.fetchall():
        if isinstance(row, dict):
            emp_code_key = row.get('emp_code_key')
            leave_count = row.get('leave_count')
        else:
            emp_code_key = row[0] if len(row) > 0 else None
            leave_count = row[1] if len(row) > 1 else 0
        if emp_code_key:
            counts[str(emp_code_key).strip().lower()] = _format_count_value(leave_count)
    return counts


def _attendance_leave_count_for_employee(leave_counts, emp_code):
    return leave_counts.get(str(emp_code or '').strip().lower(), 0)


def _previous_incentive_period(year, month):
    year_value = int(year)
    month_label = _normalize_month_label(month)
    month_num = month_num_from_label(month_label, datetime.now().month)
    if month_num == 1:
        return year_value - 1, month_name[12], 12
    return year_value, month_name[month_num - 1], month_num - 1


def _next_incentive_period(year, month):
    year_value = int(year)
    month_label = _normalize_month_label(month)
    month_num = month_num_from_label(month_label, datetime.now().month)
    if month_num == 12:
        return year_value + 1, month_name[1], 1
    return year_value, month_name[month_num + 1], month_num + 1


def _numeric_or_zero(value):
    decimal_value = _coerce_decimal(value)
    if decimal_value is None:
        return 0.0
    return float(decimal_value)


def _normalize_nism_certificate(value):
    text = str(value or '').strip().lower()
    if text in {'yes', 'y', 'true', '1'}:
        return 'Yes'
    if text in {'no', 'n', 'false', '0'}:
        return 'No'
    return 'No'


def _amounts_from_nism(final_bonus_amount, nism_certificate):
    final_bonus = _numeric_or_zero(final_bonus_amount)
    if final_bonus < 0:
        return 0.0, final_bonus
    if _normalize_nism_certificate(nism_certificate) == 'Yes':
        return final_bonus, 0.0
    return 0.0, final_bonus


def _deduction_amount(value):
    return abs(_numeric_or_zero(value))


def _final_bonus_amount(incentive_amount, previous_incentive, red_dot_deduction, excess_leave_deduction):
    amount = (
        Decimal(str(_numeric_or_zero(incentive_amount)))
        + Decimal(str(_numeric_or_zero(previous_incentive)))
        - Decimal(str(_deduction_amount(red_dot_deduction)))
        - Decimal(str(_deduction_amount(excess_leave_deduction)))
    )
    return _round_amount_to_whole(amount)


def _fetch_current_incentive_detail_adjustments(cursor, year, month):
    year_value = int(year)
    month_label = _normalize_month_label(month)
    cursor.execute("""
        SELECT LOWER(TRIM(emp_code)) AS emp_code_key,
               red_dot_month,
               red_dot_deduction_amount
        FROM incentive_detailed_log
        WHERE year = %s
          AND month = %s
    """, (year_value, month_label))

    values = {}
    for row in cursor.fetchall():
        if isinstance(row, dict):
            emp_code_key = row.get('emp_code_key')
            red_dot_month = row.get('red_dot_month')
            red_dot_deduction_amount = row.get('red_dot_deduction_amount')
        else:
            emp_code_key = row[0] if len(row) > 0 else None
            red_dot_month = row[1] if len(row) > 1 else None
            red_dot_deduction_amount = row[2] if len(row) > 2 else None
        if not emp_code_key:
            continue

        red_dot_count = _first_red_dot_count(red_dot_month)
        red_dot_deduction_decimal = _coerce_decimal(red_dot_deduction_amount)
        values[str(emp_code_key).strip().lower()] = {
            'red_dot_month': red_dot_count,
            'red_dot_deduction_amount': (
                abs(float(red_dot_deduction_decimal))
                if red_dot_deduction_decimal is not None
                else None
            ),
        }
    return values


def _norm_name_key(value):
    return re.sub(r'\s+', ' ', str(value or '').strip().lower())


def _build_employee_key_resolver(rows):
    """Resolve any incentive row's (emp_code, emp_name) to the canonical current emp_code.

    An employee's incentive rows can end up under a different emp_code across months (e.g.
    the master emp_code was changed, or an uploaded sheet matched by name), while emp_info
    still holds the current code. The current-month listing joins emp_info to incentive rows
    by name OR code, so carry-forward / accumulation lookups must resolve prior rows the same
    way - otherwise a re-coded employee (matched by name in the current month) loses their
    previous month's carry-forward and remarks while everyone with a stable code works.

    Name resolution is only applied when a name unambiguously maps to a single current
    employee, so two different people who share a name are never merged.
    """
    code_set = set()
    name_to_codes = {}
    for row in rows or []:
        code = str(row.get('emp_code') or '').strip().lower()
        if not code:
            continue
        code_set.add(code)
        name_key = _norm_name_key(row.get('emp_name'))
        if name_key:
            name_to_codes.setdefault(name_key, set()).add(code)
    name_to_code = {
        name_key: next(iter(codes))
        for name_key, codes in name_to_codes.items()
        if len(codes) == 1
    }

    def resolve(emp_code, emp_name):
        code = str(emp_code or '').strip().lower()
        if code in code_set:
            return code
        return name_to_code.get(_norm_name_key(emp_name), code)

    return resolve


def _fetch_previous_incentive_values(cursor, year, month, resolver=None):
    prev_year, prev_month, _ = _previous_incentive_period(year, month)
    values = {}

    def _key_for(emp_code, emp_name):
        if resolver is not None:
            return resolver(emp_code, emp_name)
        return str(emp_code or '').strip().lower()

    cursor.execute("""
        SELECT LOWER(TRIM(emp_code)) AS emp_code_key,
               emp_name,
               final_bonus_amount,
               carry_forward_for_month,
               remarks,
               nism_certificate,
               incentive_amount
        FROM incentive_detailed_log
        WHERE year = %s
          AND month = %s
    """, (prev_year, prev_month))
    for row in cursor.fetchall():
        if isinstance(row, dict):
            emp_code_key = row.get('emp_code_key')
            emp_name = row.get('emp_name')
            final_bonus_amount = row.get('final_bonus_amount')
            carry_forward_for_month = row.get('carry_forward_for_month')
            remarks = row.get('remarks')
            nism_certificate = row.get('nism_certificate')
            incentive_amount = row.get('incentive_amount')
        else:
            emp_code_key = row[0] if len(row) > 0 else None
            emp_name = row[1] if len(row) > 1 else None
            final_bonus_amount = row[2] if len(row) > 2 else None
            carry_forward_for_month = row[3] if len(row) > 3 else None
            remarks = row[4] if len(row) > 4 else None
            nism_certificate = row[5] if len(row) > 5 else None
            incentive_amount = row[6] if len(row) > 6 else None
        if emp_code_key:
            values[_key_for(emp_code_key, emp_name)] = {
                'previous_final_bonus': _numeric_or_zero(final_bonus_amount),
                'previous_carry_forward': _numeric_or_zero(carry_forward_for_month),
                'previous_nism': _normalize_nism_certificate(nism_certificate),
                'previous_incentive_amount': _numeric_or_zero(incentive_amount),
                'previous_remarks': _carry_forward_remarks_for_month(
                    remarks, nism_certificate, incentive_amount
                ),
            }

    cursor.execute("""
        SELECT LOWER(TRIM(emp_code)) AS emp_code_key,
               emp_name,
               final_amount,
               remark,
               nism_certificate,
               bonus_amount
        FROM incentive
        WHERE year = %s
          AND month = %s
    """, (prev_year, prev_month))
    for row in cursor.fetchall():
        if isinstance(row, dict):
            emp_code_key = row.get('emp_code_key')
            emp_name = row.get('emp_name')
            final_amount = row.get('final_amount')
            remark = row.get('remark')
            nism_certificate = row.get('nism_certificate')
            bonus_amount = row.get('bonus_amount')
        else:
            emp_code_key = row[0] if len(row) > 0 else None
            emp_name = row[1] if len(row) > 1 else None
            final_amount = row[2] if len(row) > 2 else None
            remark = row[3] if len(row) > 3 else None
            nism_certificate = row[4] if len(row) > 4 else None
            bonus_amount = row[5] if len(row) > 5 else None
        if not emp_code_key:
            continue
        values.setdefault(_key_for(emp_code_key, emp_name), {
            'previous_final_bonus': _numeric_or_zero(final_amount),
            'previous_carry_forward': 0.0,
            'previous_nism': _normalize_nism_certificate(nism_certificate),
            'previous_incentive_amount': _numeric_or_zero(bonus_amount),
            'previous_remarks': _carry_forward_remarks_for_month(
                remark, nism_certificate, bonus_amount
            ),
        })

    return values


def _financial_year_start_year(year, month):
    """Return the calendar year of April that starts the financial year for (year, month).

    Financial year runs April -> March. Apr..Dec belong to the FY that started that
    same calendar year; Jan..Mar belong to the FY that started the previous year.
    """
    month_num = month_num_from_label(_normalize_month_label(month), datetime.now().month)
    year_value = int(year)
    return year_value if month_num >= 4 else year_value - 1


def _accumulate_carry_lines(month_entries, fy_start_period, selected_period):
    """Build the carried-forward remark block for a month by walking the financial year.

    month_entries: iterable of (period_tuple, remarks, incentive_amount, nism_certificate).
    Lines from every prior month in [fy_start_period, selected_period) accumulate in
    chronological order (exact duplicates removed) so the full April -> selected-month
    history is always reconstructed regardless of the order months were calculated.

    NISM = Yes reset (unchanged behaviour): a prior month that is NISM = Yes AND paid an
    incentive (> 0) is a reset boundary - nothing up to and including it carries into
    later months. Months with no paid incentive still carry forward.
    """
    lines = []
    seen = set()
    for period, remarks, incentive, nism in sorted(month_entries, key=lambda entry: entry[0]):
        if not all(period) or period < fy_start_period or period >= selected_period:
            continue
        for line in _extract_alpha_remark_lines(_effective_incentive_remark(remarks)):
            cleaned = line.strip()
            if not cleaned:
                continue
            dedupe_key = cleaned.lower()
            if dedupe_key in seen:
                continue
            seen.add(dedupe_key)
            lines.append(cleaned)
        if _normalize_nism_certificate(nism) == 'Yes' and _numeric_or_zero(incentive) > 0:
            lines = []
            seen = set()
    return _sequence_remark_lines(lines) if lines else ''


def _fetch_accumulated_carry_remarks(cursor, year, month, employees=None):
    """Per-employee accumulated carry-forward remarks from FY start up to (not incl.)
    the selected month, keyed by the canonical current emp_code.

    `employees` is the list of current-month row dicts (each with emp_code / emp_name).
    Prior rows are matched by emp_code OR emp_name (mirroring the detail listing) and
    resolved back to the canonical current emp_code, so an employee whose incentive rows
    drifted onto a different code still accumulates their full history."""
    year_value = int(year)
    month_label = _normalize_month_label(month)
    selected_period = _period_tuple(year_value, month_label)
    if not all(selected_period):
        return {}
    fy_start_year = _financial_year_start_year(year_value, month_label)
    fy_start_period = (fy_start_year, 4)

    resolver = _build_employee_key_resolver(employees) if employees is not None else None

    scope_sql = ""
    params = [fy_start_year, fy_start_year + 1]
    normalized_codes = []
    normalized_names = []
    if employees is not None:
        for emp in employees:
            code = str(emp.get('emp_code') or '').strip().lower()
            if code:
                normalized_codes.append(code)
            name_key = _norm_name_key(emp.get('emp_name'))
            if name_key:
                normalized_names.append(name_key)
        normalized_codes = list(dict.fromkeys(normalized_codes))
        normalized_names = list(dict.fromkeys(normalized_names))
        # An explicit-but-empty scope means "no employees" - avoid a full-table scan.
        if not normalized_codes and not normalized_names:
            return {}
        scope_terms = []
        if normalized_codes:
            scope_terms.append(
                f"LOWER(TRIM(emp_code)) IN ({','.join(['%s'] * len(normalized_codes))})"
            )
            params.extend(normalized_codes)
        if normalized_names:
            scope_terms.append(
                f"LOWER(TRIM(emp_name)) IN ({','.join(['%s'] * len(normalized_names))})"
            )
            params.extend(normalized_names)
        scope_sql = f" AND ({' OR '.join(scope_terms)})"

    def _resolve_key(raw_code, emp_name):
        if resolver is not None:
            return resolver(raw_code, emp_name)
        return str(raw_code or '').strip().lower()

    # emp_key -> { period_tuple: {'remarks', 'incentive', 'nism', 'source'} }
    records = {}

    cursor.execute(f"""
        SELECT LOWER(TRIM(emp_code)) AS emp_code_key, emp_name, year, month,
               remarks, incentive_amount, nism_certificate
        FROM incentive_detailed_log
        WHERE year IN (%s, %s){scope_sql}
    """, params)
    for row in cursor.fetchall():
        raw_code = row.get('emp_code_key')
        if not raw_code:
            continue
        period = _period_tuple(row.get('year'), row.get('month'))
        if not all(period) or period < fy_start_period or period >= selected_period:
            continue
        emp_key = _resolve_key(raw_code, row.get('emp_name'))
        records.setdefault(emp_key, {})[period] = {
            'remarks': row.get('remarks'),
            'incentive': row.get('incentive_amount'),
            'nism': row.get('nism_certificate'),
            'source': 'detail',
        }

    cursor.execute(f"""
        SELECT LOWER(TRIM(emp_code)) AS emp_code_key, emp_name, year, month,
               remark, bonus_amount, nism_certificate
        FROM incentive
        WHERE year IN (%s, %s){scope_sql}
    """, params)
    for row in cursor.fetchall():
        raw_code = row.get('emp_code_key')
        if not raw_code:
            continue
        period = _period_tuple(row.get('year'), row.get('month'))
        if not all(period) or period < fy_start_period or period >= selected_period:
            continue
        emp_key = _resolve_key(raw_code, row.get('emp_name'))
        emp_map = records.setdefault(emp_key, {})
        if period in emp_map:  # detailed_log is authoritative; summary only fills gaps
            continue
        emp_map[period] = {
            'remarks': row.get('remark'),
            'incentive': row.get('bonus_amount'),
            'nism': row.get('nism_certificate'),
            'source': 'summary',
        }

    carried = {}
    for emp_key, period_map in records.items():
        month_entries = [
            (period, entry['remarks'], entry['incentive'], entry['nism'])
            for period, entry in period_map.items()
        ]
        carried[emp_key] = _accumulate_carry_lines(month_entries, fy_start_period, selected_period)
    return carried


def _previous_incentive_value_for_employee(previous_values, emp_code, field):
    value = previous_values.get(str(emp_code or '').strip().lower(), {}).get(field, 0.0)
    return _format_count_value(value)


def _is_generated_incentive_remark(value):
    text = str(value or '').strip().lower()
    if not text:
        return False
    return (
        text.startswith('processed from ')
        and 'incentive percentage' in text
        and 'rounded to' in text
    )


def _effective_incentive_remark(value):
    text = str(value or '').strip()
    if not text:
        return ''
    if _is_generated_incentive_remark(text):
        return ''
    return text


def _period_tuple(year, month):
    try:
        year_value = int(year)
    except (TypeError, ValueError):
        return 0, 0
    month_value = month_num_from_label(_normalize_month_label(month), 0)
    return year_value, month_value


def _is_future_incentive_period(year, month, reference_now=None):
    now = reference_now or datetime.now()
    return _period_tuple(year, month) > (now.year, now.month)


def _future_incentive_period_message(reference_now=None):
    now = reference_now or datetime.now()
    return (
        f"Incentive calculation is available only for the current month and previous months. "
        f"Please choose {now.strftime('%B %Y')} or an earlier period."
    )


def _fetch_nism_history(cursor, emp_codes=None):
    normalized_emp_codes = [
        str(code).strip().lower()
        for code in (emp_codes or [])
        if str(code or '').strip()
    ]
    scope_sql = ""
    params = []
    if normalized_emp_codes:
        placeholders = ','.join(['%s'] * len(normalized_emp_codes))
        scope_sql = f" WHERE LOWER(TRIM(emp_code)) IN ({placeholders})"
        params = normalized_emp_codes

    history_by_employee = {}

    for table_name, source_priority in (('incentive', 1), ('incentive_detailed_log', 2)):
        cursor.execute(f"""
            SELECT LOWER(TRIM(emp_code)) AS emp_code_key,
                   year,
                   month,
                   nism_certificate
            FROM {table_name}
            {scope_sql}
        """, params)
        for row in cursor.fetchall():
            if isinstance(row, dict):
                emp_code_key = row.get('emp_code_key')
                row_year = row.get('year')
                row_month = row.get('month')
                nism_certificate = row.get('nism_certificate')
            else:
                emp_code_key = row[0] if len(row) > 0 else None
                row_year = row[1] if len(row) > 1 else None
                row_month = row[2] if len(row) > 2 else None
                nism_certificate = row[3] if len(row) > 3 else None

            if not emp_code_key:
                continue

            period_key = _period_tuple(row_year, row_month)
            if not all(period_key):
                continue

            employee_history = history_by_employee.setdefault(str(emp_code_key), {})
            existing = employee_history.get(period_key)
            normalized_nism = _normalize_nism_certificate(nism_certificate)
            if existing is None or source_priority >= existing[0]:
                employee_history[period_key] = (source_priority, normalized_nism)

    return history_by_employee


def _effective_nism_for_period(history_by_employee, emp_code, year, month):
    emp_key = str(emp_code or '').strip().lower()
    employee_history = history_by_employee.get(emp_key, {})
    target_period = _period_tuple(year, month)
    latest_nism = 'No'
    latest_period = (0, 0)

    for period_key, (_, nism_certificate) in employee_history.items():
        if period_key <= target_period and period_key >= latest_period:
            latest_period = period_key
            latest_nism = _normalize_nism_certificate(nism_certificate)

    return latest_nism


def _ensure_mistake_source_column(cursor):
    """Ensure the mistake table can flag where a Red Dot entry originated.

    'manual' (default) covers mistakes logged via Submit Mistake, while
    'incentive_sheet' marks Red Dots materialized from an uploaded incentive sheet.
    """
    cursor.execute("SHOW COLUMNS FROM mistake LIKE 'source'")
    if not cursor.fetchone():
        cursor.execute(
            "ALTER TABLE mistake ADD COLUMN source VARCHAR(20) NOT NULL DEFAULT 'manual'"
        )


def _ensure_red_dot_decimal_schema():
    conn = None
    cursor = None
    try:
        conn = mysql.connector.connect(**DB_CONFIG)
        cursor = conn.cursor()
        decimal_columns = (
            ('reddot', 'red_dot', 'DECIMAL(6,2) NOT NULL DEFAULT 0'),
            ('incentive', 'red_dot', 'DECIMAL(6,2) DEFAULT 0'),
            ('mistake', 'impact', 'DECIMAL(6,2) DEFAULT 0'),
        )
        for table_name, column_name, column_definition in decimal_columns:
            if check_if_table_exists(cursor, table_name):
                cursor.execute(
                    f"ALTER TABLE {table_name} MODIFY COLUMN {column_name} {column_definition}"
                )
        if check_if_table_exists(cursor, 'mistake'):
            _ensure_mistake_source_column(cursor)
        conn.commit()
    except Exception as err:
        print(f"[RED_DOT_SCHEMA_ERROR] {err}")
    finally:
        try:
            if cursor:
                cursor.close()
            if conn:
                conn.close()
        except Exception:
            pass


def _first_numeric_row_value(row, columns):
    for column in columns:
        value = row.get(column) if hasattr(row, 'get') else None
        if _coerce_decimal(value) is not None:
            return column, value
    return None, None


def _resolve_incentive_amount(row, fallback_columns=()):
    percentage_column, percentage_value = _first_numeric_row_value(row, INCENTIVE_PERCENTAGE_COLUMNS)
    if percentage_column:
        rounded_percentage = _round_incentive_percentage(percentage_value)
        return _incentive_amount_from_percentage(percentage_value), rounded_percentage

    incentive_value = row.get('incentive_amount') if hasattr(row, 'get') else None
    incentive_decimal = _coerce_decimal(incentive_value)
    if incentive_decimal is not None:
        if Decimal('0') <= incentive_decimal <= Decimal('100'):
            rounded_percentage = _round_incentive_percentage(incentive_value)
            return _incentive_amount_from_percentage(incentive_value), rounded_percentage
        return float(incentive_decimal), None

    for column in fallback_columns:
        fallback_value = row.get(column) if hasattr(row, 'get') else None
        fallback_decimal = _coerce_decimal(fallback_value)
        if fallback_decimal is not None:
            return float(fallback_decimal), None

    return 0.0, None

# Helper for Dynamic Column Labels
EMP_COLUMN_LABELS = {
    'emp_code': 'Employee Code',
    'emp_name': 'Employee Name',
    'company': 'Company',
    'doj': 'Date of Joining',
    'department': 'Department',
    'manager_code': 'Manager Code',
    'assigned_position': 'Assigned Position',
    'custom_position': 'Your Position',
    'mail': 'Office Mail ID',
    'contact': 'Contact No.',
    'dob': 'Date of Birth',
    'profile_pic': 'Profile Picture'
}

def get_emp_columns_list():
    """Returns the list of column keys from the schema dictionary."""
    return list(EMP_INFO_COLUMNS.keys())

def _get_year_list(sel_year=None):
    """Returns a list of years from cur_year-5 to cur_year+5."""
    cur_y = datetime.now().year
    # Ensure the selected year is included if it's outside the range
    start = min(cur_y - 5, sel_year - 1) if sel_year else cur_y - 5
    end = max(cur_y + 5, sel_year + 1) if sel_year else cur_y + 5
    return list(range(start, end + 1))

ATTENDANCE_SCHEMA_READY = False
ATTENDANCE_SCHEMA_CHECKED = False
LEAVE_SUMMARY_SCHEMA_READY = False
LEAVE_SUMMARY_SCHEMA_CHECKED = False
CORE_SCHEMA_CHECKED = False
REQUEST_WORKFLOW_SCHEMA_READY = False
REQUEST_WORKFLOW_SCHEMA_CHECKED = False
REQUEST_WORKFLOW_ID_COLUMN = None
PROFILE_PICTURE_MIGRATION_CHECKED = False

def _normalize_attendance_status(status):
    value = (status or '').strip()
    if not value:
        return ''

    cleaned = value.upper().replace('-', ' ').replace('_', ' ')
    cleaned = ' '.join(cleaned.split())
    mapping = {
        'P': 'P',
        'PRESENT': 'P',
        'L': 'L',
        'LEAVE': 'L',
        'HD': 'HD',
        'HALF DAY': 'HD',
        'HALFDAY': 'HD',
        'WFH': 'WFH',
        'WORK FROM HOME': 'WFH',
        'HO': 'HO',
        'HOLIDAY': 'HO',
    }
    return mapping.get(cleaned, cleaned)

def _normalize_attendance_records(records, key):
    for record in records:
        record[key] = _normalize_attendance_status(record.get(key))
    return records

def _attendance_status_sql(column_name):
    return f"""CASE
        WHEN UPPER(REPLACE(REPLACE(TRIM({column_name}), '-', ' '), '_', ' ')) IN ('P', 'PRESENT') THEN 'P'
        WHEN UPPER(REPLACE(REPLACE(TRIM({column_name}), '-', ' '), '_', ' ')) IN ('L', 'LEAVE') THEN 'L'
        WHEN UPPER(REPLACE(REPLACE(TRIM({column_name}), '-', ' '), '_', ' ')) IN ('HD', 'HALF DAY', 'HALFDAY') THEN 'HD'
        WHEN UPPER(REPLACE(REPLACE(TRIM({column_name}), '-', ' '), '_', ' ')) IN ('WFH', 'WORK FROM HOME') THEN 'WFH'
        WHEN UPPER(REPLACE(REPLACE(TRIM({column_name}), '-', ' '), '_', ' ')) IN ('HO', 'HOLIDAY') THEN 'HO'
        ELSE UPPER(TRIM({column_name}))
    END"""

# -------------------- Super Admin: company scoping helpers --------------------
SUPER_ADMIN_DEFAULT_COMPANY = 'MegaServe'
SUPER_ADMIN_ALL = 'All'

def _is_super_admin():
    """A Super Admin logs in with role normalized to 'admin' but is flagged at login."""
    return bool(session.get('is_super_admin'))

def get_selected_company():
    """Resolve the Super Admin's currently selected company.

    Defaults to 'MegaServe'. Returns 'All' when the user chose to view every company.
    The choice is persisted in the session so it sticks across pages.
    """
    sc = (request.args.get('company') or session.get('selected_company') or SUPER_ADMIN_DEFAULT_COMPANY).strip()
    session['selected_company'] = sc
    return sc

def super_admin_company_filter(company_column='e.company'):
    """Return (sql_fragment, params) that scopes a query to the selected company.

    Yields an empty fragment when the user is not a Super Admin or chose 'All',
    so it can be appended to any WHERE clause unconditionally.
    """
    if not _is_super_admin():
        return '', []
    sc = get_selected_company()
    if sc == SUPER_ADMIN_ALL:
        return '', []
    # Compare case-insensitively so the stored company casing doesn't have to match
    # the picker selection (e.g. 'megaserve' == 'MegaServe').
    return (f" AND UPPER(COALESCE(NULLIF(TRIM({company_column}), ''), '{SUPER_ADMIN_DEFAULT_COMPANY}')) = UPPER(%s)", [sc])

def _elevated_role_predicate(role_col):
    """SQL boolean that is TRUE when `role_col` holds an elevated (non-user) login role.

    Covers Super Admin / Admin / Manager plus every staff-team alias that logs in with
    management privileges. Only genuine 'user' logins (and people with no login) are kept
    on the employee roster. Kept in one place so the roster filter and any future callers
    stay in sync.
    """
    return (
        f"(LOWER(TRIM({role_col})) LIKE '%admin%'"
        f" OR LOWER(TRIM({role_col})) LIKE '%manager%'"
        f" OR LOWER(TRIM({role_col})) IN "
        "('mgr','datateam','data team','backteam','back team','techteam','tech team',"
        "'super_admin','super admin','superadmin','administrator'))"
    )

def employee_roster_filter(emp_code_column='emp_info.emp_code'):
    """Return (join_sql, where_sql) that hides management logins from employee listings.

    Super Admin / Admin / Manager accounts are not real employees on the roster and must
    never surface in the attendance/employee sections -- only genuine 'user' role people
    (and roster rows with no login at all) should show.

    An emp_info row is hidden when it maps to an elevated (Super Admin / Admin / Manager)
    login by emp_code OR email OR name -- this catches management even when their employee
    emp_code drifts from their login emp_code. CRUCIALLY, a row is never hidden if it has
    its OWN non-elevated ('user') login: that proves it is a real employee, so a manager who
    merely shares a name can't knock it off the roster. The where fragment is self-contained
    (already wrapped in parentheses) so it can be AND-ed into any WHERE clause; the join
    fragment is empty, kept only for call-site compatibility.
    """
    join = ""
    where = (
        f" (LOWER(TRIM({emp_code_column})) NOT IN ("
        " SELECT LOWER(TRIM(ei.emp_code)) FROM emp_info ei"
        " JOIN user _mu ON ("
        "   LOWER(TRIM(_mu.emp_code)) = LOWER(TRIM(ei.emp_code))"
        "   OR (TRIM(COALESCE(_mu.pmail, '')) <> '' AND LOWER(TRIM(_mu.pmail)) = LOWER(TRIM(COALESCE(ei.mail, ''))))"
        "   OR (TRIM(COALESCE(_mu.emp_name, '')) <> '' AND LOWER(TRIM(_mu.emp_name)) = LOWER(TRIM(COALESCE(ei.emp_name, ''))))"
        " )"
        f" WHERE {_elevated_role_predicate('_mu.Role')}"
        "   AND NOT EXISTS ("
        "     SELECT 1 FROM user _su"
        "     WHERE LOWER(TRIM(_su.emp_code)) = LOWER(TRIM(ei.emp_code))"
        f"       AND NOT {_elevated_role_predicate('_su.Role')}"
        "   )"
        " ))"
    )
    return join, where

def reconcile_emp_info_from_status(conn=None):
    """Create emp_info rows for genuine 'user'-role people who exist in `status`/`user`
    but not `emp_info`.

    The DB triggers add a `status` row automatically whenever someone is inserted into the
    `doj` table, and users are created via the Add-User flow. As a result a real employee
    can end up with a `user` login and a `status` row but NO `emp_info` record -- so they
    show in the Users / Status sections yet stay invisible in the Employee, Attendance and
    Leave sections, which all read from `emp_info`.

    We only materialize people whose OWN login role is a plain 'user' (never Super Admin /
    Admin / Manager), and we skip anyone whose name already exists on the roster -- so this
    can never pull management accounts or duplicate an existing employee onto the roster.
    Idempotent and safe to call on request: when there's nothing to reconcile it is just a
    cheap SELECT.
    """
    own_conn = conn is None
    try:
        if own_conn:
            conn = mysql.connector.connect(**DB_CONFIG)
        # Read the orphans first. This must be a separate statement from the emp_info
        # INSERT: emp_info has an AFTER INSERT trigger that writes to `status`, and MySQL
        # forbids that trigger from firing while the same statement is reading `status`
        # (error 1442). Insert with plain VALUES afterwards to sidestep it.
        rcur = conn.cursor(dictionary=True)
        rcur.execute(
            f"""
            SELECT s.emp_code AS emp_code,
                   COALESCE(NULLIF(TRIM(s.emp_name), ''), NULLIF(TRIM(u.emp_name), ''), s.emp_code) AS emp_name,
                   NULLIF(TRIM(u.pmail), '') AS mail,
                   s.doj AS doj
            FROM status s
            JOIN user u ON LOWER(TRIM(u.emp_code)) = LOWER(TRIM(s.emp_code))
                       AND NOT {_elevated_role_predicate('u.Role')}
            LEFT JOIN emp_info e ON LOWER(TRIM(e.emp_code)) = LOWER(TRIM(s.emp_code))
            WHERE e.emp_code IS NULL
              AND TRIM(COALESCE(s.emp_code, '')) <> ''
              AND (s.is_deleted IS NULL OR s.is_deleted = 0)
              AND NOT EXISTS (
                    SELECT 1 FROM emp_info e2
                    WHERE TRIM(COALESCE(s.emp_name, '')) <> ''
                      AND LOWER(TRIM(e2.emp_name)) = LOWER(TRIM(s.emp_name))
              )
            """
        )
        orphans = rcur.fetchall()
        rcur.close()

        if orphans:
            wcur = conn.cursor()
            for o in orphans:
                try:
                    # Carry doj through so the emp_info AFTER-INSERT trigger keeps the
                    # existing status row's date instead of nulling it.
                    wcur.execute(
                        "INSERT INTO emp_info (emp_code, emp_name, mail, company, doj) "
                        "VALUES (%s, %s, %s, %s, %s)",
                        (o['emp_code'], o['emp_name'], o['mail'], SUPER_ADMIN_DEFAULT_COMPANY, o['doj'])
                    )
                except Exception as ie:
                    print(f"[emp_info_reconcile_row_error] {o.get('emp_code')}: {ie}")
            conn.commit()
            wcur.close()
    except Exception as e:
        print(f"[emp_info_reconcile_error] {e}")
    finally:
        if own_conn and conn is not None:
            conn.close()

def get_company_list(cursor):
    """Distinct company list for the picker: 'All' first, then companies (MegaServe ensured)."""
    cursor.execute(
        "SELECT DISTINCT COALESCE(NULLIF(TRIM(company), ''), %s) AS company "
        "FROM emp_info ORDER BY company",
        (SUPER_ADMIN_DEFAULT_COMPANY,)
    )
    companies = [r['company'] for r in cursor.fetchall()]
    # Ensure MegaServe is present (case-insensitively) so it can be the default pick.
    if not any(c.lower() == SUPER_ADMIN_DEFAULT_COMPANY.lower() for c in companies):
        companies.insert(0, SUPER_ADMIN_DEFAULT_COMPANY)
    return [SUPER_ADMIN_ALL] + companies

def _coerce_datetime(value):
    if value in (None, ''):
        return None

    if isinstance(value, datetime):
        return value

    if isinstance(value, date):
        return datetime.combine(value, datetime.min.time())

    if isinstance(value, str):
        cleaned = value.strip()
        for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d", "%d/%m/%Y %H:%M:%S", "%d/%m/%Y"):
            try:
                return datetime.strptime(cleaned, fmt)
            except ValueError:
                continue
    return None


def _normalize_request_status(value, default='Pending'):
    cleaned = (str(value or '')).strip()
    if not cleaned:
        return default

    mapping = {
        'pending': 'Pending',
        'approved': 'Approved',
        'accepted': 'Approved',
        'rejected': 'Rejected',
        'cancelled': 'Rejected',
    }
    return mapping.get(cleaned.lower(), default)


def _request_is_pending(record):
    if not record:
        return False
    return _normalize_request_status(record.get('status')) == 'Pending'


def _request_manager_pending(record):
    if not record:
        return False
    return _normalize_request_status(record.get('manager_action')) == 'Pending'


def _request_admin_pending(record):
    if not record:
        return False
    return _normalize_request_status(record.get('admin_action')) == 'Pending'


def _request_cancelled_by_user(record):
    if not record:
        return False

    status = _normalize_request_status(record.get('status'))
    admin_action = _normalize_request_status(record.get('admin_action'))
    admin_remark = (record.get('admin_remark') or '').strip().lower()
    return status == 'Rejected' and admin_action == 'Pending' and admin_remark == 'cancelled by employee'


def _request_workflow_integer_column(column_info):
    if not column_info:
        return False
    column_type = _request_workflow_column_type(column_info)
    return any(
        int_type in column_type
        for int_type in ('bigint', 'int', 'mediumint', 'smallint', 'tinyint')
    )


def _request_workflow_column_name(column_info):
    if isinstance(column_info, dict):
        return column_info.get('Field') or column_info.get('field')
    return column_info[0]


def _request_workflow_column_extra(column_info):
    if isinstance(column_info, dict):
        return column_info.get('Extra') or column_info.get('extra') or ''
    return column_info[5] if len(column_info) > 5 else ''


def _request_workflow_column_type(column_info):
    if not column_info:
        return ''
    if isinstance(column_info, dict):
        return str(column_info.get('Type') or column_info.get('type') or '').lower()
    return str(column_info[1]).lower()


def _request_workflow_quoted_column(column_name):
    if not column_name or not re.fullmatch(r'[A-Za-z0-9_]+', str(column_name)):
        raise ValueError('Invalid request identifier column.')
    return f"`{column_name}`"


def _request_workflow_find_id_column(cursor, existing_columns=None):
    existing_columns = existing_columns or get_existing_columns(cursor, 'user_requests')

    for column_name in ('id', 'request_id', 'req_id', 'user_request_id'):
        column_info = existing_columns.get(column_name)
        if _request_workflow_integer_column(column_info):
            return _request_workflow_column_name(column_info)

    cursor.execute("SHOW INDEX FROM user_requests WHERE Key_name = 'PRIMARY'")
    primary_rows = cursor.fetchall()
    if len(primary_rows) == 1:
        row = primary_rows[0]
        primary_column = row.get('Column_name') if isinstance(row, dict) else row[4]
        column_info = existing_columns.get(str(primary_column).lower())
        if _request_workflow_integer_column(column_info):
            return _request_workflow_column_name(column_info)

    for column_info in existing_columns.values():
        if (
            _request_workflow_integer_column(column_info)
            and 'auto_increment' in str(_request_workflow_column_extra(column_info)).lower()
        ):
            return _request_workflow_column_name(column_info)

    return None


def _request_workflow_has_auto_increment(existing_columns):
    for column_info in existing_columns.values():
        if 'auto_increment' in str(_request_workflow_column_extra(column_info)).lower():
            return True
    return False


def _ensure_request_workflow_id_column(cursor, existing_columns):
    id_column = _request_workflow_find_id_column(cursor, existing_columns)
    if id_column:
        return id_column

    if 'id' not in existing_columns:
        cursor.execute("ALTER TABLE user_requests ADD COLUMN id INT NULL FIRST")
        cursor.execute("SET @request_rownum := 0")
        cursor.execute("""
            UPDATE user_requests
            SET id = (@request_rownum := @request_rownum + 1)
            WHERE id IS NULL
        """)

        cursor.execute("SHOW INDEX FROM user_requests WHERE Key_name = 'PRIMARY'")
        has_primary_key = cursor.fetchone() is not None
        if has_primary_key:
            cursor.execute("ALTER TABLE user_requests ADD UNIQUE KEY uq_user_requests_id (id)")
        else:
            cursor.execute("ALTER TABLE user_requests ADD PRIMARY KEY (id)")

        if not _request_workflow_has_auto_increment(existing_columns):
            cursor.execute("ALTER TABLE user_requests MODIFY COLUMN id INT NOT NULL AUTO_INCREMENT")
        else:
            cursor.execute("ALTER TABLE user_requests MODIFY COLUMN id INT NOT NULL")

        existing_columns = get_existing_columns(cursor, 'user_requests')

    return _request_workflow_find_id_column(cursor, existing_columns)


def _request_workflow_id_column():
    global REQUEST_WORKFLOW_ID_COLUMN
    if REQUEST_WORKFLOW_ID_COLUMN:
        return REQUEST_WORKFLOW_ID_COLUMN

    conn = None
    cursor = None
    try:
        conn = mysql.connector.connect(**DB_CONFIG)
        cursor = conn.cursor()
        if not check_if_table_exists(cursor, 'user_requests'):
            return None
        REQUEST_WORKFLOW_ID_COLUMN = _request_workflow_find_id_column(cursor)
        return REQUEST_WORKFLOW_ID_COLUMN
    except mysql.connector.Error as err:
        print(f"[request_workflow_id_column_error] {err}")
        return None
    finally:
        try:
            if cursor:
                cursor.close()
            if conn:
                conn.close()
        except Exception:
            pass


def _normalize_request_row(record):
    if not record:
        return record

    if record.get('id') is None:
        for column_name in (
            REQUEST_WORKFLOW_ID_COLUMN,
            'request_id',
            'req_id',
            'user_request_id',
        ):
            if column_name and record.get(column_name) is not None:
                record['id'] = record.get(column_name)
                break

    record['request_title'] = (record.get('request_title') or 'Untitled Request').strip() or 'Untitled Request'
    record['request_description'] = (record.get('request_description') or '').strip()

    manager_action = _normalize_request_status(record.get('manager_action'))
    admin_action = _normalize_request_status(record.get('admin_action'))
    final_status = _normalize_request_status(record.get('status'))
    if admin_action in ('Approved', 'Rejected'):
        final_status = admin_action

    record['manager_action'] = manager_action
    record['admin_action'] = admin_action
    record['status'] = final_status
    record['manager_approved_by'] = (record.get('manager_approved_by') or '').strip()
    record['manager_remark'] = (record.get('manager_remark') or '').strip()
    record['admin_approved_by'] = (record.get('admin_approved_by') or '').strip()
    record['admin_remark'] = (record.get('admin_remark') or '').strip()
    record['action_by'] = (record.get('action_by') or '').strip()
    record['created_at'] = _coerce_datetime(record.get('created_at')) or _coerce_datetime(record.get('action_date'))
    record['action_date'] = _coerce_datetime(record.get('action_date'))
    return record


def _normalize_request_rows(records):
    for record in records:
        _normalize_request_row(record)
    return records


def _filter_visible_request_queue(records):
    visible = []
    for record in records or []:
        _normalize_request_row(record)
        if _request_cancelled_by_user(record):
            continue
        visible.append(record)
    return visible


def _ensure_attendance_schema():
    global ATTENDANCE_SCHEMA_READY, ATTENDANCE_SCHEMA_CHECKED
    if ATTENDANCE_SCHEMA_CHECKED:
        return

    conn = None
    cursor = None
    try:
        conn = mysql.connector.connect(**DB_CONFIG)
        cursor = conn.cursor(dictionary=True, buffered=True)

        cursor.execute("SHOW TABLES LIKE 'attendance'")
        if not cursor.fetchone():
            ATTENDANCE_SCHEMA_READY = True
            return

        cursor.execute("SHOW COLUMNS FROM attendance LIKE 'id'")
        has_id = cursor.fetchone() is not None
        if not has_id:
            cursor.execute("SHOW INDEX FROM attendance WHERE Key_name = 'PRIMARY'")
            has_primary = cursor.fetchone() is not None
            if has_primary:
                cursor.execute(
                    "ALTER TABLE attendance ADD COLUMN id BIGINT NOT NULL AUTO_INCREMENT UNIQUE FIRST"
                )
            else:
                cursor.execute(
                    "ALTER TABLE attendance ADD COLUMN id BIGINT NOT NULL AUTO_INCREMENT PRIMARY KEY FIRST"
                )

        cursor.execute(f"""
            UPDATE attendance
            SET Status = {_attendance_status_sql('Status')},
                Month = DATE_FORMAT(`Date`, '%M'),
                Year = YEAR(`Date`)
            WHERE `Date` IS NOT NULL
        """)

        cursor.execute("""
            DELETE a1 FROM attendance a1
            JOIN attendance a2
              ON LOWER(a1.emp_code) = LOWER(a2.emp_code)
             AND a1.Date = a2.Date
             AND a1.id < a2.id
        """)

        cursor.execute("SHOW INDEX FROM attendance WHERE Key_name = 'uq_attendance_emp_date'")
        if cursor.fetchone() is None:
            cursor.execute(
                "ALTER TABLE attendance ADD UNIQUE KEY uq_attendance_emp_date (emp_code, Date)"
            )

        conn.commit()
        ATTENDANCE_SCHEMA_READY = True
    except mysql.connector.Error as err:
        if conn:
            conn.rollback()
        print(f"[ATTENDANCE_SCHEMA_ERROR] {err}")
    finally:
        ATTENDANCE_SCHEMA_CHECKED = True
        if cursor:
            cursor.close()
        if conn:
            conn.close()

def _ensure_leave_summary_schema():
    global LEAVE_SUMMARY_SCHEMA_READY, LEAVE_SUMMARY_SCHEMA_CHECKED
    if LEAVE_SUMMARY_SCHEMA_CHECKED:
        return LEAVE_SUMMARY_SCHEMA_READY

    conn = None
    cursor = None
    try:
        conn = mysql.connector.connect(**DB_CONFIG)
        cursor = conn.cursor(dictionary=True)
        # Ensure EVERY column the leave-balance / check-balance queries read or write.
        # Previously only manual_override/manual_fields were guarded here, and the PL/CL
        # split columns were relied upon from the startup migration in db_schema_setup.py.
        # When that startup migration didn't run (or failed), production hit an
        # "Unknown column 'opening_pl'" error and the Check Balance page returned a 500.
        # Guarding them here (idempotent) makes the page self-heal regardless of how the
        # process was started.
        required_columns = [
            ('opening_pl',      'DECIMAL(5,1) DEFAULT 0'),
            ('opening_cl',      'DECIMAL(5,1) DEFAULT 0'),
            ('accrued_pl',      'DECIMAL(5,1) DEFAULT 0'),
            ('accrued_cl',      'DECIMAL(5,1) DEFAULT 0'),
            ('closing_pl',      'DECIMAL(5,1) DEFAULT 0'),
            ('closing_cl',      'DECIMAL(5,1) DEFAULT 0'),
            ('manual_override', 'TINYINT(1) DEFAULT 0'),
            ('manual_fields',   'TEXT NULL'),
        ]
        for col_name, col_def in required_columns:
            cursor.execute("SHOW COLUMNS FROM leave_summary LIKE %s", (col_name,))
            if not cursor.fetchone():
                cursor.execute(f"ALTER TABLE leave_summary ADD COLUMN {col_name} {col_def}")
        conn.commit()
        LEAVE_SUMMARY_SCHEMA_READY = True
    except mysql.connector.Error as err:
        print(f"[leave_summary_schema_error] {err}")
        LEAVE_SUMMARY_SCHEMA_READY = False
    finally:
        LEAVE_SUMMARY_SCHEMA_CHECKED = True
        try:
            if cursor:
                cursor.close()
            if conn:
                conn.close()
        except Exception:
            pass
    return LEAVE_SUMMARY_SCHEMA_READY


def _ensure_request_workflow_schema():
    global REQUEST_WORKFLOW_SCHEMA_READY, REQUEST_WORKFLOW_SCHEMA_CHECKED, REQUEST_WORKFLOW_ID_COLUMN
    if REQUEST_WORKFLOW_SCHEMA_CHECKED and REQUEST_WORKFLOW_SCHEMA_READY:
        return bool(_request_workflow_id_column())

    safe_column_definitions = {
        'emp_code': 'VARCHAR(10) NULL',
        'emp_name': 'VARCHAR(100) NULL',
        'request_title': 'VARCHAR(255) NULL',
        'request_description': 'TEXT NULL',
        'manager_action': "VARCHAR(20) DEFAULT 'Pending'",
        'manager_approved_by': 'VARCHAR(100) DEFAULT NULL',
        'manager_remark': 'TEXT NULL',
        'admin_action': "VARCHAR(20) DEFAULT 'Pending'",
        'admin_approved_by': 'VARCHAR(100) DEFAULT NULL',
        'admin_remark': 'TEXT NULL',
        'status': "VARCHAR(20) DEFAULT 'Pending'",
        'action_by': 'VARCHAR(100) DEFAULT NULL',
        'action_date': 'DATETIME DEFAULT NULL',
        'created_at': 'TIMESTAMP NULL DEFAULT CURRENT_TIMESTAMP',
    }

    conn = None
    cursor = None
    try:
        conn = mysql.connector.connect(**DB_CONFIG)
        cursor = conn.cursor()

        if not check_if_table_exists(cursor, 'user_requests'):
            cursor.execute(get_user_requests_schema_sql())

        existing_columns = get_existing_columns(cursor, 'user_requests')
        if 'id' not in existing_columns:
            try:
                REQUEST_WORKFLOW_ID_COLUMN = _ensure_request_workflow_id_column(cursor, existing_columns)
            except mysql.connector.Error as id_err:
                print(f"[request_workflow_add_id_error] {id_err}")
                conn.rollback()
                existing_columns = get_existing_columns(cursor, 'user_requests')
                REQUEST_WORKFLOW_ID_COLUMN = _request_workflow_find_id_column(cursor, existing_columns)
                if not REQUEST_WORKFLOW_ID_COLUMN:
                    raise
            else:
                existing_columns = get_existing_columns(cursor, 'user_requests')
        else:
            REQUEST_WORKFLOW_ID_COLUMN = _request_workflow_find_id_column(cursor, existing_columns)

        for column_name, definition in safe_column_definitions.items():
            if column_name in existing_columns:
                continue
            try:
                cursor.execute(f"ALTER TABLE user_requests ADD COLUMN {column_name} {definition}")
            except mysql.connector.Error as add_err:
                print(f"[request_workflow_add_column_error] {column_name}: {add_err}")
                conn.rollback()
                existing_columns = get_existing_columns(cursor, 'user_requests')
                if column_name not in existing_columns:
                    raise
            else:
                existing_columns[column_name] = None

        # Use VARCHAR for workflow states so legacy enum values such as
        # Accepted can be normalized without MySQL rejecting the update.
        for column_name in ('manager_action', 'admin_action', 'status'):
            try:
                cursor.execute(
                    f"ALTER TABLE user_requests MODIFY COLUMN {column_name} "
                    "VARCHAR(20) DEFAULT 'Pending'"
                )
            except mysql.connector.Error as modify_err:
                print(f"[request_workflow_status_column_warning] {column_name}: {modify_err}")
                conn.rollback()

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
        conn.commit()

        optional_modifications = [
            (
                'manager_action',
                "ALTER TABLE user_requests MODIFY COLUMN manager_action "
                "VARCHAR(20) DEFAULT 'Pending'",
            ),
            (
                'admin_action',
                "ALTER TABLE user_requests MODIFY COLUMN admin_action "
                "VARCHAR(20) DEFAULT 'Pending'",
            ),
            (
                'status',
                "ALTER TABLE user_requests MODIFY COLUMN status "
                "VARCHAR(20) DEFAULT 'Pending'",
            ),
            ('manager_approved_by', "ALTER TABLE user_requests MODIFY COLUMN manager_approved_by VARCHAR(100) DEFAULT NULL"),
            ('admin_approved_by', "ALTER TABLE user_requests MODIFY COLUMN admin_approved_by VARCHAR(100) DEFAULT NULL"),
            ('action_by', "ALTER TABLE user_requests MODIFY COLUMN action_by VARCHAR(100) DEFAULT NULL"),
            ('action_date', "ALTER TABLE user_requests MODIFY COLUMN action_date DATETIME DEFAULT NULL"),
            ('created_at', "ALTER TABLE user_requests MODIFY COLUMN created_at TIMESTAMP NULL DEFAULT CURRENT_TIMESTAMP"),
        ]

        for column_name, sql in optional_modifications:
            try:
                cursor.execute(sql)
            except mysql.connector.Error as modify_err:
                print(f"[request_workflow_modify_column_warning] {column_name}: {modify_err}")
                conn.rollback()

        REQUEST_WORKFLOW_SCHEMA_READY = _request_workflow_columns_available(cursor)
        conn.commit()
    except mysql.connector.Error as err:
        if conn:
            conn.rollback()
        print(f"[request_workflow_schema_error] {err}")
        REQUEST_WORKFLOW_SCHEMA_READY = False
    finally:
        REQUEST_WORKFLOW_SCHEMA_CHECKED = True
        try:
            if cursor:
                cursor.close()
            if conn:
                conn.close()
        except Exception:
            pass

    return REQUEST_WORKFLOW_SCHEMA_READY


def _request_workflow_columns_available(existing_cursor=None):
    global REQUEST_WORKFLOW_ID_COLUMN
    required_columns = {
        'emp_code', 'emp_name', 'request_title', 'request_description',
        'manager_action', 'manager_approved_by', 'manager_remark',
        'admin_action', 'admin_approved_by', 'admin_remark',
        'status', 'action_by', 'action_date', 'created_at',
    }

    conn = None
    cursor = existing_cursor
    try:
        if cursor is None:
            conn = mysql.connector.connect(**DB_CONFIG)
            cursor = conn.cursor()
        if not check_if_table_exists(cursor, 'user_requests'):
            return False
        existing_columns = set(get_existing_columns(cursor, 'user_requests').keys())
        missing_columns = sorted(required_columns - existing_columns)
        if missing_columns:
            print(f"[request_workflow_schema_missing] {', '.join(missing_columns)}")
            return False
        REQUEST_WORKFLOW_ID_COLUMN = _request_workflow_find_id_column(cursor)
        if not REQUEST_WORKFLOW_ID_COLUMN:
            print("[request_workflow_schema_missing] numeric request identifier column")
            return False
        return True
    except mysql.connector.Error as err:
        print(f"[request_workflow_schema_check_error] {err}")
        return False
    finally:
        try:
            if cursor and existing_cursor is None:
                cursor.close()
            if conn:
                conn.close()
        except Exception:
            pass


def _request_workflow_ready():
    if _ensure_request_workflow_schema():
        return True

    # Production databases can reject harmless MODIFY COLUMN migrations even
    # when the workflow columns already exist. In that case, keep the page and
    # reviewer actions available instead of bouncing users to the dashboard.
    return _request_workflow_columns_available()

def _is_safe_url(target):
    ref_url = urlparse(request.host_url)
    test_url = urlparse(urljoin(request.host_url, target))
    return test_url.scheme in ('http', 'https') and ref_url.netloc == test_url.netloc

def redirect_back(default_endpoint, **values):
    target = request.form.get('next') or request.args.get('next') or request.referrer
    if target and _is_safe_url(target):
        return redirect(target)
    return redirect(url_for(default_endpoint, **values))

app = Flask(__name__)
app.secret_key = APP_CONFIG['SECRET_KEY']
app.permanent_session_lifetime = timedelta(days=30)

# Behind Cloud Run / a TLS-terminating proxy the app receives requests over http
# internally, so url_for(..., _external=True) would build http:// links (triggering
# the browser "not secure" warning on email action links). Trust the proxy's
# X-Forwarded-Proto/Host headers and prefer https so all external URLs are https://.
from werkzeug.middleware.proxy_fix import ProxyFix
app.config['PREFERRED_URL_SCHEME'] = 'https'
app.wsgi_app = ProxyFix(app.wsgi_app, x_proto=1, x_host=1)

app.register_blueprint(auth_bp)


def _ensure_core_schema():
    global CORE_SCHEMA_CHECKED
    if CORE_SCHEMA_CHECKED:
        return

    try:
        create_tables()
        _ensure_profile_picture_migration()
        _ensure_red_dot_decimal_schema()
        CORE_SCHEMA_CHECKED = True
    except Exception as err:
        print(f"[CORE_SCHEMA_ERROR] {err}")


@app.before_request
def _normalize_session_context():
    _ensure_core_schema()

    session_role = session.get('role')
    if session_role is not None:
        normalized_role = normalize_role(session_role)
        if normalized_role != session_role:
            session['role'] = normalized_role

        if normalized_role == 'manager' and not session.get('manager_code'):
            session['manager_code'] = session.get('emp_code')
        elif normalized_role in ('admin', 'super_admin'):
            session['manager_code'] = None

UPLOAD_FOLDER = 'uploads'
PROFILE_PIC_FOLDER = os.path.join('static', 'uploads', 'profile_pics')
os.makedirs(PROFILE_PIC_FOLDER, exist_ok=True)
template_path = 'static/temp/incentive.xlsx'


def _is_db_profile_pic(stored_value):
    return bool(stored_value) and str(stored_value).startswith('db:')


def _profile_pic_marker(filename=None):
    stamp = int(datetime.now().timestamp())
    safe_name = secure_filename(filename or 'profile')
    return f"db:{stamp}:{safe_name}"


def _legacy_profile_pic_abs_path(stored_value):
    if not stored_value:
        return None
    return os.path.join('static', str(stored_value).replace('/', os.sep))


def _profile_picture_url(emp_code, stored_value):
    if not stored_value or not emp_code:
        return None
    if _is_db_profile_pic(stored_value):
        return url_for('serve_profile_picture', emp_code=emp_code, v=stored_value)
    return url_for('static', filename=stored_value)


def _ensure_profile_picture_migration():
    global PROFILE_PICTURE_MIGRATION_CHECKED
    if PROFILE_PICTURE_MIGRATION_CHECKED:
        return

    conn = None
    cur = None
    write_cur = None
    try:
        conn = mysql.connector.connect(**DB_CONFIG)
        cur = conn.cursor(dictionary=True, buffered=True)
        cur.execute("""
            SELECT emp_code, profile_pic
            FROM emp_info
            WHERE profile_pic IS NOT NULL AND profile_pic <> '' AND profile_pic NOT LIKE 'db:%'
        """)
        rows = cur.fetchall() or []
        if not rows:
            PROFILE_PICTURE_MIGRATION_CHECKED = True
            return

        write_cur = conn.cursor()
        migrated_any = False
        for row in rows:
            stored_value = row.get('profile_pic')
            legacy_path = _legacy_profile_pic_abs_path(stored_value)
            if not legacy_path or not os.path.exists(legacy_path):
                continue

            with open(legacy_path, 'rb') as image_file:
                image_data = image_file.read()

            filename = os.path.basename(legacy_path)
            content_type = mimetypes.guess_type(filename)[0] or 'application/octet-stream'
            marker = _profile_pic_marker(filename)

            write_cur.execute("""
                INSERT INTO profile_picture_store (emp_code, filename, content_type, image_data)
                VALUES (%s, %s, %s, %s)
                ON DUPLICATE KEY UPDATE
                    filename = VALUES(filename),
                    content_type = VALUES(content_type),
                    image_data = VALUES(image_data)
            """, (row['emp_code'], filename, content_type, image_data))
            write_cur.execute("UPDATE emp_info SET profile_pic = %s WHERE emp_code = %s", (marker, row['emp_code']))
            migrated_any = True

        if migrated_any:
            conn.commit()
        PROFILE_PICTURE_MIGRATION_CHECKED = True
    except Exception as err:
        print(f"[PROFILE_PIC_MIGRATION_ERROR] {err}")
    finally:
        if cur:
            cur.close()
        if write_cur:
            write_cur.close()
        if conn:
            conn.close()

# Jinja filter: display clean leave decimals (9.0→9, 9.5→9.5)
@app.template_filter('fmt_leave')
def fmt_leave_filter(value):
    try:
        v = float(value)
        return int(v) if v == int(v) else v
    except (TypeError, ValueError):
        return value

def _leave_ts():
    # Uses your Flask SECRET_KEY; set a distinct salt for this purpose
    secret = app.config.get('SECRET_KEY', 'change-me')
    return URLSafeTimedSerializer(secret_key=secret, salt='leave-email-action')

def build_leave_action_url(leave_id: int, action: str, role: str = 'admin'):
    """Create a signed, time-limited URL for email Approve/Reject buttons.

    The token encodes WHICH side (manager or admin) the recipient acts as, so
    one click records only that side's approval and never finalizes alone.
    """
    token = _leave_ts().dumps({
        'id': int(leave_id),
        'action': action.lower(),
        'role': (role or 'admin').lower(),
    })
    return url_for('leave_email_action', token=token, _external=True)

# -------------------- adduser --------------------
@app.route('/add_user', methods=['POST'])
def add_user():
    """Add user - restricted by role. Admin can add anyone, Manager can only add for their employees"""
    from werkzeug.security import generate_password_hash
    
    # Get form data
    emp_code = (request.form.get('emp_code') or '').strip()
    emp_name = (request.form.get('emp_name') or '').strip()
    pmail = (request.form.get('pmail') or '').strip().lower()
    role = (request.form.get('role') or '').strip()
    password = (request.form.get('password') or '').strip()

    try:
        # Validate required fields
        if not all([emp_code, emp_name, pmail, role, password]):
            flash("All fields (emp_code, name, email, role, password) are required.", "error")
            return redirect(url_for('dashboard'))
        
        # Validate email format
        import re
        email_pattern = r'^[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$'
        if not re.match(email_pattern, pmail):
            flash("Invalid email format.", "error")
            return redirect(url_for('dashboard'))
        
        # Validate password length
        if len(password) < 6:
            flash("Password must be at least 6 characters.", "error")
            return redirect(url_for('dashboard'))
        
        # Check if user is authenticated
        if 'emp_code' not in session:
            flash("Access denied.", "error")
            return redirect(url_for('home'))
        
        session_role = session.get('role')
        session_emp_code = session.get('emp_code')
        
        # Only admin, super_admin and manager can add users
        if session_role not in ['admin', 'super_admin', 'manager']:
            flash("Only admins and managers can add users.", "error")
            return redirect(url_for('dashboard'))
        
        # Proceed with user creation
        conn = mysql.connector.connect(**DB_CONFIG)
        
        # Check if user already exists by emp_code (case-insensitive)
        cursor = conn.cursor(dictionary=True, buffered=True)
        cursor.execute("SELECT emp_code FROM user WHERE LOWER(emp_code) = LOWER(%s)", (emp_code,))
        if cursor.fetchone():
            flash(f"User with emp_code '{emp_code}' already exists.", "error")
            cursor.close()
            conn.close()
            return redirect(url_for('dashboard'))
        
        # Check if email already exists
        cursor.execute("SELECT emp_code FROM user WHERE LOWER(pmail) = %s", (pmail,))
        if cursor.fetchone():
            flash(f"User with email '{pmail}' already exists.", "error")
            cursor.close()
            conn.close()
            return redirect(url_for('dashboard'))
        
        # Hash the password
        hashed_password = generate_password_hash(password)
        
        # Normalize role for storage. Super Admin must be stored as 'super_admin'
        # (normalize_role would collapse it to 'admin'), otherwise login can't flag
        # the account and the company dropdown / cross-company access never appear.
        role_normalized = canonical_storage_role(role)
        
        # Insert new user
        cursor.close()
        cursor = conn.cursor()
        cursor.execute("""
            INSERT INTO user (emp_code, emp_name, pmail, Role, password)
            VALUES (%s, %s, %s, %s, %s)
        """, (emp_code, emp_name, pmail, role_normalized, hashed_password))
        
        conn.commit()
        cursor.close()
        conn.close()

        flash(f"User '{emp_name}' ({emp_code}) added successfully.", "success")
        return redirect(url_for('dashboard'))

    except mysql.connector.Error as err:
        print(f"[USER_ADD_ERROR] {err}")
        flash(f"Database error: {str(err)[:100]}", "error")
        return redirect(url_for('dashboard'))
    except Exception as err:
        print(f"[USER_ADD_UNEXPECTED_ERROR] {err}")
        flash(f"Unexpected error: {str(err)[:100]}", "error")
        return redirect(url_for('dashboard'))


@app.route('/api/check_emp_code', methods=['GET'])
def api_check_emp_code():
    code = (request.args.get('code') or '').strip()
    if not code:
        return jsonify({'ok': True, 'exists': False})
    try:
        conn = mysql.connector.connect(**DB_CONFIG)
        cur = conn.cursor(dictionary=True, buffered=True)
        cur.execute("SELECT 1 FROM user WHERE LOWER(emp_code) = LOWER(%s)", (code,))
        exists = cur.fetchone() is not None
    except Exception as e:
        print(f"[CHECK_CODE_ERROR] {e}")
        return jsonify({'ok': False, 'message': 'Error checking code'}), 500
    finally:
        try:
            cur.close()
            conn.close()
        except Exception:
            pass
    return jsonify({'ok': True, 'exists': exists})

# -------------------- Authentication --------------------
@app.route('/')
def home():
    return render_template('login.html')

# -------------------- Dashboard --------------------
@app.route('/admin/dashboard')
@app.route('/manager/dashboard')
@app.route('/user/dashboard')
def role_dashboard_fallback():
    return redirect(url_for('dashboard'))

# Builds role-specific dashboard data, including the user's active monthly leave count.
@app.route('/dashboard')
def dashboard():
    """Render the logged-in user's dashboard with role-specific counts and summaries."""
    if 'emp_code' not in session:
        return redirect(url_for('home'))

    _ensure_attendance_schema()

    role = session['role']
    emp_code = session['emp_code']
    emp_name = session['emp_name']
    today = datetime.now().date()

    print("DASHBOARD role:", session.get('role'), "| emp_code:", session.get('emp_code'))

    if role in ('admin', 'super_admin', 'manager'):

        conn = mysql.connector.connect(**DB_CONFIG)

        cursor = conn.cursor(dictionary=True, buffered=True)

        current_month = today.strftime('%B')
        current_year = today.year
        is_super_admin = _is_super_admin()
        companies = []
        selected_company = ''

        if is_super_admin:
            companies = get_company_list(cursor)
            selected_company = get_selected_company()
            # Resolve the selection to the actual stored casing (case-insensitive),
            # falling back to MegaServe by default. This keeps the inline company
            # comparisons below matching regardless of how the company was typed.
            canonical = next((c for c in companies if c.lower() == selected_company.lower()), None)
            selected_company = canonical or SUPER_ADMIN_DEFAULT_COMPANY
            session['selected_company'] = selected_company
        # When 'All' is selected, the Super Admin sees company-wide totals (no company filter)
        scope_to_company = is_super_admin and selected_company != SUPER_ADMIN_ALL

        # Get subordinates for manager
        sub_emp_codes = []
        if role == 'manager':
            manager_code = session.get('manager_code') or session.get('emp_code')
            if not manager_code:
                flash("Manager code not found. Please contact admin.", "error")
                return redirect(url_for('home'))
            cursor.execute("""
                SELECT e.emp_code 
                FROM emp_info e
                JOIN status s ON e.emp_code = s.emp_code
                WHERE e.manager_code = %s AND s.status = 'Active' AND s.is_deleted = 0
            """, (manager_code,))
            sub_emp_codes = [row['emp_code'] for row in cursor.fetchall()]
            if not sub_emp_codes:
                sub_emp_codes = ['']  # avoid empty

        # Attendance Today - use manager-style logic but apply admin/super_admin scope as needed
        if role == 'manager':
            status_sql = _attendance_status_sql('Status')
            emp_placeholders = ','.join(['%s'] * len(sub_emp_codes))
            query = """
                SELECT 
                    COALESCE(COUNT(CASE WHEN {status_sql} = 'P' THEN 1 END), 0) AS P,
                    COALESCE(COUNT(CASE WHEN {status_sql} = 'L' THEN 1 END), 0) AS L,
                    COALESCE(COUNT(CASE WHEN {status_sql} = 'HD' THEN 1 END), 0) AS HD,
                    COALESCE(COUNT(CASE WHEN {status_sql} = 'WFH' THEN 1 END), 0) AS WFH
                FROM attendance
                WHERE Date = CURDATE() AND emp_code IN ({emp_placeholders})
            """.format(status_sql=status_sql, emp_placeholders=emp_placeholders)
            cursor.execute(query, sub_emp_codes)
        elif scope_to_company:
            status_sql = _attendance_status_sql('a.Status')
            cursor.execute("""
                SELECT
                    COALESCE(COUNT(CASE WHEN {status_sql} = 'P' THEN 1 END), 0) AS P,
                    COALESCE(COUNT(CASE WHEN {status_sql} = 'L' THEN 1 END), 0) AS L,
                    COALESCE(COUNT(CASE WHEN {status_sql} = 'HD' THEN 1 END), 0) AS HD,
                    COALESCE(COUNT(CASE WHEN {status_sql} = 'WFH' THEN 1 END), 0) AS WFH
                FROM attendance a
                JOIN emp_info e ON a.emp_code = e.emp_code
                JOIN status s ON a.emp_code = s.emp_code
                WHERE a.Date = CURDATE()
                  AND s.status = 'Active'
                  AND s.is_deleted = 0
                  AND COALESCE(NULLIF(TRIM(e.company), ''), 'MegaServe') = %s
            """.format(status_sql=status_sql), (selected_company,))
        else:
            # Admin: same logic but without emp_code filter (sees all employees)
            status_sql = _attendance_status_sql('a.Status')
            cursor.execute("""
                SELECT 
                    COALESCE(COUNT(CASE WHEN {status_sql} = 'P' THEN 1 END), 0) AS P,
                    COALESCE(COUNT(CASE WHEN {status_sql} = 'L' THEN 1 END), 0) AS L,
                    COALESCE(COUNT(CASE WHEN {status_sql} = 'HD' THEN 1 END), 0) AS HD,
                    COALESCE(COUNT(CASE WHEN {status_sql} = 'WFH' THEN 1 END), 0) AS WFH
                FROM attendance a
                JOIN status s ON a.emp_code = s.emp_code
                WHERE a.Date = CURDATE() AND s.status = 'Active' AND s.is_deleted = 0
            """.format(status_sql=status_sql))
        attendance_summary = cursor.fetchone()

        # Today's Attendance List: managers see their team, admin sees all (same query shape)
        today_attendance_list = []
        excl_join, excl_where = employee_roster_filter('e.emp_code')
        if role == 'manager' and sub_emp_codes:
            cursor.execute(f"""
                SELECT a.emp_code, e.emp_name, a.Status
                FROM attendance a
                JOIN emp_info e ON a.emp_code = e.emp_code
                JOIN status s ON e.emp_code = s.emp_code
                {excl_join}
                WHERE a.Date = CURDATE() AND s.status = 'Active' AND s.is_deleted = 0 AND a.emp_code IN ({','.join(['%s'] * len(sub_emp_codes))})
                  AND {excl_where}
            """, sub_emp_codes)
            today_attendance_list = cursor.fetchall()
        elif scope_to_company:
            cursor.execute(f"""
                SELECT a.emp_code, e.emp_name, a.Status
                FROM attendance a
                JOIN emp_info e ON a.emp_code = e.emp_code
                JOIN status s ON e.emp_code = s.emp_code
                {excl_join}
                WHERE a.Date = CURDATE()
                  AND s.status = 'Active'
                  AND s.is_deleted = 0
                  AND COALESCE(NULLIF(TRIM(e.company), ''), 'MegaServe') = %s
                  AND {excl_where}
            """, (selected_company,))
            today_attendance_list = cursor.fetchall()
        elif role == 'admin':
            cursor.execute(f"""
                SELECT a.emp_code, e.emp_name, a.Status
                FROM attendance a
                JOIN emp_info e ON a.emp_code = e.emp_code
                JOIN status s ON e.emp_code = s.emp_code
                {excl_join}
                WHERE a.Date = CURDATE() AND s.status = 'Active' AND s.is_deleted = 0
                  AND {excl_where}
            """)
            today_attendance_list = cursor.fetchall()
        _normalize_attendance_records(today_attendance_list, 'Status')

        # Current Month Leave Applications - count only Approved, not cancelled, overlapping current month
        first_day = date(today.year, today.month, 1)
        last_day = (first_day + relativedelta(months=1)) - timedelta(days=1)

        if scope_to_company:
            cursor.execute("""
                SELECT COUNT(*) AS total
                FROM leave_application la
                JOIN emp_info e ON la.emp_code = e.emp_code
                JOIN status s ON la.emp_code = s.emp_code
                WHERE la.status = 'Approved'
                  AND (la.is_cancelled IS NULL OR la.is_cancelled = 0)
                  AND la.from_date <= %s AND la.to_date >= %s
                  AND s.status = 'Active' AND s.is_deleted = 0
                  AND COALESCE(NULLIF(TRIM(e.company), ''), 'MegaServe') = %s
            """, (last_day, first_day, selected_company))
        elif role == 'admin':
            cursor.execute("""
                SELECT COUNT(*) AS total
                FROM leave_application la
                JOIN status s ON la.emp_code = s.emp_code
                WHERE la.status = 'Approved'
                  AND (la.is_cancelled IS NULL OR la.is_cancelled = 0)
                  AND la.from_date <= %s AND la.to_date >= %s
                  AND s.status = 'Active' AND s.is_deleted = 0
            """, (last_day, first_day))
        else:
            # Manager: Count only Approved leaves for the current month for their team
            # admin_action is the source of truth for final approval. is_cancelled must be 0.
            cursor.execute(("""
                SELECT COUNT(*) AS total
                FROM leave_application la
                JOIN status s ON la.emp_code = s.emp_code
                WHERE la.admin_action = 'Approved'
                  AND (la.is_cancelled IS NULL OR la.is_cancelled = 0)
                  AND la.from_date <= %s AND la.to_date >= %s
                  AND la.emp_code IN ({})
                  AND s.status = 'Active' AND s.is_deleted = 0
            """).format(','.join(['%s'] * len(sub_emp_codes))), [last_day, first_day] + sub_emp_codes)
        month_leaves = cursor.fetchone()['total']

        # Pending Leave Requests
        if scope_to_company:
            cursor.execute("""
                SELECT COUNT(*) AS total
                FROM leave_application la
                JOIN emp_info e ON la.emp_code = e.emp_code
                JOIN status s ON la.emp_code = s.emp_code
                WHERE la.status = 'Pending'
                  AND (la.is_cancelled IS NULL OR la.is_cancelled = 0)
                  AND la.to_date >= DATE_SUB(CURDATE(), INTERVAL DAYOFMONTH(CURDATE()) - 1 DAY)
                  AND s.status = 'Active' AND s.is_deleted = 0
                  AND COALESCE(NULLIF(TRIM(e.company), ''), 'MegaServe') = %s
            """, (selected_company,))
        elif role == 'admin':
            cursor.execute("""
                SELECT COUNT(*) AS total
                FROM leave_application la
                JOIN status s ON la.emp_code = s.emp_code
                WHERE la.status = 'Pending'
                  AND (la.is_cancelled IS NULL OR la.is_cancelled = 0)
                  AND la.to_date >= DATE_SUB(CURDATE(), INTERVAL DAYOFMONTH(CURDATE()) - 1 DAY)
                  AND s.status = 'Active' AND s.is_deleted = 0
            """)
        else:
            cursor.execute("""
                SELECT COUNT(*) AS total
                FROM leave_application la
                JOIN status s ON la.emp_code = s.emp_code
                WHERE la.status = 'Pending'
                  AND (la.is_cancelled IS NULL OR la.is_cancelled = 0)
                  AND la.to_date >= DATE_SUB(CURDATE(), INTERVAL DAYOFMONTH(CURDATE()) - 1 DAY)
                  AND la.emp_code IN ({}) AND s.status = 'Active' AND s.is_deleted = 0
            """.format(','.join(['%s'] * len(sub_emp_codes))), sub_emp_codes)
        pending_leaves = cursor.fetchone()['total']

        # Final Salary Released (Previous Month) - only for admin/super_admin
        if role in ('admin', 'super_admin'):
            previous_month = (today - relativedelta(months=1)).strftime('%B')
            previous_year = (today - relativedelta(months=1)).year
            if scope_to_company:
                cursor.execute("""
                    SELECT COALESCE(SUM(sal.final_salary), 0) AS total
                    FROM salary sal
                    JOIN emp_info e ON sal.emp_code = e.emp_code
                    JOIN status s ON sal.emp_code = s.emp_code
                    WHERE sal.month = %s AND sal.year = %s
                      AND s.status = 'Active' AND s.is_deleted = 0
                      AND COALESCE(NULLIF(TRIM(e.company), ''), 'MegaServe') = %s
                """, (previous_month, previous_year, selected_company))
            else:
                cursor.execute("""
                    SELECT COALESCE(SUM(sal.final_salary), 0) AS total
                    FROM salary sal
                    JOIN status s ON sal.emp_code = s.emp_code
                    WHERE sal.month = %s AND sal.year = %s AND s.status = 'Active' AND s.is_deleted = 0
                """, (previous_month, previous_year))
            salary_total = cursor.fetchone()['total']
            
            # Algo Allocation (Last Month)
            if scope_to_company:
                cursor.execute("""
                    SELECT COALESCE(SUM(al.return_amt), 0) AS total
                    FROM algo al
                    JOIN emp_info e ON al.emp_code = e.emp_code
                    JOIN status s ON al.emp_code = s.emp_code
                    WHERE al.month = %s AND al.year = %s
                      AND s.status = 'Active' AND s.is_deleted = 0
                      AND COALESCE(NULLIF(TRIM(e.company), ''), 'MegaServe') = %s
                """, (previous_month, previous_year, selected_company))
            else:
                cursor.execute("""
                    SELECT COALESCE(SUM(al.return_amt), 0) AS total
                    FROM algo al
                    JOIN status s ON al.emp_code = s.emp_code
                    WHERE al.month = %s AND al.year = %s AND s.status = 'Active' AND s.is_deleted = 0
                """, (previous_month, previous_year))
            algo_total = cursor.fetchone()['total']
        else:
            salary_total = 0
            algo_total = 0

        # Leaves on 0DTE dates (matching the Leaves on 0DTE Dates page logic)
        if scope_to_company:
            cursor.execute("""
                SELECT COUNT(*) AS count
                FROM leave_application la
                JOIN odte o ON o.date BETWEEN la.from_date AND la.to_date
                JOIN emp_info e ON la.emp_code = e.emp_code
                JOIN status s ON la.emp_code = s.emp_code
                WHERE la.status = 'Approved'
                  AND la.is_cancelled = 0
                  AND WEEKDAY(o.date) IN (1, 3)
                  AND o.date >= DATE_FORMAT(CURDATE(), '%Y-%m-01')
                  AND o.date < DATE_ADD(DATE_FORMAT(CURDATE(), '%Y-%m-01'), INTERVAL 1 MONTH)
                  AND s.status = 'Active'
                  AND s.is_deleted = 0
                  AND COALESCE(NULLIF(TRIM(e.company), ''), 'MegaServe') = %s
            """, (selected_company,))
        elif role == 'admin':
            cursor.execute("""
                SELECT COUNT(*) AS count
                FROM leave_application la
                JOIN odte o ON o.date BETWEEN la.from_date AND la.to_date
                JOIN status s ON la.emp_code = s.emp_code
                WHERE la.status = 'Approved'
                  AND la.is_cancelled = 0
                  AND WEEKDAY(o.date) IN (1, 3)
                  AND o.date >= DATE_FORMAT(CURDATE(), '%Y-%m-01')
                  AND o.date < DATE_ADD(DATE_FORMAT(CURDATE(), '%Y-%m-01'), INTERVAL 1 MONTH)
                  AND s.status = 'Active'
                  AND s.is_deleted = 0
            """)
        else:
            cursor.execute("""
                SELECT COUNT(*) AS count
                FROM leave_application la
                JOIN odte o ON o.date BETWEEN la.from_date AND la.to_date
                JOIN status s ON la.emp_code = s.emp_code
                WHERE la.status = 'Approved'
                  AND la.is_cancelled = 0
                  AND WEEKDAY(o.date) IN (1, 3)
                  AND o.date >= DATE_FORMAT(CURDATE(), '%Y-%m-01')
                  AND o.date < DATE_ADD(DATE_FORMAT(CURDATE(), '%Y-%m-01'), INTERVAL 1 MONTH)
                  AND la.emp_code IN ({})
                  AND s.status = 'Active'
                  AND s.is_deleted = 0
            """.format(','.join(['%s'] * len(sub_emp_codes))), sub_emp_codes)
        odte_leaves_count = cursor.fetchone()['count']

        # Pending User Requests
        if scope_to_company:
            cursor.execute("""
                SELECT COUNT(*) AS total
                FROM user_requests ur
                JOIN emp_info e ON ur.emp_code = e.emp_code
                JOIN status s ON ur.emp_code = s.emp_code
                WHERE ur.status = 'Pending'
                  AND s.status = 'Active'
                  AND s.is_deleted = 0
                  AND COALESCE(NULLIF(TRIM(e.company), ''), 'MegaServe') = %s
            """, (selected_company,))
        elif role == 'admin':
            cursor.execute("""
                SELECT COUNT(*) AS total 
                FROM user_requests ur
                JOIN status s ON ur.emp_code = s.emp_code
                WHERE ur.status = 'Pending' AND s.status = 'Active' AND s.is_deleted = 0
            """)
        else:
            cursor.execute("""
                SELECT COUNT(*) AS total 
                FROM user_requests ur
                JOIN status s ON ur.emp_code = s.emp_code
                WHERE ur.status = 'Pending' AND ur.emp_code IN ({}) AND s.status = 'Active' AND s.is_deleted = 0
            """.format(','.join(['%s'] * len(sub_emp_codes))), sub_emp_codes)
        pending_requests = cursor.fetchone()['total']

        # Employee list for dropdown (emp_info) - for admin/super_admin all, for manager subordinates
        excl_join, excl_where = employee_roster_filter('e.emp_code')
        if scope_to_company:
            cursor.execute(f"""
                SELECT e.emp_name, e.emp_code
                FROM emp_info e
                JOIN status s ON e.emp_code = s.emp_code
                {excl_join}
                WHERE s.status = 'Active'
                  AND s.is_deleted = 0
                  AND COALESCE(NULLIF(TRIM(e.company), ''), 'MegaServe') = %s
                  AND {excl_where}
            """, (selected_company,))
        elif role == 'admin':
            cursor.execute(f"""
                SELECT e.emp_name, e.emp_code
                FROM emp_info e
                JOIN status s ON e.emp_code = s.emp_code
                {excl_join}
                WHERE s.status = 'Active' AND s.is_deleted = 0
                  AND {excl_where}
            """)
        else:
            cursor.execute(f"""
                SELECT e.emp_name, e.emp_code
                FROM emp_info e
                JOIN status s ON e.emp_code = s.emp_code
                {excl_join}
                WHERE e.manager_code = %s AND s.status = 'Active' AND s.is_deleted = 0
                  AND {excl_where}
            """, (manager_code,))
        employee_list = cursor.fetchall()

        cursor.close()
        conn.close()

        template_name = 'Admin/index.html' if role in ('admin', 'super_admin') else 'Manager/index.html'
        # Ensure template variable is always defined to avoid NameError in templates
        user_opening_balance = 0
        return render_template(template_name,
                               username=emp_name,
                               role=role,
                               is_super_admin=is_super_admin,
                               companies=companies,
                               selected_company=selected_company,
                               attendance_summary=attendance_summary,
                               month_leaves=month_leaves,
                               pending_leaves=pending_leaves,
                               pending_requests=pending_requests,
                               salary_total=salary_total,
                               algo_total=algo_total,
                               odte_leaves_count=odte_leaves_count,
                               employee_list=employee_list,
                               today_attendance_list=today_attendance_list,
                               emp_columns=get_emp_columns_list(),
                               emp_labels=EMP_COLUMN_LABELS,
                       user_opening_balance=user_opening_balance,
                               current_date=today.strftime('%Y-%m-%d'))


    else:
        conn = mysql.connector.connect(**DB_CONFIG)

        cursor = conn.cursor(dictionary=True, buffered=True)

        # Monthly attendance summary
        status_sql = _attendance_status_sql('Status')
        cursor.execute("""
            SELECT 
                COUNT(CASE WHEN {status_sql} = 'P' THEN 1 END) AS P,
                COUNT(CASE WHEN {status_sql} = 'L' THEN 1 END) AS L,
                COUNT(CASE WHEN {status_sql} = 'HD' THEN 1 END) AS HD
            FROM attendance
            WHERE emp_code = %s AND MONTH(Date) = %s AND YEAR(Date) = %s
        """.format(status_sql=status_sql), (emp_code, today.month, today.year))
        month_attendance = cursor.fetchone()

        # Leaves applied this month
        cursor.execute("""
            SELECT COUNT(*) AS total
            FROM leave_application
            WHERE emp_code = %s AND MONTH(from_date) = %s AND YEAR(from_date) = %s
              AND (is_cancelled IS NULL OR is_cancelled = 0)
              AND (status IS NULL OR status != 'Cancelled')
        """, (emp_code, today.month, today.year))
        user_month_leaves = cursor.fetchone()['total']

        # Incentive last month
        prev_month = (today - relativedelta(months=1)).strftime('%B')
        prev_year = (today - relativedelta(months=1)).year
        cursor.execute("""
            SELECT COALESCE(SUM(final_amount), 0) AS total
            FROM incentive
            WHERE emp_code = %s AND month = %s AND year = %s
        """, (emp_code, prev_month, prev_year))
        user_last_incentive = cursor.fetchone()['total']

        # Salary last month
        cursor.execute("""
            SELECT COALESCE(SUM(final_salary), 0) AS total
            FROM salary
            WHERE emp_code = %s AND month = %s AND year = %s
        """, (emp_code, prev_month, prev_year))
        user_last_salary = cursor.fetchone()['total']

        # Latest leave application status (for fun dashboard animation)
        cursor.execute("""
            SELECT id, status, leave_type, from_date, to_date
            FROM leave_application
            WHERE emp_code = %s AND status IN ('Approved', 'Rejected')
            ORDER BY applied_on DESC
            LIMIT 1
        """, (emp_code,))
        latest_leave = cursor.fetchone()
        latest_leave_status = latest_leave['status'] if latest_leave else None
        latest_leave_id = latest_leave['id'] if latest_leave else None


        # Request counts (Pending, Approved, Rejected)
        cursor.execute("""
            SELECT 
                COUNT(CASE WHEN status = 'Pending' THEN 1 END) AS pending,
                COUNT(CASE WHEN status = 'Approved' THEN 1 END) AS approved,
                COUNT(CASE WHEN status = 'Rejected' THEN 1 END) AS rejected
            FROM user_requests
            WHERE emp_code = %s
        """, (emp_code,))
        request_counts = cursor.fetchone()

        cursor.close()
        conn.close()

        # Compute the user's opening balance to show in User dashboard
        conn2 = mysql.connector.connect(**DB_CONFIG)
        cur2 = conn2.cursor(dictionary=True, buffered=True)
        try:
            year_int = today.year
            month_num = today.month
            month_year = f"{year_int:04d}-{month_num:02d}"

            cur2.execute("SELECT opening_balance FROM leave_summary WHERE emp_code=%s AND month_year=%s", (emp_code, month_year))
            ob_row = cur2.fetchone()
            if ob_row and ob_row.get('opening_balance') is not None:
                user_opening_balance = _f(ob_row['opening_balance'])
            else:
                # fallback: prefer previous month's closing, else compute recursively from DOJ
                this_first = date(year_int, month_num, 1)
                prev_last = this_first - timedelta(days=1)
                prev_y, prev_m = prev_last.year, prev_last.month
                prev_ym = f"{prev_y:04d}-{prev_m:02d}"

                cur2.execute("SELECT l_doj FROM status WHERE emp_code = %s", (emp_code,))
                s_row = cur2.fetchone()
                l_doj = s_row['l_doj'] if s_row else None
                l_doj_month = (l_doj.month if (l_doj and isinstance(l_doj, (datetime, date))) else 1)

                cur2.execute("SELECT closing_balance FROM leave_summary WHERE emp_code=%s AND month_year=%s", (emp_code, prev_ym))
                prev_row = cur2.fetchone()
                if prev_row:
                    user_opening_balance = max(0.0, _f(prev_row['closing_balance']))
                else:
                    user_opening_balance = 0.0
                    if l_doj and date(l_doj.year, l_doj.month, 1) <= date(prev_y, prev_m, 1):
                        user_opening_balance = _calculate_opening_balance_recursively(cur2, emp_code, l_doj, l_doj_month, prev_y, prev_m)
        finally:
            try:
                cur2.close()
                conn2.close()
            except Exception:
                pass

        return render_template('User/index.html',
                               username=emp_name,
                               role=role,
                               month_attendance=month_attendance,
                               user_month_leaves=user_month_leaves,
                               user_last_incentive=user_last_incentive,
                               emp_columns=get_emp_columns_list(),
                               emp_labels=EMP_COLUMN_LABELS,
                               user_last_salary=user_last_salary,
                               latest_leave_status=latest_leave_status,
                               latest_leave_id=latest_leave_id,
                               user_opening_balance=user_opening_balance,
                               request_counts=request_counts)

# -------------------- Logout --------------------
@app.route('/logout') 
def logout():
    session.clear()
    return redirect(url_for('home'))


# -------------------- Super Admin Dashboard --------------------
@app.route('/superadmin')
def superadmin():
    if 'emp_code' not in session or session.get('role') != 'superadmin':
        return redirect(url_for('home'))

    conn = mysql.connector.connect(**DB_CONFIG)
    cursor = conn.cursor(dictionary=True, buffered=True)

    # build companies list
    cursor.execute("SELECT DISTINCT COALESCE(NULLIF(TRIM(company), ''), 'MegaServe') AS company FROM emp_info ORDER BY company")
    companies = [r['company'] for r in cursor.fetchall()]

    selected_company = request.args.get('company') or session.get('selected_company') or 'MegaServe'
    session['selected_company'] = selected_company

    # Attendance summary scoped to company
    status_sql = _attendance_status_sql('a.Status')
    cursor.execute(f"""
        SELECT 
            COALESCE(COUNT(CASE WHEN {status_sql} = 'P' THEN 1 END), 0) AS P,
            COALESCE(COUNT(CASE WHEN {status_sql} = 'L' THEN 1 END), 0) AS L,
            COALESCE(COUNT(CASE WHEN {status_sql} = 'HD' THEN 1 END), 0) AS HD,
            COALESCE(COUNT(CASE WHEN {status_sql} = 'WFH' THEN 1 END), 0) AS WFH
        FROM attendance a
        JOIN emp_info e ON a.emp_code = e.emp_code
        JOIN status s ON a.emp_code = s.emp_code
        WHERE a.Date = CURDATE() AND s.status = 'Active' AND s.is_deleted = 0 AND e.company = %s
    """, (selected_company,))
    attendance_summary = cursor.fetchone() or {'P':0,'L':0,'HD':0,'WFH':0}

    # Current month leaves (Approved)
    today = datetime.now().date()
    first_day = date(today.year, today.month, 1)
    last_day = (first_day + relativedelta(months=1)) - timedelta(days=1)
    cursor.execute("""
        SELECT COUNT(*) AS total
        FROM leave_application la
        JOIN emp_info e ON la.emp_code = e.emp_code
        JOIN status s ON la.emp_code = s.emp_code
        WHERE la.status = 'Approved'
          AND (la.is_cancelled IS NULL OR la.is_cancelled = 0)
          AND la.from_date <= %s AND la.to_date >= %s
          AND s.status = 'Active' AND s.is_deleted = 0
          AND e.company = %s
    """, (last_day, first_day, selected_company))
    month_leaves = cursor.fetchone()['total']

    # Pending leaves (current month + upcoming only)
    cursor.execute("""
        SELECT COUNT(*) AS total
        FROM leave_application la
        JOIN emp_info e ON la.emp_code = e.emp_code
        JOIN status s ON la.emp_code = s.emp_code
        WHERE la.status = 'Pending'
          AND (la.is_cancelled IS NULL OR la.is_cancelled = 0)
          AND la.to_date >= DATE_SUB(CURDATE(), INTERVAL DAYOFMONTH(CURDATE()) - 1 DAY)
          AND s.status = 'Active' AND s.is_deleted = 0
          AND e.company = %s
    """, (selected_company,))
    pending_leaves = cursor.fetchone()['total']

    # Leaves on 0DTE
    cursor.execute("""
        SELECT COUNT(*) AS count
        FROM leave_application la
        JOIN odte o ON o.date BETWEEN la.from_date AND la.to_date
        JOIN emp_info e ON la.emp_code = e.emp_code
        JOIN status s ON la.emp_code = s.emp_code
        WHERE la.status = 'Approved'
          AND la.is_cancelled = 0
          AND WEEKDAY(o.date) IN (1, 3)
          AND o.date >= DATE_FORMAT(CURDATE(), '%%Y-%%m-01')
          AND o.date < DATE_ADD(DATE_FORMAT(CURDATE(), '%%Y-%%m-01'), INTERVAL 1 MONTH)
          AND s.status = 'Active'
          AND s.is_deleted = 0
          AND e.company = %s
    """, (selected_company,))
    odte_leaves_count = cursor.fetchone()['count']

    cursor.close()
    conn.close()

    return render_template('SuperAdmin/index.html',
                           username=session.get('emp_name'),
                           companies=companies,
                           selected_company=selected_company,
                           attendance_summary=attendance_summary,
                           month_leaves=month_leaves,
                           pending_leaves=pending_leaves,
                           odte_leaves_count=odte_leaves_count)

# -------------------- Admin Today Attendance Details --------------------
@app.route('/admin/today_attendance/<status>')
def admin_today_attendance_details(status):
    if 'emp_code' not in session or session.get('role') not in ('admin', 'super_admin'):
        return redirect(url_for('home'))

    _ensure_attendance_schema()

    valid = {'P': 'Present', 'HD': 'Half Day', 'L': 'Leave', 'WFH': 'Work From Home'}
    if status not in valid:
        return redirect(url_for('dashboard'))

    conn = mysql.connector.connect(**DB_CONFIG)
    cursor = conn.cursor(dictionary=True, buffered=True)
    try:
        comp_sql, comp_params = super_admin_company_filter('e.company')
        cursor.execute("""
            SELECT a.emp_code, e.emp_name, e.department, a.Status
            FROM attendance a
            JOIN emp_info e ON a.emp_code = e.emp_code
            JOIN status s ON a.emp_code = s.emp_code
            WHERE a.Date = CURDATE() AND {status_sql} = %s
              AND s.status = 'Active' AND s.is_deleted = 0{comp_sql}
            ORDER BY e.emp_name
        """.format(status_sql=_attendance_status_sql('a.Status'), comp_sql=comp_sql), [status] + comp_params)
        attendance_list = cursor.fetchall()
        _normalize_attendance_records(attendance_list, 'Status')
    finally:
        cursor.close()
        conn.close()

    return render_template('Admin/today_attendance_details.html',
                           attendance_list=attendance_list,
                           status_name=valid[status],
                           status=status)

# -------------------- Email Configuration --------------------
# Single source of truth is config.EMAIL_CONFIG (env-driven, see config.py).
# HR_EMAIL stays a module-level name for backward compatibility: app.py routes
# and feedback_scheduler.py (`from app import HR_EMAIL`) depend on it.
# The sender address/password are NOT redefined here -- login.send_email() is the
# only code that authenticates to SMTP and it now reads config.EMAIL_CONFIG too.
HR_EMAIL = EMAIL_CONFIG['HR_RECIPIENTS']


# -------------------- Employee Section --------------------
from flask import render_template, request, redirect, url_for, session
import mysql.connector

# ... your other imports / DB_CONFIG above

@app.route('/employee', methods=['GET'])
def employee():
    # must be logged in
    if 'emp_code' not in session:
        return redirect(url_for('home'))

    conn = mysql.connector.connect(**DB_CONFIG)
    cur  = conn.cursor(dictionary=True, buffered=True)

    try:
        role     = session.get('role')
        emp_code = session.get('emp_code')

        # Surface any Active person who exists in `status`/`user` but has no emp_info row
        # yet, so they appear on the roster instead of being invisible here.
        if role in ('admin', 'super_admin', 'manager'):
            reconcile_emp_info_from_status(conn)

        # Admin / Super Admin: show list (optionally filtered with ?q= and by company)
        if role in ('admin', 'super_admin'):
            q = (request.args.get('q') or '').strip()
            super_admin = _is_super_admin()
            selected_company = get_selected_company() if super_admin else ''

            # Dynamically construct column list from the schema dictionary
            # Qualify & alias columns to avoid ambiguity when joining other tables (e.g. `status`)
            base_cols = ", ".join([f"emp_info.{c} AS {c}" for c in EMP_INFO_COLUMNS.keys()])

            where = []
            params = []
            if q:
                like = f"%{q}%"
                where.append("(emp_info.emp_code LIKE %s OR emp_info.emp_name LIKE %s "
                             "OR emp_info.department LIKE %s OR emp_info.company LIKE %s)")
                params += [like, like, like, like]

            comp_sql, comp_params = super_admin_company_filter('emp_info.company')
            excl_join, excl_where = employee_roster_filter('emp_info.emp_code')

            sql = (
                f"SELECT {base_cols}, COALESCE(s.status, '') AS status "
                "FROM emp_info "
                "LEFT JOIN status s ON LOWER(TRIM(s.emp_code)) = LOWER(TRIM(emp_info.emp_code)) "
                "AND s.is_deleted = 0"
                + excl_join
            )
            # The roster filter always applies, so WHERE is always present.
            where.append(excl_where)
            sql += " WHERE " + " AND ".join(where) + comp_sql
            params += comp_params
            sql += " ORDER BY emp_info.emp_code"
            cur.execute(sql, params)

            employees = cur.fetchall()
            companies = get_company_list(cur) if super_admin else []
            return render_template('Admin/employee.html', employees=employees,
                                   emp_columns=get_emp_columns_list(), emp_labels=EMP_COLUMN_LABELS,
                                   is_super_admin=super_admin, companies=companies,
                                   selected_company=selected_company)

        # Manager: show subordinates
        elif role == 'manager':
            manager_code = session.get('manager_code')
            if not manager_code:
                flash("Manager code not found. Please contact admin.", "error")
                return redirect(url_for('home'))
            
            # Dynamic columns for manager view as well
            # Qualify & alias to prevent ambiguous column names when joining `status`
            base_cols = ", ".join([f"emp_info.{c} AS {c}" for c in EMP_INFO_COLUMNS.keys()])
            excl_join, excl_where = employee_roster_filter('emp_info.emp_code')
            cur.execute(
                f"""
                SELECT {base_cols}, COALESCE(s.status, '') AS status
                FROM emp_info
                LEFT JOIN status s ON LOWER(TRIM(s.emp_code)) = LOWER(TRIM(emp_info.emp_code))
                    AND s.is_deleted = 0
                {excl_join}
                WHERE emp_info.manager_code = %s AND {excl_where}
                ORDER BY emp_info.emp_code
                """,
                (manager_code,)
            )
            employees = cur.fetchall()
            return render_template('Manager/employee.html', employees=employees, emp_columns=get_emp_columns_list(), emp_labels=EMP_COLUMN_LABELS)

        # User: personal view
        else:
            # Dynamic columns for personal profile
            # Qualify & alias columns consistently
            cols_sql = ", ".join([f"emp_info.{c} AS {c}" for c in EMP_INFO_COLUMNS.keys()])
            cur.execute(
                f"""
                SELECT {cols_sql}
                FROM emp_info
                WHERE LOWER(TRIM(emp_code)) = LOWER(TRIM(%s))
                """,
                (emp_code,)
            )
            profile = cur.fetchone()
            if not profile and session.get('pmail'):
                cur.execute(
                    f"""
                    SELECT {cols_sql}
                    FROM emp_info
                    JOIN user ON LOWER(TRIM(user.emp_code)) = LOWER(TRIM(emp_info.emp_code))
                    WHERE LOWER(TRIM(user.pmail)) = LOWER(TRIM(%s))
                    """,
                    (session.get('pmail'),)
                )
                profile = cur.fetchone()

            if not profile and session.get('emp_name'):
                cur.execute(
                    f"""
                    SELECT {cols_sql}
                    FROM emp_info
                    WHERE LOWER(TRIM(emp_name)) = LOWER(TRIM(%s))
                    ORDER BY emp_code
                    LIMIT 1
                    """,
                    (session.get('emp_name'),)
                )
                profile = cur.fetchone()

            if profile:
                session['emp_code'] = profile.get('emp_code', session.get('emp_code'))
                session['emp_name'] = profile.get('emp_name', session.get('emp_name'))

            if not profile:
                flash("Your profile record could not be found. If your employee code was changed, please log in again.", "error")
            profile_pic_url = None
            if profile:
                profile_pic_url = _profile_picture_url(profile.get('emp_code'), profile.get('profile_pic'))
            return render_template(
                'User/employee.html',
                profile=profile,
                profile_pic_url=profile_pic_url,
                emp_columns=get_emp_columns_list(),
                emp_labels=EMP_COLUMN_LABELS
            )

    finally:
        cur.close()
        conn.close()


@app.route('/uleave/cancel/<int:leave_id>', methods=['POST'])
def uleave_cancel(leave_id):
    """Let an employee cancel their own pending leave before Admin has taken final action."""
    if 'emp_code' not in session or session.get('role', '').strip().lower() != 'user':
        return jsonify({'ok': False, 'message': 'Unauthorized'}), 403

    emp_code = session['emp_code']
    emp_name = session.get('emp_name', '')
    conn = mysql.connector.connect(**DB_CONFIG)
    cursor = conn.cursor(dictionary=True)

    try:
        cursor.execute("SELECT * FROM leave_application WHERE id = %s", (leave_id,))
        row = cursor.fetchone()
        if not row:
            return jsonify({'ok': False, 'message': 'Leave not found.'}), 404

        if row.get('emp_code') != emp_code:
            return jsonify({'ok': False, 'message': 'Unauthorized.'}), 403

        # Ensure the leave is still pending and admin hasn't acted
        status_val = (row.get('status') or 'Pending').strip()
        if status_val.lower() != 'pending':
            return jsonify({'success': False, 'message': 'Only pending leaves can be cancelled.'}), 400

        admin_action = (row.get('admin_action') or 'Pending').strip()
        if admin_action.lower() != 'pending':
            return jsonify({'success': False, 'message': 'Admin has already taken action on this leave.'}), 400

        # Prefer setting explicit cancel flags if DB supports them
        cursor.execute("SHOW COLUMNS FROM leave_application LIKE 'is_cancelled'")
        has_is_cancelled = cursor.fetchone() is not None
        cursor.execute("SHOW COLUMNS FROM leave_application LIKE 'cancelled_at'")
        has_cancelled_at = cursor.fetchone() is not None
        cursor.execute("SHOW COLUMNS FROM leave_application LIKE 'cancelled_by'")
        has_cancelled_by = cursor.fetchone() is not None

        rows_affected = 0
        if has_is_cancelled:
            sets = ["is_cancelled = 1", "status = 'Cancelled'"]
            if has_cancelled_at:
                sets.append("cancelled_at = NOW()")
            if has_cancelled_by:
                sets.append("cancelled_by = %s")

            sql = "UPDATE leave_application SET " + ", ".join(sets) + " WHERE id = %s AND emp_code = %s AND (status = 'Pending') AND (is_cancelled = 0 OR is_cancelled IS NULL)"

            if has_cancelled_by:
                cursor.execute(sql, (emp_name, leave_id, emp_code))
            else:
                cursor.execute(sql, (leave_id, emp_code))

            rows_affected = cursor.rowcount
        else:
            # fallback: attempt to set status to 'Cancelled' for compatibility
            try:
                cursor.execute("UPDATE leave_application SET status = %s WHERE id = %s AND emp_code = %s AND (status = 'Pending')", ('Cancelled', leave_id, emp_code))
                rows_affected = cursor.rowcount
            except Exception:
                # fallback to safe short admin_action value if status enum prevents 'Cancelled'
                cursor.execute("UPDATE leave_application SET status = %s WHERE id = %s AND emp_code = %s AND (status = 'Pending')", ('Rejected', leave_id, emp_code))
                rows_affected = cursor.rowcount

        conn.commit()
        print(f"[uleave_cancel] rows_affected={rows_affected} for leave_id={leave_id} by emp_code={emp_code}")
        if rows_affected == 0:
            return jsonify({'success': False, 'message': 'Could not cancel leave (already processed or no permission).'}), 400
        return jsonify({'success': True, 'message': 'Leave request cancelled'})

    except Exception as e:
        return jsonify({'ok': False, 'message': str(e)}), 500
    finally:
        try:
            cursor.close()
            conn.close()
        except Exception:
            pass

# -------------------- Adding a New Employee (from user table) --------------------
@app.route('/employee/add', methods=['POST'])
def add_employee():
    if session.get('role') not in ['admin', 'manager']:
        flash("Access denied.", "error")
        return redirect(url_for('employee'))

    f = request.form

    def clean(s):
        return (s or "").strip()

    def date_or_none(v):
        v = (v or "").strip()
        return v if v else None

    # Dynamically collect all fields defined in EMP_INFO_COLUMNS
    emp_data = {}
    for col_name, col_def in EMP_INFO_COLUMNS.items():
        val = clean(f.get(col_name))
        if 'DATE' in col_def.upper():
            val = date_or_none(val)
        
        # Special case for manager_code if manager is adding
        if col_name == 'manager_code' and session.get('role') == 'manager':
            val = session.get('manager_code')
            
        emp_data[col_name] = val

    if not emp_data.get('emp_code') or not emp_data.get('emp_name'):
        flash("Employee Code and Name are required.", "error")
        return redirect(url_for('employee'))

    conn = mysql.connector.connect(**DB_CONFIG)
    cur = conn.cursor(dictionary=True, buffered=True)
    try:
        # prevent duplicate PK (case-insensitive)
        cur.execute("SELECT 1 FROM emp_info WHERE LOWER(emp_code)=LOWER(%s)", (emp_data['emp_code'],))
        if cur.fetchone():
            if 'conn' in locals(): cur.close(); conn.close()
            flash(f"Employee with code '{emp_data['emp_code']}' already exists.", "error")
            return redirect(url_for('employee'))

        cols = ", ".join(emp_data.keys())
        placeholders = ", ".join(["%s"] * len(emp_data))
        values = list(emp_data.values())

        sql = f"INSERT INTO emp_info ({cols}) VALUES ({placeholders})"
        cur.execute(sql, tuple(values))
        
        conn.commit()
        flash("Employee added to emp_info.", "success")
    except Exception as e:
        conn.rollback()
        print(f"[EMP_ADD_ERROR] {e}")
        flash(f"Failed to add employee: {e}", "error")
    finally:
        if 'cur' in locals(): cur.close()
        if 'conn' in locals(): conn.close()

    return redirect(url_for('employee'))


# -------------------- Searching Employee --------------------
@app.route('/employee/fetch/<emp_code>')
def fetch_employee(emp_code):
    conn = mysql.connector.connect(**DB_CONFIG)

    cursor = conn.cursor(dictionary=True, buffered=True)
    cursor.execute("SELECT * FROM emp_info WHERE emp_code = %s", (emp_code,))
    emp = cursor.fetchone()
    cursor.close()
    conn.close()
    return jsonify(emp)

# -------------------- Employee Data Deletion --------------------
@app.route('/employee/delete', methods=['POST'])
def delete_employee():
    if session.get('role') not in ('admin', 'super_admin'):
        flash("Access denied.", "error")
        return redirect(url_for('employee'))

    selected = request.form.getlist('selected[]')
    if not selected:
        flash("No employees selected.", "error")
        return redirect(url_for('employee'))

    conn = mysql.connector.connect(**DB_CONFIG)

    cursor = conn.cursor()
    format_strings = ','.join(['%s'] * len(selected))
    cursor.execute(f"DELETE FROM emp_info WHERE emp_code IN ({format_strings})", tuple(selected))
    conn.commit()
    cursor.close()
    conn.close()

    flash("Selected employees deleted successfully.", "success")
    return redirect(url_for('employee'))

@app.route('/employee/update', methods=['POST'])
def update_employee():
    if 'emp_code' not in session:
        return redirect(url_for('home'))

    form = request.form
    original_emp_code = form.get('original_emp_code')  # stored hidden
    new_emp_code = form.get('emp_code')  # editable field
    
    if not original_emp_code:
        flash("Error: Original emp_code missing", "error")
        return redirect(url_for('employee'))
    
    new_emp_code = (new_emp_code or "").strip() if new_emp_code else original_emp_code
    
    role = session.get('role')
    emp_code_session = session.get('emp_code')
    manager_code_session = session.get('manager_code') or emp_code_session

    conn = mysql.connector.connect(**DB_CONFIG)
    cursor = conn.cursor(dictionary=True, buffered=True)
    
    try:
        # Fetch current record to perform "dirty check" and prevent accidental overwrites
        original_emp_code = (original_emp_code or "").strip()
        cursor.execute("SELECT * FROM emp_info WHERE LOWER(TRIM(emp_code)) = LOWER(TRIM(%s))", (original_emp_code,))
        existing_data = cursor.fetchone()
        if not existing_data:
            flash("Employee not found.", "error")
            return redirect(url_for('employee'))

        if role != 'admin' and (role != 'manager' or existing_data.get('manager_code') != manager_code_session):
            flash("Access denied.", "error")
            return redirect(url_for('employee'))

        if not new_emp_code:
            new_emp_code = original_emp_code

        if new_emp_code != original_emp_code:
            cursor.execute(
                "SELECT 1 FROM emp_info WHERE LOWER(TRIM(emp_code)) = LOWER(TRIM(%s)) AND LOWER(TRIM(emp_code)) <> LOWER(TRIM(%s))",
                (new_emp_code, original_emp_code)
            )
            if cursor.fetchone():
                flash(f"Employee code '{new_emp_code}' already exists.", "error")
                return redirect(url_for('employee'))

            # Clean stale one-to-one sync rows created by earlier buggy code updates.
            cursor.execute("DELETE FROM status WHERE LOWER(TRIM(emp_code)) = LOWER(TRIM(%s))", (new_emp_code,))
            cursor.execute("DELETE FROM doj WHERE LOWER(TRIM(emp_code)) = LOWER(TRIM(%s))", (new_emp_code,))

        def clean(s):
            return (s or "").strip()

        def date_or_none(v):
            v = (v or "").strip()
            return v if v else None

        # Dynamically build UPDATE fields ONLY for changed values
        updates = []
        values = []
        changed_fields = {}
        
        for col_name, col_def in EMP_INFO_COLUMNS.items():
            if col_name == 'emp_code': continue # Handled separately below
            
            # 1. Get value from form
            raw_val = form.get(col_name)
            
            # 2. If field is missing from form (not just empty, but actually missing), skip it
            # This handles cases where certain fields might not be in the form due to permissions or UI logic
            if raw_val is None:
                continue

            val = clean(raw_val)
            if 'DATE' in col_def.upper():
                val = date_or_none(val)
                if val:
                    try:
                        val = datetime.strptime(val, '%Y-%m-%d').date()
                    except: 
                        # If date format is wrong, keep existing value to be safe
                        val = existing_data.get(col_name)
            
            # 3. Dirty checking: only update if changed
            existing_val = existing_data.get(col_name)
            
            # Handle date comparison (SQL dates come back as datetime.date objects)
            if val != existing_val:
                # SPECIAL RULE: If new value is empty string/None but existing is not, 
                # we usually want to keep the existing data UNLESS it's a field the user explicitly wants to clear.
                # For this HRMS, we'll follow the "Keep existing unless changed" rule strictly.
                if val in ["", None] and existing_val not in ["", None]:
                    # If user submitted a blank but we have data, we'll keep existing data 
                    # This prevents accidental overwrites from blank inputs.
                    continue
                
                updates.append(f"{col_name} = %s")
                values.append(val)
                changed_fields[col_name] = val

        # 1. Update emp_code across linked tables if changed.
        # Move one-to-one master rows before emp_info so UPDATE triggers reuse the same row.
        if new_emp_code != original_emp_code:
            tables = ["status", "doj", "emp_info", "user", "attendance", "leave_application",
                      "salary", "algo", "incentive", "mistake", "reddot"]
            for tbl in tables:
                cursor.execute(
                    f"UPDATE {tbl} SET emp_code = %s WHERE LOWER(TRIM(emp_code)) = LOWER(TRIM(%s))",
                    (new_emp_code, original_emp_code)
                )

        # 2. Update remaining fields in emp_info
        if updates:
            values.append(new_emp_code)
            cursor.execute(f"UPDATE emp_info SET {', '.join(updates)} WHERE emp_code = %s", tuple(values))

        # 3. Keep one-to-one master rows synced instead of creating new rows later
        effective_emp_code = new_emp_code
        effective_emp_name = changed_fields.get('emp_name', existing_data.get('emp_name'))
        effective_doj = changed_fields.get('doj', existing_data.get('doj'))

        if new_emp_code != original_emp_code or 'emp_name' in changed_fields:
            cursor.execute(
                """
                UPDATE user
                SET emp_code = %s, emp_name = %s
                WHERE LOWER(TRIM(emp_code)) = LOWER(TRIM(%s))
                """,
                (effective_emp_code, effective_emp_name, original_emp_code)
            )

        if new_emp_code != original_emp_code or 'emp_name' in changed_fields or 'doj' in changed_fields:
            lookup_codes = [original_emp_code]
            if new_emp_code != original_emp_code:
                lookup_codes.append(new_emp_code)

            status_sets = ["emp_code = %s", "emp_name = %s"]
            status_params = [effective_emp_code, effective_emp_name]
            if 'doj' in changed_fields:
                status_sets.append("doj = %s")
                status_params.append(effective_doj)

            status_where = " OR ".join(["LOWER(TRIM(emp_code)) = LOWER(TRIM(%s))"] * len(lookup_codes))
            cursor.execute(
                f"UPDATE status SET {', '.join(status_sets)} WHERE {status_where}",
                tuple(status_params + lookup_codes)
            )

            doj_sets = ["emp_code = %s", "emp_name = %s"]
            doj_params = [effective_emp_code, effective_emp_name]
            if 'doj' in changed_fields:
                doj_sets.append("doj = %s")
                doj_params.append(effective_doj)

            doj_where = " OR ".join(["LOWER(TRIM(emp_code)) = LOWER(TRIM(%s))"] * len(lookup_codes))
            cursor.execute(
                f"UPDATE doj SET {', '.join(doj_sets)} WHERE {doj_where}",
                tuple(doj_params + lookup_codes)
            )

        conn.commit()
        flash("Employee details updated successfully!", "success")

    except Exception as e:
        if 'conn' in locals(): conn.rollback()
        flash(f"Error updating employee: {e}", "error")
    finally:
        if 'cursor' in locals(): cursor.close()
        if 'conn' in locals(): conn.close()

    return redirect(url_for('employee'))

    return redirect(url_for('employee'))

# -------------------- Profile Update (Contact / DP) --------------------
@app.route('/profile/update', methods=['POST'])
def update_profile():
    if 'emp_code' not in session:
        return jsonify({'success': False, 'message': 'Not logged in'}), 401

    emp_code = session.get('emp_code')
    contact = request.form.get('contact', '').strip()
    custom_position = request.form.get('custom_position', '').strip()

    updates = []
    values = []

    if contact:
        # Basic regex for 10-digit India-based number (numeric only)
        import re
        if not re.match(r'^\d{10}$', contact):
            return jsonify({'success': False, 'message': 'Invalid contact number. Must be 10 digits.'}), 400
        updates.append("contact = %s")
        values.append(contact)

    if custom_position is not None:
        updates.append("custom_position = %s")
        values.append(custom_position)

    if not updates:
        return jsonify({'success': False, 'message': 'No changes provided'}), 400

    try:
        conn = mysql.connector.connect(**DB_CONFIG)
        cur = conn.cursor()
        values.append(emp_code)
        cur.execute(f"UPDATE emp_info SET {', '.join(updates)} WHERE emp_code = %s", tuple(values))
        conn.commit()
        cur.close()
        conn.close()
        return jsonify({'success': True, 'message': 'Profile updated successfully'})
    except Exception as e:
        print(f"[PROFILE_UPDATE_ERROR] {e}")
        return jsonify({'success': False, 'message': str(e)}), 500

@app.route('/profile/upload_dp', methods=['POST'])
def upload_dp():
    if 'emp_code' not in session:
        return jsonify({'success': False, 'message': 'Not logged in'}), 401

    if 'profile_pic' not in request.files:
        return jsonify({'success': False, 'message': 'No file part'}), 400

    file = request.files['profile_pic']
    if file.filename == '':
        return jsonify({'success': False, 'message': 'No selected file'}), 400

    # Validate file type
    allowed_extensions = {'png', 'jpg', 'jpeg'}
    ext = file.filename.rsplit('.', 1)[1].lower() if '.' in file.filename else ''
    if ext not in allowed_extensions:
        return jsonify({'success': False, 'message': 'Unsupported file format. Use JPG or PNG.'}), 400

    # Validate file size (2MB)
    file.seek(0, os.SEEK_END)
    file_length = file.tell()
    if file_length > 2 * 1024 * 1024:
        return jsonify({'success': False, 'message': 'File size exceeds 2MB limit.'}), 400
    file.seek(0)

    emp_code = session.get('emp_code')
    filename = secure_filename(f"{emp_code}_{int(datetime.now().timestamp())}.{ext}")
    image_bytes = file.read()
    content_type = file.mimetype or mimetypes.guess_type(filename)[0] or 'application/octet-stream'
    marker = _profile_pic_marker(filename)

    try:
        conn = mysql.connector.connect(**DB_CONFIG)
        cur = conn.cursor()

        cur.execute("SELECT profile_pic FROM emp_info WHERE emp_code = %s", (emp_code,))
        old_pic = cur.fetchone()
        if old_pic and old_pic[0] and not _is_db_profile_pic(old_pic[0]):
            old_path = _legacy_profile_pic_abs_path(old_pic[0])
            if old_path and os.path.exists(old_path):
                try:
                    os.remove(old_path)
                except Exception:
                    pass

        cur.execute("""
            INSERT INTO profile_picture_store (emp_code, filename, content_type, image_data)
            VALUES (%s, %s, %s, %s)
            ON DUPLICATE KEY UPDATE
                filename = VALUES(filename),
                content_type = VALUES(content_type),
                image_data = VALUES(image_data)
        """, (emp_code, filename, content_type, image_bytes))
        cur.execute("UPDATE emp_info SET profile_pic = %s WHERE emp_code = %s", (marker, emp_code))
        conn.commit()
        cur.close()
        conn.close()
        return jsonify({
            'success': True,
            'message': 'Profile picture updated',
            'path': url_for('serve_profile_picture', emp_code=emp_code, v=marker)
        })
    except Exception as e:
        print(f"[DP_UPLOAD_ERROR] {e}")
        return jsonify({'success': False, 'message': str(e)}), 500


@app.route('/profile/photo/<emp_code>')
def serve_profile_picture(emp_code):
    if 'emp_code' not in session:
        return redirect(url_for('home'))

    session_role = session.get('role')
    session_emp_code = session.get('emp_code')
    if session_emp_code != emp_code and session_role not in ('admin', 'manager'):
        return jsonify({'success': False, 'message': 'Unauthorized'}), 403

    conn = mysql.connector.connect(**DB_CONFIG)
    cur = conn.cursor(dictionary=True, buffered=True)
    try:
        cur.execute("SELECT filename, content_type, image_data FROM profile_picture_store WHERE emp_code = %s", (emp_code,))
        row = cur.fetchone()
        if row and row.get('image_data'):
            return send_file(
                io.BytesIO(row['image_data']),
                mimetype=row.get('content_type') or 'application/octet-stream',
                download_name=row.get('filename') or f'{emp_code}.png'
            )

        cur.execute("SELECT profile_pic FROM emp_info WHERE emp_code = %s", (emp_code,))
        stored = cur.fetchone()
        legacy_path = _legacy_profile_pic_abs_path(stored.get('profile_pic') if stored else None)
        if legacy_path and os.path.exists(legacy_path):
            mime = mimetypes.guess_type(legacy_path)[0] or 'application/octet-stream'
            return send_file(legacy_path, mimetype=mime)
    finally:
        cur.close()
        conn.close()

    return jsonify({'success': False, 'message': 'Profile picture not found'}), 404

@app.route('/profile/remove_dp', methods=['POST'])
def remove_dp():
    if 'emp_code' not in session:
        return jsonify({'success': False, 'message': 'Not logged in'}), 401

    emp_code = session.get('emp_code')

    try:
        conn = mysql.connector.connect(**DB_CONFIG)
        cur = conn.cursor()
        
        # Get current profile pic to delete the file
        cur.execute("SELECT profile_pic FROM emp_info WHERE emp_code = %s", (emp_code,))
        row = cur.fetchone()
        
        if row and row[0]:
            old_path = None if _is_db_profile_pic(row[0]) else _legacy_profile_pic_abs_path(row[0])
            if old_path and os.path.exists(old_path):
                try:
                    os.remove(old_path)
                except Exception as e:
                    print(f"[REMOVE_DP_FILE_ERROR] {e}")

        cur.execute("DELETE FROM profile_picture_store WHERE emp_code = %s", (emp_code,))
        cur.execute("UPDATE emp_info SET profile_pic = NULL WHERE emp_code = %s", (emp_code,))
        conn.commit()
        cur.close()
        conn.close()
        
        return jsonify({'success': True, 'message': 'Profile photo removed successfully.'})
    except Exception as e:
        print(f"[REMOVE_DP_ERROR] {e}")
        return jsonify({'success': False, 'message': str(e)}), 500

# -------------------- Attendance Section --------------------
@app.route('/attendance')
def attendance():
    if 'emp_code' not in session:
        return redirect(url_for('home'))

    _ensure_attendance_schema()

    role = session.get('role')
    emp_code = session.get('emp_code')

    if role not in ['admin', 'super_admin', 'manager']:
        return redirect(url_for('home'))

    conn = mysql.connector.connect(**DB_CONFIG)
    cursor = conn.cursor(dictionary=True, buffered=True)

    # Ensure Active people who only exist in status/user get an emp_info row so they are
    # markable here (attendance reads emp_info JOIN status).
    reconcile_emp_info_from_status(conn)

    super_admin = _is_super_admin()
    companies = []
    selected_company = ''
    if super_admin:
        selected_company = get_selected_company()
        companies = get_company_list(cursor)
        comp_sql, comp_params = super_admin_company_filter('e.company')
        excl_join, excl_where = employee_roster_filter('e.emp_code')
        cursor.execute(f"""
            SELECT e.emp_code, e.emp_name
            FROM emp_info e
            JOIN status s ON e.emp_code = s.emp_code
            {excl_join}
            WHERE s.status = 'Active'
              AND s.is_deleted = 0{comp_sql}
              AND {excl_where}
        """, comp_params)
        employees = cursor.fetchall()
        template = 'Admin/attendance.html'
    elif role == 'admin':
        excl_join, excl_where = employee_roster_filter('e.emp_code')
        cursor.execute(f"""
            SELECT e.emp_code, e.emp_name
            FROM emp_info e
            JOIN status s ON e.emp_code = s.emp_code
            {excl_join}
            WHERE s.status = 'Active' AND s.is_deleted = 0
              AND {excl_where}
        """)
        employees = cursor.fetchall()
        template = 'Admin/attendance.html'
    else:  # manager
        manager_code = session.get('manager_code')
        if not manager_code:
            flash("Manager code not found. Please contact admin.", "error")
            return redirect(url_for('home'))
        excl_join, excl_where = employee_roster_filter('e.emp_code')
        cursor.execute(f"""
            SELECT e.emp_code, e.emp_name
            FROM emp_info e
            JOIN status s ON e.emp_code = s.emp_code
            {excl_join}
            WHERE s.status = 'Active' AND s.is_deleted = 0 AND e.manager_code = %s
              AND {excl_where}
        """, (manager_code,))
        employees = cursor.fetchall()
        template = 'Manager/attendance.html'

    # Load existing attendance for the selected date (for edit mode)
    current_date = datetime.now().strftime('%Y-%m-%d')
    sel_date = request.args.get('date', current_date)
    existing_attendance = {}
    try:
        emp_codes = [e['emp_code'] for e in employees]
        if emp_codes:
            placeholders = ','.join(['%s'] * len(emp_codes))
            cursor.execute(f"""
                SELECT emp_code, Status FROM attendance
                WHERE Date = %s AND emp_code IN ({placeholders})
                ORDER BY id DESC
            """, [sel_date] + emp_codes)
            for row in cursor.fetchall():
                existing_attendance[row['emp_code']] = _normalize_attendance_status(row['Status'])
    except Exception:
        pass

    # ---- Monthly stats for the combined history view (shown on same page) ----
    now_dt = datetime.now()
    q_month = (request.args.get('month') or '').strip()
    q_year = (request.args.get('year') or '').strip()
    stat_year = int(q_year) if q_year.isdigit() else now_dt.year
    stat_month = int(q_month) if (q_month.isdigit() and 1 <= int(q_month) <= 12) else now_dt.month

    emp_codes_all = [e['emp_code'] for e in employees]
    try:
        agg = _get_monthly_attendance_aggregates(
            cursor, stat_year, stat_month, emp_codes=emp_codes_all
        ) if emp_codes_all else {}
    except Exception:
        agg = {}

    attendance_stats = {}
    for _code in emp_codes_all:
        _r = agg.get(_code, {})
        attendance_stats[_code] = {
            'present': int(_f(_r.get('present_only_count', 0))),
            'leaves': _f(_r.get('leave_count', 0)),
            'half_day': _f(_r.get('half_day_count', 0)),
            'holiday': _f(_r.get('holiday_count', 0)),
            'wfh': int(_f(_r.get('wfh_count', 0))),
        }

    stat_total_days = calendar.monthrange(stat_year, stat_month)[1]
    stat_months = [(i, month_name[i]) for i in range(1, 13)]
    stat_years = _get_year_list(stat_year)

    cursor.close()
    conn.close()

    # A "fresh" Sunday (no attendance saved for anyone yet) defaults everyone to Holiday.
    # Once any record exists for that Sunday, employees without a record are shown as
    # Unmarked -- so an intentional unmark survives a page reload instead of snapping
    # back to 'HO'.
    try:
        _sel = datetime.strptime(sel_date, '%Y-%m-%d').date()
        sel_is_sunday = (_sel.weekday() == 6)
    except Exception:
        sel_is_sunday = False
    sunday_fresh_default = sel_is_sunday and not existing_attendance

    return render_template(template, employees=employees,
                           current_date=sel_date,
                           existing_attendance=existing_attendance,
                           sunday_fresh_default=sunday_fresh_default,
                           attendance_stats=attendance_stats,
                           stat_month=stat_month, stat_year=stat_year,
                           stat_month_name=month_name[stat_month],
                           stat_total_days=stat_total_days,
                           stat_months=stat_months, stat_years=stat_years,
                           is_super_admin=super_admin, companies=companies,
                           selected_company=selected_company)

# -------------------- Attendance Marking --------------------
@app.route('/attendance/mark', methods=['POST'])
def mark_attendance():
    if 'emp_code' not in session:
        return redirect(url_for('home'))

    _ensure_attendance_schema()

    role = session.get('role')
    emp_code_session = session.get('emp_code')

    if role not in ['admin', 'super_admin', 'manager']:
        return redirect(url_for('home'))

    date_str = request.form.get('date')
    if not date_str:
        flash("Date is required.", "error")
        return redirect(url_for('attendance'))

    attendance_date = datetime.strptime(date_str, "%Y-%m-%d").date()
    month = attendance_date.strftime('%B')
    year = attendance_date.year
    is_sunday = (attendance_date.weekday() == 6)

    conn = mysql.connector.connect(**DB_CONFIG)
    cursor = conn.cursor()

    if role in ('admin', 'super_admin'):
        excl_join, excl_where = employee_roster_filter('e.emp_code')
        cursor.execute(f"""
            SELECT e.emp_code, e.emp_name
            FROM emp_info e
            JOIN status s ON e.emp_code = s.emp_code
            {excl_join}
            WHERE s.status = 'Active' AND s.is_deleted = 0
              AND {excl_where}
        """)
        employees = cursor.fetchall()
    else:  # manager
        manager_code = session.get('manager_code') or emp_code_session
        excl_join, excl_where = employee_roster_filter('e.emp_code')
        cursor.execute(f"""
            SELECT e.emp_code, e.emp_name
            FROM emp_info e
            JOIN status s ON e.emp_code = s.emp_code
            {excl_join}
            WHERE s.status = 'Active' AND s.is_deleted = 0 AND e.manager_code = %s
              AND {excl_where}
        """, (manager_code,))
        employees = cursor.fetchall()

    # Sunday holiday handling:
    # Sunday is an official holiday, so on a FRESH Sunday (the admin submits without
    # having set anybody) everyone still defaults to 'HO'. But the moment at least one
    # explicit status is present, any employee left blank is treated as an INTENTIONAL
    # unmark (record removed) rather than being force-marked 'HO'. This lets the admin
    # unmark specific people on a Sunday when needed while keeping the bulk default.
    submitted_statuses = {
        ec: _normalize_attendance_status(request.form.get(f'status_{ec}', ''))
        for ec, _ in employees
    }
    sunday_bulk_default = is_sunday and not any(submitted_statuses.values())

    saved_count = 0
    for emp_code, emp_name in employees:
        status = submitted_statuses.get(emp_code, '')

        if sunday_bulk_default and not status:
            status = 'HO'

        cursor.execute("DELETE FROM attendance WHERE LOWER(emp_code) = LOWER(%s) AND Date = %s",
                      (emp_code, attendance_date))
        if status:
            cursor.execute("""
                INSERT INTO attendance (emp_code, emp_name, Date, Status, Month, Year)
                VALUES (%s, %s, %s, %s, %s, %s)
            """, (emp_code, emp_name, attendance_date, status, month, year))
            saved_count += 1

    conn.commit()
    cursor.close()
    conn.close()

    flash(f"Attendance saved for {saved_count} employee(s).", "success")
    return redirect(url_for('attendance', date=date_str))

# -------------------- Attendance Fetch API (for AJAX date change) --------------------
@app.route('/attendance/fetch')
def fetch_attendance():
    """Return existing attendance for a given date as JSON (for edit preloading)."""
    if 'emp_code' not in session or session.get('role') not in ['admin', 'manager']:
        return jsonify({})

    _ensure_attendance_schema()

    date_str = request.args.get('date', '')
    if not date_str:
        return jsonify({})

    role = session.get('role')
    conn = mysql.connector.connect(**DB_CONFIG)
    cursor = conn.cursor(dictionary=True, buffered=True)

    # allow optional status filter; default to Active
    status_param = (request.args.get('status') or '').strip() or 'Active'

    if status_param.lower() == 'all':
        if role in ('admin', 'super_admin'):
            cursor.execute("""
                SELECT a.emp_code, a.Status FROM attendance a
                JOIN emp_info e ON a.emp_code = e.emp_code
                WHERE a.Date = %s
            """, (date_str,))
        else:
            manager_code = session.get('manager_code', '')
            cursor.execute("""
                SELECT a.emp_code, a.Status FROM attendance a
                JOIN emp_info e ON a.emp_code = e.emp_code
                WHERE a.Date = %s AND e.manager_code = %s
            """, (date_str, manager_code))
    else:
        # Active or Inactive
        if role in ('admin', 'super_admin'):
            cursor.execute("""
                SELECT a.emp_code, a.Status FROM attendance a
                JOIN emp_info e ON a.emp_code = e.emp_code
                JOIN status s ON a.emp_code = s.emp_code
                WHERE a.Date = %s AND s.status = %s AND s.is_deleted = 0
            """, (date_str, status_param))
        else:
            manager_code = session.get('manager_code', '')
            cursor.execute("""
                SELECT a.emp_code, a.Status FROM attendance a
                JOIN emp_info e ON a.emp_code = e.emp_code
                JOIN status s ON a.emp_code = s.emp_code
                WHERE a.Date = %s AND s.status = %s AND s.is_deleted = 0
                  AND e.manager_code = %s
            """, (date_str, status_param, manager_code))

    result = {row['emp_code']: row['Status'] for row in cursor.fetchall()}
    result = {key: _normalize_attendance_status(value) for key, value in result.items()}
    cursor.close()
    conn.close()
    response = jsonify(result)
    response.headers['Cache-Control'] = 'no-store, no-cache, must-revalidate, max-age=0'
    response.headers['Pragma'] = 'no-cache'
    response.headers['Expires'] = '0'
    return response

# -------------------- Attendance View section --------------------
@app.route('/attendance/view')
def view_monthly_attendance():
    if 'emp_code' not in session or session.get('role') not in ['admin', 'super_admin', 'manager']:
        return redirect(url_for('home'))

    _ensure_attendance_schema()

    role = session.get('role')

    # --- Parse filters from query string ---
    q_month = (request.args.get('month') or '').strip()
    q_year  = (request.args.get('year')  or '').strip()

    now = datetime.now()
    sel_year = int(q_year) if q_year.isdigit() else now.year

    month_num = None
    if q_month.isdigit():
        m = int(q_month)
        if 1 <= m <= 12:
            month_num = m
    elif q_month:
        low = q_month.lower()
        for i in range(1, 13):
            if month_name[i].lower().startswith(low):
                month_num = i
                break
    if month_num is None:
        month_num = now.month

    sel_month_name = month_name[month_num]

    # --- Query DB ---
    conn = mysql.connector.connect(**DB_CONFIG)
    cursor = conn.cursor(dictionary=True, buffered=True)

    sub_emp_codes = []
    if role == 'manager':
        manager_code = session.get('manager_code')
        if not manager_code:
            flash("Manager code not found. Please contact admin.", "error")
            return redirect(url_for('home'))
        cursor.execute("SELECT emp_code FROM emp_info WHERE manager_code = %s", (manager_code,))
        sub_emp_codes = [row['emp_code'] for row in cursor.fetchall()]
        if not sub_emp_codes:
            sub_emp_codes = ['']

    # Respect optional ?status=Active|Inactive|all (default Active)
    status_param = (request.args.get('status') or '').strip() or 'Active'
    status_filter = None if status_param.lower() == 'all' else status_param

    super_admin = _is_super_admin()
    companies = []
    selected_company = ''
    if super_admin:
        selected_company = get_selected_company()
        companies = get_company_list(cursor)
    if role in ('admin', 'super_admin'):
        summary_map = _get_monthly_attendance_aggregates(cursor, sel_year, month_num, status_filter=status_filter,
                                                         company=(selected_company if super_admin else None))
    else:
        summary_map = _get_monthly_attendance_aggregates(cursor, sel_year, month_num, emp_codes=sub_emp_codes, status_filter=status_filter)
    summary = [{
        'emp_code': row['emp_code'],
        'emp_name': row.get('emp_name'),
        'Present': int(_f(row.get('present_count', 0))),
        'Leave_c': _f(row.get('leave_count', 0)),
        'Half_day': _f(row.get('half_day_count', 0)),
        'Holiday': _f(row.get('holiday_count', 0)),
    } for row in summary_map.values()]

    years = _get_year_list(sel_year)
    months = [(i, month_name[i]) for i in range(1, 13)]

    template = 'Manager/view_attendance.html' if role == 'manager' else 'Admin/view_attendance.html'

    # Total number of calendar days in the selected month (e.g. 28/30/31)
    total_days = calendar.monthrange(sel_year, month_num)[1]

    return render_template(
        template,
        summary=summary,
        month_name=sel_month_name,
        month_num=month_num,
        year=sel_year,
        months=months,
        years=years,
        total_days=total_days,
        is_super_admin=super_admin,
        companies=companies,
        selected_company=selected_company
    )


# -------------------- API: Companies and Company-scoped data (for Super Admin)
@app.route('/api/companies')
def api_companies():
    if 'emp_code' not in session or not session.get('is_super_admin'):
        return jsonify({'ok': False, 'message': 'Unauthorized'}), 403
    try:
        conn = mysql.connector.connect(**DB_CONFIG)
        cur = conn.cursor(dictionary=True, buffered=True)
        cur.execute("SELECT DISTINCT COALESCE(NULLIF(TRIM(company), ''), 'MegaServe') AS company FROM emp_info ORDER BY company")
        companies = [r['company'] for r in cur.fetchall()]
    except Exception as e:
        print('[API_COMPANIES_ERROR]', e)
        return jsonify({'ok': False, 'message': 'DB error'}), 500
    finally:
        try:
            cur.close(); conn.close()
        except Exception:
            pass
    return jsonify({'ok': True, 'companies': companies})


@app.route('/api/company_data')
def api_company_data():
    if 'emp_code' not in session or not session.get('is_super_admin'):
        return jsonify({'ok': False, 'message': 'Unauthorized'}), 403
    company = (request.args.get('company') or '').strip() or 'MegaServe'
    try:
        conn = mysql.connector.connect(**DB_CONFIG)
        cur = conn.cursor(dictionary=True, buffered=True)

        # Attendance summary
        status_sql = _attendance_status_sql('a.Status')
        cur.execute(f"""
            SELECT 
                COALESCE(COUNT(CASE WHEN {status_sql} = 'P' THEN 1 END), 0) AS P,
                COALESCE(COUNT(CASE WHEN {status_sql} = 'L' THEN 1 END), 0) AS L,
                COALESCE(COUNT(CASE WHEN {status_sql} = 'HD' THEN 1 END), 0) AS HD,
                COALESCE(COUNT(CASE WHEN {status_sql} = 'WFH' THEN 1 END), 0) AS WFH
            FROM attendance a
            JOIN emp_info e ON a.emp_code = e.emp_code
            JOIN status s ON a.emp_code = s.emp_code
            WHERE a.Date = CURDATE() AND s.status = 'Active' AND s.is_deleted = 0 AND e.company = %s
        """, (company,))
        attendance_summary = cur.fetchone() or {'P':0,'L':0,'HD':0,'WFH':0}

        # Leaves and pending
        today = datetime.now().date()
        first_day = date(today.year, today.month, 1)
        last_day = (first_day + relativedelta(months=1)) - timedelta(days=1)
        cur.execute("""
            SELECT COUNT(*) AS total
            FROM leave_application la
            JOIN emp_info e ON la.emp_code = e.emp_code
            JOIN status s ON la.emp_code = s.emp_code
            WHERE la.status = 'Approved'
              AND (la.is_cancelled IS NULL OR la.is_cancelled = 0)
              AND la.from_date <= %s AND la.to_date >= %s
              AND s.status = 'Active' AND s.is_deleted = 0
              AND e.company = %s
        """, (last_day, first_day, company))
        month_leaves = cur.fetchone()['total']

        cur.execute("""
            SELECT COUNT(*) AS total
            FROM leave_application la
            JOIN emp_info e ON la.emp_code = e.emp_code
            JOIN status s ON la.emp_code = s.emp_code
            WHERE la.status = 'Pending'
              AND (la.is_cancelled IS NULL OR la.is_cancelled = 0)
              AND la.to_date >= DATE_SUB(CURDATE(), INTERVAL DAYOFMONTH(CURDATE()) - 1 DAY)
              AND s.status = 'Active' AND s.is_deleted = 0
              AND e.company = %s
        """, (company,))
        pending_leaves = cur.fetchone()['total']

        cur.execute("""
            SELECT COUNT(*) AS count
            FROM leave_application la
            JOIN odte o ON o.date BETWEEN la.from_date AND la.to_date
            JOIN emp_info e ON la.emp_code = e.emp_code
            JOIN status s ON la.emp_code = s.emp_code
            WHERE la.status = 'Approved'
              AND la.is_cancelled = 0
              AND WEEKDAY(o.date) IN (1, 3)
              AND o.date >= DATE_FORMAT(CURDATE(), '%%Y-%%m-01')
              AND o.date < DATE_ADD(DATE_FORMAT(CURDATE(), '%%Y-%%m-01'), INTERVAL 1 MONTH)
              AND s.status = 'Active'
              AND s.is_deleted = 0
              AND e.company = %s
        """, (company,))
        odte_leaves_count = cur.fetchone()['count']

        # Employees list for company
        cur.execute("SELECT emp_code, emp_name FROM emp_info WHERE company = %s ORDER BY emp_code", (company,))
        employees = cur.fetchall()

    except Exception as e:
        print('[API_COMPANY_DATA_ERROR]', e)
        return jsonify({'ok': False, 'message': 'DB error'}), 500
    finally:
        try:
            cur.close(); conn.close()
        except Exception:
            pass

    return jsonify({'ok': True, 'attendance_summary': attendance_summary,
                    'month_leaves': month_leaves, 'pending_leaves': pending_leaves,
                    'odte_leaves_count': odte_leaves_count, 'employees': employees})

# -------------------- View Individual Employee Attendance (Admin/Manager) --------------------
@app.route('/attendance/user/<emp_code>')
def admin_user_attendance(emp_code):
    """View detailed attendance calendar for a specific employee"""
    if 'emp_code' not in session or session.get('role') not in ['admin', 'super_admin', 'manager']:
        return redirect(url_for('home'))
    
    _ensure_attendance_schema()

    role = session.get('role')
    
    # For managers, verify employee belongs to them
    if role == 'manager':
        manager_code = session.get('manager_code')
        if not manager_code:
            flash("Manager code not found.", "error")
            return redirect(url_for('attendance'))
        
        # Check if employee belongs to this manager
        conn = mysql.connector.connect(**DB_CONFIG)
        cursor = conn.cursor(dictionary=True, buffered=True)
        cursor.execute("SELECT emp_code FROM emp_info WHERE emp_code = %s AND manager_code = %s", 
                      (emp_code, manager_code))
        emp_check = cursor.fetchone()
        cursor.close()
        conn.close()
        
        if not emp_check:
            flash("You do not have permission to view this employee's attendance.", "error")
            return redirect(url_for('view_monthly_attendance'))
    
    # Get month and year from query params
    current_year = datetime.now().year
    current_month = datetime.now().month
    
    selected_month = int(request.args.get('month', current_month))
    selected_year = int(request.args.get('year', current_year))
    
    # Get employee info
    conn = mysql.connector.connect(**DB_CONFIG)
    cursor = conn.cursor(dictionary=True, buffered=True)
    
    cursor.execute("SELECT emp_name FROM emp_info WHERE emp_code = %s", (emp_code,))
    emp_info = cursor.fetchone()
    emp_name = emp_info['emp_name'] if emp_info else emp_code
    
    # Get attendance records for selected month/year
    query = """
        SELECT Date, Status FROM attendance
        WHERE emp_code = %s AND MONTH(Date) = %s AND YEAR(Date) = %s
        ORDER BY Date
    """
    cursor.execute(query, (emp_code, selected_month, selected_year))
    records = cursor.fetchall()
    _normalize_attendance_records(records, 'Status')
    
    cursor.close()
    conn.close()
    
    # Summary counters
    summary = {
        'Present': sum(1 for r in records if r['Status'] in ['P', 'WFH']),
        'Leave_c': sum(1 for r in records if r['Status'] == 'L'),
        'Half_day': sum(1 for r in records if r['Status'] == 'HD'),
        'Holiday': sum(1 for r in records if r['Status'] == 'HO')
    }
    
    # Generate calendar structure
    calendar_data = []
    cal = calendar.Calendar(firstweekday=6)  # Sunday as first day
    month_days = cal.monthdatescalendar(selected_year, selected_month)
    
    for week in month_days:
        week_data = []
        for day in week:
            if day.month != selected_month:
                week_data.append(None)
            else:
                status = next((r['Status'] for r in records if r['Date'] == day), '')
                week_data.append({
                    'date': day,
                    'status': status
                })
        calendar_data.append(week_data)
    
    # Render appropriate template for admin/manager attendance view
    template = 'Admin/attendance_user.html' if role in ('admin', 'super_admin') else 'Manager/attendance_user.html'
    return render_template(template,
                           emp_code=emp_code,
                           emp_name=emp_name,
                           summary=summary,
                           calendar_data=calendar_data,
                           selected_year=selected_year,
                           selected_month=selected_month,
                           calendar=calendar,
                           current_year=datetime.now().year,
                           years=_get_year_list(selected_year))

#  -------------------- Attendance View Section User --------------------
@app.route('/uattendance', methods=['GET', 'POST'])
def uattendance():
    if 'emp_code' not in session:
        return redirect(url_for('login'))

    _ensure_attendance_schema()

    emp_code = session['emp_code']
    emp_name = session.get('emp_name', '')
    current_year = datetime.now().year
    current_month = datetime.now().month

    selected_year = current_year
    selected_month = current_month

    if request.method == 'POST':
        selected_year = int(request.form.get('year', current_year))
        selected_month = int(request.form.get('month', current_month))

    # Connect to MySQL
    conn = mysql.connector.connect(**DB_CONFIG)
    cursor = conn.cursor(dictionary=True, buffered=True)

    # Get attendance for the selected month/year
    # ALIAS columns for template compatibility (User/uattendance.html uses record.date, record.status)
    query = """
        SELECT Date as date, Status as status
        FROM attendance
        WHERE emp_code = %s AND MONTH(Date) = %s AND YEAR(Date) = %s
        ORDER BY Date
    """
    cursor.execute(query, (emp_code, selected_month, selected_year))
    records = cursor.fetchall()
    _normalize_attendance_records(records, 'status')

    cursor.close()
    conn.close()

    # Summary counters
    summary = {
        'Present': sum(1 for r in records if r['status'] in ['P', 'WFH']),
        'Leave_c': sum(1 for r in records if r['status'] == 'L'),
        'Half_day': sum(1 for r in records if r['status'] == 'HD'),
        'Holiday': sum(1 for r in records if r['status'] == 'HO')
    }

    # Generate calendar structure for month
    calendar_data = []
    cal = calendar.Calendar(firstweekday=6)  # Sunday as first day
    month_days = cal.monthdatescalendar(selected_year, selected_month)

    for week in month_days:
        week_data = []
        for day in week:
            if day.month != selected_month:
                week_data.append(None)
            else:
                # Match against 'date' (lowercase alias)
                status = next((r['status'] for r in records if r['date'] == day), '')
                week_data.append({
                    'date': day,
                    'status': status
                })
        calendar_data.append(week_data)

    return render_template('User/uattendance.html',
                           emp_code=emp_code,
                           emp_name=emp_name,
                           summary=summary,
                           attendance_records=records,
                           calendar_data=calendar_data,
                           current_year=current_year,
                           selected_year=selected_year,
                           selected_month=selected_month,
                           calendar=calendar,
                           years=_get_year_list(selected_year))

# -------------------- Incentive Section --------------------
def _fetch_incentive_overview_rows(cursor, year, month, manager_code=None, company=None, department=None):
    excl_join, excl_where = employee_roster_filter('e.emp_code')
    query = f"""
        SELECT
            e.emp_code AS emp_code,
            e.emp_name AS emp_name,
            COALESCE(NULLIF(TRIM(e.company), ''), NULLIF(TRIM(i.company), '')) AS payroll,
            i.policy,
            DATE_FORMAT(COALESCE(e.doj, s.doj), '%Y-%m-%d') AS doj
        FROM emp_info e
        LEFT JOIN status s
            ON LOWER(TRIM(e.emp_code)) = LOWER(TRIM(s.emp_code))
        LEFT JOIN incentive i
            ON LOWER(TRIM(e.emp_code)) = LOWER(TRIM(i.emp_code))
           AND i.year = %s
           AND i.month = %s
        {excl_join}
        WHERE (s.emp_code IS NULL OR (s.status = 'Active' AND s.is_deleted = 0))
          AND {excl_where}
    """
    params = [year, month]

    if company and company != SUPER_ADMIN_ALL:
        query += "\n          AND COALESCE(NULLIF(TRIM(e.company), ''), 'MegaServe') = %s\n"
        params.append(company)

    department_value = (str(department).strip() if department is not None else '')
    if department_value and department_value.lower() != 'all':
        query += "\n          AND LOWER(TRIM(COALESCE(e.department, ''))) = LOWER(TRIM(%s))\n"
        params.append(department_value)

    if manager_code:
        query += """
          AND LOWER(TRIM(COALESCE(e.manager_code, ''))) = LOWER(TRIM(%s))
        """
        params.append(manager_code)

    query += """
        ORDER BY e.emp_code
    """

    cursor.execute(query, tuple(params))
    rows = cursor.fetchall()
    for row in rows:
        row['policy'] = _compute_incentive_policy(row.get('doj'), year, month)
    return rows


def _get_incentive_department_list(cursor, company=None):
    """Distinct, non-empty departments of active roster employees for the department filter."""
    excl_join, excl_where = employee_roster_filter('e.emp_code')
    query = f"""
        SELECT DISTINCT TRIM(e.department) AS department
        FROM emp_info e
        LEFT JOIN status s
            ON LOWER(TRIM(e.emp_code)) = LOWER(TRIM(s.emp_code))
        {excl_join}
        WHERE TRIM(COALESCE(e.department, '')) <> ''
          AND (s.emp_code IS NULL OR (s.status = 'Active' AND s.is_deleted = 0))
          AND {excl_where}
    """
    params = []
    if company and company != SUPER_ADMIN_ALL:
        query += "\n          AND COALESCE(NULLIF(TRIM(e.company), ''), 'MegaServe') = %s\n"
        params.append(company)
    query += "\n        ORDER BY department\n"
    cursor.execute(query, tuple(params))
    return [row['department'] for row in cursor.fetchall() if (row.get('department') or '').strip()]


@app.route('/incentive', methods=['GET'])
def incentive():
    if 'emp_code' not in session or session.get('role') not in ('admin', 'super_admin'):
        return redirect(url_for('home'))

    now = datetime.now()
    year = request.args.get('year') or str(now.year)
    month = request.args.get('month') or now.strftime('%B')
    incentive_data = []
    future_period_error = None
    super_admin = _is_super_admin()
    companies = []
    selected_company = ''
    departments = []

    if year and month:
        if _is_future_incentive_period(year, month, now):
            future_period_error = _future_incentive_period_message(now)
        else:
            conn = mysql.connector.connect(**DB_CONFIG)
            cursor = conn.cursor(dictionary=True, buffered=True)
            if super_admin:
                selected_company = get_selected_company()
                companies = get_company_list(cursor)
            incentive_data = _fetch_incentive_overview_rows(
                cursor, year, month, company=(selected_company if super_admin else None))
            departments = _get_incentive_department_list(
                cursor, company=(selected_company if super_admin else None))
            cursor.close()
            conn.close()
    elif super_admin:
        conn = mysql.connector.connect(**DB_CONFIG)
        cursor = conn.cursor(dictionary=True, buffered=True)
        selected_company = get_selected_company()
        companies = get_company_list(cursor)
        departments = _get_incentive_department_list(cursor, company=selected_company)
        cursor.close()
        conn.close()
    else:
        conn = mysql.connector.connect(**DB_CONFIG)
        cursor = conn.cursor(dictionary=True, buffered=True)
        departments = _get_incentive_department_list(cursor)
        cursor.close()
        conn.close()

    return render_template('Admin/incentive.html',
                           incentive_data=incentive_data,
                           year=year,
                           month=month,
                           future_period_error=future_period_error,
                           previous_incentive_month=_previous_incentive_period(year, month)[1],
                           carry_forward_month=_next_incentive_period(year, month)[1],
                           current_year=datetime.now().year,
                           current_month_number=now.month,
                           years=_get_year_list(),
                           is_super_admin=super_admin,
                           companies=companies,
                           selected_company=selected_company,
                           departments=departments)

# -------------------- Incentive Full View Section --------------------
def _fetch_incentive_detail_rows(cursor, year, month, emp_codes=None, status_filter=None, department=None):
    year_value = int(year)
    month_value = _normalize_month_label(month)
    month_num = month_num_from_label(month_value, datetime.now().month)
    scope_sql = ""
    params = [year_value, month_value, year_value, month_value, year_value, month_value, year_value, month_num]

    if emp_codes is not None:
        placeholders = ','.join(['%s'] * len(emp_codes))
        scope_sql = f" AND e.emp_code IN ({placeholders})"
        params.extend(emp_codes)

    department_value = (str(department).strip() if department is not None else '')
    if department_value and department_value.lower() != 'all':
        scope_sql += " AND LOWER(TRIM(COALESCE(e.department, ''))) = LOWER(TRIM(%s))"
        params.append(department_value)

    # status_filter: 'Active' | 'Inactive' | 'all' (None or 'all' means no status restriction).
    # Built AFTER scope_sql so its placeholder order matches the param append order
    # (emp_codes -> department -> status), which stays correct in every combination.
    status_clause = ''
    if status_filter and status_filter.lower() != 'all':
        if status_filter.lower() == 'active':
            status_clause = "(s.emp_code IS NULL OR (s.status = 'Active' AND s.is_deleted = 0))"
        else:
            status_clause = "(s.status = %s AND s.is_deleted = 0)"
            params.append(status_filter)

    excl_join, excl_where = employee_roster_filter('e.emp_code')
    where_prefix = f"WHERE 1=1{scope_sql}"
    if status_clause:
        where_prefix += f" AND {status_clause}"
    where_prefix += f" AND {excl_where}"

    cursor.execute(f"""
        SELECT e.emp_code AS emp_code,
               e.emp_name AS emp_name,
               COALESCE(NULLIF(TRIM(e.company), ''), '-') AS payroll,
               -- DOJ is sourced only from the employee master (emp_info); status.doj is
               -- a trigger-synced mirror. Never from the uploaded incentive sheet / doj import.
               DATE_FORMAT(COALESCE(e.doj, s.doj), '%Y-%m-%d') AS doj,
               COALESCE(NULLIF(TRIM(d.policy), ''), NULLIF(TRIM(i.policy), '')) AS policy,
               d.id AS detail_id,
               i.emp_code AS summary_emp_code,
               i.bonus_average AS rounded_percentage,
               i.bonus_amount AS summary_bonus_amount,
               COALESCE(d.incentive_amount, i.bonus_amount, 0) AS incentive_amount,
               rd.red_dot_count AS current_red_dot_count,
               d.red_dot_month AS stored_red_dot_month,
               i.red_dot AS summary_red_dot,
               COALESCE(d.red_dot_deduction_amount, i.red_dot_deduction) AS stored_red_dot_deduction_amount,
               COALESCE(d.absent_days, att.leave_count, 0) AS absent_days,
               d.absent_days_gt_1_5,
               d.working_days,
               d.incentive_deduction_excess_leave,
               d.previous_incentive_carry_forward,
               COALESCE(d.final_bonus_amount, i.final_amount) AS final_bonus_amount,
               d.remarks AS remarks,
               COALESCE(d.nism_certificate, i.nism_certificate) AS nism_certificate,
               COALESCE(d.amount_to_disburse, i.final_amount) AS amount_to_disburse,
               d.carry_forward_for_month
        FROM emp_info e
        LEFT JOIN status s
            ON LOWER(TRIM(e.emp_code)) = LOWER(TRIM(s.emp_code))
        LEFT JOIN incentive_detailed_log d
            ON (
                LOWER(TRIM(e.emp_name)) = LOWER(TRIM(d.emp_name))
                OR LOWER(TRIM(e.emp_code)) = LOWER(TRIM(d.emp_code))
            )
           AND d.year = %s
           AND d.month = %s
        LEFT JOIN incentive i
            ON (
                LOWER(TRIM(e.emp_name)) = LOWER(TRIM(i.emp_name))
                OR LOWER(TRIM(e.emp_code)) = LOWER(TRIM(i.emp_code))
            )
           AND i.year = %s
           AND i.month = %s
        LEFT JOIN (
            SELECT r.emp_code,
                   COALESCE(SUM(r.red_dot), 0) AS red_dot_count
            FROM reddot r
            WHERE r.year = %s
              AND r.month = %s
            GROUP BY r.emp_code
        ) rd
            ON LOWER(TRIM(e.emp_code)) = LOWER(TRIM(rd.emp_code))
        LEFT JOIN (
            SELECT a.emp_code,
                   COALESCE(SUM(
                       CASE
                           WHEN {_attendance_status_sql('a.Status')} = 'L' THEN 1
                           WHEN {_attendance_status_sql('a.Status')} = 'HD' THEN 0.5
                           ELSE 0
                       END
                   ), 0) AS leave_count
            FROM attendance a
            WHERE YEAR(a.Date) = %s
              AND MONTH(a.Date) = %s
            GROUP BY a.emp_code
        ) att
            ON LOWER(TRIM(e.emp_code)) = LOWER(TRIM(att.emp_code))
        {excl_join}
        {where_prefix}
        ORDER BY e.emp_code ASC
    """, params)
    rows = cursor.fetchall()
    # Resolve carry-forward by name OR code (like the listing join) so a re-coded employee
    # still inherits their previous month's carry-forward amount and remarks.
    key_resolver = _build_employee_key_resolver(rows)
    previous_values = _fetch_previous_incentive_values(cursor, year_value, month_value, resolver=key_resolver)
    accumulated_carry = _fetch_accumulated_carry_remarks(cursor, year_value, month_value, rows)
    nism_history = _fetch_nism_history(cursor, [row.get('emp_code') for row in rows])
    for row in rows:
        if row.get('policy') is None:
            row['policy'] = _compute_incentive_policy(row.get('doj'), year, month)
        policy = row.get('policy') if row.get('policy') is not None else '-'
        incentive_amount = _numeric_or_zero(row.get('incentive_amount'))
        if incentive_amount == 0:
            summary_bonus_amount = _numeric_or_zero(row.get('summary_bonus_amount'))
            if summary_bonus_amount:
                incentive_amount = summary_bonus_amount
            else:
                rounded_percentage = _coerce_decimal(row.get('rounded_percentage'))
                if rounded_percentage is not None and rounded_percentage > 0:
                    incentive_amount = _apply_incentive_policy_amount(
                        _incentive_amount_from_percentage(rounded_percentage),
                        policy,
                    )
        row['incentive_amount'] = incentive_amount
        red_dot_count = _first_red_dot_count(
            row.get('stored_red_dot_month'),
            row.get('summary_red_dot'),
            row.get('current_red_dot_count'),
        )
        if red_dot_count is None:
            red_dot_count = 0
        row['red_dot_month'] = _format_red_dot_count(red_dot_count)
        stored_red_dot_deduction = _coerce_decimal(row.get('stored_red_dot_deduction_amount'))
        row['red_dot_deduction_amount'] = (
            float(stored_red_dot_deduction)
            if stored_red_dot_deduction is not None
            else _red_dot_deduction_from_count(red_dot_count)
        )
        row['absent_days'] = _format_count_value(row.get('absent_days'))
        if row.get('absent_days_gt_1_5') is None:
            row['absent_days_gt_1_5'] = _absent_days_over_one_point_five(row.get('absent_days'))
        if row.get('incentive_deduction_excess_leave') is None and _numeric_or_zero(row.get('working_days')) > 0:
            row['incentive_deduction_excess_leave'] = _incentive_deduction_on_excess_leave(
                row.get('incentive_amount'),
                row.get('absent_days_gt_1_5'),
                row.get('working_days'),
            )
        row['previous_incentive_carry_forward'] = _previous_incentive_value_for_employee(
            previous_values,
            row.get('emp_code'),
            'previous_carry_forward',
        )
        # Full April -> selected-month history (carried forward) followed by this
        # month's own stored remarks; finalize dedups and re-sequences A./B./C. ...
        carried_remarks = accumulated_carry.get(
            str(row.get('emp_code') or '').strip().lower(), ''
        )
        current_stored = _effective_incentive_remark(row.get('remarks'))
        row['remarks'] = _finalize_incentive_remarks(
            _merge_red_dot_remarks(carried_remarks, current_stored),
            row.get('incentive_amount'),
            year_value,
            month_value,
        )
        row['nism_certificate'] = _effective_nism_for_period(
            nism_history,
            row.get('emp_code'),
            year_value,
            month_value,
        )
        has_current_incentive = bool(row.get('detail_id') or row.get('summary_emp_code'))
        if has_current_incentive:
            row['final_bonus_amount'] = _final_bonus_amount(
                row.get('incentive_amount'),
                row.get('previous_incentive_carry_forward'),
                row.get('red_dot_deduction_amount'),
                row.get('incentive_deduction_excess_leave'),
            )
        else:
            row['final_bonus_amount'] = _numeric_or_zero(row.get('final_bonus_amount'))
        row['amount_to_disburse'], row['carry_forward_for_month'] = _amounts_from_nism(
            row.get('final_bonus_amount'),
            row.get('nism_certificate'),
        )
    return rows


def _build_incentive_detail_export_df(rows, year, month_label):
    red_dot_label = f"Red Dot({month_label})"
    _, previous_month_label, _ = _previous_incentive_period(year, month_label)
    _, next_month_label, _ = _next_incentive_period(year, month_label)
    previous_incentive_label = f"Previous Incentive({previous_month_label})"
    carry_forward_label = f"Carry Forward for {next_month_label}"
    export_rows = []
    for row in rows:
        export_rows.append({
            'Employee Code': row.get('emp_code', ''),
            'Employee Name': row.get('emp_name', ''),
            'Payroll': row.get('payroll') or '-',
            'DOJ': row.get('doj') or '-',
            'Policy': row.get('policy') if row.get('policy') is not None else '-',
            'Incentive Amount': row.get('incentive_amount'),
            red_dot_label: row.get('red_dot_month') if row.get('red_dot_month') is not None else '-',
            'Red Dot Deduction Amount': row.get('red_dot_deduction_amount'),
            'Absent Days': row.get('absent_days'),
            'Absent Days(>1.5)': row.get('absent_days_gt_1_5'),
            'Incentive Deduction on Excess leave': row.get('incentive_deduction_excess_leave'),
            previous_incentive_label: row.get('previous_incentive_carry_forward'),
            'Final Bonus Amount': row.get('final_bonus_amount'),
            'Remarks': _format_incentive_export_remark(row.get('remarks')),
            'NISM Certificate': row.get('nism_certificate') or '-',
            'Amount to Disburse': row.get('amount_to_disburse'),
            carry_forward_label: row.get('carry_forward_for_month'),
        })

    columns = [
        'Employee Code',
        'Employee Name',
        'Payroll',
        'DOJ',
        'Policy',
        'Incentive Amount',
        red_dot_label,
        'Red Dot Deduction Amount',
        'Absent Days',
        'Absent Days(>1.5)',
        'Incentive Deduction on Excess leave',
        previous_incentive_label,
        'Final Bonus Amount',
        'Remarks',
        'NISM Certificate',
        'Amount to Disburse',
        carry_forward_label,
    ]
    return pd.DataFrame(export_rows, columns=columns)


def _format_incentive_export_remark(value):
    text = str(value or '').strip()
    if not text or text == '-':
        return '-'
    formatted = re.sub(r'\s*([A-Z])\.\s*', r'\n\1. ', text)
    return formatted.lstrip()


def _apply_incentive_export_widths(worksheet, column_count):
    column_widths = [18, 24, 24, 18, 18, 24, 14, 18, 30, 28, 18, 30, 20, 18, 22, 20, 24]
    for idx in range(1, column_count + 1):
        width = column_widths[idx - 1] if idx <= len(column_widths) else 18
        worksheet.column_dimensions[chr(64 + idx)].width = width
    worksheet.column_dimensions['N'].width = 55

    for row in worksheet.iter_rows(min_row=2):
        remark_line_count = 1
        for cell in row:
            if cell.column_letter == 'N' and cell.value:
                cell.alignment = cell.alignment.copy(wrap_text=True, vertical='top')
                remark_line_count = max(str(cell.value).count('\n') + 1, 1)
        worksheet.row_dimensions[row[0].row].height = max(28, min(220, remark_line_count * 18))


def _send_incentive_detail_export(rows, year, month, prefix):
    month_label = _normalize_month_label(month)
    df = _build_incentive_detail_export_df(rows, year, month_label)
    output = io.BytesIO()
    with pd.ExcelWriter(output, engine='openpyxl') as writer:
        df.to_excel(writer, sheet_name='Detailed Incentive Log', index=False)
        worksheet = writer.sheets['Detailed Incentive Log']
        _apply_incentive_export_widths(worksheet, len(df.columns))

    output.seek(0)
    filename = f"{prefix}_{year}_{month_label.lower()}_detailed_log.xlsx"
    return send_file(
        output,
        mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        as_attachment=True,
        download_name=filename
    )


def _send_incentive_multi_month_export(month_rows, year, start_month, prefix):
    start_month_label = _normalize_month_label(start_month)
    output = io.BytesIO()
    with pd.ExcelWriter(output, engine='openpyxl') as writer:
        wrote_sheet = False
        for month_label, rows in month_rows:
            df = _build_incentive_detail_export_df(rows, year, month_label)
            sheet_name = month_label[:31]
            df.to_excel(writer, sheet_name=sheet_name, index=False)
            _apply_incentive_export_widths(writer.sheets[sheet_name], len(df.columns))
            wrote_sheet = True

        if not wrote_sheet:
            df = pd.DataFrame()
            df.to_excel(writer, sheet_name='No Data', index=False)

    output.seek(0)
    filename = f"{prefix}_{year}_january_to_{start_month_label.lower()}_detailed_log.xlsx"
    return send_file(
        output,
        mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        as_attachment=True,
        download_name=filename
    )


def _update_incentive_remarks_record(cursor, emp_code, year, month, remarks):
    month_label = _normalize_month_label(month)
    year_value = int(year)
    normalized_remarks = (remarks or '').strip()

    _ensure_incentive_red_dot_baseline_table(cursor)

    cursor.execute("""
        UPDATE incentive_detailed_log
        SET remarks = %s
        WHERE emp_code = %s AND year = %s AND month = %s
    """, (normalized_remarks, emp_code, year_value, month_label))
    detail_updated = cursor.rowcount

    cursor.execute("""
        UPDATE incentive
        SET remark = %s
        WHERE emp_code = %s AND year = %s AND month = %s
    """, (normalized_remarks, emp_code, year_value, month_label))
    summary_updated = cursor.rowcount

    cursor.execute("""
        INSERT INTO incentive_red_dot_baseline (
            emp_code, year, month, base_red_dot, base_detail_remarks, base_summary_remark, baseline_source
        )
        VALUES (
            %s,
            %s,
            %s,
            COALESCE((
                SELECT base_red_dot
                FROM incentive_red_dot_baseline
                WHERE emp_code = %s AND year = %s AND month = %s
            ), 0),
            %s,
            %s,
            COALESCE((
                SELECT baseline_source
                FROM incentive_red_dot_baseline
                WHERE emp_code = %s AND year = %s AND month = %s
            ), 'inferred')
        )
        ON DUPLICATE KEY UPDATE
            base_detail_remarks = VALUES(base_detail_remarks),
            base_summary_remark = VALUES(base_summary_remark)
    """, (
        emp_code,
        year_value,
        month_label,
        emp_code,
        year_value,
        month_label,
        normalized_remarks,
        normalized_remarks,
        emp_code,
        year_value,
        month_label,
    ))

    return detail_updated > 0 or summary_updated > 0


def _update_incentive_nism_record(cursor, emp_code, year, month, nism_certificate):
    month_label = _normalize_month_label(month)
    year_value = int(year)
    normalized_nism = _normalize_nism_certificate(nism_certificate)
    start_period = _period_tuple(year_value, month_label)
    current_amount_to_disburse = None
    current_carry_forward_for_month = None
    detail_updated = 0
    summary_updated = 0

    cursor.execute("""
        SELECT year, month, final_bonus_amount
        FROM incentive_detailed_log
        WHERE emp_code = %s
    """, (emp_code,))
    detail_rows = cursor.fetchall()

    for row in detail_rows:
        if isinstance(row, dict):
            row_year = row.get('year')
            row_month = row.get('month')
            final_bonus_amount = row.get('final_bonus_amount')
        else:
            row_year = row[0] if len(row) > 0 else None
            row_month = row[1] if len(row) > 1 else None
            final_bonus_amount = row[2] if len(row) > 2 else None

        period_key = _period_tuple(row_year, row_month)
        if not all(period_key) or period_key < start_period:
            continue

        amount_to_disburse, carry_forward_for_month = _amounts_from_nism(final_bonus_amount, normalized_nism)
        cursor.execute("""
            UPDATE incentive_detailed_log
            SET nism_certificate = %s,
                amount_to_disburse = %s,
                carry_forward_for_month = %s
            WHERE emp_code = %s AND year = %s AND month = %s
        """, (normalized_nism, amount_to_disburse, carry_forward_for_month, emp_code, row_year, _normalize_month_label(row_month)))
        detail_updated += cursor.rowcount

        if period_key == start_period:
            current_amount_to_disburse = amount_to_disburse
            current_carry_forward_for_month = carry_forward_for_month

    cursor.execute("""
        SELECT i.year,
               i.month,
               d.final_bonus_amount,
               i.final_amount
        FROM incentive i
        LEFT JOIN incentive_detailed_log d
            ON LOWER(TRIM(i.emp_code)) = LOWER(TRIM(d.emp_code))
           AND i.year = d.year
           AND i.month = d.month
        WHERE i.emp_code = %s
    """, (emp_code,))
    summary_rows = cursor.fetchall()

    for row in summary_rows:
        if isinstance(row, dict):
            row_year = row.get('year')
            row_month = row.get('month')
            final_bonus_amount = row.get('final_bonus_amount')
            current_final_amount = row.get('final_amount')
        else:
            row_year = row[0] if len(row) > 0 else None
            row_month = row[1] if len(row) > 1 else None
            final_bonus_amount = row[2] if len(row) > 2 else None
            current_final_amount = row[3] if len(row) > 3 else None

        period_key = _period_tuple(row_year, row_month)
        if not all(period_key) or period_key < start_period:
            continue

        base_final_bonus = final_bonus_amount if final_bonus_amount is not None else current_final_amount
        amount_to_disburse, carry_forward_for_month = _amounts_from_nism(base_final_bonus, normalized_nism)
        cursor.execute("""
            UPDATE incentive
            SET nism_certificate = %s,
                final_amount = %s
            WHERE emp_code = %s AND year = %s AND month = %s
        """, (normalized_nism, amount_to_disburse, emp_code, row_year, _normalize_month_label(row_month)))
        summary_updated += cursor.rowcount

        if period_key == start_period and current_amount_to_disburse is None:
            current_amount_to_disburse = amount_to_disburse
            current_carry_forward_for_month = carry_forward_for_month

    if current_amount_to_disburse is None:
        current_amount_to_disburse = 0.0
    if current_carry_forward_for_month is None:
        current_carry_forward_for_month = 0.0

    return (
        detail_updated > 0 or summary_updated > 0,
        normalized_nism,
        current_amount_to_disburse,
        current_carry_forward_for_month,
    )


def _propagate_previous_incentive_to_next_month(cursor, year, month, rows):
    next_year, next_month_label, _ = _next_incentive_period(year, month)
    updated_count = 0

    for row in rows:
        emp_code = (row.get('emp_code') or '').strip()
        if not emp_code:
            continue

        cursor.execute("""
            UPDATE incentive_detailed_log
            SET previous_incentive_carry_forward = %s
            WHERE emp_code = %s
              AND year = %s
              AND month = %s
        """, (
            _round_amount_to_whole(row.get('carry_forward_for_month')),
            emp_code,
            next_year,
            next_month_label,
        ))
        updated_count += cursor.rowcount

    return updated_count


@app.route('/incentive/view-full')
def view_full_incentive():
    if 'emp_code' not in session or session.get('role') not in ('admin', 'super_admin'):
        return redirect(url_for('home'))

    now = datetime.now()
    year = request.args.get('year') or str(now.year)
    month = request.args.get('month') or now.strftime('%B')
    error_message = None
    departments = []

    if _is_future_incentive_period(year, month, now):
        full_data = []
        error_message = _future_incentive_period_message(now)
    else:
        conn = mysql.connector.connect(**DB_CONFIG)
        cursor = conn.cursor(dictionary=True, buffered=True)
        _sync_incentive_red_dot_period(conn, year, month)
        status_param = (request.args.get('status') or '').strip() or 'Active'
        department_param = (request.args.get('department') or '').strip()
        full_data = _fetch_incentive_detail_rows(
            cursor, year, month, status_filter=status_param, department=department_param)
        departments = _get_incentive_department_list(cursor)
        cursor.close()
        conn.close()
    _, previous_incentive_month, _ = _previous_incentive_period(year, month)
    _, carry_forward_month, _ = _next_incentive_period(year, month)

    return render_template(
        'Admin/incentive_detailed_log.html',
        full_data=full_data,
        error_message=error_message,
        year=year,
        month=month,
        previous_incentive_month=previous_incentive_month,
        carry_forward_month=carry_forward_month,
        departments=departments,
    )


@app.route('/incentive/export-detailed')
def export_incentive_detailed_admin():
    if 'emp_code' not in session or session.get('role') not in ('admin', 'super_admin'):
        return redirect(url_for('home'))

    now = datetime.now()
    year = request.args.get('year') or str(now.year)
    month = request.args.get('month') or now.strftime('%B')
    scope = request.args.get('scope') or 'current'
    # Respect the same status filter as the detailed-log view (defaults to Active) so the
    # download only includes the currently-filtered employees, not everyone.
    status_param = (request.args.get('status') or '').strip() or 'Active'
    department_param = (request.args.get('department') or '').strip()
    month_label = _normalize_month_label(month)

    conn = mysql.connector.connect(**DB_CONFIG)
    cursor = conn.cursor(dictionary=True, buffered=True)
    try:
        if scope == 'from_current':
            current_month_num = month_num_from_label(month_label, now.month)
            month_rows = []
            for month_num in range(1, current_month_num + 1):
                export_month = month_name[month_num]
                month_rows.append((
                    export_month,
                    _fetch_incentive_detail_rows(cursor, year, export_month, status_filter=status_param, department=department_param)
                ))
            return _send_incentive_multi_month_export(month_rows, year, month_label, 'admin_incentive')

        rows = _fetch_incentive_detail_rows(cursor, year, month_label, status_filter=status_param, department=department_param)
        return _send_incentive_detail_export(rows, year, month_label, 'admin_incentive')
    finally:
        cursor.close()
        conn.close()


@app.route('/admin/incentive/remarks/update', methods=['POST'])
def admin_update_incentive_remarks():
    if 'emp_code' not in session or session.get('role') != 'admin':
        return jsonify({'success': False, 'message': 'Unauthorized'}), 403

    payload = request.get_json(silent=True) or {}
    emp_code = (payload.get('emp_code') or '').strip()
    year = payload.get('year')
    month = payload.get('month')
    remarks = payload.get('remarks', '')

    if not emp_code or not year or not month:
        return jsonify({'success': False, 'message': 'Employee, year, and month are required.'}), 400
    if _is_future_incentive_period(year, month):
        return jsonify({'success': False, 'message': _future_incentive_period_message()}), 400

    conn = mysql.connector.connect(**DB_CONFIG)
    cursor = conn.cursor()
    try:
        updated = _update_incentive_remarks_record(cursor, emp_code, year, month, remarks)
        conn.commit()
    finally:
        cursor.close()
        conn.close()

    if not updated:
        return jsonify({'success': False, 'message': 'Record not found for the selected period.'}), 404

    return jsonify({'success': True, 'message': 'Remarks saved successfully.'})


@app.route('/admin/incentive/nism/update', methods=['POST'])
def admin_update_incentive_nism():
    if 'emp_code' not in session or session.get('role') != 'admin':
        return jsonify({'success': False, 'message': 'Unauthorized'}), 403

    payload = request.get_json(silent=True) or {}
    emp_code = (payload.get('emp_code') or '').strip()
    year = payload.get('year')
    month = payload.get('month')
    nism_certificate = payload.get('nism_certificate')

    if not emp_code or not year or not month:
        return jsonify({'success': False, 'message': 'Employee, year, and month are required.'}), 400
    if _is_future_incentive_period(year, month):
        return jsonify({'success': False, 'message': _future_incentive_period_message()}), 400

    conn = mysql.connector.connect(**DB_CONFIG)
    cursor = conn.cursor()
    try:
        updated, normalized_nism, amount_to_disburse, carry_forward_for_month = _update_incentive_nism_record(
            cursor,
            emp_code,
            year,
            month,
            nism_certificate,
        )
        conn.commit()
    finally:
        cursor.close()
        conn.close()

    if not updated:
        return jsonify({'success': False, 'message': 'Record not found for the selected period.'}), 404

    return jsonify({
        'success': True,
        'message': 'NISM certificate saved successfully.',
        'nism_certificate': normalized_nism,
        'amount_to_disburse': amount_to_disburse,
        'carry_forward_for_month': carry_forward_for_month,
    })

# -------------------- Incentive Preview --------------------
@app.route('/incentive/preview')
def incentive_preview():
    if 'emp_code' not in session or session.get('role') != 'admin':
        return jsonify([])

    year = request.args.get('year')
    month = request.args.get('month')
    if year and month and _is_future_incentive_period(year, month):
        return jsonify([])

    conn = mysql.connector.connect(**DB_CONFIG)
    cursor = conn.cursor(dictionary=True, buffered=True)
    data = _fetch_incentive_overview_rows(cursor, year, month)
    cursor.close()
    conn.close()

    return jsonify([
        {
            'emp_code': row['emp_code'],
            'emp_name': row['emp_name'],
            'payroll': row.get('payroll') or '-',
            'policy': row.get('policy') if row.get('policy') is not None else '-',
            'doj': row.get('doj') or '-'
        } for row in data
    ])


def _build_incentive_percentage_preview(cursor, year, month, percentage, working_days, department=None):
    year_value = int(year)
    month_label = _normalize_month_label(month)
    rounded_percentage = _round_incentive_percentage(percentage)
    monthly_incentive_amount = _incentive_amount_from_percentage(percentage)
    working_days_value = float(_coerce_decimal(working_days) or Decimal('0'))

    rows = _fetch_incentive_overview_rows(cursor, year_value, month_label, department=department)
    detail_adjustments = _fetch_current_incentive_detail_adjustments(cursor, year_value, month_label)
    red_dot_counts = _fetch_red_dot_counts(cursor, year_value, month_label)
    attendance_leave_counts = _fetch_attendance_leave_counts(cursor, year_value, month_label)
    key_resolver = _build_employee_key_resolver(rows)
    previous_values = _fetch_previous_incentive_values(cursor, year_value, month_label, resolver=key_resolver)
    accumulated_carry = _fetch_accumulated_carry_remarks(cursor, year_value, month_label, rows)
    nism_history = _fetch_nism_history(cursor, [row.get('emp_code') for row in rows])
    preview_rows = []
    for row in rows:
        policy = row.get('policy') if row.get('policy') is not None else '-'
        incentive_amount = _apply_incentive_policy_amount(monthly_incentive_amount, policy)
        detail_adjustment = detail_adjustments.get(str(row.get('emp_code') or '').strip().lower(), {})
        red_dot_count = detail_adjustment.get('red_dot_month')
        if red_dot_count is None:
            red_dot_count = _red_dot_count_for_employee(red_dot_counts, row.get('emp_code'))
        red_dot_deduction = detail_adjustment.get('red_dot_deduction_amount')
        if red_dot_deduction is None:
            red_dot_deduction = _red_dot_deduction_from_count(red_dot_count)
        absent_days = _attendance_leave_count_for_employee(attendance_leave_counts, row.get('emp_code'))
        absent_days_gt_1_5 = _absent_days_over_one_point_five(absent_days)
        incentive_deduction_excess_leave = _incentive_deduction_on_excess_leave(
            incentive_amount,
            absent_days_gt_1_5,
            working_days_value,
        )
        previous_incentive = _previous_incentive_value_for_employee(
            previous_values,
            row.get('emp_code'),
            'previous_carry_forward',
        )
        previous_incentive = _round_amount_to_whole(previous_incentive)
        carried_remarks = accumulated_carry.get(
            str(row.get('emp_code') or '').strip().lower(), ''
        )
        remarks = _finalize_incentive_remarks(
            carried_remarks, incentive_amount, year_value, month_label
        )
        final_bonus_amount = _final_bonus_amount(
            incentive_amount,
            previous_incentive,
            red_dot_deduction,
            incentive_deduction_excess_leave,
        )
        nism_certificate = _effective_nism_for_period(
            nism_history,
            row.get('emp_code'),
            year_value,
            month_label,
        )
        amount_to_disburse, carry_forward_for_month = _amounts_from_nism(final_bonus_amount, nism_certificate)
        preview_rows.append({
            'emp_code': row.get('emp_code'),
            'emp_name': row.get('emp_name'),
            'payroll': row.get('payroll') or '-',
            'doj': row.get('doj') or '-',
            'policy': policy,
            'input_percentage': float(_coerce_decimal(percentage) or Decimal('0')),
            'rounded_percentage': rounded_percentage or 0,
            'working_days': working_days_value,
            'incentive_amount': incentive_amount,
            'red_dot_month': _format_red_dot_count(red_dot_count),
            'red_dot_deduction_amount': red_dot_deduction,
            'absent_days': absent_days,
            'absent_days_gt_1_5': absent_days_gt_1_5,
            'incentive_deduction_excess_leave': incentive_deduction_excess_leave,
            'previous_incentive_carry_forward': previous_incentive,
            'remarks': remarks,
            'nism_certificate': nism_certificate,
            'carry_forward_for_month': carry_forward_for_month,
            'final_bonus_amount': final_bonus_amount,
            'amount_to_disburse': amount_to_disburse,
        })
    return preview_rows


@app.route('/admin/incentive/process-percentage', methods=['POST'])
def process_incentive_percentage():
    if 'emp_code' not in session or session.get('role') != 'admin':
        return jsonify({'success': False, 'message': 'Unauthorized'}), 403

    payload = request.get_json(silent=True) or {}
    year = payload.get('year')
    month = payload.get('month')
    percentage = payload.get('percentage')
    working_days = payload.get('working_days')
    department = payload.get('department')

    if not year or not month:
        return jsonify({'success': False, 'message': 'Please select both year and month.'}), 400
    if _coerce_decimal(percentage) is None:
        return jsonify({'success': False, 'message': 'Please enter a valid incentive percentage.'}), 400
    if _coerce_decimal(working_days) is None or _coerce_decimal(working_days) <= 0:
        return jsonify({'success': False, 'message': 'Please enter a valid number of working days.'}), 400
    try:
        year_value = int(year)
    except (TypeError, ValueError):
        return jsonify({'success': False, 'message': 'Please select a valid year.'}), 400

    month_label = _normalize_month_label(month)
    if month_label == '-':
        return jsonify({'success': False, 'message': 'Please select a valid month.'}), 400
    if _is_future_incentive_period(year_value, month_label):
        return jsonify({'success': False, 'message': _future_incentive_period_message()}), 400

    conn = mysql.connector.connect(**DB_CONFIG)
    cursor = conn.cursor(dictionary=True, buffered=True)
    try:
        rows = _build_incentive_percentage_preview(cursor, year_value, month_label, percentage, working_days, department=department)
    finally:
        cursor.close()
        conn.close()

    return jsonify({
        'success': True,
        'rows': rows,
        'rounded_percentage': _round_incentive_percentage(percentage) or 0,
        'incentive_amount': _incentive_amount_from_percentage(percentage),
        'working_days': float(_coerce_decimal(working_days) or Decimal('0')),
    })


@app.route('/admin/incentive/save-percentage', methods=['POST'])
def save_incentive_percentage():
    if 'emp_code' not in session or session.get('role') != 'admin':
        return jsonify({'success': False, 'message': 'Unauthorized'}), 403

    payload = request.get_json(silent=True) or {}
    year = payload.get('year')
    month = payload.get('month')
    percentage = payload.get('percentage')
    working_days = payload.get('working_days')
    department = payload.get('department')

    if not year or not month:
        return jsonify({'success': False, 'message': 'Please select both year and month.'}), 400
    if _coerce_decimal(percentage) is None:
        return jsonify({'success': False, 'message': 'Please enter a valid incentive percentage.'}), 400
    if _coerce_decimal(working_days) is None or _coerce_decimal(working_days) <= 0:
        return jsonify({'success': False, 'message': 'Please enter a valid number of working days.'}), 400

    try:
        year_value = int(year)
    except (TypeError, ValueError):
        return jsonify({'success': False, 'message': 'Please select a valid year.'}), 400

    month_label = _normalize_month_label(month)
    if month_label == '-':
        return jsonify({'success': False, 'message': 'Please select a valid month.'}), 400
    if _is_future_incentive_period(year_value, month_label):
        return jsonify({'success': False, 'message': _future_incentive_period_message()}), 400

    rounded_percentage = _round_incentive_percentage(percentage) or 0

    conn = mysql.connector.connect(**DB_CONFIG)
    cursor = conn.cursor(dictionary=True, buffered=True)
    try:
        rows = _build_incentive_percentage_preview(cursor, year_value, month_label, percentage, working_days, department=department)
        if not rows:
            message = 'No active employees found for this period.'
            if department and str(department).strip().lower() not in ('', 'all'):
                message = f'No active employees found in the "{department}" department for this period.'
            return jsonify({'success': False, 'message': message}), 400

        insert_cursor = conn.cursor()
        for row in rows:
            insert_cursor.execute("""
                INSERT INTO incentive_detailed_log (
                    emp_code, emp_name, year, month, policy, incentive_amount,
                    red_dot_month, red_dot_deduction_amount, absent_days, absent_days_gt_1_5,
                    working_days, incentive_deduction_excess_leave, previous_incentive_carry_forward,
                    final_bonus_amount, remarks, nism_certificate, amount_to_disburse,
                    carry_forward_for_month
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                ON DUPLICATE KEY UPDATE
                    emp_name = VALUES(emp_name),
                    policy = VALUES(policy),
                    incentive_amount = VALUES(incentive_amount),
                    red_dot_month = VALUES(red_dot_month),
                    red_dot_deduction_amount = VALUES(red_dot_deduction_amount),
                    absent_days = VALUES(absent_days),
                    absent_days_gt_1_5 = VALUES(absent_days_gt_1_5),
                    working_days = VALUES(working_days),
                    incentive_deduction_excess_leave = VALUES(incentive_deduction_excess_leave),
                    previous_incentive_carry_forward = VALUES(previous_incentive_carry_forward),
                    final_bonus_amount = VALUES(final_bonus_amount),
                    nism_certificate = VALUES(nism_certificate),
                    amount_to_disburse = VALUES(amount_to_disburse),
                    carry_forward_for_month = VALUES(carry_forward_for_month)
            """, (
                row.get('emp_code'),
                row.get('emp_name'),
                year_value,
                month_label,
                row.get('policy') if row.get('policy') != '-' else '',
                row.get('incentive_amount'),
                row.get('red_dot_month') or 0,
                row.get('red_dot_deduction_amount') or 0.0,
                row.get('absent_days') or 0.0,
                row.get('absent_days_gt_1_5') or 0.0,
                row.get('working_days') or 0.0,
                row.get('incentive_deduction_excess_leave') or 0.0,
                row.get('previous_incentive_carry_forward') or 0.0,
                row.get('final_bonus_amount'),
                (row.get('remarks') or '').strip(),
                row.get('nism_certificate') or 'No',
                row.get('amount_to_disburse'),
                row.get('carry_forward_for_month') or 0.0,
            ))

        propagated_count = _propagate_previous_incentive_to_next_month(
            insert_cursor,
            year_value,
            month_label,
            rows,
        )

        conn.commit()
        insert_cursor.close()
    except Exception:
        conn.rollback()
        raise
    finally:
        cursor.close()
        conn.close()

    return jsonify({
        'success': True,
        'message': f'Saved incentive detailed log for {len(rows)} employees. Updated previous incentive for {propagated_count} next-month rows.',
        'year': year_value,
        'month': month_label,
        'redirect_url': url_for('view_full_incentive', year=year_value, month=month_label),
    })

# -------------------- Incentive Upload --------------------
def _ensure_incentive_upload_schema(cursor):
    for table_name in ('incentive', 'salary', 'algo'):
        cursor.execute(f"SHOW COLUMNS FROM {table_name} LIKE 'company'")
        if cursor.fetchone():
            cursor.execute(f"ALTER TABLE {table_name} MODIFY COLUMN company VARCHAR(100)")


@app.route('/admin/incentive/upload', methods=['POST'])
def upload_incentive_admin():
    if 'incentive_file' not in request.files:
        return jsonify({'message': 'No file part'}), 400

    file = request.files['incentive_file']
    if file.filename == '':
        return jsonify({'message': 'No selected file'}), 400

    try:
        conn = mysql.connector.connect(**DB_CONFIG)
        cursor = conn.cursor()
        _ensure_incentive_upload_schema(cursor)
        selected_year_raw = request.form.get('year') or request.form.get('selected_year')
        selected_month_raw = request.form.get('month') or request.form.get('selected_month')

        filename = secure_filename(file.filename)
        filepath = os.path.join('uploads', filename)
        os.makedirs('uploads', exist_ok=True)
        file.save(filepath)

        workbook = pd.read_excel(filepath, sheet_name=None, header=None)
        normalized_frames = []
        column_aliases = {
            'code': 'emp_code',
            'employee_code': 'emp_code',
            'employee_code_': 'emp_code',
            'employee_id': 'emp_code',
            'employeeid': 'emp_code',
            'emp_id': 'emp_code',
            'empcode': 'emp_code',
            'emp_code_': 'emp_code',
            'employee_name': 'emp_name',
            'name': 'emp_name',
            'employee': 'emp_name',
            'employee_name_': 'emp_name',
            'emp_name_': 'emp_name',
            'payroll': 'company',
            'payroll_company': 'company',
            'company_name': 'company',
            'percentage': 'percentage',
            'percentage_number': 'percentage_number',
            'percent': 'percentage',
            'incentive_percentage': 'incentive_percentage',
            'incentive_percent': 'incentive_percentage',
            'bonus_percentage': 'bonus_percentage',
            'doj': 'doj',
            'date_of_joining': 'doj',
            'monthname': 'month',
            'month_name': 'month',
            'mon': 'month',
            'remarks': 'remarks',
            'remark': 'remark',
            'comments': 'remarks',
            'red_dot_month': 'red_dot_month',
            'red_dot_deduction_amount': 'red_dot_deduction_amount',
            'red_dot_deduction_amt': 'red_dot_deduction_amount',
            'absent_days_1_5': 'absent_days_gt_1_5',
            'absent_days_gt_1_5': 'absent_days_gt_1_5',
            'absent_days_greater_than_1_5': 'absent_days_gt_1_5',
            'working_days': 'working_days',
            'number_of_working_days': 'working_days',
            'no_of_working_days': 'working_days',
            'incentive_deduction_on_excess_leave': 'incentive_deduction_excess_leave',
            'incentive_deduction_excess_leave': 'incentive_deduction_excess_leave',
            'prev_incentive': 'previous_incentive_carry_forward',
            'prev_incentive_': 'previous_incentive_carry_forward',
            'prev_incentive_carry_forwaded': 'previous_incentive_carry_forward',
            'prev_incentive_carry_forwarded': 'previous_incentive_carry_forward',
            'prev_incentive_carry_forward': 'previous_incentive_carry_forward',
            'previous_incentive_carry_forwaded': 'previous_incentive_carry_forward',
            'previous_incentive_carry_forwarded': 'previous_incentive_carry_forward',
            'previous_incentive_carry_forward': 'previous_incentive_carry_forward',
            'previous_incentive_carry_forward_': 'previous_incentive_carry_forward',
            'carry_forward': 'carry_forward_for_month',
            'carry_forward_for_the_month': 'carry_forward_for_month',
            'final_bonus_amount': 'final_bonus_amount',
            'final_amount': 'final_amount',
            'amount_to_disburse': 'amount_to_disburse',
            'yr': 'year',
            'year_': 'year',
            'month_': 'month',
        }
        header_candidates = set(column_aliases.keys()) | set(INCENTIVE_PERCENTAGE_COLUMNS) | {
            'doj', 'payroll', 'name', 'policy', 'month', 'year', 'incentive_amount'
        }

        def infer_period_from_text(value):
            text = str(value or '').strip()
            if not text or text.lower() == 'nan':
                return None, None

            normalized = re.sub(r'[_\-/]+', ' ', text).strip()
            lowered = normalized.lower()

            inferred_month = None
            inferred_year = None

            for idx in range(1, 13):
                full_name = month_name[idx].lower()
                short_name = full_name[:3]
                if re.search(rf'\b{re.escape(full_name)}\b', lowered) or re.search(rf'\b{re.escape(short_name)}\b', lowered):
                    inferred_month = month_name[idx]
                    break

            year_match = re.search(r'\b(20\d{2}|19\d{2})\b', normalized)
            if year_match:
                inferred_year = int(year_match.group(1))
            else:
                short_year_match = re.search(r'(?<!\d)(\d{2})(?!\d)', normalized)
                if short_year_match:
                    short_year = int(short_year_match.group(1))
                    inferred_year = 2000 + short_year if short_year < 70 else 1900 + short_year

            if not inferred_month:
                numeric_match = re.search(r'\b(0?[1-9]|1[0-2])\b', normalized)
                date_like_month = re.search(r'\b(0?[1-9]|1[0-2])\s*[-/ ]\s*\d{2,4}\b', text)
                only_month_number = re.fullmatch(r'\s*(0?[1-9]|1[0-2])\s*', normalized)
                if numeric_match and (inferred_year is not None or date_like_month or only_month_number):
                    inferred_month = month_name[int(numeric_match.group(1))]

            return inferred_year, inferred_month

        def is_blank_sheet_value(value):
            if pd.isna(value):
                return True
            text = str(value).strip()
            return not text or text == '-' or text.lower() == 'nan'

        def collect_sheet_text(raw_values):
            values = []
            for value in raw_values:
                if is_blank_sheet_value(value):
                    continue
                values.append(str(value).strip())
            return values

        def merge_inferred_period(current_year, current_month, source_text):
            source_year, source_month = infer_period_from_text(source_text)
            return current_year or source_year, current_month or source_month

        def prepare_uploaded_sheet(raw_df, sheet_name):
            if raw_df is None or raw_df.empty:
                return None

            best_row_index = 0
            best_score = -1
            scan_limit = min(len(raw_df.index), 10)

            for idx in range(scan_limit):
                normalized_cells = [_normalize_sheet_header(val) for val in raw_df.iloc[idx].tolist()]
                score = sum(1 for cell in normalized_cells if cell in header_candidates)
                if score > best_score:
                    best_score = score
                    best_row_index = idx

            prepared_df = raw_df.iloc[best_row_index + 1:].copy()
            prepared_df.columns = [_normalize_sheet_header(val) for val in raw_df.iloc[best_row_index].tolist()]
            prepared_df = prepared_df.loc[:, [col for col in prepared_df.columns if col and not str(col).startswith('unnamed')]]
            prepared_df = prepared_df.dropna(how='all')
            if prepared_df.empty:
                return None

            prepared_df = prepared_df.rename(columns={col: column_aliases[col] for col in prepared_df.columns if col in column_aliases})
            dynamic_column_map = {}
            for col in prepared_df.columns:
                col_text = str(col)
                if (
                    col_text.startswith('red_dot')
                    and col_text not in {'red_dot', 'red_dot_month', 'red_dot_deduction_amount'}
                    and 'deduction' not in col_text
                ):
                    dynamic_column_map[col_text] = 'red_dot_month'
                elif (
                    col_text.startswith('prev_incentive')
                    and col_text != 'previous_incentive_carry_forward'
                ):
                    dynamic_column_map[col_text] = 'previous_incentive_carry_forward'
                elif (
                    col_text.startswith('previous_incentive')
                    and col_text != 'previous_incentive_carry_forward'
                ):
                    dynamic_column_map[col_text] = 'previous_incentive_carry_forward'
                elif (
                    ('previous' in col_text or 'prev' in col_text)
                    and 'incentive' in col_text
                    and col_text != 'previous_incentive_carry_forward'
                ):
                    dynamic_column_map[col_text] = 'previous_incentive_carry_forward'
                elif (
                    col_text.startswith('carry_forward')
                    and col_text not in {'carry_forward_for_month', 'previous_incentive_carry_forward'}
                ):
                    dynamic_column_map[col_text] = 'carry_forward_for_month'
            if dynamic_column_map:
                prepared_df = prepared_df.rename(columns=dynamic_column_map)
            prepared_df = prepared_df.loc[:, ~prepared_df.columns.duplicated()]

            inferred_year, inferred_month = infer_period_from_text(sheet_name)
            if best_row_index > 0 and (not inferred_year or not inferred_month):
                title_text = ' '.join(collect_sheet_text(raw_df.iloc[:best_row_index].to_numpy().ravel()))
                inferred_year, inferred_month = merge_inferred_period(inferred_year, inferred_month, title_text)

            if not inferred_month:
                header_values = collect_sheet_text(raw_df.iloc[best_row_index].tolist())
                red_dot_headers = [
                    value for value in header_values
                    if 'red' in value.lower() and 'dot' in value.lower() and 'deduction' not in value.lower()
                ]
                if red_dot_headers:
                    inferred_year, inferred_month = merge_inferred_period(
                        inferred_year,
                        inferred_month,
                        ' '.join(red_dot_headers)
                    )

            if 'year' not in prepared_df.columns and inferred_year:
                prepared_df['year'] = inferred_year
            elif 'year' in prepared_df.columns and inferred_year:
                prepared_df['year'] = prepared_df['year'].apply(
                    lambda value: inferred_year if is_blank_sheet_value(value) else value
                )
            if 'month' not in prepared_df.columns and inferred_month:
                prepared_df['month'] = inferred_month
            elif 'month' in prepared_df.columns and inferred_month:
                prepared_df['month'] = prepared_df['month'].apply(
                    lambda value: inferred_month if is_blank_sheet_value(value) else value
                )

            return prepared_df

        for sheet_name, raw_sheet_df in workbook.items():
            sheet_df = prepare_uploaded_sheet(raw_sheet_df, sheet_name)
            if sheet_df is None or sheet_df.empty:
                continue
            normalized_frames.append(sheet_df)

        if not normalized_frames:
            return jsonify({'message': 'The uploaded Excel file has no readable rows.'}), 400

        df = pd.concat(normalized_frames, ignore_index=True, sort=False)

        df = df.fillna('-')
        df = df.replace(r'^\s*$', '-', regex=True)

        def safe_float(val):
            try:
                return float(val) if val != '-' else 0.0
            except Exception:
                return 0.0

        def safe_int(val):
            try:
                return int(float(val)) if val != '-' else 0
            except Exception:
                return 0

        def safe_text(val, default='-'):
            if val is None:
                return default
            text = str(val).strip()
            if not text or text.lower() == 'nan':
                return default
            return text

        def normalize_text_key(val):
            text = safe_text(val, default='').lower()
            text = re.sub(r'\s+', ' ', text).strip()
            return text

        def normalize_date_key(val):
            text = safe_text(val, default='')
            if not text:
                return None
            try:
                parsed = pd.to_datetime(text, errors='coerce', dayfirst=True)
            except Exception:
                parsed = pd.NaT
            if pd.isna(parsed):
                return None
            return parsed.date().isoformat()

        selected_year = safe_int(selected_year_raw)
        selected_month = _normalize_month_label(selected_month_raw)

        has_identity = 'emp_name' in df.columns or 'emp_code' in df.columns
        has_year = 'year' in df.columns or selected_year > 0
        has_month = 'month' in df.columns
        missing_base = []
        if not has_identity:
            missing_base.append('Employee Name / Name')
        if not has_year:
            missing_base.append('Year')
        if not has_month:
            missing_base.append('Month')
        if missing_base:
            detected_columns = ', '.join(str(col) for col in df.columns)
            return jsonify({'message': f"Missing required headers: {', '.join(missing_base)}. Detected columns: {detected_columns}"}), 400

        summary_input_columns = [
            'company', 'policy', 'bonus_average', 'bonus_amount', 'red_dot',
            'red_dot_deduction', 'nism_certificate', 'nism_amount',
            'final_amount', 'remark', 'remarks', 'incentive_amount',
            'percentage', 'percentage_number', 'incentive_percentage',
            'bonus_percentage',
            'final_bonus_amount', 'amount_to_disburse'
        ]
        detail_input_columns = [
            'policy', 'incentive_amount', 'red_dot_month', 'red_dot_deduction_amount',
            'absent_days', 'absent_days_gt_1_5', 'working_days', 'incentive_deduction_excess_leave',
            'previous_incentive_carry_forward', 'final_bonus_amount', 'remarks',
            'nism_certificate', 'amount_to_disburse', 'carry_forward_for_month'
        ]
        summary_input_present = any(col in df.columns for col in summary_input_columns)
        detail_input_present = any(col in df.columns for col in detail_input_columns)

        if not summary_input_present and not detail_input_present:
            return jsonify({'message': 'No matching incentive columns were found in the uploaded sheet.'}), 400

        insert_summary = summary_input_present
        insert_detail = detail_input_present

        cursor.execute("SELECT emp_code, emp_name, company, doj FROM emp_info")
        employee_lookup = {}
        employee_name_lookup = {}
        for row in cursor.fetchall():
            emp_code_db = safe_text(row[0], default='')
            if not emp_code_db:
                continue
            record = {
                'emp_code': emp_code_db,
                'emp_name': row[1],
                'company': row[2],
                'doj': row[3],
            }
            employee_lookup[emp_code_db.strip().lower()] = record
            name_key = normalize_text_key(row[1])
            if name_key:
                employee_name_lookup.setdefault(name_key, []).append(record)

        upload_periods = []
        merged_rows = {}
        seen_periods = set()
        unresolved_employees = []

        for _, row in df.iterrows():
            emp_code = safe_text(row.get('emp_code'), default='')
            emp_name = safe_text(row.get('emp_name', ''), default='')
            company = safe_text(row.get('company', row.get('payroll', '-')))
            doj_value = row.get('doj', '-')
            row_year = safe_int(row.get('year', selected_year))
            row_month = _normalize_month_label(row.get('month'))
            resolved_employee = None

            if emp_name and emp_name != '-':
                candidates = list(employee_name_lookup.get(normalize_text_key(emp_name), []))
                if len(candidates) > 1 and company not in ['', '-']:
                    company_key = normalize_text_key(company)
                    filtered = [c for c in candidates if normalize_text_key(c.get('company')) == company_key]
                    if filtered:
                        candidates = filtered
                if len(candidates) > 1:
                    doj_key = normalize_date_key(doj_value)
                    if doj_key:
                        filtered = [
                            c for c in candidates
                            if c.get('doj') and str(c.get('doj').isoformat()) == doj_key
                        ]
                        if filtered:
                            candidates = filtered
                if len(candidates) == 1:
                    resolved_employee = candidates[0]

            if not resolved_employee and emp_code and emp_code != '-':
                resolved_employee = employee_lookup.get(emp_code.strip().lower())

            if resolved_employee:
                emp_code = resolved_employee['emp_code']
                if safe_text(resolved_employee.get('emp_name'), default='-') != '-':
                    emp_name = safe_text(resolved_employee.get('emp_name'))
                if safe_text(resolved_employee.get('company'), default='-') != '-':
                    company = safe_text(resolved_employee.get('company'))
                if resolved_employee.get('doj'):
                    doj_value = resolved_employee.get('doj')

            if not emp_code or emp_code == '-' or row_year <= 0 or row_month == '-':
                if emp_name and emp_name != '-' and (not emp_code or emp_code == '-'):
                    unresolved_employees.append(emp_name)
                continue

            merge_key = (emp_code.strip().lower(), row_year, row_month)
            row_dict = row.to_dict()
            row_dict['emp_code'] = emp_code
            row_dict['emp_name'] = emp_name
            row_dict['company'] = company
            row_dict['doj'] = doj_value
            row_dict['year'] = row_year
            row_dict['month'] = row_month
            if merge_key not in merged_rows:
                merged_rows[merge_key] = row_dict
            else:
                for col, val in row_dict.items():
                    normalized_val = safe_text(val, default='-')
                    if normalized_val != '-':
                        merged_rows[merge_key][col] = val

            period_key = (row_year, row_month)
            if period_key not in seen_periods:
                seen_periods.add(period_key)
                upload_periods.append(period_key)

        valid_rows = list(merged_rows.values())

        if not valid_rows:
            if unresolved_employees:
                unresolved_preview = ', '.join(unresolved_employees[:5])
                return jsonify({'message': f"Could not match uploaded employee names with Employees master data: {unresolved_preview}"}), 400
            return jsonify({'message': 'No valid rows found. The uploaded sheet must contain Employee Name plus a month in the sheet name, title, header, or Month column.'}), 400

        month_order = {month_name[idx]: idx for idx in range(1, 13)}
        valid_rows.sort(
            key=lambda item: (
                safe_int(item.get('year')),
                month_order.get(_normalize_month_label(item.get('month')), 0),
                safe_text(item.get('emp_code')),
            )
        )

        if insert_summary:
            for row_year, row_month in upload_periods:
                cursor.execute("DELETE FROM incentive WHERE year = %s AND month = %s", (row_year, row_month))

        if insert_detail:
            _ensure_incentive_red_dot_baseline_table(cursor)
            _ensure_mistake_source_column(cursor)
            for row_year, row_month in upload_periods:
                cursor.execute("DELETE FROM incentive_detailed_log WHERE year = %s AND month = %s", (row_year, row_month))
                cursor.execute("DELETE FROM incentive_red_dot_baseline WHERE year = %s AND month = %s", (row_year, row_month))
                # Drop previously materialized incentive-sheet red dots so this upload
                # re-creates them cleanly (avoids double-counting the new baseline).
                cursor.execute("""
                    DELETE r FROM reddot r
                    JOIN mistake m ON r.mistake_id = m.id
                    WHERE m.year = %s AND m.month = %s AND m.source = 'incentive_sheet'
                """, (row_year, row_month))
                cursor.execute(
                    "DELETE FROM mistake WHERE year = %s AND month = %s AND source = 'incentive_sheet'",
                    (row_year, row_month),
                )

        summary_rows_inserted = 0
        detail_rows_inserted = 0

        for row in valid_rows:
            row_year = safe_int(row.get('year'))
            row_month = _normalize_month_label(row.get('month'))
            emp_code = safe_text(row.get('emp_code'))
            emp_master = employee_lookup.get(emp_code.strip().lower(), {})
            emp_name = safe_text(row.get('emp_name', emp_master.get('emp_name', '-')))
            company = safe_text(row.get('company', emp_master.get('company', '-')))
            uploaded_policy = safe_text(row.get('policy', '-'))
            remark = safe_text(row.get('remark', row.get('remarks', '-')))
            remarks = safe_text(row.get('remarks', row.get('remark', '-')))
            nism_certificate = safe_text(row.get('nism_certificate', '-'))
            uploaded_red_dot_count = _first_red_dot_count(row.get('red_dot_month'), row.get('red_dot'))
            red_dot_count = uploaded_red_dot_count if uploaded_red_dot_count is not None else 0
            red_dot_display_count = _format_red_dot_count(red_dot_count)
            _, red_dot_deduction_input = _first_numeric_row_value(row, ('red_dot_deduction_amount', 'red_dot_deduction'))
            red_dot_deduction = safe_float(red_dot_deduction_input) if red_dot_deduction_input is not None else 0.0
            absent_days = safe_float(row.get('absent_days', '-'))
            absent_days_gt_1_5 = safe_float(row.get('absent_days_gt_1_5', '-'))
            previous_incentive = safe_float(row.get('previous_incentive_carry_forward', '-'))
            policy = uploaded_policy
            _, incentive_amount_input = _first_numeric_row_value(row, ('incentive_amount', 'bonus_amount'))
            incentive_amount = safe_float(incentive_amount_input) if incentive_amount_input is not None else 0.0
            row_working_days = _coerce_decimal(row.get('working_days'))
            working_days = row_working_days if row_working_days is not None and row_working_days > 0 else Decimal('0')
            incentive_deduction_excess_leave = safe_float(row.get('incentive_deduction_excess_leave', '-'))
            _, bonus_average_input = _first_numeric_row_value(
                row,
                ('bonus_average', 'percentage', 'percentage_number', 'incentive_percentage', 'bonus_percentage')
            )
            bonus_average = safe_float(bonus_average_input) if bonus_average_input is not None else 0.0
            _, summary_final_input = _first_numeric_row_value(row, ('final_amount', 'amount_to_disburse', 'final_bonus_amount'))
            summary_final_amount = safe_float(summary_final_input) if summary_final_input is not None else 0.0
            _, detail_final_input = _first_numeric_row_value(row, ('final_bonus_amount', 'final_amount'))
            final_bonus_amount = safe_float(detail_final_input) if detail_final_input is not None else 0.0
            nism_certificate = _normalize_nism_certificate(nism_certificate)
            amount_to_disburse = safe_float(row.get('amount_to_disburse', '-'))
            carry_forward_for_month = safe_float(row.get('carry_forward_for_month', '-'))

            if insert_summary:
                cursor.execute("""
                    INSERT INTO incentive (
                        emp_code, emp_name, company, year, month,
                        bonus_average, bonus_amount, red_dot, policy, red_dot_deduction,
                        nism_certificate, nism_amount, final_amount, remark
                    ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                """, (
                    emp_code,
                    emp_name,
                    company,
                    row_year,
                    row_month,
                    bonus_average,
                    incentive_amount,
                    red_dot_display_count,
                    policy,
                    red_dot_deduction,
                    nism_certificate,
                    safe_float(row.get('nism_amount', '-')),
                    summary_final_amount,
                    remark,
                ))
                summary_rows_inserted += 1

            if insert_detail:
                cursor.execute("""
                    INSERT INTO incentive_detailed_log (
                        emp_code, emp_name, year, month, policy, incentive_amount,
                        red_dot_month, red_dot_deduction_amount, absent_days, absent_days_gt_1_5,
                        working_days, incentive_deduction_excess_leave, previous_incentive_carry_forward,
                        final_bonus_amount, remarks, nism_certificate, amount_to_disburse,
                        carry_forward_for_month
                    ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                """, (
                    emp_code,
                    emp_name,
                    row_year,
                    row_month,
                    policy,
                    incentive_amount,
                    red_dot_display_count,
                    red_dot_deduction,
                    absent_days,
                    absent_days_gt_1_5,
                    float(working_days or Decimal('0')),
                    incentive_deduction_excess_leave,
                    previous_incentive,
                    final_bonus_amount,
                    remarks,
                    nism_certificate,
                    amount_to_disburse,
                    carry_forward_for_month,
                ))
                cursor.execute("""
                    INSERT INTO incentive_red_dot_baseline (
                        emp_code, year, month, base_red_dot, base_detail_remarks, base_summary_remark, baseline_source
                    ) VALUES (%s, %s, %s, %s, %s, %s, %s)
                    ON DUPLICATE KEY UPDATE
                        base_red_dot = VALUES(base_red_dot),
                        base_detail_remarks = VALUES(base_detail_remarks),
                        base_summary_remark = VALUES(base_summary_remark),
                        baseline_source = VALUES(baseline_source)
                """, (
                    emp_code,
                    row_year,
                    row_month,
                    red_dot_display_count,
                    remarks,
                    remark,
                    'upload',
                ))
                detail_rows_inserted += 1

        conn.commit()
        cursor.close()
        conn.close()

        if insert_summary and insert_detail:
            message = f'Uploaded {summary_rows_inserted} incentive summary rows and {detail_rows_inserted} detailed log rows successfully'
        elif insert_detail:
            message = f'Uploaded {detail_rows_inserted} detailed incentive log rows successfully'
        else:
            message = f'Uploaded {summary_rows_inserted} incentive summary rows successfully'

        target_year, target_month = max(
            upload_periods,
            key=lambda p: (p[0], month_order.get(p[1], 0))
        )

        # Materialize uploaded incentive-sheet red dots so they appear in the
        # Red Dot List immediately without requiring a separate view request.
        try:
            conn2 = mysql.connector.connect(**DB_CONFIG)
            try:
                _sync_incentive_red_dot_period(conn2, target_year, target_month)
            finally:
                conn2.close()
        except Exception:
            # Non-fatal: log traceback and continue returning success for upload.
            traceback.print_exc()

        return jsonify({
            'message': message,
            'year': target_year,
            'month': target_month,
            'reddot_url': url_for('reddot_list', year=target_year, month=target_month)
        })

    except Exception as e:
        traceback.print_exc()
        return jsonify({'message': f'Server error during file processing: {e}'}), 500

# -------------------- Incentive Sheet dowmload Template --------------------
@app.route('/incentive/template')
def download_incentive_template():
    # Build absolute path to the template file
    full_path = os.path.join(current_app.root_path, 'static', 'temp', 'incentive.xlsx')
    
    # Debug print (optional)
    print(f"Sending file from: {full_path}")

    return send_file(full_path, as_attachment=True)

# -------------------- Algo Section --------------------
@app.route('/algo', methods=['GET'])
def algo():
    if 'emp_code' not in session or session.get('role') != 'admin':
        return redirect(url_for('home'))

    super_admin = _is_super_admin()
    companies = []
    selected_company = ''
    if super_admin:
        conn = mysql.connector.connect(**DB_CONFIG)
        cursor = conn.cursor(dictionary=True, buffered=True)
        selected_company = get_selected_company()
        companies = get_company_list(cursor)
        cursor.close()
        conn.close()

    return render_template('Admin/algo.html',
                           current_year=datetime.now().year,
                           current_month_number=datetime.now().month,
                           current_month_name=datetime.now().strftime('%B'),
                           years=_get_year_list(),
                           selected_status='Active',
                           is_super_admin=super_admin,
                           companies=companies,
                           selected_company=selected_company)


# -------------------- Algo grid helpers --------------------
ALGO_MONTH_ABBR = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun',
                   'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']
ALGO_MONTH_FULL = ['January', 'February', 'March', 'April', 'May', 'June',
                   'July', 'August', 'September', 'October', 'November', 'December']
ALGO_MONTH_LOOKUP = {}
for _algo_i in range(12):
    ALGO_MONTH_LOOKUP[ALGO_MONTH_ABBR[_algo_i].lower()] = _algo_i + 1
    ALGO_MONTH_LOOKUP[ALGO_MONTH_FULL[_algo_i].lower()] = _algo_i + 1

# First month column shown in the algo grid
ALGO_GRID_START = (2024, 1)


def _algo_month_index(m):
    if m is None:
        return None
    s = str(m).strip().lower()
    if s in ALGO_MONTH_LOOKUP:
        return ALGO_MONTH_LOOKUP[s]
    try:
        n = int(float(s))
        if 1 <= n <= 12:
            return n
    except (TypeError, ValueError):
        pass
    return None


def _algo_label(year, month_index):
    return f"{ALGO_MONTH_ABBR[month_index - 1]}-{str(int(year))[-2:]}"


def _algo_inr(value):
    """Indian-grouped integer string; blank for falsy values."""
    try:
        v = float(value)
    except (TypeError, ValueError):
        return ''
    if not v:
        return ''
    neg = v < 0
    v = abs(round(v))
    s = str(int(v))
    if len(s) > 3:
        last3 = s[-3:]
        rest = s[:-3]
        parts = []
        while len(rest) > 2:
            parts.insert(0, rest[-2:])
            rest = rest[:-2]
        if rest:
            parts.insert(0, rest)
        s = ','.join(parts) + ',' + last3
    return ('-' + s) if neg else s


def _algo_consideration(emp):
    """Consideration month from algo_start, else c_doj, else doj."""
    for key in ('algo_start', 'c_doj', 'doj'):
        d = emp.get(key)
        if d:
            try:
                return _algo_label(d.year, d.month)
            except AttributeError:
                continue
    return '-'


def _emp_algo_start(emp):
    """Algo start date for an employee (stored value, else derived from doj)."""
    started = emp.get('algo_start')
    if started:
        return started
    doj_value = emp.get('doj')
    if doj_value:
        try:
            _, _, algo_start = calculate_doj_related_dates(doj_value)
            return algo_start
        except Exception:
            return None
    return None


def _build_algo_grid(emp_rows, algo_rows, end_period=None, ref_date=None):
    """Build the month-by-month allocation grid keyed off the employee table."""
    if ref_date is None:
        ref_date = datetime.now().date()
    # Month columns: Jan-24 .. current month (or end_period if later)
    now = datetime.now()
    end = (now.year, now.month)
    if end_period and end_period > end:
        end = end_period
    months = []
    y, m = ALGO_GRID_START
    while (y, m) <= end:
        months.append((y, m))
        m += 1
        if m > 12:
            m = 1
            y += 1
    month_cols = [_algo_label(y, m) for (y, m) in months]

    # Allocation lookup: (emp_code_lower, label) -> formatted amount
    alloc = {}
    for r in algo_rows:
        mi = _algo_month_index(r.get('month'))
        yr = r.get('year')
        if mi is None or yr is None:
            continue
        label = _algo_label(int(yr), mi)
        code = (r.get('emp_code') or '').strip().lower()
        alloc[(code, label)] = _algo_inr(r.get('amount_allocated'))

    employees = []
    for e in emp_rows:
        code = e.get('emp_code') or ''
        code_l = code.strip().lower()
        employees.append({
            'emp_code': code or '-',
            'emp_name': e.get('emp_name') or '-',
            'payroll': e.get('company') or '-',
            'consideration': _algo_consideration(e),
            # Algo allocation from doj mgmt (₹2L doubling every 6 months, capped ₹32L),
            # computed live for ref_date — used to compute the algo amount.
            'allocation': float(calculate_algo_allocation(_emp_algo_start(e), ref_date) or 0),
            'cells': {label: alloc.get((code_l, label), '') for label in month_cols},
        })

    return {
        'month_cols': month_cols,
        'algo_employees': employees,
        'algo_has_data': bool(employees),
    }


def _fetch_algo_grid(end_period=None, ref_date=None, status_filter='Active'):
    """Query employee + algo data and build the month-by-month grid.

    status_filter: 'Active' (default), 'Inactive', or 'all'.
    """
    conn = mysql.connector.connect(**DB_CONFIG)
    cursor = conn.cursor(dictionary=True, buffered=True)

    # Employee meta (code, name, payroll, doj, consideration) from the employee table.
    # Exclude Super Admin / Admin / Manager logins (e.g. super01) — they are not real
    # employees on the roster and must not appear in any algo table. Join `status` so
    # we only show Active employees (unless the status filter is changed).
    emp_comp_sql, emp_comp_params = super_admin_company_filter('e.company')
    roster_join, roster_where = employee_roster_filter('e.emp_code')

    status_sql = " AND s.is_deleted = 0"
    status_params = []
    if status_filter and str(status_filter).lower() != 'all':
        status_sql += " AND s.status = %s"
        status_params.append(status_filter)

    cursor.execute(
        "SELECT e.emp_code, e.emp_name, e.company, e.doj, "
        "d.algo_start AS algo_start, d.c_doj AS c_doj "
        "FROM emp_info e "
        "JOIN status s ON LOWER(TRIM(e.emp_code)) = LOWER(TRIM(s.emp_code)) "
        "LEFT JOIN doj d ON LOWER(TRIM(e.emp_code)) = LOWER(TRIM(d.emp_code))"
        + roster_join +
        " WHERE " + roster_where + status_sql + emp_comp_sql + " ORDER BY e.emp_name",
        status_params + emp_comp_params)
    emp_rows = cursor.fetchall()

    # Monthly allocation values from the algo table
    algo_comp_sql, algo_comp_params = super_admin_company_filter('a.company')
    cursor.execute(
        "SELECT a.emp_code, a.year, a.month, a.amount_allocated "
        "FROM algo a WHERE 1=1" + algo_comp_sql,
        algo_comp_params)
    algo_rows = cursor.fetchall()

    cursor.close()
    conn.close()

    return _build_algo_grid(emp_rows, algo_rows, end_period=end_period, ref_date=ref_date)


@app.route('/admin/algo/process', methods=['POST'])
def algo_process():
    if 'emp_code' not in session or session.get('role') != 'admin':
        return jsonify({'success': False, 'message': 'Unauthorized'}), 403

    data = request.get_json(silent=True) or {}
    year = data.get('year')
    month = data.get('month')
    percentage = data.get('percentage')
    status_filter = (data.get('status') or 'Active').strip() or 'Active'

    month_index = _algo_month_index(month)
    if not year or month_index is None:
        return jsonify({'success': False, 'message': 'Please select both year and month.'}), 400
    try:
        pct = float(percentage)
    except (TypeError, ValueError):
        return jsonify({'success': False, 'message': 'Please enter a valid algo percentage.'}), 400

    year_int = int(year)
    target_period = (year_int, month_index)
    target_label = _algo_label(year_int, month_index)
    # Allocation is taken as of the selected month-end (matches doj mgmt's 6-monthly schedule)
    ref_date = date(year_int, month_index, calendar.monthrange(year_int, month_index)[1])

    # Build the grid up to the selected month, then compute the algo amount for that
    # month from each employee's allocation (doj mgmt): algo = allocation * pct / 100.
    view = _fetch_algo_grid(end_period=target_period, ref_date=ref_date, status_filter=status_filter)
    for emp in view['algo_employees']:
        algo_amount = (emp.get('allocation') or 0) * pct / 100.0
        emp['cells'][target_label] = _algo_inr(algo_amount)

    return jsonify({
        'success': True,
        'month_cols': view['month_cols'],
        'rows': view['algo_employees'],
        'target_month': target_label,
        'percentage': pct,
    })

# -------------------- Algo View Full Section --------------------
@app.route('/algo/view-full')
def view_full_algo():
    if 'emp_code' not in session or session.get('role') != 'admin':
        return redirect(url_for('home'))

    status_param = (request.args.get('status') or '').strip() or 'Active'

    super_admin = _is_super_admin()
    companies = []
    selected_company = ''
    if super_admin:
        conn = mysql.connector.connect(**DB_CONFIG)
        cursor = conn.cursor(dictionary=True, buffered=True)
        selected_company = get_selected_company()
        companies = get_company_list(cursor)
        cursor.close()
        conn.close()

    view = _fetch_algo_grid(status_filter=status_param)
    return render_template('Admin/view_full_algo.html',
                           is_super_admin=super_admin,
                           companies=companies,
                           selected_company=selected_company,
                           selected_status=status_param,
                           **view)


# -------------------- Algo Detailed Log Export --------------------
@app.route('/algo/export-detailed')
def export_algo_detailed():
    if 'emp_code' not in session or session.get('role') != 'admin':
        return redirect(url_for('home'))

    status_param = (request.args.get('status') or '').strip() or 'Active'
    view = _fetch_algo_grid(status_filter=status_param)
    columns = ['Employee Code', 'Employee Name', 'Payroll', 'Consideration Month'] + view['month_cols']
    data = []
    for e in view['algo_employees']:
        row = [e['emp_code'], e['emp_name'], e['payroll'], e['consideration']]
        row += [e['cells'].get(m, '') for m in view['month_cols']]
        data.append(row)
    df = pd.DataFrame(data, columns=columns)

    output = io.BytesIO()
    with pd.ExcelWriter(output, engine='openpyxl') as writer:
        df.to_excel(writer, sheet_name='Algo Detailed Log', index=False)
    output.seek(0)
    return send_file(
        output,
        mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        as_attachment=True,
        download_name='algo_detailed_log.xlsx')

# -------------------- Algo Preview --------------------
@app.route('/algo/preview')
def algo_preview():
    if 'emp_code' not in session or session.get('role') != 'admin':
        return jsonify([])

    year = request.args.get('year')
    month = request.args.get('month')

    conn = mysql.connector.connect(**DB_CONFIG)
    cursor = conn.cursor(dictionary=True, buffered=True)
    cursor.execute("SELECT emp_code, emp_name, return_amt FROM algo WHERE year = %s AND month = %s", (year, month))
    data = cursor.fetchall()
    cursor.close()
    conn.close()

    return jsonify([
        {'emp_code': row['emp_code'], 'emp_name': row['emp_name'], 'amount': row['return_amt']} for row in data
    ])

# -------------------- Algo Upload --------------------
@app.route('/algo/upload', methods=['POST'])
def upload_algo():
    if 'emp_code' not in session or session.get('role') != 'admin':
        return redirect(url_for('home'))

    try:
        file = request.files.get('algo_file')
        if not file or not file.filename.endswith('.xlsx'):
            flash('Invalid file type. Please upload an Excel file.', 'error')
            return redirect(url_for('algo'))

        filepath = os.path.join('uploads', secure_filename(file.filename))
        os.makedirs('uploads', exist_ok=True)
        file.save(filepath)

        df = pd.read_excel(filepath)
        df.columns = [col.strip().lower().replace(" ", "_") for col in df.columns]

        expected_cols = ['emp_code', 'emp_name', 'company', 'year', 'month', 'amount_allocated', 'return_amt', 'remark']
        missing = [col for col in expected_cols if col not in df.columns]
        if missing:
            flash(f"Missing columns: {', '.join(missing)}", 'error')
            return redirect(url_for('algo'))

        df = df[expected_cols].fillna('-')

        conn = mysql.connector.connect(**DB_CONFIG)
        cursor = conn.cursor()

        for _, row in df.iterrows():
            cursor.execute("""
                INSERT INTO algo (
                    emp_code, emp_name, company, year, month,
                    amount_allocated, return_amt, remark
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
            """, tuple(row))

        conn.commit()
        cursor.close()
        conn.close()

        flash("Algo data uploaded successfully.", "success")
        return redirect(url_for('algo'))

    except Exception as e:
        print("Upload error:", e)
        flash(f"Server error: {e}", "error")
        return redirect(url_for('algo'))

# -------------------- Algo Template --------------------
@app.route('/algo/template')
def download_algo_template():
    template_path = os.path.join(current_app.root_path, 'static', 'temp', 'algo_template.xlsx')
    return send_file(template_path, as_attachment=True)

# -------------------- Salary Section --------------------
@app.route('/salary', methods=['GET'])
def salary():
    if 'emp_code' not in session or session.get('role') != 'admin':
        return redirect(url_for('home'))

    year = request.args.get('year')
    month = request.args.get('month')
    salary_data = []
    super_admin = _is_super_admin()
    companies = []
    selected_company = ''

    if year and month or super_admin:
        conn = mysql.connector.connect(**DB_CONFIG)
        cursor = conn.cursor(dictionary=True, buffered=True)
        if super_admin:
            selected_company = get_selected_company()
            companies = get_company_list(cursor)
        if year and month:
            comp_sql, comp_params = super_admin_company_filter('e.company')
            comp_join = (" JOIN emp_info e ON LOWER(TRIM(sal.emp_code)) = LOWER(TRIM(e.emp_code))"
                         if comp_sql else "")
            cursor.execute("""
                SELECT sal.emp_code, sal.emp_name, sal.incentive, sal.algo, sal.base_salary, sal.final_salary
                FROM salary sal
                JOIN status s ON sal.emp_code = s.emp_code""" + comp_join + """
                WHERE sal.year = %s AND sal.month = %s AND s.status = 'Active' AND s.is_deleted = 0""" + comp_sql + """
            """, [year, month] + comp_params)
            salary_data = cursor.fetchall()
        cursor.close()
        conn.close()

    return render_template('Admin/salary.html', salary_data=salary_data, year=year, month=month,
                           current_year=datetime.now().year,
                           years=_get_year_list(),
                           is_super_admin=super_admin,
                           companies=companies,
                           selected_company=selected_company)

# -------------------- Salary Full View Section --------------------
@app.route('/salary/view-full')
def view_full_salary():
    if 'emp_code' not in session or session.get('role') != 'admin':
        return redirect(url_for('home'))

    year = request.args.get('year')
    month = request.args.get('month')

    conn = mysql.connector.connect(**DB_CONFIG)
    cursor = conn.cursor(dictionary=True, buffered=True)
    cursor.execute("""
        SELECT emp_code, emp_name, incentive, ins_desc, algo, algo_desc, base_salary, final_salary
        FROM salary
        WHERE year = %s AND month = %s
    """, (year, month))
    full_data = cursor.fetchall()
    cursor.close()
    conn.close()

    return render_template('Admin/view_full_salary.html', full_data=full_data, year=year, month=month)

# -------------------- Salary Preview --------------------
@app.route('/salary/preview')
def salary_preview():
    if 'emp_code' not in session or session.get('role') != 'admin':
        return jsonify([])

    year = request.args.get('year')
    month = request.args.get('month')

    conn = mysql.connector.connect(**DB_CONFIG)
    cursor = conn.cursor(dictionary=True, buffered=True)
    cursor.execute("""
        SELECT emp_code, emp_name, company, incentive, algo, base_salary, final_salary
        FROM salary
        WHERE year = %s AND month = %s
    """, (year, month))
    data = cursor.fetchall()
    cursor.close()
    conn.close()

    return jsonify([
        {
            'emp_code': row['emp_code'],
            'emp_name': row['emp_name'],
            'company': row['company'],
            'incentive': row['incentive'],
            'algo': row['algo'],
            'base_salary': row['base_salary'],
            'final_salary': row['final_salary']
        } for row in data
    ])

# -------------------- Salary Upload --------------------
@app.route('/admin/salary/upload', methods=['POST'])
def upload_salary_admin():
    if 'salary_file' not in request.files:
        return jsonify({'message': 'No file part'}), 400

    file = request.files['salary_file']
    if file.filename == '':
        return jsonify({'message': 'No selected file'}), 400

    try:
        conn = mysql.connector.connect(**DB_CONFIG)
        cursor = conn.cursor()

        filename = secure_filename(file.filename)
        filepath = os.path.join('uploads', filename)
        os.makedirs('uploads', exist_ok=True)
        file.save(filepath)

        df = pd.read_excel(filepath)

        df.columns = [str(c).strip().lower().replace(" ", "_") for c in df.columns]

        header_map = {
            'emp_code': 'emp_code',
            'emp_name': 'emp_name',
            'company': 'company',
            'year': 'year',
            'month': 'month',
            'incentive': 'incentive',
            'ins_desc': 'ins_desc',
            'algo': 'algo',
            'algo_desc': 'algo_desc',
            'base_salary': 'base_salary',
            'final_salary': 'final_salary'
        }

        missing = [v for v in header_map.values() if v not in df.columns]
        if missing:
            for col in missing:
                df[col] = '-'
            flash(f"Missing headers added with default '-': {', '.join(missing)}", "warning")

        df = df[header_map.values()]
        df = df.fillna('-').replace(r'^\s*$', '-', regex=True)

        def safe_float(val):
            try:
                return float(val) if val != '-' else 0.0
            except:
                return 0.0

        def safe_int(val):
            try:
                return int(float(val)) if val != '-' else 0
            except:
                return 0

        month = str(df.iloc[0]['month'])
        year = int(df.iloc[0]['year']) if str(df.iloc[0]['year']).isdigit() else 0

        cursor.execute("SELECT COUNT(*) FROM salary WHERE month = %s AND year = %s", (month, year))
        if cursor.fetchone()[0] > 0:
            return jsonify({'message': f'Data for {month} {year} already exists.'}), 400

        for _, row in df.iterrows():
            cursor.execute("""
                INSERT INTO salary (
                    emp_code, emp_name, company, year, month,
                    incentive, ins_desc, algo, algo_desc,
                    base_salary, final_salary
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            """, (
                str(row['emp_code']),
                str(row['emp_name']),
                str(row['company']),
                safe_int(row['year']),
                str(row['month']),
                safe_float(row['incentive']),
                str(row['ins_desc']),
                safe_float(row['algo']),
                str(row['algo_desc']),
                safe_float(row['base_salary']),
                safe_float(row['final_salary'])
            ))
        conn.commit()
        cursor.close()
        conn.close()

        return jsonify({'message': 'Salary data uploaded successfully'})

    except Exception as e:
        traceback.print_exc()
        return jsonify({'message': f'Server error during file processing: {e}'}), 500

# -------------------- Salary Template Download --------------------
@app.route('/salary/template')
def download_salary_template():
    full_path = os.path.join(current_app.root_path, 'static', 'temp', 'salary.xlsx')
    return send_file(full_path, as_attachment=True)

# -------------------- User Leave Section --------------------
@app.route('/uleave', methods=['GET'])
def uleave():
    """Show the employee leave landing page with balance summary and leave history."""
    if 'emp_code' not in session or session.get('role', '').strip().lower() != 'user':
        return redirect(url_for('home'))
    
    emp_code = session['emp_code']
    today_dt = datetime.now()
    year_arg = request.args.get('year', str(today_dt.year))
    month_arg = request.args.get('month', today_dt.strftime('%B'))
    year_int = int(year_arg) if str(year_arg).isdigit() else today_dt.year
    month_num = month_num_from_label(month_arg, today_dt.month)
    month_num = max(1, min(12, month_num))
    month_label = calendar.month_name[month_num]
    balance_year_int, balance_month_num = year_int, month_num
    if (balance_year_int, balance_month_num) > (today_dt.year, today_dt.month):
        balance_year_int, balance_month_num = today_dt.year, today_dt.month
    month_year = f"{balance_year_int:04d}-{balance_month_num:02d}"

    conn = mysql.connector.connect(**DB_CONFIG)
    cursor = conn.cursor(dictionary=True, buffered=True)
    
    cursor.execute("SELECT emp_name FROM user WHERE emp_code = %s", (emp_code,))
    emp_name = (cursor.fetchone() or {}).get('emp_name', '')

    # Fetch all leaves for the user
    cursor.execute("""
        SELECT la.id, la.from_date, la.to_date, la.leave_type, la.day_type, la.reason, la.status,
               la.manager_action, la.admin_action, la.manager_remark, la.admin_remark,
               la.applied_on, la.is_cancelled,
               mu.emp_name as manager_name
        FROM leave_application la
        LEFT JOIN emp_info ei ON la.emp_code = ei.emp_code
        LEFT JOIN user mu ON ei.manager_code = mu.emp_code
        WHERE la.emp_code=%s
          AND (la.is_cancelled = 0 OR la.is_cancelled IS NULL OR la.admin_action = 'Cancelled' OR la.manager_action = 'Cancelled')
        ORDER BY applied_on DESC, from_date DESC
    """, (emp_code,))
    raw_leaves = cursor.fetchall()

    # End of current month
    if today_dt.month == 12:
        end_of_month = date(today_dt.year, 12, 31)
    else:
        end_of_month = date(today_dt.year, today_dt.month + 1, 1) - timedelta(days=1)

    filtered_leaves = []
    for l in raw_leaves:
        # Check if future dated (starts after current month)
        is_upcoming = l['from_date'] > end_of_month
        status = (l.get('status') or 'Pending').strip()

        # Rule: include all statuses for all months (including Pending/Cancelled in upcoming months)
        # (no filtering-out of upcoming pending/approved/rejected)

        l['approval_trail'], l['remark'] = _format_leave_action_and_remark(l)

        # Normalize cancel flag
        try:
            l['is_cancelled'] = int(bool(l.get('is_cancelled'))) if 'is_cancelled' in l else 0
        except Exception:
            l['is_cancelled'] = 0

        filtered_leaves.append(l)

    try:
        _ensure_leave_summary_schema()
        cursor.execute("SELECT l_doj FROM status WHERE emp_code = %s", (emp_code, ))
        s_row = cursor.fetchone()
        l_doj = s_row['l_doj'] if s_row else None

        _sync_leave_summary_row(cursor, emp_code, emp_name, balance_year_int, balance_month_num, l_doj=l_doj, preserve_existing_components=False)
        conn.commit()

        cursor.execute("SELECT * FROM leave_summary WHERE emp_code=%s AND month_year=%s", (emp_code, month_year))
        leave_summary = cursor.fetchone()

    except Exception as e:
        print(f"[uleave_balance_sync_error] {e}")
        leave_summary = {
            'opening_balance': 0.0, 'leaves_accrued': 0.0, 'leaves_taken': 0.0, 'closing_balance': 0.0, 'lwp': 0.0,
            'opening_pl': 0.0, 'opening_cl': 0.0, 'accrued_pl': 0.0, 'accrued_cl': 0.0, 'closing_pl': 0.0, 'closing_cl': 0.0
        }

    cursor.close(); conn.close()
    return render_template(
        'User/uleave_history.html',
        emp_code=emp_code,
        emp_name=emp_name,
        leave_history=filtered_leaves,
        leave_summary=leave_summary,
        selected_year=year_int,
        selected_month_num=month_num,
        selected_month_label=month_label,
        month_names=list(calendar.month_name)[1:],
    )

# Shows the leave application form and the user's currently pending leave applications.
@app.route('/uleave/apply', methods=['GET', 'POST'])
def uleave_apply():
    """Render and process employee leave applications, including the 10-day backdate window."""
    if 'emp_code' not in session or session.get('role', '').strip().lower() != 'user':
        return redirect(url_for('home'))

    emp_code = session['emp_code']
    conn = mysql.connector.connect(**DB_CONFIG)
    cursor = conn.cursor(dictionary=True, buffered=True)

    # Basic user info
    cursor.execute("SELECT emp_name, pmail FROM user WHERE emp_code = %s", (emp_code,))
    u = cursor.fetchone() or {}
    emp_name = u.get('emp_name', '')
    emp_email = u.get('pmail')

    # Surface only active pending leave applications above the apply form.
    cursor.execute("""
        SELECT from_date, to_date, leave_type, status, applied_on, is_cancelled
        FROM leave_application
        WHERE emp_code = %s
          AND status = 'Pending'
          AND (is_cancelled IS NULL OR is_cancelled = 0)
        ORDER BY applied_on DESC, from_date DESC
        LIMIT 5
    """, (emp_code,))
    recent_leaves = cursor.fetchall()

    if request.method == 'POST':
        from_date  = request.form['from_date']
        to_date    = request.form['to_date']
        leave_type = request.form['leave_type']
        day_type   = request.form['day_type']
        reason     = request.form['reason']
        fd = datetime.strptime(from_date, "%Y-%m-%d").date()
        td = datetime.strptime(to_date,   "%Y-%m-%d").date()
        month_year = fd.strftime("%Y-%m")

        if td < fd:
            flash("To Date cannot be earlier than From Date.", "error")
            cursor.close(); conn.close()
            return redirect(url_for('uleave_apply'))

        # Validation: Half-day must be same day
        if day_type in ['First Half', 'Second Half'] and fd != td:
            flash("Half-day leave (First Half / Second Half) must be for a single date.", "error")
            cursor.close(); conn.close()
            return redirect(url_for('uleave_apply'))

        today_date = date.today()
        earliest_allowed_date = today_date - timedelta(days=10)
        if fd < earliest_allowed_date or td < earliest_allowed_date:
            flash("You can apply for leave up to the last 10 days only.", "error")
            cursor.close(); conn.close()
            return redirect(url_for('uleave_apply'))

        cursor.execute("""
            SELECT COUNT(*) AS cnt
            FROM leave_application
            WHERE emp_code = %s
              AND (status IS NULL OR LOWER(status) != 'rejected')
              AND NOT (to_date < %s OR from_date > %s)
              AND is_cancelled = 0
        """, (emp_code, fd, td))
        row = cursor.fetchone()
        existing_count = row['cnt'] if row and isinstance(row, dict) else (row[0] if row else 0)
        if existing_count and existing_count > 0:
            flash("You have already applied for leave on one or more of the selected date(s).", "duplicate_leave")
            cursor.close(); conn.close()
            return redirect(url_for('uleave_apply'))

        diff = (td - fd).days + 1
        leave_count = 0.5 if day_type in ['First Half', 'Second Half'] else float(diff)

        cursor.execute("""
            INSERT INTO leave_application
                (emp_code, emp_name, month_year, leave_count, from_date, to_date, leave_type, day_type, reason, status)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
        """, (emp_code, emp_name, month_year, leave_count,
              from_date, to_date, leave_type, day_type, reason, 'Pending'))
        conn.commit()
        new_id = cursor.lastrowid

        # Notification Logic
        manager_email = None
        try:
            cursor.execute("""
                SELECT u.pmail 
                FROM user u 
                JOIN emp_info e ON u.emp_code = e.manager_code 
                WHERE e.emp_code = %s
            """, (emp_code,))
            m_row = cursor.fetchone()
            if m_row:
                manager_email = m_row.get('pmail')
        except Exception as e:
            print("[leave apply] Manager email lookup error:", e)

        # Notify Employee
        if emp_email:
            try:
                subject_emp = "📩 Leave Request Submitted -- Pending Approval"
                body_emp = f"""
                <p>Hi {emp_name},</p>
                <p>Your leave request has been submitted successfully and is currently <b>Pending</b>.</p>
                <ul>
                    <li><b>Dates:</b> {from_date} to {to_date}</li>
                    <li><b>Type:</b> {leave_type} ({day_type})</li>
                    <li><b>Reason:</b> {reason}</li>
                </ul>
                <p>You will be notified once a decision is made.</p>
                """
                send_email(emp_email, subject_emp, body_emp)
            except Exception as e: print("[leave apply] employee email error:", e)

        # Notify Manager & Admin with ROLE-SPECIFIC one-click action links so a
        # click records only that side's approval (never finalizes alone).
        try:
            subject_notify = f"📩 New Leave Request Submitted -- {emp_name} ({emp_code})"

            def _notify_body(approve_url, reject_url, who):
                return f"""
            <p><b>{emp_name}</b> has applied for leave.</p>
            <ul>
                <li><b>Dates:</b> {from_date} to {to_date}</li>
                <li><b>Type:</b> {leave_type} ({day_type})</li>
                <li><b>Reason:</b> {reason}</li>
                <li><b>Status:</b> Pending</li>
            </ul>
            <p>Acting as <b>{who}</b>:</p>
            <p>
                <a href='{approve_url}' style='padding: 8px 16px; background: #10b981; color: white; text-decoration: none; border-radius: 4px;'>Approve</a>
                &nbsp;
                <a href='{reject_url}' style='padding: 8px 16px; background: #ef4444; color: white; text-decoration: none; border-radius: 4px;'>Reject</a>
            </p>
            <p style='color:#6b7280;font-size:12px;'>A leave is only finalised once BOTH the Manager and Admin approve.</p>
            """

            # Admin / HR copy (acts as Admin)
            admin_approve = build_leave_action_url(new_id, 'approve', 'admin')
            admin_reject = build_leave_action_url(new_id, 'reject', 'admin')
            send_email(HR_EMAIL, subject_notify, _notify_body(admin_approve, admin_reject, 'Admin'))

            # Manager copy (acts as Manager)
            if manager_email:
                mgr_approve = build_leave_action_url(new_id, 'approve', 'manager')
                mgr_reject = build_leave_action_url(new_id, 'reject', 'manager')
                send_email(manager_email, subject_notify, _notify_body(mgr_approve, mgr_reject, 'Manager'))
        except Exception as e: print("[leave apply] Notification email error:", e)

        cursor.close(); conn.close()
        flash("Leave application submitted successfully!", "success")
        return redirect(url_for('uleave_history'))

    cursor.close(); conn.close()
    return render_template('User/uleave_apply.html', emp_code=emp_code, emp_name=emp_name, recent_leaves=recent_leaves)

@app.route('/uleave/history', methods=['GET'])
def uleave_history():
    """Redirect to the main leave landing page which now shows history."""
    return redirect(url_for('uleave'))

@app.route('/uleave/balance', methods=['GET'])
def uleave_balance_api():
    """Return refreshed leave balance JSON for the logged-in employee."""
    if 'emp_code' not in session or session.get('role', '').strip().lower() != 'user':
        return jsonify({'ok': False, 'message': 'Unauthorized'}), 403

    _ensure_leave_summary_schema()

    emp_code = session['emp_code']
    today = datetime.now()
    year_arg = request.args.get('year', str(today.year))
    month_arg = request.args.get('month', today.strftime('%B'))
    year_int = int(year_arg) if str(year_arg).isdigit() else today.year
    month_num = month_num_from_label(month_arg, today.month)
    month_num = max(1, min(12, month_num))
    requested_year_int = year_int
    requested_month_num = month_num
    if (year_int, month_num) > (today.year, today.month):
        year_int, month_num = today.year, today.month
    month_year = f"{year_int:04d}-{month_num:02d}"

    conn = mysql.connector.connect(**DB_CONFIG)
    cur = conn.cursor(dictionary=True, buffered=True)

    try:
        # 1. Employee metadata
        cur.execute("""
            SELECT COALESCE(u.emp_name, e.emp_name, %s) AS emp_name,
                   s.l_doj
            FROM user u
            LEFT JOIN emp_info e ON LOWER(TRIM(e.emp_code)) = LOWER(TRIM(u.emp_code))
            LEFT JOIN status s ON LOWER(TRIM(s.emp_code)) = LOWER(TRIM(u.emp_code))
            WHERE u.emp_code = %s
        """, (session.get('emp_name', ''), emp_code))
        s_row = cur.fetchone()
        l_doj = s_row['l_doj'] if s_row else None
        emp_name = (s_row or {}).get('emp_name') or session.get('emp_name', '')

        _sync_leave_summary_row(cur, emp_code, emp_name, year_int, month_num, l_doj=l_doj, preserve_existing_components=False)
        conn.commit()

        # 2. Return updated row
        cur.execute("SELECT * FROM leave_summary WHERE emp_code=%s AND month_year=%s", (emp_code, month_year))
        row = cur.fetchone()
        return jsonify({
            'ok': True,
            'data': row,
            'requested': {'year': requested_year_int, 'month': requested_month_num},
            'effective': {'year': year_int, 'month': month_num},
        })

    except Exception as e:
        return jsonify({'ok': False, 'message': str(e)}), 500
    finally:
        cur.close()
        conn.close()


@app.route('/user/check-balance-record', methods=['GET'])
def user_check_balance_record():
    """Show the logged-in user's month-wise check balance history."""
    if 'emp_code' not in session or session.get('role', '').strip().lower() != 'user':
        return redirect(url_for('home'))

    _ensure_leave_summary_schema()

    emp_code = session['emp_code']
    today = datetime.now().date()
    year_arg = request.args.get('year', str(today.year))
    year_int = int(year_arg) if str(year_arg).isdigit() else today.year

    conn = mysql.connector.connect(**DB_CONFIG)
    cur = conn.cursor(dictionary=True, buffered=True)

    try:
        cur.execute("""
            SELECT COALESCE(u.emp_name, e.emp_name, %s) AS emp_name,
                   s.l_doj
            FROM user u
            LEFT JOIN emp_info e ON LOWER(TRIM(e.emp_code)) = LOWER(TRIM(u.emp_code))
            LEFT JOIN status s ON LOWER(TRIM(s.emp_code)) = LOWER(TRIM(u.emp_code))
            WHERE u.emp_code = %s
        """, (session.get('emp_name', ''), emp_code))
        employee = cur.fetchone() or {}
        emp_name = employee.get('emp_name') or session.get('emp_name', '')
        l_doj = _coerce_to_date(employee.get('l_doj'))

        start_date = l_doj if isinstance(l_doj, date) else date(year_int, 1, 1)
        start_year = min(start_date.year, year_int)
        for y, m in iter_months(start_year, 1, year_int, 12):
            period_first = date(y, m, 1)
            if period_first > today:
                break
            if l_doj and period_first < date(l_doj.year, l_doj.month, 1):
                continue
            _sync_leave_summary_row(
                cur,
                emp_code,
                emp_name,
                y,
                m,
                l_doj=l_doj,
                preserve_existing_components=False
            )

        conn.commit()

        cur.execute("""
            SELECT id, emp_code, emp_name, month_year,
                   leaves_taken, opening_balance, leaves_accrued, closing_balance, lwp,
                   opening_pl, opening_cl, accrued_pl, accrued_cl, closing_pl, closing_cl,
                   last_updated
            FROM leave_summary
            WHERE emp_code = %s
              AND month_year LIKE %s
            ORDER BY month_year
        """, (emp_code, f"{year_int:04d}-%"))
        rows = cur.fetchall() or []
        latest_row = rows[-1] if rows else None

        return render_template(
            'User/check_balance_record.html',
            rows=rows,
            latest_row=latest_row,
            year=year_int,
            years=_get_year_list(year_int),
            username=emp_name
        )
    finally:
        cur.close()
        conn.close()


# -------------------- User Requests --------------------
# (Consolidated into single GET/POST implementation further below.)
@app.route('/urequest/cancel/<int:request_id>', methods=['POST'])
def urequest_cancel(request_id):
    if 'emp_code' not in session or session.get('role', '').strip().lower() != 'user':
        return redirect(url_for('home'))

    if not _request_workflow_ready():
        flash('Request workflow database columns are not ready. Please contact Admin.', 'error')
        return redirect(url_for('urequest'))
    id_column = _request_workflow_id_column()
    if not id_column:
        flash('Request workflow database identifier is not ready. Please contact Admin.', 'error')
        return redirect(url_for('urequest'))
    id_column_sql = _request_workflow_quoted_column(id_column)

    emp_code = session['emp_code']
    emp_name = session.get('emp_name', '')
    conn = mysql.connector.connect(**DB_CONFIG)
    cursor = conn.cursor(dictionary=True, buffered=True)

    try:
        cursor.execute(f"SELECT * FROM user_requests WHERE {id_column_sql} = %s", (request_id,))
        req = cursor.fetchone()
        if not req:
            flash('Request not found.', 'error')
            return redirect(url_for('urequest'))
        _normalize_request_row(req)

        if req.get('emp_code') != emp_code:
            flash('Unauthorized.', 'error')
            return redirect(url_for('urequest'))

        if not _request_is_pending(req):
            flash('Only pending requests can be cancelled.', 'error')
            return redirect(url_for('urequest'))

        if not _request_admin_pending(req):
            flash('This request has already been finalized by Admin.', 'error')
            return redirect(url_for('urequest'))

        action_by = emp_name or emp_code
        cancel_note = 'Cancelled by employee'
        cursor.execute(f"""
            UPDATE user_requests
            SET status = %s,
                action_by = %s,
                action_date = NOW(),
                admin_remark = %s
            WHERE {id_column_sql} = %s
              AND emp_code = %s
              AND status = 'Pending'
              AND admin_action = 'Pending'
        """, ('Rejected', action_by, cancel_note, request_id, emp_code))

        if cursor.rowcount == 0:
            conn.rollback()
            flash('Could not cancel request. It may already be processed.', 'error')
            return redirect(url_for('urequest'))

        conn.commit()

        flash('Request cancelled successfully.', 'success')
    except Exception as e:
        flash(f'Error cancelling request: {e}', 'error')
    finally:
        cursor.close()
        conn.close()

    return redirect(url_for('urequest'))

# -------------------- User: Make a Request --------------------
@app.route('/urequest/apply', methods=['GET', 'POST'])
def urequest_apply():
    if 'emp_code' not in session or session.get('role', '').strip().lower() != 'user':
        return redirect(url_for('home'))

    if not _request_workflow_ready():
        flash('Request workflow database columns are not ready. Please contact Admin.', 'error')
        return redirect(url_for('urequest'))

    emp_code = session['emp_code']
    conn = mysql.connector.connect(**DB_CONFIG)
    cursor = conn.cursor(dictionary=True, buffered=True)

    # Fetch user details
    cursor.execute("SELECT emp_name FROM user WHERE emp_code = %s", (emp_code,))
    user = cursor.fetchone()
    emp_name = user['emp_name'] if user else ''

    if request.method == 'POST':
        title = (request.form.get('request_title') or '').strip()
        desc = (request.form.get('description') or '').strip()
        
        if title and desc:
            try:
                # 1) Insert request
                cursor.execute("""
                    INSERT INTO user_requests (
                        emp_code, emp_name, request_title, request_description,
                        manager_action, admin_action, status, created_at
                    )
                    VALUES (%s, %s, %s, %s, 'Pending', 'Pending', 'Pending', NOW())
                """, (emp_code, emp_name, title, desc))
                conn.commit()
                flash('Request submitted successfully.', 'success')
                
                # 2) Fetch emails for notification
                cursor.execute("""
                    SELECT u.pmail 
                    FROM user u 
                    JOIN emp_info e ON u.emp_code = e.manager_code 
                    WHERE e.emp_code = %s
                """, (emp_code,))
                mgr_row = cursor.fetchone()
                manager_email = mgr_row.get('pmail') if mgr_row else None

                cursor.execute("SELECT pmail FROM user WHERE emp_code = %s", (emp_code,))
                u_row = cursor.fetchone()
                user_email = u_row.get('pmail') if u_row else None
                
                # 3) Trigger Notifications
                if manager_email:
                    subject_mgr = f"New Request from {emp_name}: {title}"
                    body_mgr = f"""
                    <p>Hi,</p>
                    <p><b>{emp_name}</b> ({emp_code}) has submitted a new request via the User Panel.</p>
                    <p><b>Title:</b> {title}</p>
                    <p><b>Description:</b> {desc}</p>
                    <p>Please review and take preliminary action in the <a href="{url_for('manage_requests', _external=True)}">Manager Dashboard</a>.</p>
                    <p>Best Regards,<br>MegaServe ERP System</p>
                    """
                    send_email(manager_email, subject_mgr, body_mgr)
                
                # Admin Notifications
                subject_admin = f"[Admin Notification] New Request: {title} ({emp_name})"
                body_admin = f"""
                <p>A new user request has been submitted by <b>{emp_name}</b>.</p>
                <hr>
                <p><b>Title:</b> {title}</p>
                <p><b>Description:</b> {desc}</p>
                <p>Status: <b>Pending Manager Review</b></p>
                """
                for admin_mail in HR_EMAIL:
                    send_email(admin_mail, subject_admin, body_admin)
                
                # User Confirmation
                if user_email:
                    subject_user = "Your Request has been Submitted"
                    body_user = f"""
                    <p>Hi {emp_name},</p>
                    <p>Your request '<b>{title}</b>' has been successfully submitted and is now <b>Pending</b>.</p>
                    <p>It will first be reviewed by your Manager, followed by final action from the Admin.</p>
                    <p>Best Regards,<br>MegaServe Tech</p>
                    """
                    send_email(user_email, subject_user, body_user)

            except Exception as e:
                print(f"[UREQUEST_ERROR] {e}")
                flash(f"Error submitting request: {e}", "error")
        else:
            flash("Title and Description are required.", "error")

        cursor.close()
        conn.close()
        return redirect(url_for('urequest_apply'))

    cursor.close()
    conn.close()
    return render_template('User/urequest_apply.html', emp_name=emp_name)


# -------------------- User Requests --------------------
@app.route('/urequest', methods=['GET', 'POST'])
def urequest():
    if 'emp_code' not in session or session.get('role', '').strip().lower() != 'user':
        return redirect(url_for('home'))

    if not _request_workflow_ready():
        flash('Request workflow database columns are not ready. Please contact Admin.', 'error')
        return redirect(url_for('dashboard'))

    emp_code = session['emp_code']
    conn = mysql.connector.connect(**DB_CONFIG)
    cursor = conn.cursor(dictionary=True, buffered=True)

    # Fetch user details
    cursor.execute("SELECT emp_name FROM user WHERE emp_code = %s", (emp_code,))
    user = cursor.fetchone()
    emp_name = user['emp_name'] if user else ''

    if request.method == 'POST':
        title = request.form.get('request_title')
        description = request.form.get('request_description')

        if title and description:
            cursor.execute("""
                INSERT INTO user_requests (
                    emp_code, emp_name, request_title, request_description,
                    manager_action, admin_action, status, created_at
                )
                VALUES (%s, %s, %s, %s, 'Pending', 'Pending', 'Pending', NOW())
            """, (emp_code, emp_name, title, description))
            conn.commit()
            flash('Request submitted successfully!', 'success')
        else:
            flash('Title and Description are required.', 'error')
        
        cursor.close()
        conn.close()
        return redirect(url_for('urequest'))

    # Fetch filtered history
    status_filter = request.args.get('status', 'All')

    query = "SELECT * FROM user_requests WHERE emp_code = %s"
    params = [emp_code]
    if status_filter != 'All':
        query += " AND status = %s"
        params.append(status_filter)
    query += " ORDER BY created_at DESC"

    cursor.execute(query, tuple(params))
    request_history = cursor.fetchall()
    _normalize_request_rows(request_history)

    # Request counts for stats
    cursor.execute("""
        SELECT 
            COUNT(CASE WHEN status = 'Pending' THEN 1 END) AS pending,
            COUNT(CASE WHEN status = 'Approved' THEN 1 END) AS approved,
            COUNT(CASE WHEN status = 'Rejected' THEN 1 END) AS rejected
        FROM user_requests
        WHERE emp_code = %s
        """, (emp_code,))
    request_counts = cursor.fetchone() or {'pending': 0, 'approved': 0, 'rejected': 0}

    cursor.close()
    conn.close()

    return render_template('User/urequest.html', 
                           emp_name=emp_name, 
                           request_history=request_history,
                           request_counts=request_counts,
                           current_filter=status_filter)

# -------------------- Admin Leave Section --------------------
# Force reload - fixing NameError: hide_pending
# Builds the admin/manager leave review tables, including applied dates.
@app.route('/leave')
def leave():
    """Load admin/manager leave tables for pending review and approved/rejected history."""
    if 'emp_code' not in session:
        return redirect(url_for('home'))

    role = session.get('role')
    emp_code = session.get('emp_code')

    if role not in ['admin', 'manager']:
        return redirect(url_for('home'))

    month = datetime.now().strftime('%B')
    year = datetime.now().year

    leave_summary = []
    pending_leaves = []
    super_admin = _is_super_admin()
    companies = []
    selected_company = ''

    try:
        conn = mysql.connector.connect(**DB_CONFIG)
        cursor = conn.cursor(dictionary=True, buffered=True)

        # Show leaves from today onwards
        today_date = datetime.now().date()
        current_month = datetime.now().month
        current_year = datetime.now().year

        # Custom view logic
        view_mode = request.args.get('view')
        status_filter = request.args.get('status')
 
        if view_mode == 'current_leave':
            # For admin dashboard cards we want Approved current-month behaviour
            # but do NOT force manager views to Approved only. Managers will see current+upcoming.
            if role in ('admin', 'super_admin'):
                status_filter = 'Approved'
        elif view_mode == 'pending':
            status_filter = 'Pending'


        if role in ('admin', 'super_admin'):
            # Super Admin: optionally scope every query below to the selected company
            comp_sql, comp_params = super_admin_company_filter('ei.company')
            if super_admin:
                selected_company = get_selected_company()
                companies = get_company_list(cursor)
            # Main Leaves section: show all leaves by default (no date restriction).
            # Only apply the Approved+current-month overlap when user explicitly requests view=current_leave.
            if view_mode == 'current_leave':
                first_day_of_month = today_date.replace(day=1)
                last_day_of_month = (first_day_of_month + relativedelta(months=1)) - timedelta(days=1)
                cursor.execute("""
                    SELECT la.id, la.emp_code, la.emp_name, la.leave_type, la.applied_on, la.from_date, la.to_date, la.status,
                           la.is_cancelled,
                           la.admin_action, la.manager_action, la.manager_remark, la.admin_remark,
                           la.admin_approved_by, la.manager_approved_by,
                           mu.emp_name as manager_name
                    FROM leave_application la
                    JOIN status s ON la.emp_code = s.emp_code
                    LEFT JOIN emp_info ei ON la.emp_code = ei.emp_code
                    LEFT JOIN user mu ON ei.manager_code = mu.emp_code
                    WHERE la.status = 'Approved'
                      AND (la.is_cancelled IS NULL OR la.is_cancelled = 0)
                      AND la.from_date <= %s AND la.to_date >= %s
                      AND s.status = 'Active' AND s.is_deleted = 0""" + comp_sql + """
                    ORDER BY la.from_date DESC
                """, [last_day_of_month, first_day_of_month] + comp_params)
                leave_summary = cursor.fetchall()
            else:
                if status_filter:
                    # If status filter provided, apply it without date restriction
                    cursor.execute("""
                        SELECT la.id, la.emp_code, la.emp_name, la.leave_type, la.applied_on, la.from_date, la.to_date, la.status,
                               la.is_cancelled,
                               la.admin_action, la.manager_action, la.manager_remark, la.admin_remark,
                               la.admin_approved_by, la.manager_approved_by,
                               mu.emp_name as manager_name
                        FROM leave_application la
                        JOIN status s ON la.emp_code = s.emp_code
                        LEFT JOIN emp_info ei ON la.emp_code = ei.emp_code
                        LEFT JOIN user mu ON ei.manager_code = mu.emp_code
                        WHERE la.status = %s AND s.status = 'Active' AND s.is_deleted = 0""" + comp_sql + """
                        ORDER BY la.from_date DESC
                    """, [status_filter] + comp_params)
                else:
                    # Default: list only FINALIZED leaves (admin took the final action).
                    # A request stays out of this Approved/Rejected table while it is still
                    # Pending -- it lives solely in the "Pending Applications" panel until the
                    # admin (or super admin) approves/rejects it. Manager recommendations keep
                    # the status Pending, so they never leak in here.
                    cursor.execute("""
                        SELECT la.id, la.emp_code, la.emp_name, la.leave_type, la.applied_on, la.from_date, la.to_date, la.status,
                               la.is_cancelled,
                               la.admin_action, la.manager_action, la.manager_remark, la.admin_remark,
                               la.admin_approved_by, la.manager_approved_by,
                               mu.emp_name as manager_name
                        FROM leave_application la
                        JOIN status s ON la.emp_code = s.emp_code
                        LEFT JOIN emp_info ei ON la.emp_code = ei.emp_code
                        LEFT JOIN user mu ON ei.manager_code = mu.emp_code
                        WHERE s.status = 'Active' AND s.is_deleted = 0
                          AND la.status <> 'Pending'
                          AND (la.is_cancelled = 0 OR la.is_cancelled IS NULL OR la.admin_action = 'Cancelled' OR la.manager_action = 'Cancelled')""" + comp_sql + """
                        ORDER BY la.from_date DESC
                    """, comp_params)
                leave_summary = cursor.fetchall()

            # Format trail and remark for Admin's summary view.
            for leave in leave_summary:
                leave['approver_display'], leave['display_remark'] = _format_leave_action_and_remark(leave)

            # Get pending leaves for Admin panel — current month + upcoming only
            # (to_date in the current month or later), matching the dashboard count.
            pending_query = """
                SELECT la.id, la.emp_code, la.emp_name, la.applied_on, la.from_date, la.to_date,
                       la.leave_type, la.day_type, la.reason, la.status,
                       la.is_cancelled,
                       la.manager_action, la.admin_action, la.manager_remark, la.admin_remark,
                       la.manager_approved_by, la.admin_approved_by,
                       ei.manager_code, mu.emp_name as manager_name
                FROM leave_application la
                JOIN status s ON la.emp_code = s.emp_code
                LEFT JOIN emp_info ei ON la.emp_code = ei.emp_code
                LEFT JOIN user mu ON ei.manager_code = mu.emp_code
                WHERE la.status = 'Pending'
                  AND (la.is_cancelled IS NULL OR la.is_cancelled = 0)
                  AND la.to_date >= DATE_SUB(CURDATE(), INTERVAL DAYOFMONTH(CURDATE()) - 1 DAY)
                  AND s.status = 'Active' AND s.is_deleted = 0""" + comp_sql + """
                ORDER BY la.from_date ASC
            """
            cursor.execute(pending_query, comp_params)
            pending_leaves = cursor.fetchall()

            # Format action log and remark for admin pending panel.
            for leave in pending_leaves:
                leave['approver_display'], leave['display_remark'] = _format_leave_action_and_remark(leave)
        else:  # manager
            manager_code = session.get('manager_code') or session.get('emp_code')
            if not manager_code:
                flash("Manager code not found. Please contact admin.", "error")
                return redirect(url_for('home'))

            # Get subordinates' emp_codes (Active only)
            cursor.execute("""
                SELECT e.emp_code 
                FROM emp_info e
                JOIN status s ON e.emp_code = s.emp_code
                WHERE e.manager_code = %s AND s.status = 'Active' AND s.is_deleted = 0
            """, (manager_code,))
            sub_emp_codes = [row['emp_code'] for row in cursor.fetchall()]
            if not sub_emp_codes:
                sub_emp_codes = ['']  # to avoid empty IN

            # Manager Leaves view
            fmt = ','.join(['%s'] * len(sub_emp_codes))
            
            if view_mode == 'current_leave':
                # Clicked from Dashboard: Show ONLY Approved current-month leaves (matching dashboard count)
                first_day_of_month = today_date.replace(day=1)
                last_day_of_month = (first_day_of_month + relativedelta(months=1)) - timedelta(days=1)
                base_query = f"""
                    SELECT la.emp_code, la.emp_name, la.leave_type, la.applied_on, la.from_date, la.to_date, la.status,
                           la.is_cancelled,
                           la.admin_action, la.manager_action, la.manager_remark, la.admin_remark,
                           la.admin_approved_by, la.manager_approved_by,
                           mu.emp_name as manager_name
                    FROM leave_application la
                    LEFT JOIN emp_info ei ON la.emp_code = ei.emp_code
                    LEFT JOIN user mu ON ei.manager_code = mu.emp_code
                    WHERE la.admin_action = 'Approved'
                      AND (la.is_cancelled IS NULL OR la.is_cancelled = 0)
                      AND la.from_date <= %s AND la.to_date >= %s
                      AND la.emp_code IN ({fmt})
                """
                params = [last_day_of_month, first_day_of_month] + sub_emp_codes
            else:
                # Default Leaves Section: include all leaves from any month for team
                base_query = f"""
                    SELECT la.emp_code, la.emp_name, la.leave_type, la.applied_on, la.from_date, la.to_date, la.status,
                           la.is_cancelled,
                           la.admin_action, la.manager_action, la.admin_approved_by, la.manager_approved_by,
                           la.manager_remark, la.admin_remark,
                           mu.emp_name as manager_name
                    FROM leave_application la
                    LEFT JOIN emp_info ei ON la.emp_code = ei.emp_code
                    LEFT JOIN user mu ON ei.manager_code = mu.emp_code
                    WHERE la.emp_code IN ({fmt})
                      AND (la.is_cancelled = 0 OR la.is_cancelled IS NULL OR la.admin_action = 'Cancelled' OR la.manager_action = 'Cancelled')
                """
                params = list(sub_emp_codes)

                # Apply status filter if explicitly provided (e.g., from dropdown/tabs).
                # With no explicit filter, hide still-Pending requests so this Approved/
                # Rejected table only reflects leaves the admin has finalized -- pending
                # ones remain solely in the "Pending Applications" panel.
                if status_filter and status_filter != 'All':
                    base_query += " AND status = %s"
                    params.append(status_filter)
                else:
                    base_query += " AND la.status <> 'Pending'"

            # Sort upcoming/current first
            base_query += " ORDER BY from_date ASC"
            cursor.execute(base_query, tuple(params))
            leave_summary = cursor.fetchall()

            # Format trail and remark for Manager's summary view.
            for leave in leave_summary:
                leave['approver_display'], leave['display_remark'] = _format_leave_action_and_remark(leave)

            # Pending leaves for subordinates: only current month + upcoming
            # (to_date in the current month or later).
            pending_query = f"""
                SELECT la.id, la.emp_code, la.emp_name, la.applied_on, la.from_date, la.to_date, la.leave_type, la.day_type, la.reason, la.status,
                       la.is_cancelled,
                       la.manager_action, la.admin_action, la.manager_remark, la.admin_remark,
                       la.manager_approved_by, la.admin_approved_by,
                       mu.emp_name as manager_name
                FROM leave_application la
                LEFT JOIN emp_info ei ON la.emp_code = ei.emp_code
                LEFT JOIN user mu ON ei.manager_code = mu.emp_code
                WHERE la.status = 'Pending'
                  AND (la.is_cancelled IS NULL OR la.is_cancelled = 0)
                  AND la.to_date >= DATE_SUB(CURDATE(), INTERVAL DAYOFMONTH(CURDATE()) - 1 DAY)
                  AND la.emp_code IN ({fmt})
                ORDER BY la.from_date ASC
            """
            cursor.execute(pending_query, tuple(sub_emp_codes))
            pending_leaves = cursor.fetchall()

            # Format action log and remark for manager pending panel.
            for leave in pending_leaves:
                leave['approver_display'], leave['display_remark'] = _format_leave_action_and_remark(leave)

        cursor.close()
        conn.close()
    except mysql.connector.Error as err:
        flash(f"Database Error: {err}", "error")

    template = 'Admin/leave.html' if role in ('admin', 'super_admin') else 'Manager/leave.html'

    return render_template(template,
                           leave_summary=leave_summary,
                           pending_leaves=pending_leaves,
                           month=month,
                           year=year,
                           is_super_admin=super_admin,
                           companies=companies,
                           selected_company=selected_company)

# -------------------- Check Balance routing --------------------
@app.route('/check_balance', methods=['GET'])
def check_balance():
    """Send each role to the leave balance page they are allowed to use."""
    if 'emp_code' not in session:
        return redirect(url_for('home'))

    role = session.get('role', '').strip().lower()
    if role in ('admin', 'super_admin'):
        return redirect(url_for('leave_balance'))
    elif role == 'manager':
        return redirect(url_for('manager_leave_balance'))
    elif role == 'user':
        return redirect(url_for('uleave'))

    return redirect(url_for('home'))

# -------------------- Two-level leave approval helpers --------------------
def _norm_action(value):
    """Normalize an approval-action value, defaulting blanks to 'Pending'."""
    v = (value or 'Pending').strip()
    return v if v else 'Pending'


def _derive_leave_status(manager_action, admin_action, manager_required=True):
    """Single source of truth for a leave's overall status.

    The Admin holds the FINAL decision:
      - Admin Cancelled -> Cancelled
      - Admin Approved  -> Approved   (final, regardless of the manager)
      - Admin Rejected  -> Rejected   (final, regardless of the manager)
      - Admin Pending   -> Pending    (the manager's action is only a
                                        recommendation; a manager may act until
                                        the admin takes the final decision)
    `manager_required` is accepted for backward compatibility but intentionally
    unused -- the admin alone finalizes the request.
    """
    a = _norm_action(admin_action)
    if a == 'Cancelled':
        return 'Cancelled'
    if a == 'Approved':
        return 'Approved'
    if a == 'Rejected':
        return 'Rejected'
    # Admin has not acted yet -> the request stays Pending (manager only recommends).
    return 'Pending'


def _leave_manager_required(cursor, emp_code):
    """True when the employee has a manager who must approve before the admin."""
    try:
        cursor.execute("SELECT manager_code FROM emp_info WHERE emp_code = %s", (emp_code,))
        row = cursor.fetchone()
    except Exception:
        return True
    if not row:
        return False
    mc = row.get('manager_code') if isinstance(row, dict) else row[0]
    mc = (mc or '').strip()
    if not mc or mc.lower() in ('none', 'null'):
        return False
    return mc != emp_code


def _leave_recipient_emails(cursor, emp_code):
    """Return (employee_email, manager_email) for leave notifications."""
    emp_email = manager_email = None
    try:
        cursor.execute("SELECT pmail FROM user WHERE emp_code = %s", (emp_code,))
        r = cursor.fetchone() or {}
        emp_email = r.get('pmail') if isinstance(r, dict) else (r[0] if r else None)
    except Exception:
        pass
    try:
        cursor.execute(
            "SELECT u.pmail FROM user u JOIN emp_info e ON u.emp_code = e.manager_code "
            "WHERE e.emp_code = %s",
            (emp_code,))
        r = cursor.fetchone()
        if r:
            manager_email = r.get('pmail') if isinstance(r, dict) else r[0]
    except Exception:
        pass
    return emp_email, manager_email


def _mark_leave_attendance(cursor, leave):
    """Stamp attendance rows for each day of an approved leave."""
    f_date = leave.get('from_date')
    t_date = leave.get('to_date')
    e_code = leave.get('emp_code')
    e_name = leave.get('emp_name')
    d_type = leave.get('day_type')
    if not (f_date and t_date):
        return
    att_status = 'L' if d_type == 'Full Day' else 'HD'
    curr_d = f_date
    while curr_d <= t_date:
        cursor.execute("""
            INSERT INTO attendance (emp_code, emp_name, Date, Status, Month, Year)
            VALUES (%s, %s, %s, %s, %s, %s)
            ON DUPLICATE KEY UPDATE Status = VALUES(Status), Month = VALUES(Month), Year = VALUES(Year)
        """, (e_code, e_name, curr_d, att_status, curr_d.strftime('%B'), curr_d.year))
        curr_d += timedelta(days=1)


def _notify_leave_decision(cursor, leave, overall_status, actor_role,
                           manager_action, admin_action):
    """Email the employee on EVERY manager/admin action.

    - Admin acts   -> final decision mail (Approved/Rejected).
    - Manager acts -> recommendation mail; the request still awaits the Admin's
      final decision. HR is also nudged so they can finalize.
    """
    emp_email, _manager_email = _leave_recipient_emails(cursor, leave.get('emp_code'))
    emp_name = leave.get('emp_name', '')

    def _d(x):
        try:
            return x.strftime('%d/%m/%Y')
        except Exception:
            return str(x) if x is not None else ''

    dates = f"{_d(leave.get('from_date'))} &rarr; {_d(leave.get('to_date'))}"
    ltype = f"{leave.get('leave_type', '')} ({leave.get('day_type', '')})"

    is_admin = (actor_role or '').strip().lower() in ('admin', 'super_admin')
    decision = _norm_action(admin_action) if is_admin else _norm_action(manager_action)

    if is_admin:
        # Final decision taken by the Admin.
        icon = '✅' if decision == 'Approved' else '❌'
        subject = f"{icon} Leave {decision} -- {emp_name}"
        note = (f"Your leave request has been <b>{decision}</b> by the "
                f"<b>Admin</b> (final decision).")
        status_line = decision
    else:
        # Manager recommendation; still awaiting the Admin's final decision.
        icon = '🟢' if decision == 'Approved' else '🔴'
        subject = f"{icon} Leave {decision} by Manager -- {emp_name}"
        note = (f"Your leave request has been <b>{decision}</b> by your "
                f"<b>Manager</b>. It now awaits the <b>Admin</b>'s final decision.")
        status_line = f"{overall_status} (awaiting Admin)"

    if emp_email:
        body = f"""
        <p>Hi {emp_name},</p>
        <p>{note}</p>
        <ul>
          <li><b>Dates:</b> {dates}</li>
          <li><b>Type:</b> {ltype}</li>
          <li><b>Status:</b> <b>{status_line}</b></li>
        </ul>
        """
        try:
            send_email(emp_email, subject, body)
        except Exception:
            pass

    # When the Manager acts, nudge HR/Admin to take the final decision.
    if not is_admin:
        try:
            fyi = f"""
            <p>{emp_name}'s leave was <b>{decision} by the Manager</b> and now awaits
            the <b>Admin</b> final decision.</p>
            <ul>
              <li><b>Dates:</b> {dates}</li>
              <li><b>Type:</b> {ltype}</li>
            </ul>
            """
            send_email(HR_EMAIL, f"📥 Awaiting Admin Decision -- {emp_name}", fyi)
        except Exception:
            pass


def _apply_leave_decision(cursor, conn, leave, role, action, approver_code, remark):
    """Apply one manager/admin approve|reject decision through the two-level workflow.

    Derives the overall status from BOTH approval actions and only triggers
    attendance / summary / employee email when the request reaches a final
    state. Returns {ok, status, finalized, message}.
    """
    leave_id = leave['id']
    emp_code = leave.get('emp_code')
    role = (role or '').strip().lower()
    is_admin = role in ('admin', 'super_admin')
    decision = 'Approved' if action == 'approve' else 'Rejected'

    current_status = (leave.get('status') or 'Pending').strip()
    if int(bool(leave.get('is_cancelled'))) == 1 or current_status.lower() == 'cancelled' \
            or _norm_action(leave.get('admin_action')) == 'Cancelled':
        return {'ok': False, 'status': current_status, 'finalized': False,
                'message': 'Request already cancelled.'}
    if current_status.lower() != 'pending':
        return {'ok': False, 'status': current_status, 'finalized': False,
                'message': f'Already {current_status.lower()}.'}

    manager_action = _norm_action(leave.get('manager_action'))
    admin_action = _norm_action(leave.get('admin_action'))
    if is_admin:
        admin_action = decision
    else:
        manager_action = decision

    # Admin holds the final decision; a manager action keeps the request Pending.
    new_status = _derive_leave_status(manager_action, admin_action)

    if is_admin:
        cursor.execute("""
            UPDATE leave_application
            SET admin_action = %s, admin_approved_by = %s, admin_remark = %s, status = %s
            WHERE id = %s AND (status IS NULL OR LOWER(status) = 'pending')
              AND (is_cancelled IS NULL OR is_cancelled = 0)
        """, (admin_action, approver_code, remark, new_status, leave_id))
    else:
        cursor.execute("""
            UPDATE leave_application
            SET manager_action = %s, manager_approved_by = %s, manager_remark = %s, status = %s
            WHERE id = %s AND (status IS NULL OR LOWER(status) = 'pending')
              AND (is_cancelled IS NULL OR is_cancelled = 0)
        """, (manager_action, approver_code, remark, new_status, leave_id))
    conn.commit()

    if cursor.rowcount == 0:
        return {'ok': False, 'status': current_status, 'finalized': False,
                'message': 'Already processed by someone else.'}

    finalized = new_status in ('Approved', 'Rejected')

    if new_status == 'Approved':
        try:
            _mark_leave_attendance(cursor, leave)
            conn.commit()
            update_leave_summary_for_employee(emp_code)
        except Exception as e:
            print(f"[leave decision] attendance/summary failed emp={emp_code}: {e}")

    try:
        _notify_leave_decision(cursor, leave, new_status, role, manager_action, admin_action)
    except Exception as e:
        print(f"[leave decision] notification failed: {e}")

    if finalized:
        message = f'Leave {new_status.lower()} successfully.'
    elif decision == 'Approved':
        message = 'Manager approval recorded. Awaiting Admin final decision.'
    else:
        message = 'Manager rejection recorded. Awaiting Admin final decision.'

    return {'ok': True, 'status': new_status, 'finalized': finalized, 'message': message}


# -------------------- Approve/Reject Leave --------------------
@app.route('/leave/action/<int:leave_id>/<action>', methods=['GET', 'POST'])
def leave_action(leave_id, action):
    """Approve or reject a leave request from the admin/manager review table."""
    ajax = request.headers.get('X-Requested-With') == 'XMLHttpRequest'
    action = (action or '').lower()
    if action not in ('approve', 'reject'):
        if ajax:
            return jsonify({'ok': False, 'message': 'Invalid action.'}), 400
        return "❌ Invalid action.", 400

    new_status = 'Approved' if action == 'approve' else 'Rejected'
    remark = (request.form.get('remark', '') or '').strip()
    conn = cursor = None

    # small helper for date formatting in emails
    def _fmt_date(d):
        try:
            return d.strftime('%d/%m/%Y')
        except Exception:
            return str(d) if d is not None else ''

    try:
        conn = mysql.connector.connect(**DB_CONFIG)
        cursor = conn.cursor(dictionary=True, buffered=True)

        # 1) Fetch the leave row
        cursor.execute("SELECT * FROM leave_application WHERE id = %s", (leave_id,))
        leave = cursor.fetchone()
        if not leave:
            if ajax:
                return jsonify({'ok': False, 'message': 'Leave application not found.'}), 404
            return "❌ Leave application not found.", 404

        # Check permissions
        role = session.get('role')
        emp_code_session = session.get('emp_code')
        if role == 'manager':
            cursor.execute("SELECT manager_code FROM emp_info WHERE emp_code = %s", (leave['emp_code'],))
            mgr_row = cursor.fetchone()
            if not mgr_row or mgr_row['manager_code'] != emp_code_session:
                if ajax:
                    return jsonify({'ok': False, 'message': 'Access denied.'}), 403
                return "Access denied.", 403
        elif role not in ('admin', 'super_admin'):
            if ajax:
                return jsonify({'ok': False, 'message': 'Access denied.'}), 403
            return "Access denied.", 403

        current_status = (leave.get('status') or 'Pending').strip()
        # Prevent admin/manager actions on cancelled requests
        is_cancelled_flag = int(bool(leave.get('is_cancelled'))) if 'is_cancelled' in leave else 0
        if is_cancelled_flag == 1 or (str(leave.get('status') or '').strip().lower() == 'cancelled') or (str(leave.get('admin_action') or '').strip().lower() == 'cancelled'):
            msg = 'Request already cancelled.'
            if ajax:
                return jsonify({'ok': False, 'message': msg}), 409
            return f"⚠ {msg}", 409

        if current_status.lower() != 'pending':
            msg = f"Already {current_status.lower()}."
            if ajax:
                return jsonify({'ok': False, 'message': msg, 'status': current_status}), 409
            return f"⚠ {msg}", 409

        # 2) Apply the decision through the shared two-level workflow.
        #    Status is derived from BOTH approvals; the admin no longer finalizes
        #    alone, and emails fire only when the request reaches a final state.
        approver_code = session.get('emp_code', 'admin')
        result = _apply_leave_decision(cursor, conn, leave, role, action, approver_code, remark)

        if not result['ok']:
            if ajax:
                return jsonify({'ok': False, 'message': result['message'], 'status': result['status']}), 409
            return f"⚠ {result['message']}", 409

        if ajax:
            return jsonify({'ok': True, 'message': result['message'], 'id': leave_id, 'status': result['status']}), 200

        flash(result['message'], "success")
        return redirect(url_for('leave'))

    except Exception as e:
        if ajax:
            return jsonify({'ok': False, 'message': f'Error: {e}'}), 500
        return f"<h2>❌ Error: {e}</h2>", 500

    finally:
        try:
            if cursor: cursor.close()
            if conn: conn.close()
        except Exception:
            pass


@app.route('/leave/cancel/<int:leave_id>', methods=['POST'])
def leave_cancel(leave_id):
    """Cancel a pending leave from admin/manager panels while preserving the approval trail."""
    if 'emp_code' not in session or session.get('role') not in ['admin', 'manager']:
        return jsonify({'ok': False, 'message': 'Unauthorized'}), 403

    role = session.get('role')
    approver_code = session.get('emp_code')
    remark = (request.form.get('remark', '') or '').strip()
    ajax = request.headers.get('X-Requested-With') == 'XMLHttpRequest'

    conn = cursor = None
    try:
        conn = mysql.connector.connect(**DB_CONFIG)
        cursor = conn.cursor(dictionary=True, buffered=True)

        cursor.execute("SELECT * FROM leave_application WHERE id = %s", (leave_id,))
        leave = cursor.fetchone()
        if not leave:
            if ajax:
                return jsonify({'ok': False, 'message': 'Leave application not found.'}), 404
            return "❌ Leave application not found.", 404

        if role == 'manager':
            cursor.execute("SELECT manager_code FROM emp_info WHERE emp_code = %s", (leave['emp_code'],))
            mgr_row = cursor.fetchone()
            if not mgr_row or mgr_row.get('manager_code') != approver_code:
                if ajax:
                    return jsonify({'ok': False, 'message': 'Access denied.'}), 403
                return "Access denied.", 403

        # Only non-finalized pending requests can be cancelled in this direction
        current_status = (leave.get('status') or 'Pending').strip()
        is_cancelled_flag = int(bool(leave.get('is_cancelled', 0)))
        if current_status.lower() != 'pending' or is_cancelled_flag == 1:
            msg = 'Only pending leaves can be cancelled.'
            if ajax:
                return jsonify({'ok': False, 'message': msg}), 409
            flash(msg, 'error')
            return redirect(url_for('leave'))

        _ensure_leave_cancel_enum_support(cursor)

        if role == 'manager':
            cursor.execute("""
                UPDATE leave_application
                SET status = 'Pending', is_cancelled = 0,
                    manager_remark = %s, manager_action = 'Cancelled', manager_approved_by = %s
                WHERE id = %s
                  AND (status IS NULL OR LOWER(status) = 'pending')
                  AND (is_cancelled IS NULL OR is_cancelled = 0)
            """, (remark, approver_code, leave_id))
        else:
            cursor.execute("""
                UPDATE leave_application
                SET status = 'Cancelled', is_cancelled = 1,
                    admin_remark = %s, admin_action = 'Cancelled', admin_approved_by = %s
                WHERE id = %s
                  AND (status IS NULL OR LOWER(status) = 'pending')
                  AND (is_cancelled IS NULL OR is_cancelled = 0)
            """, (remark, approver_code, leave_id))

        if cursor.rowcount == 0:
            msg = 'Already processed by someone else.'
            if ajax:
                return jsonify({'ok': False, 'message': msg}), 409
            flash(msg, 'error')
            return redirect(url_for('leave'))

        conn.commit()

        try:
            cursor.execute("SELECT pmail FROM user WHERE emp_code = %s", (leave['emp_code'],))
            u_row = cursor.fetchone() or {}
            emp_email = u_row.get('pmail')
            if emp_email:
                action_by = 'Manager' if role == 'manager' else 'Admin'
                if role == 'manager':
                    subject = "⏳ Leave Cancellation Requested by Manager"
                    body = f"""
                    <p>Hi {leave.get('emp_name','')},</p>
                    <p>Your leave request from {leave.get('from_date')} to {leave.get('to_date')} has been marked <b>Cancelled by Manager</b>.</p>
                    <p>This is still <b>waiting for Admin final decision</b>.</p>
                    <p>Remark: {remark or 'No remark provided'}</p>
                    """
                else:
                    subject = f"🚫 Leave Cancelled by {action_by}"
                    body = f"""
                    <p>Hi {leave.get('emp_name','')},</p>
                    <p>Your leave request from {leave.get('from_date')} to {leave.get('to_date')} has been <b>Cancelled by {action_by}</b>.</p>
                    <p>Remark: {remark or 'No remark provided'}</p>
                    """
                send_email(emp_email, subject, body)
        except Exception as e:
            print(f"[leave_cancel] notification error: {e}")

        if ajax:
            message = 'Cancellation sent for Admin final decision.' if role == 'manager' else 'Leave cancelled successfully.'
            return jsonify({'ok': True, 'message': message, 'id': leave_id}), 200

        flash('Cancellation sent for Admin final decision.' if role == 'manager' else 'Leave cancelled successfully.', 'success')
        return redirect(url_for('leave'))

    except Exception as e:
        if ajax:
            return jsonify({'ok': False, 'message': str(e)}), 500
        return f"<h2>❌ Error: {e}</h2>", 500

    finally:
        try:
            if cursor: cursor.close()
            if conn: conn.close()
        except Exception:
            pass


@app.route('/leave/revoke/<int:leave_id>', methods=['POST'])
def leave_revoke(leave_id):
    """Let Admin undo a final leave action and return the request to Pending."""
    if 'emp_code' not in session or session.get('role') != 'admin':
        return jsonify({'ok': False, 'message': 'Unauthorized'}), 403

    ajax = request.headers.get('X-Requested-With') == 'XMLHttpRequest'
    conn = cursor = None
    try:
        conn = mysql.connector.connect(**DB_CONFIG)
        cursor = conn.cursor(dictionary=True, buffered=True)

        cursor.execute("SELECT * FROM leave_application WHERE id = %s", (leave_id,))
        leave = cursor.fetchone()
        if not leave:
            if ajax:
                return jsonify({'ok': False, 'message': 'Leave application not found.'}), 404
            return "Leave application not found.", 404

        previous_admin_action = (leave.get('admin_action') or 'Pending').strip()
        if previous_admin_action not in ('Approved', 'Rejected', 'Cancelled'):
            msg = 'No admin action available to revoke.'
            if ajax:
                return jsonify({'ok': False, 'message': msg}), 409
            flash(msg, 'error')
            return redirect(url_for('leave'))

        cursor.execute("""
            UPDATE leave_application
            SET admin_action = 'Pending',
                admin_approved_by = NULL,
                admin_remark = '',
                status = 'Pending',
                is_cancelled = 0
            WHERE id = %s
        """, (leave_id,))

        if previous_admin_action == 'Approved':
            _remove_leave_attendance_records(cursor, leave)

        conn.commit()

        if previous_admin_action == 'Approved':
            try:
                update_leave_summary_for_employee(leave.get('emp_code'))
            except Exception as e:
                print(f"[leave_revoke] summary update failed for {leave.get('emp_code')}: {e}")

        if ajax:
            return jsonify({'ok': True, 'message': 'Admin action revoked successfully.', 'id': leave_id}), 200

        flash('Admin action revoked successfully.', 'success')
        return redirect(url_for('leave'))

    except Exception as e:
        if ajax:
            return jsonify({'ok': False, 'message': str(e)}), 500
        return f"<h2>Error: {e}</h2>", 500

    finally:
        try:
            if cursor: cursor.close()
            if conn: conn.close()
        except Exception:
            pass


# -------------------- Manager Leave Approval --------------------
@app.route('/manager/leave/action/<int:leave_id>/<action>', methods=['GET', 'POST'])
def manager_leave_action(leave_id, action):
    """Record a manager's recommendation without finalizing the employee leave status."""
    if session.get('role') != 'manager':
        flash("Access denied.", "error")
        return redirect(url_for('home'))

    ajax = request.headers.get('X-Requested-With') == 'XMLHttpRequest'
    action = (action or '').lower()
    if action not in ('approve', 'reject'):
        if ajax:
            return jsonify({'ok': False, 'message': 'Invalid action.'}), 400
        return "❌ Invalid action.", 400

    new_status = 'Approved' if action == 'approve' else 'Rejected'
    remark = (request.form.get('remark', '') or '').strip()
    manager_code = session.get('manager_code') or session.get('emp_code')
    conn = cursor = None

    def _fmt_date(d):
        try:
            return d.strftime('%d-%m-%Y')
        except Exception:
            return str(d) if d is not None else ''

    try:
        conn = mysql.connector.connect(**DB_CONFIG)
        cursor = conn.cursor(dictionary=True, buffered=True)

        # Fetch the leave row
        cursor.execute("SELECT * FROM leave_application WHERE id = %s", (leave_id,))
        leave = cursor.fetchone()
        if not leave:
            if ajax:
                return jsonify({'ok': False, 'message': 'Leave application not found.'}), 404
            return "❌ Leave application not found.", 404

        # Verify that employee belongs to this manager
        cursor.execute("SELECT manager_code FROM emp_info WHERE emp_code = %s", (leave['emp_code'],))
        emp_row = cursor.fetchone()
        if not emp_row or emp_row['manager_code'] != manager_code:
            if ajax:
                return jsonify({'ok': False, 'message': 'Access denied.'}), 403
            return "Access denied.", 403

        # Check if leave is still Pending
        current_status = (leave.get('status') or 'Pending').strip()
        if current_status.lower() != 'pending':
            msg = f"Already {current_status.lower()}."
            if ajax:
                return jsonify({'ok': False, 'message': msg, 'status': current_status}), 409
            return f"⚠ {msg}", 409

        # Record the manager recommendation through the shared two-level workflow.
        # The leave stays Pending until the Admin also approves; no approval email
        # is sent to the employee at this stage.
        result = _apply_leave_decision(cursor, conn, leave, 'manager', action, manager_code, remark)

        if not result['ok']:
            if ajax:
                return jsonify({'ok': False, 'message': result['message'], 'status': result['status']}), 409
            return f"⚠ {result['message']}", 409

        if ajax:
            return jsonify({'ok': True, 'message': result['message'], 'id': leave_id, 'status': result['status']}), 200

        flash(result['message'], "success")
        return redirect(url_for('leave'))

    except Exception as e:
        if ajax:
            return jsonify({'ok': False, 'message': f'Error: {e}'}), 500
        return f"<h2>❌ Error: {e}</h2>", 500

    finally:
        try:
            if cursor: cursor.close()
            if conn: conn.close()
        except Exception:
            pass

# -------------------- Mail Leave Actions --------------------
@app.route('/leave/email-action/<token>', methods=['GET'])
def leave_email_action(token):
    """
    Email action endpoint for approving/rejecting a leave.
    - No login required.
    - Records the approval for the role encoded in the token (manager OR admin)
      and derives the overall status from BOTH approvals via the shared workflow.
      It must NEVER finalize the overall status from a single side.
    - Redirects to the HRMS login page afterwards.
    """
    # 1) Decode & validate token
    try:
        data = _leave_ts().loads(token, max_age=7 * 24 * 3600)  # 7 days validity
        action = (data.get('action') or '').lower()
        leave_id = int(data.get('id') or 0)
        role = (data.get('role') or 'admin').lower()
        if role in ('super_admin', 'hr', 'super-admin'):
            role = 'admin'
        if role not in ('manager', 'admin'):
            role = 'admin'
        if action not in ('approve', 'reject') or not leave_id:
            # Bad token/content -> just send them to login
            return redirect(url_for('home'))
    except Exception:
        # Bad/expired token -> login
        return redirect(url_for('home'))

    conn = cursor = None
    try:
        conn = mysql.connector.connect(**DB_CONFIG)
        cursor = conn.cursor(dictionary=True, buffered=True)

        cursor.execute("SELECT * FROM leave_application WHERE id = %s", (leave_id,))
        leave = cursor.fetchone()

        # If leave id not found, just redirect
        if not leave:
            return redirect(url_for('home'))

        # Apply via the shared two-level workflow (handles guards, status
        # derivation, attendance/summary and final-state emails). The helper
        # is a no-op if the request is already finalized or cancelled.
        _apply_leave_decision(cursor, conn, leave, role, action, f'{role}-email', '')

        # 2) After handling, always redirect to login page
        return redirect(url_for('home'))

    except Exception:
        # On any error, still redirect to login (no details leaked)
        return redirect(url_for('home'))

    finally:
        try:
            if cursor: cursor.close()
            if conn: conn.close()
        except Exception:
            pass


# -------------------- Update Leave Summary Table --------------------
def update_leave_balance_summary():
    _ensure_leave_summary_schema()
    conn = mysql.connector.connect(**DB_CONFIG)
    cursor = conn.cursor(dictionary=True, buffered=True)

    today = datetime.now()
    month = today.month
    year = today.year

    cursor.execute("""
        SELECT e.emp_code, e.emp_name, s.l_doj
        FROM emp_info e
        LEFT JOIN status s ON s.emp_code = e.emp_code
        ORDER BY e.emp_code
    """)
    employees = cursor.fetchall()

    for emp in employees:
        _sync_leave_summary_row(cursor, emp['emp_code'], emp['emp_name'], year, month, l_doj=emp.get('l_doj'), preserve_existing_components=False)

        # Total leaves taken this month — derive from attendance (full-day=1, half-day=0.5)







    conn.commit()
    cursor.close()
    conn.close()

def update_leave_summary_for_employee(emp_code):
    _ensure_leave_summary_schema()
    conn = mysql.connector.connect(**DB_CONFIG)
    cursor = conn.cursor(dictionary=True, buffered=True)

    today = datetime.now()
    month = today.month
    year = today.year

    cursor.execute("""
        SELECT e.emp_name, s.l_doj
        FROM emp_info e
        LEFT JOIN status s ON s.emp_code = e.emp_code
        WHERE e.emp_code = %s
    """, (emp_code,))
    emp = cursor.fetchone()
    if emp:
        _sync_leave_summary_row(cursor, emp_code, emp['emp_name'], year, month, l_doj=emp.get('l_doj'), preserve_existing_components=False)

    conn.commit()
    cursor.close()
    conn.close()

@app.route('/update_leave_summary')
def trigger_update_leave_summary():
    if 'emp_code' not in session or session.get('role') != 'admin':
        return redirect(url_for('home'))
    update_leave_balance_summary()
    flash("Leave balance summary updated successfully.", "success")
    return redirect(url_for('leave'))

# -------------------- Mistakes --------------------
@app.route('/submit_mistake', methods=['POST'])
def submit_mistake():
    emp_name = request.form.get('emp_name', '').strip()
    emp_code = request.form.get('emp_code', '').strip()
    date_str = request.form.get('date', '').strip()   # 'YYYY-MM-DD'
    month    = request.form.get('month', '').strip()  # kept for mistake table
    year     = request.form.get('year', '').strip()
    mistake  = request.form.get('mistake', '').strip()
    impact   = request.form.get('impact', '').strip()
    remark   = request.form.get('remark', '').strip()

    # Basic validation
    if not emp_name or not emp_code or not date_str:
        flash("emp_name, emp_code, and date are required.", "danger")
        return redirect(url_for('dashboard'))

    try:
        # Coerce types
        date_obj = datetime.strptime(date_str, "%Y-%m-%d").date()
        impact_val = _normalized_mistake_impact(mistake, impact)
        year_val = int(year) if year not in ('', None, '-') else date_obj.year
        month_val = month or calendar.month_name[date_obj.month]

        conn = mysql.connector.connect(**DB_CONFIG)
        cursor = conn.cursor()

        # Insert into mistake (keep your schema as-is)
        cursor.execute("""
            INSERT INTO mistake (emp_name, emp_code, date, month, year, mistake, impact, remark)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
        """, (emp_name, emp_code, date_obj, month_val, year_val, mistake, impact_val, remark))
        conn.commit()

        mistake_id = cursor.lastrowid
        cursor.close()

        # Build row and sync into reddot
        mistake_row = {
            'id': mistake_id,
            'emp_code': emp_code,
            'emp_name': emp_name,
            'date': date_obj,       # derive month/year from this
            'impact': impact_val,   # becomes red_dot
            'remark': remark,
        }
        upsert_reddot_from_mistake(conn, mistake_row)

        flash("Mistake submitted successfully!", "success")
    except mysql.connector.Error as err:
        # Optional: log err
        flash('An error occurred while submitting the mistake.', 'danger')
    finally:
        try:
            conn.close()
        except:
            pass

    return redirect(url_for('dashboard'))


# -------------------- View Mistake --------------------
@app.route('/mistake/view')
def view_mistake():
    if 'emp_code' not in session or session.get('role') != 'admin':
        return redirect(url_for('home'))

    now = datetime.now()
    has_filters = bool(request.args)
    emp_code = request.args.get('emp_code', '').strip()
    emp_name = request.args.get('emp_name', '').strip()
    month = request.args.get('month', '').strip() if has_filters else now.strftime('%B')
    year = request.args.get('year', '').strip() if has_filters else str(now.year)
    mistake_type = request.args.get('mistake', '').strip() if has_filters else 'Red Dot'
    remark = request.args.get('remark', '').strip()

    where = [
        "s.status = 'Active'",
        "s.is_deleted = 0",
    ]
    params = []

    if emp_code:
        where.append("m.emp_code LIKE %s")
        params.append(f"%{emp_code}%")
    if emp_name:
        where.append("m.emp_name LIKE %s")
        params.append(f"%{emp_name}%")
    if month:
        where.append("m.month = %s")
        params.append(_normalize_month_label(month))
    if year:
        try:
            year_value = int(year)
            where.append("m.year = %s")
            params.append(year_value)
            year = str(year_value)
        except (TypeError, ValueError):
            year = ''
    if mistake_type:
        where.append("m.mistake = %s")
        params.append(mistake_type)
    if remark:
        where.append("COALESCE(m.remark, '') LIKE %s")
        params.append(f"%{remark}%")

    conn = mysql.connector.connect(**DB_CONFIG)
    # Surface uploaded incentive-sheet red dots as Red Dot mistakes so they appear here too.
    if month and str(year).isdigit():
        _materialize_incentive_sheet_red_dots(conn, year, month)
    cursor = conn.cursor(dictionary=True, buffered=True)
    cursor.execute(f"""
        SELECT m.*
        FROM mistake m
        JOIN status s ON m.emp_code = s.emp_code
        WHERE {' AND '.join(where)}
        ORDER BY m.date DESC, m.id DESC
    """, params)
    mistakes = cursor.fetchall()
    cursor.close()
    conn.close()

    return render_template(
        'Admin/view_mistake.html',
        mistakes=mistakes,
        filters={
            'emp_code': emp_code,
            'emp_name': emp_name,
            'month': _normalize_month_label(month) if month else '',
            'year': year,
            'mistake': mistake_type,
            'remark': remark,
        },
        month_names=list(calendar.month_name)[1:],
        years=_get_year_list(int(year) if str(year).isdigit() else None),
        current_month=now.strftime('%B'),
        current_year=now.year,
    )

# -------------------- Delete Mistake --------------------
@app.route('/mistake/delete', methods=['POST'])
def delete_mistakes():
    if 'emp_code' not in session or session.get('role') != 'admin':
        return redirect(url_for('home'))

    delete_ids = request.form.getlist('delete_ids')

    if not delete_ids:
        flash("Please select at least one record to delete.", "warning")
        return redirect(url_for('view_mistake'))

    try:
        conn = mysql.connector.connect(**DB_CONFIG)
        cursor = conn.cursor()
        affected_periods = set()

        fmt = ','.join(['%s'] * len(delete_ids))
        cursor.execute(f"SELECT emp_code, year, month FROM mistake WHERE id IN ({fmt})", tuple(delete_ids))
        for emp_code_value, year_value, month_value in cursor.fetchall():
            normalized_month = _normalize_month_label(month_value)
            if emp_code_value and normalized_month != '-':
                affected_periods.add((str(emp_code_value).strip(), int(year_value), normalized_month))

        # Delete from mistake
        cursor.execute(f"DELETE FROM mistake WHERE id IN ({fmt})", tuple(delete_ids))

        # Also delete corresponding reddot rows (keyed by mistake_id)
        cursor.execute(f"DELETE FROM reddot WHERE mistake_id IN ({fmt})", tuple(delete_ids))

        conn.commit()
        for emp_code_value, year_value, month_value in affected_periods:
            _sync_incentive_red_dot_from_mistakes(conn, emp_code_value, year_value, month_value)
        cursor.close()
        conn.close()

        flash("Selected records deleted successfully!", "success")
    except Exception as e:
        # Optional: log e
        flash("An error occurred while deleting records.", "error")

    return redirect(url_for('view_mistake'))


# -------------------- Manager: Submit Mistake --------------------
@app.route('/manager/mistake/submit', methods=['POST'])
def manager_submit_mistake():
    """Manager version of submit_mistake - restricted to manager's employees"""
    if 'emp_code' not in session or session.get('role') != 'manager':
        return redirect(url_for('home'))
    
    manager_code = session.get('manager_code')
    if not manager_code:
        flash("Manager code not found.", "error")
        return redirect(url_for('dashboard'))
    
    emp_name = request.form.get('emp_name', '').strip()
    emp_code = request.form.get('emp_code', '').strip()
    date_str = request.form.get('date', '').strip()
    month    = request.form.get('month', '').strip()
    year     = request.form.get('year', '').strip()
    mistake  = request.form.get('mistake', '').strip()
    impact   = request.form.get('impact', '').strip()
    remark   = request.form.get('remark', '').strip()

    # Basic validation
    if not emp_name or not emp_code or not date_str:
        flash("emp_name, emp_code, and date are required.", "danger")
        return redirect(url_for('dashboard'))

    try:
        conn = mysql.connector.connect(**DB_CONFIG)
        cursor = conn.cursor(dictionary=True, buffered=True)
        
        # Verify that emp_code belongs to manager's subordinates
        cursor.execute("SELECT manager_code FROM emp_info WHERE emp_code = %s", (emp_code,))
        emp_record = cursor.fetchone()
        
        if not emp_record or emp_record['manager_code'] != manager_code:
            cursor.close()
            conn.close()
            flash("Access denied. You can only log mistakes for your employees.", "error")
            return redirect(url_for('dashboard'))
        
        # Coerce types
        date_obj = datetime.strptime(date_str, "%Y-%m-%d").date()
        impact_val = _normalized_mistake_impact(mistake, impact)
        year_val = int(year) if year not in ('', None, '-') else date_obj.year
        month_val = month or calendar.month_name[date_obj.month]

        cursor = conn.cursor()
        
        # Insert into mistake
        cursor.execute("""
            INSERT INTO mistake (emp_name, emp_code, date, month, year, mistake, impact, remark)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
        """, (emp_name, emp_code, date_obj, month_val, year_val, mistake, impact_val, remark))
        conn.commit()

        mistake_id = cursor.lastrowid
        cursor.close()

        # Build row and sync into reddot
        mistake_row = {
            'id': mistake_id,
            'emp_code': emp_code,
            'emp_name': emp_name,
            'date': date_obj,
            'impact': impact_val,
            'remark': remark,
        }
        upsert_reddot_from_mistake(conn, mistake_row)

        flash("Mistake submitted successfully!", "success")
    except mysql.connector.Error as err:
        flash('An error occurred while submitting the mistake.', 'danger')
    finally:
        try:
            conn.close()
        except:
            pass

    return redirect(url_for('dashboard'))

# -------------------- Manager: View Mistake --------------------
@app.route('/manager/mistake/view')
def manager_view_mistake():
    """Manager version of view_mistake - restricted to manager's employees"""
    if 'emp_code' not in session or session.get('role') != 'manager':
        return redirect(url_for('home'))
    
    manager_code = session.get('manager_code')
    if not manager_code:
        flash("Manager code not found.", "error")
        return redirect(url_for('dashboard'))
    now = datetime.now()
    has_filters = bool(request.args)
    emp_code = request.args.get('emp_code', '').strip()
    emp_name = request.args.get('emp_name', '').strip()
    month = request.args.get('month', '').strip() if has_filters else now.strftime('%B')
    year = request.args.get('year', '').strip() if has_filters else str(now.year)
    mistake_type = request.args.get('mistake', '').strip() if has_filters else 'Red Dot'
    remark = request.args.get('remark', '').strip()

    # Resolve manager subordinates
    conn = mysql.connector.connect(**DB_CONFIG)
    cursor = conn.cursor(dictionary=True, buffered=True)
    cursor.execute("""
        SELECT e.emp_code 
        FROM emp_info e
        JOIN status s ON e.emp_code = s.emp_code
        WHERE e.manager_code = %s AND s.is_deleted = 0
    """, (manager_code,))
    subordinates = cursor.fetchall()
    sub_codes = [emp['emp_code'] for emp in subordinates]

    if not sub_codes:
        cursor.close()
        conn.close()
        flash("No subordinate employees found.", "info")
        return render_template('Manager/view_mistake.html', mistakes=[])

    # status handling: default to 'Active' (same as admin), allow 'Inactive' or 'All'
    status_param = request.args.get('status', 'Active')
    where = []
    params = []

    if status_param and status_param.lower() != 'all':
        if status_param.lower() == 'active':
            where.append("(s.emp_code IS NULL OR (s.status = 'Active' AND s.is_deleted = 0))")
        else:
            where.append("(s.status = %s AND s.is_deleted = 0)")
            params.append(status_param)
    else:
        # no status restriction, still respect is_deleted flag where appropriate
        where.append("s.is_deleted = 0")

    # restrict to manager's subordinates
    fmt = ','.join(['%s'] * len(sub_codes))
    where.append(f"m.emp_code IN ({fmt})")
    params.extend(sub_codes)

    if emp_code:
        where.append("m.emp_code LIKE %s")
        params.append(f"%{emp_code}%")
    if emp_name:
        where.append("m.emp_name LIKE %s")
        params.append(f"%{emp_name}%")
    if month:
        where.append("m.month = %s")
        params.append(_normalize_month_label(month))
    if year:
        try:
            year_value = int(year)
            where.append("m.year = %s")
            params.append(year_value)
            year = str(year_value)
        except (TypeError, ValueError):
            year = ''
    if mistake_type:
        where.append("m.mistake = %s")
        params.append(mistake_type)
    if remark:
        where.append("COALESCE(m.remark, '') LIKE %s")
        params.append(f"%{remark}%")

    # Surface uploaded incentive-sheet red dots as Red Dot mistakes so they appear here too.
    if month and str(year).isdigit():
        _materialize_incentive_sheet_red_dots(conn, year, month)

    cursor.execute(f"""
        SELECT m.*
        FROM mistake m
        JOIN status s ON m.emp_code = s.emp_code
        WHERE {' AND '.join(where)}
        ORDER BY m.date DESC, m.id DESC
    """, params)
    mistakes = cursor.fetchall()
    cursor.close()
    conn.close()

    return render_template(
        'Manager/view_mistake.html',
        mistakes=mistakes,
        filters={
            'emp_code': emp_code,
            'emp_name': emp_name,
            'status': status_param,
            'month': _normalize_month_label(month) if month else '',
            'year': year,
            'mistake': mistake_type,
            'remark': remark,
        },
        month_names=list(calendar.month_name)[1:],
        years=_get_year_list(int(year) if str(year).isdigit() else None),
        current_month=now.strftime('%B'),
        current_year=now.year,
    )



    try:
        return int(x)
    except:
        return default

#---------------------- Red Dot --------------------------------
@app.route('/admin/reddot', methods=['GET'])
def reddot_list():
    if 'emp_code' not in session or session.get('role') != 'admin':
        return redirect(url_for('home'))

    now = datetime.now()
    emp_code = request.args.get('emp_code', '').strip()
    emp_name = request.args.get('emp_name', '').strip()
    month    = request.args.get('month', '').strip() or now.strftime('%B')
    year     = request.args.get('year', '').strip() or str(now.year)
    remark   = request.args.get('remark', '').strip()

    month_label = _normalize_month_label(month)
    try:
        year_value = int(year)
    except (TypeError, ValueError):
        year_value = now.year

    where = [
        "r.year = %s",
        "r.month = %s",
        "r.red_dot > 0",
        "(s.emp_code IS NULL OR (s.status = 'Active' AND s.is_deleted = 0))",
    ]
    params = [year_value, month_label]
    if emp_code:
        where.append("r.emp_code LIKE %s")
        params.append(f"%{emp_code}%")
    if emp_name:
        where.append("r.emp_name LIKE %s")
        params.append(f"%{emp_name}%")
    if remark:
        where.append("COALESCE(r.remark, '') LIKE %s")
        params.append(f"%{remark}%")

    where_sql = "WHERE " + " AND ".join(where)
    order_sql = "ORDER BY r.date DESC, r.id DESC"

    conn = mysql.connector.connect(**DB_CONFIG)
    cur = conn.cursor(dictionary=True, buffered=True)
    _sync_incentive_red_dot_period(conn, year_value, month_label)
    cur.execute(f"""
        SELECT r.id,
               r.mistake_id,
               r.emp_code,
               r.emp_name,
               r.date,
               r.month,
               r.year,
               r.red_dot,
               COALESCE(r.remark, '') AS remark
        FROM reddot r
        LEFT JOIN status s
            ON LOWER(TRIM(r.emp_code)) = LOWER(TRIM(s.emp_code))
        {where_sql}
        {order_sql}
    """, params)
    raw_rows = cur.fetchall()
    cur.close()
    conn.close()

    rows = []
    for row in raw_rows:
        red_dot_count = _red_dot_count_from_value(row.get('red_dot'))
        if red_dot_count is None or red_dot_count <= 0:
            continue
        rows.append({
            'id': row.get('id'),
            'mistake_id': row.get('mistake_id'),
            'emp_code': row.get('emp_code'),
            'emp_name': row.get('emp_name'),
            'date': row.get('date'),
            'month': row.get('month'),
            'year': row.get('year'),
            'red_dot': _format_red_dot_count(red_dot_count),
            'remark': row.get('remark') or '',
        })

    month_names = list(calendar.month_name)[1:]
    return render_template('Admin/admin_reddot.html',
                           rows=rows,
                           filters={'emp_code': emp_code, 'emp_name': emp_name, 'month': month_label, 'year': str(year_value), 'remark': remark},
                           month_names=month_names,
                           current_month=now.strftime('%B'),
                           current_year=now.year)

#------------------- Red Dot Update -------------------------------
@app.route('/admin/reddot/update', methods=['POST'])
def reddot_update():
    if 'emp_code' not in session or session.get('role') != 'admin':
        return redirect(url_for('home'))

    rid     = request.form.get('id')
    red_dot = request.form.get('red_dot', '').strip()
    remark  = request.form.get('remark', '').strip()

    if not rid:
        if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
            return jsonify({'message': 'Missing record id.'}), 400
        flash("Missing record id.", "error")
        return redirect(url_for('reddot_list'))

    red_dot_val = _red_dot_count_from_value(red_dot)
    if red_dot_val is None or red_dot_val < 0:
        if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
            return jsonify({'message': 'Invalid Red Dot value.'}), 400
        flash("Invalid Red Dot value.", "error")
        return redirect(url_for('reddot_list'))

    conn = mysql.connector.connect(**DB_CONFIG)
    cur = conn.cursor(dictionary=True, buffered=True)
    try:
        cur.execute("""
            SELECT id, mistake_id, emp_code, year, month
            FROM reddot
            WHERE id = %s
        """, (rid,))
        existing = cur.fetchone()
        if not existing:
            if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
                return jsonify({'message': 'Red Dot entry not found.'}), 404
            flash("Red Dot entry not found.", "error")
            return redirect(url_for('reddot_list'))

        cur.execute(
            "UPDATE reddot SET red_dot=%s, remark=%s WHERE id=%s",
            (_format_red_dot_count(red_dot_val), remark or None, rid),
        )
        if existing.get('mistake_id'):
            cur.execute("""
                UPDATE mistake
                SET impact = %s,
                    remark = %s
                WHERE id = %s
            """, (_format_red_dot_count(red_dot_val), remark or None, existing.get('mistake_id')))

        conn.commit()
        _sync_incentive_red_dot_from_mistakes(
            conn,
            existing.get('emp_code'),
            existing.get('year'),
            existing.get('month'),
        )
    except Exception:
        conn.rollback()
        raise
    finally:
        cur.close()
        conn.close()

    if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
        return jsonify({'message': 'Red Dot entry updated.'}), 200

    flash("Red Dot entry updated.", "success")
    return redirect(url_for(
        'reddot_list',
        emp_code=request.form.get('filter_emp_code', '').strip(),
        emp_name=request.form.get('filter_emp_name', '').strip(),
        month=request.form.get('filter_month', '').strip(),
        year=request.form.get('filter_year', '').strip(),
        remark=request.form.get('filter_remark', '').strip(),
    ))


@app.route('/admin/reddot/delete', methods=['POST'])
def reddot_delete():
    if 'emp_code' not in session or session.get('role') != 'admin':
        return redirect(url_for('home'))

    rid = request.form.get('id')
    if not rid:
        flash("Missing red dot record id.", "error")
        return redirect(url_for('reddot_list'))

    conn = mysql.connector.connect(**DB_CONFIG)
    cur = conn.cursor(dictionary=True, buffered=True)
    try:
        cur.execute("""
            SELECT id, mistake_id, emp_code, year, month
            FROM reddot
            WHERE id = %s
        """, (rid,))
        existing = cur.fetchone()
        if not existing:
            flash("Red Dot entry not found.", "error")
        else:
            cur.execute("DELETE FROM reddot WHERE id = %s", (rid,))
            if existing.get('mistake_id'):
                cur.execute("""
                    DELETE FROM mistake
                    WHERE id = %s
                      AND mistake = 'Red Dot'
                """, (existing.get('mistake_id'),))
            conn.commit()
            _sync_incentive_red_dot_from_mistakes(
                conn,
                existing.get('emp_code'),
                existing.get('year'),
                existing.get('month'),
            )
            flash("Red Dot entry deleted.", "success")
    except Exception:
        conn.rollback()
        flash("An error occurred while deleting the Red Dot entry.", "error")
    finally:
        cur.close()
        conn.close()

    return redirect(url_for(
        'reddot_list',
        emp_code=request.form.get('filter_emp_code', '').strip(),
        emp_name=request.form.get('filter_emp_name', '').strip(),
        month=request.form.get('filter_month', '').strip(),
        year=request.form.get('filter_year', '').strip(),
        remark=request.form.get('filter_remark', '').strip(),
    ))



@app.route('/get_attendance_list', methods=['POST'])
def get_attendance_list():
    _ensure_attendance_schema()

    status = request.json.get('status')
    date = datetime.now().date()

    conn = mysql.connector.connect(**DB_CONFIG)
    cursor = conn.cursor(dictionary=True, buffered=True)

    cursor.execute("""
        SELECT emp_name, emp_code
        FROM attendance
        WHERE {status_sql} = %s AND Date = %s
    """.format(status_sql=_attendance_status_sql('Status')), (_normalize_attendance_status(status), date))
    
    employees = cursor.fetchall()
    cursor.close()
    conn.close()

    return jsonify(employees)

@app.route('/uinsight', methods=['GET'])
def uinsight():
    if 'emp_code' not in session or session.get('role', '').strip().lower() != 'user':
        return redirect(url_for('home'))

    emp_code = session['emp_code']
    emp_name = session['emp_name']

    return render_template('User/insight.html',
                           emp_code=emp_code,
                           emp_name=emp_name)


def _get_user_incentive_full_record_rows(emp_code, reference_now=None):
    now = reference_now or datetime.now()

    conn = mysql.connector.connect(**DB_CONFIG)
    cursor = conn.cursor(dictionary=True, buffered=True)
    cursor.execute("""
        SELECT
            p.emp_code,
            COALESCE(NULLIF(TRIM(d.emp_name), ''), NULLIF(TRIM(i.emp_name), '')) AS emp_name,
            p.year,
            p.month,
            COALESCE(NULLIF(TRIM(d.policy), ''), NULLIF(TRIM(i.policy), '')) AS policy,
            i.bonus_average AS rounded_percentage,
            i.bonus_amount AS summary_bonus_amount,
            COALESCE(d.incentive_amount, i.bonus_amount, 0) AS incentive_amount,
            COALESCE(NULLIF(TRIM(d.red_dot_month), ''), CAST(i.red_dot AS CHAR)) AS red_dot_month,
            COALESCE(d.red_dot_deduction_amount, i.red_dot_deduction) AS red_dot_deduction_amount,
            d.absent_days,
            d.absent_days_gt_1_5,
            d.working_days,
            d.incentive_deduction_excess_leave,
            d.previous_incentive_carry_forward,
            COALESCE(d.final_bonus_amount, i.final_amount) AS final_bonus_amount,
            COALESCE(NULLIF(TRIM(d.remarks), ''), NULLIF(TRIM(i.remark), '')) AS remarks,
            COALESCE(NULLIF(TRIM(d.nism_certificate), ''), NULLIF(TRIM(i.nism_certificate), '')) AS nism_certificate,
            COALESCE(d.amount_to_disburse, i.final_amount) AS amount_to_disburse,
            d.carry_forward_for_month
        FROM (
            SELECT emp_code, year, month
            FROM incentive
            WHERE LOWER(TRIM(emp_code)) = LOWER(TRIM(%s))
            UNION
            SELECT emp_code, year, month
            FROM incentive_detailed_log
            WHERE LOWER(TRIM(emp_code)) = LOWER(TRIM(%s))
        ) p
        LEFT JOIN incentive i
            ON LOWER(TRIM(p.emp_code)) = LOWER(TRIM(i.emp_code))
           AND p.year = i.year
           AND p.month = i.month
        LEFT JOIN incentive_detailed_log d
            ON LOWER(TRIM(p.emp_code)) = LOWER(TRIM(d.emp_code))
           AND p.year = d.year
           AND p.month = d.month
        ORDER BY p.year DESC,
                 FIELD(p.month, 'January','February','March','April','May','June','July','August','September','October','November','December') DESC
    """, (emp_code, emp_code))
    rows = cursor.fetchall()
    nism_history = _fetch_nism_history(cursor, [emp_code])
    cursor.close()
    conn.close()

    unique_rows = []
    seen_periods = set()
    for row in rows:
        period_key = (row.get('year'), _normalize_month_label(row.get('month')))
        if period_key in seen_periods:
            continue
        seen_periods.add(period_key)
        unique_rows.append(row)

    latest_valid_by_month = {}
    current_period = (now.year, now.month)
    rows_by_period = {
        _period_tuple(row.get('year'), row.get('month')): row
        for row in unique_rows
    }

    for row in unique_rows:
        if row.get('policy') is None:
            row['policy'] = _compute_incentive_policy(None, row.get('year'), row.get('month'))
        policy = row.get('policy') if row.get('policy') is not None else '-'
        incentive_amount = _numeric_or_zero(row.get('incentive_amount'))
        if incentive_amount == 0:
            summary_bonus_amount = _numeric_or_zero(row.get('summary_bonus_amount'))
            if summary_bonus_amount:
                incentive_amount = summary_bonus_amount
            else:
                rounded_percentage = _coerce_decimal(row.get('rounded_percentage'))
                if rounded_percentage is not None and rounded_percentage > 0:
                    incentive_amount = _apply_incentive_policy_amount(
                        _incentive_amount_from_percentage(rounded_percentage),
                        policy,
                    )
        row['incentive_amount'] = incentive_amount
        row['nism_certificate'] = _effective_nism_for_period(
            nism_history,
            row.get('emp_code') or emp_code,
            row.get('year'),
            row.get('month'),
        )
        prev_year, prev_month, _ = _previous_incentive_period(row.get('year'), row.get('month'))
        previous_row = rows_by_period.get(_period_tuple(prev_year, prev_month))
        if previous_row:
            previous_nism_certificate = _effective_nism_for_period(
                nism_history,
                row.get('emp_code') or emp_code,
                prev_year,
                prev_month,
            )
            _, previous_carry_forward = _amounts_from_nism(
                previous_row.get('final_bonus_amount'),
                previous_nism_certificate,
            )
            row['previous_incentive_carry_forward'] = _round_amount_to_whole(previous_carry_forward)
        else:
            row['previous_incentive_carry_forward'] = 0.0
        if row.get('incentive_deduction_excess_leave') is None and _numeric_or_zero(row.get('working_days')) > 0:
            row['incentive_deduction_excess_leave'] = _incentive_deduction_on_excess_leave(
                row.get('incentive_amount'),
                row.get('absent_days_gt_1_5'),
                row.get('working_days'),
            )
        row['final_bonus_amount'] = _final_bonus_amount(
            row.get('incentive_amount'),
            row.get('previous_incentive_carry_forward'),
            row.get('red_dot_deduction_amount'),
            row.get('incentive_deduction_excess_leave'),
        )
        row['amount_to_disburse'], row['carry_forward_for_month'] = _amounts_from_nism(
            row.get('final_bonus_amount'),
            row.get('nism_certificate'),
        )
        # Reconstruct the full April -> selected-month carried history in-memory from
        # every prior month already loaded for this employee (order-independent).
        selected_period = _period_tuple(row.get('year'), row.get('month'))
        fy_start_period = (_financial_year_start_year(row.get('year'), row.get('month')), 4)
        carry_entries = []
        for prior_period, prior_row in rows_by_period.items():
            prior_nism = _effective_nism_for_period(
                nism_history,
                row.get('emp_code') or emp_code,
                prior_row.get('year'),
                prior_row.get('month'),
            )
            carry_entries.append((
                prior_period,
                prior_row.get('remarks'),
                prior_row.get('incentive_amount'),
                prior_nism,
            ))
        carried_remarks = _accumulate_carry_lines(carry_entries, fy_start_period, selected_period)
        current_stored = _effective_incentive_remark(row.get('remarks'))
        row['remarks'] = _finalize_incentive_remarks(
            _merge_red_dot_remarks(carried_remarks, current_stored),
            row.get('incentive_amount'),
            row.get('year'),
            row.get('month'),
        )
        normalized_month = _normalize_month_label(row.get('month'))
        row_year = row.get('year')
        month_number = month_num_from_label(normalized_month, 0)
        try:
            row_year = int(row_year)
        except (TypeError, ValueError):
            continue

        if not month_number:
            continue

        if _is_future_incentive_period(row_year, normalized_month, now):
            continue

        existing = latest_valid_by_month.get(normalized_month)
        candidate_period = (row_year, month_number)
        if existing is None or candidate_period > existing[0]:
            latest_valid_by_month[normalized_month] = (candidate_period, row)

    filtered_rows = [item[1] for item in latest_valid_by_month.values()]
    return sorted(
        filtered_rows,
        key=lambda row: (
            int(row.get('year') or 0),
            month_num_from_label(_normalize_month_label(row.get('month')), 0),
        ),
        reverse=True,
    )


@app.route('/uinsight/incentive')
def user_incentive_details():
    if 'emp_code' not in session or session.get('role', '').strip().lower() != 'user':
        return redirect(url_for('home'))

    emp_code = session['emp_code']
    emp_name = session['emp_name']
    now = datetime.now()
    year = (request.args.get('year') or '').strip()
    month = (request.args.get('month') or '').strip()
    month_label = _normalize_month_label(month) if month else ''
    preview_requested = request.args.get('processed') == '1'
    rows = []
    all_rows = []

    if preview_requested and year and month_label:
        year_value = int(year) if str(year).isdigit() else now.year
        if not _is_future_incentive_period(year_value, month_label, now):
            all_rows = _get_user_incentive_full_record_rows(emp_code, now)
            rows = [
                row for row in all_rows
                if int(row.get('year') or 0) == year_value
                and _normalize_month_label(row.get('month')) == month_label
            ]
    elif not year and not month:
        all_rows = _get_user_incentive_full_record_rows(emp_code, now)
        if all_rows:
            rows = [all_rows[0]]
            year = str(rows[0].get('year') or now.year)
            month_label = _normalize_month_label(rows[0].get('month')) or now.strftime('%B')
            preview_requested = True

    return render_template(
        'User/incentive.html',
        title='Incentive Management',
        incentive_data=rows,
        preview_requested=preview_requested,
        year=year,
        month=month_label,
        previous_incentive_month=_previous_incentive_period(
            int(year) if str(year).isdigit() else now.year,
            month_label or now.strftime('%B')
        )[1],
        carry_forward_month=_next_incentive_period(
            int(year) if str(year).isdigit() else now.year,
            month_label or now.strftime('%B')
        )[1],
        years=_get_year_list(int(year)) if str(year).isdigit() else _get_year_list(),
        emp_code=emp_code,
        emp_name=emp_name,
    )


@app.route('/uinsight/incentive/view-full')
def user_view_full_incentive():
    if 'emp_code' not in session or session.get('role', '').strip().lower() != 'user':
        return redirect(url_for('home'))

    emp_code = session['emp_code']
    emp_name = session['emp_name']
    now = datetime.now()
    year = request.args.get('year') or str(now.year)
    month = request.args.get('month') or now.strftime('%B')
    month_label = _normalize_month_label(month) or now.strftime('%B')
    year_value = int(year) if str(year).isdigit() else now.year

    rows = _get_user_incentive_full_record_rows(emp_code, now)

    return render_template(
        'User/incentive_full_records.html',
        title='Incentive Management',
        subtitle='Viewing all stored incentive records available in the admin incentive table.',
        rows=rows,
        year=year_value,
        month=month_label,
        back_url=url_for('user_incentive_details', year=year_value, month=month_label, processed=1),
        emp_code=emp_code,
        emp_name=emp_name,
    )


@app.route('/uinsight/algo')
def user_algo_details():
    if 'emp_code' not in session or session.get('role', '').strip().lower() != 'user':
        return redirect(url_for('home'))

    emp_code = session['emp_code']
    emp_name = session['emp_name']
    conn = mysql.connector.connect(**DB_CONFIG)
    cursor = conn.cursor(dictionary=True, buffered=True)
    cursor.execute("""
        SELECT year, month, company, amount_allocated, return_amt, remark
        FROM algo
        WHERE emp_code = %s
        ORDER BY year DESC,
                 FIELD(month, 'January','February','March','April','May','June','July','August','September','October','November','December') DESC
    """, (emp_code,))
    rows = cursor.fetchall()
    cursor.close()
    conn.close()

    return render_template(
        'User/insight_details.html',
        title='Algo Management',
        view_type='algo',
        rows=rows,
        back_url=url_for('uinsight'),
        emp_code=emp_code,
        emp_name=emp_name,
    )
    
@app.route('/base_salary', methods=['GET', 'POST'])
def view_base_salary():
    if session.get('role') != 'admin':
        return redirect(url_for('home'))

    conn = mysql.connector.connect(**DB_CONFIG)
    cursor = conn.cursor(dictionary=True, buffered=True)

    if request.method == 'POST':
        new_salary = request.form.get('base_salary')
        emp_code = request.form.get('emp_code')
        cursor.execute("UPDATE b_salary SET base_salary = %s WHERE emp_code = %s", (new_salary, emp_code))
        conn.commit()
        flash('Base salary updated successfully!', 'success')
        return redirect(url_for('view_base_salary'))

    cursor.execute("SELECT emp_code, emp_name, base_salary FROM b_salary")
    salary_data = cursor.fetchall()
    cursor.close()
    conn.close()

    return render_template('Admin/base_salary.html', salary_data=salary_data)

@app.route('/base-salary/update/<emp_code>', methods=['POST'])
def update_base_salary(emp_code):
    if session.get('role') != 'admin':
        return redirect(url_for('home'))

    new_salary = request.form.get('base_salary')
    try:
        new_salary = float(new_salary)
        conn = mysql.connector.connect(**DB_CONFIG)
        cursor = conn.cursor()
        cursor.execute("UPDATE b_salary SET base_salary = %s WHERE emp_code = %s", (new_salary, emp_code))
        conn.commit()
        cursor.close()
        conn.close()
        flash("Base salary updated successfully!", "success")
    except Exception as e:
        flash(f"Error updating salary: {e}", "error")

    return redirect(url_for('view_base_salary'))

def initialize_base_salaries():
    conn = mysql.connection
    cursor = conn.cursor(dictionary=True, buffered=True)

    # Get all employees
    cursor.execute("SELECT emp_code, emp_name FROM emp_info")
    employees = cursor.fetchall()

    inserted_count = 0
    for emp in employees:
        # Check if already exists in b_salary
        cursor.execute("SELECT 1 FROM b_salary WHERE emp_code = %s", (emp['emp_code'],))
        if not cursor.fetchone():
            cursor.execute("INSERT INTO b_salary (emp_code, emp_name, base_salary) VALUES (%s, %s, %s)", 
                          (emp['emp_code'], emp['emp_name'], 25000))
            inserted_count += 1

    conn.commit()
    return f"✅ Inserted {inserted_count} base salary records."

# --- DOJ logic function ---
def calculate_doj_related_dates(doj_date):
    """
    Given a datetime.date object (DOJ), return:
    - c_doj: the "considered joining month" as its 1st day. A DOJ on the 1st-14th
      counts as the same month; a DOJ on the 15th or later rolls to the next month.
    - ins_start: 1st of the month after 3 completed months (c_doj + 3 months).
      Incentive becomes active once the employee completes 3 months from the
      considered joining month.
    - algo_start: 1st of the month after 6 completed months (c_doj + 6 months).
      Algo becomes active once the employee completes 6 months from the
      considered joining month.
    All returned dates are always the 1st day of their respective month.
    """
    if doj_date.day < 15:
        c_doj = doj_date.replace(day=1)
    else:
        next_month = doj_date + relativedelta(months=1)
        c_doj = next_month.replace(day=1)

    ins_start = c_doj + relativedelta(months=3)
    algo_start = c_doj + relativedelta(months=6)

    return c_doj, ins_start, algo_start


# Algo allocation rules: starts at ₹2L when algo becomes active and doubles
# after every completed 6-month cycle (2L → 4L → 8L → 16L → 32L), capped at ₹32L.
ALGO_INITIAL_ALLOCATION = 200000
ALGO_MAX_ALLOCATION = 3200000

def calculate_algo_allocation(algo_start, ref_date=None):
    """Return the algo allocation amount for `ref_date` given the algo start date.

    - Before algo_start (not yet eligible): 0
    - At algo_start: ₹2,00,000
    - Doubles after every completed 6-month cycle since algo_start
    - Permanently capped at ₹32,00,000
    """
    if not algo_start:
        return 0
    if ref_date is None:
        ref_date = datetime.now().date()
    if ref_date < algo_start:
        return 0
    months_elapsed = (ref_date.year - algo_start.year) * 12 + (ref_date.month - algo_start.month)
    if ref_date.day < algo_start.day:
        months_elapsed -= 1
    cycles = months_elapsed // 6
    allocation = ALGO_INITIAL_ALLOCATION * (2 ** cycles)
    return min(allocation, ALGO_MAX_ALLOCATION)


def apply_doj_derived_fields(rows, ref_date=None):
    """Recompute the derived DOJ fields on each row from its `doj` value.

    Overwrites c_doj, ins_start, algo_start and current_algo_allocation so the
    DOJ Management view always reflects the current logic and the 6-monthly algo
    increase, regardless of when the stored values were last persisted. Each row
    is expected to carry a 'doj' formatted as 'YYYY-MM-DD'.
    """
    if ref_date is None:
        ref_date = datetime.now().date()
    for r in rows:
        doj_str = r.get('doj')
        if not doj_str:
            continue
        try:
            doj_date = datetime.strptime(doj_str, '%Y-%m-%d').date()
        except (TypeError, ValueError):
            continue
        c_doj, ins_start, algo_start = calculate_doj_related_dates(doj_date)
        r['c_doj'] = c_doj.strftime('%Y-%m-%d')
        r['ins_start'] = ins_start.strftime('%Y-%m-%d')
        r['algo_start'] = algo_start.strftime('%Y-%m-%d')
        r['current_algo_allocation'] = calculate_algo_allocation(algo_start, ref_date)
    return rows

# --- Combined initialization route ---
@app.route('/init_b_salary')
def init_b_salary():
    if session.get('role') != 'admin':
        return jsonify({'message': 'Unauthorized'}), 403

    conn = mysql.connector.connect(**DB_CONFIG)
    cursor = conn.cursor(dictionary=True, buffered=True)

    cursor.execute("SELECT emp_code, emp_name, doj FROM emp_info")
    employees = cursor.fetchall()

    inserted_salary = 0
    inserted_doj = 0

    for emp in employees:
        emp_code = emp['emp_code']
        emp_name = emp['emp_name']
        doj = emp.get('doj')

        # --- Insert base salary if missing ---
        cursor.execute("SELECT 1 FROM b_salary WHERE emp_code = %s", (emp_code,))
        if not cursor.fetchone():
            cursor.execute(
                "INSERT INTO b_salary (emp_code, emp_name, base_salary) VALUES (%s, %s, %s)",
                (emp_code, emp_name, 25000)
            )
            inserted_salary += 1

        # --- Insert DOJ details if missing ---
        if doj:
            cursor.execute("SELECT 1 FROM doj WHERE emp_code = %s", (emp_code,))
            if not cursor.fetchone():
                try:
                    c_doj, ins_start, algo_start = calculate_doj_related_dates(doj)
                    cursor.execute("""
                        INSERT INTO doj (emp_code, emp_name, doj, c_doj, ins_start, algo_start)
                        VALUES (%s, %s, %s, %s, %s, %s)
                    """, (emp_code, emp_name, doj, c_doj, ins_start, algo_start))
                    inserted_doj += 1
                except Exception as e:
                    print(f"[DOJ ERROR] emp_code={emp_code}, error={e}")

    conn.commit()
    cursor.close()
    conn.close()

    return jsonify({
        'message': f"✅ Initialized {inserted_salary} base salary records & {inserted_doj} DOJ records."
    })

# -------------------- Admin: User Management --------------------
@app.route('/admin/users', methods=['GET'], endpoint='admin_users')
def admin_users():
    if 'emp_code' not in session or session.get('role') not in ['admin', 'super_admin', 'manager']:
        flash("Unauthorized access.", "error")
        return redirect(url_for('dashboard'))

    role = session.get('role')
    manager_code = session.get('manager_code')

    conn = mysql.connector.connect(**DB_CONFIG)
    cursor = conn.cursor(dictionary=True, buffered=True)
    
    super_admin = _is_super_admin()
    selected_company = get_selected_company() if super_admin else ''

    if super_admin:
        comp_sql, comp_params = super_admin_company_filter('e.company')
        cursor.execute("""
            SELECT u.emp_code, u.emp_name, u.pmail, u.Role, COALESCE(e.company, '') AS company
            FROM user u
            LEFT JOIN emp_info e ON u.emp_code = e.emp_code
            WHERE 1=1""" + comp_sql + """
            ORDER BY u.emp_code
        """, comp_params)
    elif role == 'admin':
        cursor.execute("SELECT u.emp_code, u.emp_name, u.pmail, u.Role, COALESCE(e.company, '') AS company FROM user u LEFT JOIN emp_info e ON u.emp_code = e.emp_code ORDER BY u.emp_code")
    else:
        # Manager: only show users mapped to them in emp_info
        cursor.execute("""
            SELECT u.emp_code, u.emp_name, u.pmail, u.Role, COALESCE(e.company, '') AS company
            FROM user u
            JOIN emp_info e ON u.emp_code = e.emp_code
            WHERE e.manager_code = %s
            ORDER BY u.emp_code
        """, (manager_code,))
        
    users = cursor.fetchall()
    cursor.close()
    conn.close()

    # fetch companies for dropdowns
    conn2 = mysql.connector.connect(**DB_CONFIG)
    cur2 = conn2.cursor(dictionary=True, buffered=True)
    cur2.execute("SELECT DISTINCT COALESCE(NULLIF(TRIM(company), ''), 'MegaServe') AS company FROM emp_info ORDER BY company")
    companies = [r['company'] for r in cur2.fetchall()]
    # Separate list for the Super Admin company picker (includes the 'All' option)
    picker_companies = get_company_list(cur2) if super_admin else []
    cur2.close(); conn2.close()

    return render_template('Admin/userlogin.html', users=users, companies=companies,
                           is_super_admin=super_admin, picker_companies=picker_companies,
                           selected_company=selected_company)

@app.route('/admin/users/update', methods=['POST'], endpoint='admin_users_update')
def admin_users_update():
    if 'emp_code' not in session or session.get('role') not in ['admin', 'manager']:
        return jsonify({'ok': False, 'message': 'Unauthorized'}), 403

    data = request.get_json(silent=True) or request.form
    emp_code = data.get('emp_code')
    emp_name = data.get('emp_name', '').strip()
    pmail    = data.get('pmail', '').strip()
    role_input = data.get('Role') or data.get('role')
    role_perm  = normalize_role(role_input)          # for permission/RBAC checks
    role       = canonical_storage_role(role_input)  # value persisted to DB (keeps super_admin)
    company  = (data.get('company') or '').strip()

    if not emp_code:
        return jsonify({'ok': False, 'message': 'emp_code is required'}), 400

    # Fetch current values for diff
    conn = mysql.connector.connect(**DB_CONFIG)
    cur = conn.cursor(dictionary=True, buffered=True)
    cur.execute("SELECT emp_code, emp_name, pmail, Role FROM user WHERE emp_code=%s", (emp_code,))
    before = cur.fetchone()
    
    # Manager RBAC Check
    role_session = session.get('role')
    if role_session == 'manager':
        # Check if subordinates in emp_info
        manager_code_session = session.get('manager_code')
        cur.execute("SELECT manager_code FROM emp_info WHERE emp_code = %s", (emp_code,))
        row = cur.fetchone()
        if not row or row['manager_code'] != manager_code_session:
            cur.close(); conn.close()
            return jsonify({'ok': False, 'message': 'You can only update your own subordinates.'}), 403
            
        # Cannot promote to admin (super admin normalizes to 'admin' here too)
        if role_perm == 'admin':
            cur.close(); conn.close()
            return jsonify({'ok': False, 'message': 'Managers cannot assign Admin role.'}), 403

    cur.close()

    cur2 = conn.cursor()
    cur2.execute("UPDATE user SET emp_name=%s, pmail=%s, Role=%s WHERE emp_code=%s",
                 (emp_name, pmail, role, emp_code))
    # persist company to emp_info; update if exists else insert minimal row
    if company:
        cur2.execute("UPDATE emp_info SET company=%s WHERE emp_code=%s", (company, emp_code))
        if cur2.rowcount == 0:
            try:
                cur2.execute("INSERT INTO emp_info (emp_code, emp_name, company) VALUES (%s, %s, %s)", (emp_code, emp_name, company))
            except Exception:
                # ignore insertion errors (race conditions or constraints)
                pass
    conn.commit()
    cur2.close()

    # Fetch after for email diff
    cur3 = conn.cursor(dictionary=True, buffered=True)
    cur3.execute("SELECT emp_code, emp_name, pmail, Role FROM user WHERE emp_code=%s", (emp_code,))
    after = cur3.fetchone()
    cur3.close()
    conn.close()

    # Email notify (HTML) -- uses config.py + your send_email helper
    try:
        changes = []
        for key in ('emp_name', 'pmail', 'Role'):
            if (before or {}).get(key) != (after or {}).get(key):
                changes.append(f"<li><b>{key}</b>: { (before or {}).get(key) } -> { (after or {}).get(key) }</li>")

        if changes:
            body = f"""
                <h3>User Updated</h3>
                <p><b>By:</b> {session.get('emp_code')} ({session.get('emp_name')})</p>
                <p><b>Emp Code:</b> {emp_code}</p>
                <ul>{''.join(changes)}</ul>
            """
    except Exception:
        # Don't break the API if email fails; log happens in send_email helper
        pass

    return jsonify({'ok': True, 'message': 'User updated'})

@app.route('/admin/users/delete', methods=['POST'], endpoint='admin_users_delete')
def admin_users_delete():
    if 'emp_code' not in session or session.get('role') not in ['admin', 'manager']:
        return jsonify({'ok': False, 'message': 'Unauthorized'}), 403

    data = request.get_json(silent=True) or request.form
    emp_code = data.get('emp_code')
    if not emp_code:
        return jsonify({'ok': False, 'message': 'emp_code is required'}), 400

    if emp_code == session.get('emp_code'):
        return jsonify({'ok': False, 'message': 'You cannot delete your own account while logged in.'}), 400

    # Fetch current for email summary
    conn = mysql.connector.connect(**DB_CONFIG)
    cur = conn.cursor(dictionary=True, buffered=True)
    cur.execute("SELECT emp_code, emp_name, pmail, Role FROM user WHERE emp_code=%s", (emp_code,))
    victim = cur.fetchone()
    
    # Manager RBAC Check
    role_session = session.get('role')
    if role_session == 'manager':
        manager_code_session = session.get('manager_code')
        cur.execute("SELECT manager_code FROM emp_info WHERE emp_code = %s", (emp_code,))
        row = cur.fetchone()
        if not row or row['manager_code'] != manager_code_session:
            cur.close(); conn.close()
            return jsonify({'ok': False, 'message': 'You can only delete your own subordinates.'}), 403
            
    cur.close()

    cur2 = conn.cursor()
    cur2.execute("DELETE FROM user WHERE emp_code=%s", (emp_code,))
    conn.commit()
    cur2.close()
    conn.close()

    # Email notify -- uses config.py + your send_email helper
    try:
        body = f"""
            <h3>User Deleted</h3>
            <p><b>By:</b> {session.get('emp_code')} ({session.get('emp_name')})</p>
            <p><b>Emp Code:</b> {emp_code}</p>
            <p><b>Details:</b> {victim}</p>
        """
    except Exception:
        pass

    return jsonify({'ok': True, 'message': 'User deleted'})

# -------------------- 0DTE Management --------------------
@app.route('/odte', methods=['GET'])
def odte():
    if 'emp_code' not in session or session.get('role') != 'admin':
        flash("Unauthorized access.", "error")
        return redirect(url_for('dashboard'))

    conn = mysql.connector.connect(**DB_CONFIG)
    cursor = conn.cursor(dictionary=True, buffered=True)
    cursor.execute("SELECT id, date, index_value FROM odte ORDER BY date DESC")
    odte_entries = cursor.fetchall()
    cursor.close()
    conn.close()

    return render_template('Admin/odte.html', odte_entries=odte_entries)

@app.route('/odte/add', methods=['POST'])
def odte_add():
    if 'emp_code' not in session or session.get('role') != 'admin':
        return jsonify({'success': False, 'message': 'Unauthorized'}), 403

    data = request.get_json()
    date_str = data.get('date')
    index_value = data.get('index_value', '').strip()

    if not date_str or not index_value:
        return jsonify({'success': False, 'message': 'Date and Index are required'}), 400

    try:
        # Validate and convert DD/MM/YYYY to YYYY-MM-DD
        from datetime import datetime
        date_obj = datetime.strptime(date_str, '%d/%m/%Y')
        db_date_str = date_obj.strftime('%Y-%m-%d')
    except ValueError:
        return jsonify({'success': False, 'message': 'Invalid date format. Use DD/MM/YYYY'}), 400

    conn = mysql.connector.connect(**DB_CONFIG)
    cursor = conn.cursor()
    
    try:
        cursor.execute("""
            INSERT INTO odte (date, index_value) 
            VALUES (%s, %s)
        """, (db_date_str, index_value))
        conn.commit()
        
        # Get the inserted record
        cursor.execute("SELECT id, date, index_value FROM odte WHERE id = LAST_INSERT_ID()")
        new_entry = cursor.fetchone()
        
        return jsonify({
            'success': True, 
            'message': '0DTE entry added successfully',
            'entry': {
                'id': new_entry[0],
                'date': new_entry[1].strftime('%d/%m/%Y') if new_entry[1] else None,
                'index_value': new_entry[2]
            }
        })
    except Exception as e:
        conn.rollback()
        return jsonify({'success': False, 'message': f'Error: {str(e)}'}), 500
    finally:
        cursor.close()
        conn.close()

@app.route('/odte/update/<int:id>', methods=['POST'])
def odte_update(id):
    if 'emp_code' not in session or session.get('role') != 'admin':
        return jsonify({'success': False, 'message': 'Unauthorized'}), 403

    data = request.get_json()
    date_str = data.get('date')
    index_value = data.get('index_value', '').strip()

    if not date_str or not index_value:
        return jsonify({'success': False, 'message': 'Date and Index are required'}), 400

    try:
        # Validate and convert DD/MM/YYYY to YYYY-MM-DD
        from datetime import datetime
        date_obj = datetime.strptime(date_str, '%d/%m/%Y')
        db_date_str = date_obj.strftime('%Y-%m-%d')
    except ValueError:
        return jsonify({'success': False, 'message': 'Invalid date format. Use DD/MM/YYYY'}), 400

    conn = mysql.connector.connect(**DB_CONFIG)
    cursor = conn.cursor()
    
    try:
        cursor.execute("""
            UPDATE odte 
            SET date = %s, index_value = %s 
            WHERE id = %s
        """, (db_date_str, index_value, id))
        conn.commit()
        
        return jsonify({'success': True, 'message': '0DTE entry updated successfully'})
    except Exception as e:
        conn.rollback()
        return jsonify({'success': False, 'message': f'Error: {str(e)}'}), 500
    finally:
        cursor.close()
        conn.close()

@app.route('/odte/delete/<int:id>', methods=['POST'])
def odte_delete(id):
    if 'emp_code' not in session or session.get('role') != 'admin':
        return jsonify({'success': False, 'message': 'Unauthorized'}), 403

    conn = mysql.connector.connect(**DB_CONFIG)
    cursor = conn.cursor()
    
    try:
        cursor.execute("DELETE FROM odte WHERE id = %s", (id,))
        conn.commit()
        
        return jsonify({'success': True, 'message': '0DTE entry deleted successfully'})
    except Exception as e:
        conn.rollback()
        return jsonify({'success': False, 'message': f'Error: {str(e)}'}), 500
    finally:
        cursor.close()
        conn.close()

# -------------------- Feedback Mail Recipients --------------------
@app.route('/feedback_mails', methods=['GET'])
def feedback_mails():
    if 'emp_code' not in session or session.get('role') != 'admin':
        flash("Unauthorized access.", "error")
        return redirect(url_for('dashboard'))

    conn = mysql.connector.connect(**DB_CONFIG)
    cursor = conn.cursor(dictionary=True, buffered=True)
    cursor.execute(
        "SELECT id, mail_id, role, emp_code FROM feedback_mail ORDER BY role, emp_code"
    )
    feedback_entries = cursor.fetchall()

    # Pending feedback aggregates, used to populate the "Pending" column.
    # Managers are keyed by manager_code; users by employee_code; admins see the
    # organisation-wide total. Each value is (pending_feedbacks, distinct_users).
    cursor.execute("""
        SELECT manager_code AS code,
               COUNT(*) AS pending,
               COUNT(DISTINCT employee_code) AS users
        FROM feedback_tracking
        WHERE status = 'Pending'
        GROUP BY manager_code
    """)
    pending_by_manager = {r['code']: (r['pending'], r['users']) for r in cursor.fetchall()}

    cursor.execute("""
        SELECT employee_code AS code, COUNT(*) AS pending
        FROM feedback_tracking
        WHERE status = 'Pending'
        GROUP BY employee_code
    """)
    pending_by_employee = {r['code']: r['pending'] for r in cursor.fetchall()}

    cursor.execute("""
        SELECT COUNT(*) AS pending, COUNT(DISTINCT employee_code) AS users
        FROM feedback_tracking WHERE status = 'Pending'
    """)
    tot = cursor.fetchone()
    total_pending, total_users = (tot['pending'], tot['users']) if tot else (0, 0)

    # Attach pending (count, users) to each recipient row by role.
    for e in feedback_entries:
        role = (e.get('role') or '').strip().lower()
        if role == 'manager':
            e['pending'], e['pending_users'] = pending_by_manager.get(e['emp_code'], (0, 0))
        elif role == 'admin':
            e['pending'], e['pending_users'] = total_pending, total_users
        else:  # user / other
            cnt = pending_by_employee.get(e['emp_code'], 0)
            e['pending'], e['pending_users'] = cnt, (1 if cnt else 0)

    cursor.close()
    conn.close()

    return render_template('Admin/feedback_mails.html', feedback_entries=feedback_entries)

@app.route('/feedback_mails/add', methods=['POST'])
def feedback_mails_add():
    if 'emp_code' not in session or session.get('role') != 'admin':
        return jsonify({'success': False, 'message': 'Unauthorized'}), 403

    data = request.get_json()
    mail_id = (data.get('mail_id') or '').strip()
    role = (data.get('role') or '').strip()
    emp_code = (data.get('emp_code') or '').strip()

    if not mail_id or not role or not emp_code:
        return jsonify({'success': False, 'message': 'Mail ID, Role and Code are all required'}), 400

    conn = mysql.connector.connect(**DB_CONFIG)
    cursor = conn.cursor()
    try:
        cursor.execute(
            "INSERT INTO feedback_mail (mail_id, role, emp_code) VALUES (%s, %s, %s)",
            (mail_id, role, emp_code)
        )
        conn.commit()

        cursor.execute(
            "SELECT id, mail_id, role, emp_code FROM feedback_mail WHERE id = LAST_INSERT_ID()"
        )
        new_entry = cursor.fetchone()
        return jsonify({
            'success': True,
            'message': 'Feedback mail entry added successfully',
            'entry': {
                'id': new_entry[0],
                'mail_id': new_entry[1],
                'role': new_entry[2],
                'emp_code': new_entry[3]
            }
        })
    except mysql.connector.IntegrityError:
        conn.rollback()
        return jsonify({'success': False, 'message': 'This mail/role/code combination already exists'}), 400
    except Exception as e:
        conn.rollback()
        return jsonify({'success': False, 'message': f'Error: {str(e)}'}), 500
    finally:
        cursor.close()
        conn.close()

@app.route('/feedback_mails/update/<int:id>', methods=['POST'])
def feedback_mails_update(id):
    if 'emp_code' not in session or session.get('role') != 'admin':
        return jsonify({'success': False, 'message': 'Unauthorized'}), 403

    data = request.get_json()
    mail_id = (data.get('mail_id') or '').strip()
    role = (data.get('role') or '').strip()
    emp_code = (data.get('emp_code') or '').strip()

    if not mail_id or not role or not emp_code:
        return jsonify({'success': False, 'message': 'Mail ID, Role and Code are all required'}), 400

    conn = mysql.connector.connect(**DB_CONFIG)
    cursor = conn.cursor()
    try:
        cursor.execute(
            "UPDATE feedback_mail SET mail_id = %s, role = %s, emp_code = %s WHERE id = %s",
            (mail_id, role, emp_code, id)
        )
        conn.commit()
        return jsonify({'success': True, 'message': 'Feedback mail entry updated successfully'})
    except mysql.connector.IntegrityError:
        conn.rollback()
        return jsonify({'success': False, 'message': 'This mail/role/code combination already exists'}), 400
    except Exception as e:
        conn.rollback()
        return jsonify({'success': False, 'message': f'Error: {str(e)}'}), 500
    finally:
        cursor.close()
        conn.close()

@app.route('/feedback_mails/delete/<int:id>', methods=['POST'])
def feedback_mails_delete(id):
    if 'emp_code' not in session or session.get('role') != 'admin':
        return jsonify({'success': False, 'message': 'Unauthorized'}), 403

    conn = mysql.connector.connect(**DB_CONFIG)
    cursor = conn.cursor()
    try:
        cursor.execute("DELETE FROM feedback_mail WHERE id = %s", (id,))
        conn.commit()
        return jsonify({'success': True, 'message': 'Feedback mail entry deleted successfully'})
    except Exception as e:
        conn.rollback()
        return jsonify({'success': False, 'message': f'Error: {str(e)}'}), 500
    finally:
        cursor.close()
        conn.close()

# -------------------- Feedback Mail Scheduler (daily cron) --------------------
@app.route('/cron/feedback-mails', methods=['GET', 'POST'])
def cron_feedback_mails():
    """
    Daily trigger for the DOJ-based feedback mail scheduler.

    Intended to be called once per day by an external scheduler
    (e.g. Google Cloud Scheduler / OS cron) since the app runs under Gunicorn
    on Cloud Run and has no in-process scheduler.

    Protected by a shared secret: pass it via the `X-CRON-KEY` header or the
    `?key=` query parameter. Configure the expected value with the CRON_SECRET
    environment variable. Append `?dry_run=1` to preview without sending mail.
    """
    expected = os.getenv('CRON_SECRET', 'megaserve-feedback-cron')
    provided = request.headers.get('X-CRON-KEY') or request.args.get('key')
    if not provided or provided != expected:
        return jsonify({'success': False, 'message': 'Unauthorized'}), 403

    dry_run = (request.args.get('dry_run') or '').lower() in ('1', 'true', 'yes')

    try:
        from feedback_scheduler import run_feedback_scheduler
        summary = run_feedback_scheduler(dry_run=dry_run)
        return jsonify({'success': True, **summary})
    except Exception as e:
        app.logger.exception("Feedback scheduler failed")
        return jsonify({'success': False, 'message': str(e)}), 500


@app.route('/feedback_mails/run', methods=['POST'])
def feedback_mails_run():
    """
    Manual trigger from the admin Feedback Mails page. Runs the same scheduler
    used by the daily cron and returns a summary so the admin can verify
    delivery on demand. Append dry_run=1 to preview without sending.
    """
    if 'emp_code' not in session or session.get('role') != 'admin':
        return jsonify({'success': False, 'message': 'Unauthorized'}), 403

    dry_run = (request.args.get('dry_run') or '').lower() in ('1', 'true', 'yes')
    try:
        from feedback_scheduler import run_feedback_scheduler
        summary = run_feedback_scheduler(dry_run=dry_run)
        return jsonify({'success': True, **summary})
    except Exception as e:
        app.logger.exception("Manual feedback scheduler run failed")
        return jsonify({'success': False, 'message': str(e)}), 500


# -------------------- Feedback Tracking: daily pending reminders (cron) --------------------
@app.route('/cron/feedback-reminders', methods=['GET', 'POST'])
def cron_feedback_reminders():
    """Daily consolidated pending-feedback reminders to managers and admin."""
    expected = os.getenv('CRON_SECRET', 'megaserve-feedback-cron')
    provided = request.headers.get('X-CRON-KEY') or request.args.get('key')
    if not provided or provided != expected:
        return jsonify({'success': False, 'message': 'Unauthorized'}), 403

    dry_run = (request.args.get('dry_run') or '').lower() in ('1', 'true', 'yes')
    try:
        from feedback_scheduler import run_pending_reminders
        summary = run_pending_reminders(dry_run=dry_run)
        return jsonify({'success': True, **summary})
    except Exception as e:
        app.logger.exception("Feedback reminders failed")
        return jsonify({'success': False, 'message': str(e)}), 500


# -------------------- Feedback Tracking: helpers --------------------
def _session_manager_code():
    return session.get('manager_code') or session.get('emp_code')


def _jsonable(rows):
    """Convert DB rows (with date/datetime/Decimal) into JSON-serializable dicts."""
    def conv(v):
        if isinstance(v, (datetime, date)):
            return v.isoformat()
        if isinstance(v, Decimal):
            return float(v)
        return v
    if isinstance(rows, dict):
        return {k: conv(v) for k, v in rows.items()}
    return [{k: conv(v) for k, v in row.items()} for row in rows]


# -------------------- Feedback Tracking: Manager dashboard --------------------
@app.route('/feedback/manager', methods=['GET'])
def feedback_manager_dashboard():
    if 'emp_code' not in session or session.get('role') != 'manager':
        flash("Unauthorized access.", "error")
        return redirect(url_for('dashboard'))

    import feedback_service
    manager_code = _session_manager_code()
    pending = feedback_service.list_pending_for_manager(manager_code)
    return render_template('Manager/feedback.html',
                           pending=pending, pending_count=len(pending),
                           manager_code=manager_code)


# -------------------- Feedback Tracking: Admin dashboard --------------------
@app.route('/feedback/admin', methods=['GET'])
def feedback_admin_dashboard():
    if 'emp_code' not in session or session.get('role') not in ('admin', 'super_admin'):
        flash("Unauthorized access.", "error")
        return redirect(url_for('dashboard'))

    import feedback_service
    status = request.args.get('status') or ''
    manager_code = request.args.get('manager_code') or ''
    month = request.args.get('month') or ''

    rows = feedback_service.list_all(
        status=status or None,
        manager_code=manager_code or None,
        month=month or None,
    )
    total_pending = feedback_service.count_pending_total()

    # Distinct managers for the filter dropdown.
    conn = mysql.connector.connect(**DB_CONFIG)
    cur = conn.cursor(dictionary=True, buffered=True)
    cur.execute("""
        SELECT DISTINCT t.manager_code,
               COALESCE(NULLIF(TRIM(u.emp_name), ''), t.manager_code) AS manager_name
        FROM feedback_tracking t
        LEFT JOIN user u ON u.emp_code = t.manager_code
        WHERE t.manager_code IS NOT NULL AND t.manager_code <> ''
        ORDER BY manager_name
    """)
    managers = cur.fetchall()
    cur.close()
    conn.close()

    return render_template('Admin/feedback.html',
                           rows=rows, total_pending=total_pending,
                           managers=managers,
                           f_status=status, f_manager=manager_code, f_month=month)


# -------------------- Feedback Tracking: Reports --------------------
@app.route('/feedback/reports', methods=['GET'])
def feedback_reports():
    if 'emp_code' not in session or session.get('role') not in ('admin', 'super_admin'):
        flash("Unauthorized access.", "error")
        return redirect(url_for('dashboard'))

    import feedback_service
    return render_template('Admin/feedback_reports.html',
                           pending_by_manager=feedback_service.report_pending_by_manager(),
                           completed_by_manager=feedback_service.report_completed_by_manager(),
                           monthly=feedback_service.report_monthly_completion(),
                           overall=feedback_service.report_overall_completion())


# -------------------- Feedback Tracking: completion via signed email link --------------------
@app.route('/feedback/complete/<token>', methods=['GET'])
def feedback_complete_link(token):
    """No-login completion endpoint used by the 'Feedback Done' email button."""
    import feedback_service
    feedback_id = feedback_service.verify_complete_token(token)
    if not feedback_id:
        return render_template('feedback_complete.html',
                               ok=False, message="This link is invalid or has expired.")

    row = feedback_service.get_tracking(feedback_id)
    if not row:
        return render_template('feedback_complete.html',
                               ok=False, message="Feedback record not found.")

    try:
        # completed_by = the responsible manager on the record.
        result = feedback_service.complete_feedback(
            feedback_id, completed_by=row.get('manager_code') or 'EMAIL'
        )
    except Exception:
        return render_template('feedback_complete.html',
                               ok=False, message="Something went wrong. Please try again.")

    if result == 'completed':
        msg = f"Feedback for {row['employee_name']} ({row['feedback_cycle']}) marked as completed. Thank you!"
        return render_template('feedback_complete.html', ok=True, message=msg)
    if result == 'already':
        return render_template('feedback_complete.html', ok=True, message="Feedback already completed.")
    return render_template('feedback_complete.html', ok=False, message="Feedback record not found.")


# -------------------- Feedback Tracking: REST APIs --------------------
@app.route('/api/pending-feedbacks', methods=['GET'])
def api_pending_feedbacks():
    if 'emp_code' not in session or session.get('role') not in ('admin', 'super_admin'):
        return jsonify({'success': False, 'message': 'Unauthorized'}), 403
    import feedback_service
    rows = feedback_service.list_all(status='Pending')
    return jsonify({'success': True, 'count': len(rows), 'data': _jsonable(rows)})


@app.route('/api/manager/<manager_code>/pending', methods=['GET'])
def api_manager_pending(manager_code):
    role = session.get('role')
    if 'emp_code' not in session or role not in ('admin', 'super_admin', 'manager'):
        return jsonify({'success': False, 'message': 'Unauthorized'}), 403
    # A manager may only read their own team.
    if role == 'manager' and manager_code != _session_manager_code():
        return jsonify({'success': False, 'message': 'Forbidden'}), 403
    import feedback_service
    rows = feedback_service.list_pending_for_manager(manager_code)
    return jsonify({'success': True, 'count': len(rows), 'data': _jsonable(rows)})


@app.route('/api/admin/pending', methods=['GET'])
def api_admin_pending():
    if 'emp_code' not in session or session.get('role') not in ('admin', 'super_admin'):
        return jsonify({'success': False, 'message': 'Unauthorized'}), 403
    import feedback_service
    rows = feedback_service.list_all(status='Pending')
    return jsonify({'success': True, 'count': len(rows),
                    'total_pending': feedback_service.count_pending_total(),
                    'data': _jsonable(rows)})


@app.route('/api/feedback/complete/<int:feedback_id>', methods=['POST'])
def api_feedback_complete(feedback_id):
    """Dashboard completion (session-authenticated)."""
    role = session.get('role')
    if 'emp_code' not in session or role not in ('admin', 'super_admin', 'manager'):
        return jsonify({'success': False, 'message': 'Unauthorized'}), 403

    import feedback_service
    remarks = None
    if request.is_json:
        remarks = (request.get_json(silent=True) or {}).get('remarks')

    if role == 'manager':
        completed_by = _session_manager_code()
        allowed = completed_by                      # restrict to own team
    else:
        completed_by = session.get('emp_code') or 'admin'
        allowed = None                              # admin can complete any

    try:
        result = feedback_service.complete_feedback(
            feedback_id, completed_by=completed_by,
            allowed_manager_code=allowed, remarks=remarks,
        )
    except Exception as e:
        app.logger.exception("api_feedback_complete failed")
        return jsonify({'success': False, 'message': str(e)}), 500

    if result == 'completed':
        return jsonify({'success': True, 'message': 'Feedback marked as completed.'})
    if result == 'already':
        return jsonify({'success': False, 'message': 'Feedback already completed.'}), 409
    if result == 'forbidden':
        return jsonify({'success': False, 'message': 'You can only complete feedback for your team.'}), 403
    return jsonify({'success': False, 'message': 'Feedback record not found.'}), 404


@app.route('/api/feedback/history/<employee_code>', methods=['GET'])
def api_feedback_history(employee_code):
    role = session.get('role')
    if 'emp_code' not in session or role not in ('admin', 'super_admin', 'manager'):
        return jsonify({'success': False, 'message': 'Unauthorized'}), 403
    import feedback_service
    rows = feedback_service.get_history(employee_code)
    return jsonify({'success': True, 'count': len(rows), 'data': _jsonable(rows)})


# -------------------- Leaves on 0DTE --------------------
@app.route('/leaves_on_odte', methods=['GET'])
def leaves_on_odte():
    if 'emp_code' not in session or session.get('role') != 'admin':
        flash("Unauthorized access.", "error")
        return redirect(url_for('dashboard'))

    # Get selected dates from request
    selected_dates_str = request.args.get('selected_dates')
    selected_dates = set()
    if selected_dates_str:
        try:
            for date_str in selected_dates_str.split(','):
                if date_str:
                    d = datetime.strptime(date_str, '%Y-%m-%d').date()
                    selected_dates.add(d)
        except ValueError:
            pass  # Ignore invalid dates

    conn = mysql.connector.connect(**DB_CONFIG)
    cursor = conn.cursor(dictionary=True, buffered=True)

    super_admin = _is_super_admin()
    companies = []
    selected_company = ''
    if super_admin:
        selected_company = get_selected_company()
        companies = get_company_list(cursor)

    # Fetch all ODTE dates and index values for quick lookup
    cursor.execute("SELECT date, index_value FROM odte")
    odte_dict = {row['date']: row['index_value'] for row in cursor.fetchall()}

    # Get all approved leaves (active and non-deleted users, non-cancelled leaves)
    comp_sql, comp_params = super_admin_company_filter('ei.company')
    cursor.execute("""
        SELECT la.emp_name, la.emp_code, la.from_date, la.to_date
        FROM leave_application la
        JOIN status s ON la.emp_code = s.emp_code
        LEFT JOIN emp_info ei ON la.emp_code = ei.emp_code
        WHERE la.status = 'Approved'
          AND la.is_cancelled = 0
          AND s.status = 'Active'
          AND s.is_deleted = 0""" + comp_sql + """
        ORDER BY la.from_date DESC, la.emp_name ASC
    """, comp_params)

    leaves = cursor.fetchall()
    cursor.close()
    conn.close()
    
    odte_leaves = []
    for leave in leaves:
        from_date = leave['from_date']
        to_date = leave['to_date']
        emp_name = leave['emp_name']
        emp_code = leave['emp_code']
        
        # Generate all dates in the leave period
        current_date = from_date
        while current_date <= to_date:
            # Check if it's Tuesday (1) or Thursday (3)
            if current_date.weekday() in [1, 3] and current_date in odte_dict:
                odte_leaves.append({
                    'date': current_date,
                    'index_value': odte_dict[current_date],
                    'emp_name': emp_name,
                    'emp_code': emp_code
                })
            current_date += timedelta(days=1)
    
    # If selected dates provided, filter
    if selected_dates:
        odte_leaves = [leave for leave in odte_leaves if leave['date'] in selected_dates]
    
    # Filter to current month only.
    today = date.today()
    first_day = today.replace(day=1)
    if today.month == 12:
        next_month = today.replace(year=today.year + 1, month=1, day=1)
    else:
        next_month = today.replace(month=today.month + 1, day=1)
        
    odte_leaves = [leave for leave in odte_leaves if first_day <= leave['date'] < next_month]
    
    # Sort by date desc, then emp_name asc
    odte_leaves.sort(key=lambda x: (-x['date'].toordinal(), x['emp_name']))
    
    return render_template('Admin/leaves_on_odte.html', odte_leaves=odte_leaves,
                           is_super_admin=super_admin, companies=companies,
                           selected_company=selected_company)

# ------------------- Red Dot Auto Update -----------------------------
def _sync_incentive_red_dot_from_mistakes(conn, emp_code, year, month):
    month_label = _normalize_month_label(month)
    try:
        year_value = int(year)
    except (TypeError, ValueError):
        return

    if not emp_code or month_label == '-' or _is_future_incentive_period(year_value, month_label):
        return

    cur = conn.cursor(dictionary=True, buffered=True)
    try:
        _ensure_incentive_red_dot_baseline_table(cur)
        cur.execute("""
            SELECT id, date, mistake, impact, remark
            FROM mistake
            WHERE LOWER(TRIM(emp_code)) = LOWER(TRIM(%s))
              AND year = %s
              AND month = %s
            ORDER BY date ASC, id ASC
        """, (emp_code, year_value, month_label))
        mistake_rows = cur.fetchall()

        red_dot_total = sum(
            _normalized_mistake_impact(row.get('mistake'), row.get('impact')) or 0.0
            for row in mistake_rows
        )
        sequenced_remarks = _build_sequenced_red_dot_remarks(mistake_rows)
        mistake_remark_texts = set(_red_dot_remark_texts(mistake_rows))
        uploaded_baseline = _find_uploaded_incentive_baseline(conn, emp_code, year_value, month_label)

        cur.execute("""
            SELECT red_dot_month,
                   incentive_amount,
                   previous_incentive_carry_forward,
                   incentive_deduction_excess_leave,
                   remarks,
                   nism_certificate
            FROM incentive_detailed_log
            WHERE LOWER(TRIM(emp_code)) = LOWER(TRIM(%s))
              AND year = %s
              AND month = %s
        """, (emp_code, year_value, month_label))
        detail_row = cur.fetchone()

        cur.execute("""
            SELECT red_dot,
                   remark
            FROM incentive
            WHERE LOWER(TRIM(emp_code)) = LOWER(TRIM(%s))
              AND year = %s
              AND month = %s
        """, (emp_code, year_value, month_label))
        summary_row = cur.fetchone()

        cur.execute("""
            SELECT base_red_dot,
                   base_detail_remarks,
                   base_summary_remark,
                   baseline_source
            FROM incentive_red_dot_baseline
            WHERE LOWER(TRIM(emp_code)) = LOWER(TRIM(%s))
              AND year = %s
              AND month = %s
        """, (emp_code, year_value, month_label))
        baseline_row = cur.fetchone()
        baseline_is_materialized = bool(baseline_row) and (
            str(baseline_row.get('baseline_source') or '').strip().lower() == 'materialized'
        )

        stored_detail_red_dot = _red_dot_count_from_value(detail_row.get('red_dot_month')) if detail_row else None
        stored_summary_red_dot = _red_dot_count_from_value(summary_row.get('red_dot')) if summary_row else None
        stored_month_total = _first_red_dot_count(stored_detail_red_dot, stored_summary_red_dot) or 0.0
        inferred_base_red_dot = max(stored_month_total - red_dot_total, 0.0)

        if uploaded_baseline and not mistake_rows and not baseline_is_materialized:
            base_red_dot = _red_dot_count_from_value(uploaded_baseline.get('base_red_dot')) or 0.0
            base_detail_remarks = uploaded_baseline.get('base_detail_remarks') or ''
            base_summary_remark = uploaded_baseline.get('base_summary_remark') or ''
            red_dot_deduction_amount = _red_dot_deduction_from_count(base_red_dot)

            cur.execute("""
                INSERT INTO incentive_red_dot_baseline (
                    emp_code, year, month, base_red_dot, base_detail_remarks, base_summary_remark, baseline_source
                ) VALUES (%s, %s, %s, %s, %s, %s, %s)
                ON DUPLICATE KEY UPDATE
                    base_red_dot = VALUES(base_red_dot),
                    base_detail_remarks = VALUES(base_detail_remarks),
                    base_summary_remark = VALUES(base_summary_remark),
                    baseline_source = VALUES(baseline_source)
            """, (
                emp_code,
                year_value,
                month_label,
                base_red_dot,
                base_detail_remarks,
                base_summary_remark,
                'upload',
            ))

            # Baseline above keeps the pure uploaded base; the stored remarks get the
            # auto incentive line appended (never the baseline itself).
            incentive_amount_for_remark = detail_row.get('incentive_amount') if detail_row else None
            upload_detail_remarks = _finalize_incentive_remarks(
                base_detail_remarks, incentive_amount_for_remark, year_value, month_label
            )
            upload_summary_remark = _finalize_incentive_remarks(
                base_summary_remark, incentive_amount_for_remark, year_value, month_label
            )

            if detail_row:
                final_bonus_amount = _final_bonus_amount(
                    detail_row.get('incentive_amount'),
                    detail_row.get('previous_incentive_carry_forward'),
                    red_dot_deduction_amount,
                    detail_row.get('incentive_deduction_excess_leave'),
                )
                amount_to_disburse, carry_forward_for_month = _amounts_from_nism(
                    final_bonus_amount,
                    detail_row.get('nism_certificate'),
                )
                cur.execute("""
                    UPDATE incentive_detailed_log
                    SET red_dot_month = %s,
                        red_dot_deduction_amount = %s,
                        final_bonus_amount = %s,
                        remarks = %s,
                        amount_to_disburse = %s,
                        carry_forward_for_month = %s
                    WHERE LOWER(TRIM(emp_code)) = LOWER(TRIM(%s))
                      AND year = %s
                      AND month = %s
                """, (
                    _format_red_dot_count(base_red_dot),
                    red_dot_deduction_amount,
                    final_bonus_amount,
                    upload_detail_remarks,
                    amount_to_disburse,
                    carry_forward_for_month,
                    emp_code,
                    year_value,
                    month_label,
                ))

            cur.execute("""
                UPDATE incentive
                SET red_dot = %s,
                    red_dot_deduction = %s,
                    remark = %s
                WHERE LOWER(TRIM(emp_code)) = LOWER(TRIM(%s))
                  AND year = %s
                  AND month = %s
            """, (
                _format_red_dot_count(base_red_dot),
                red_dot_deduction_amount,
                upload_summary_remark,
                emp_code,
                year_value,
                month_label,
            ))
            conn.commit()
            return

        if baseline_row:
            base_red_dot = _red_dot_count_from_value(baseline_row.get('base_red_dot')) or 0.0
            base_detail_remarks = baseline_row.get('base_detail_remarks') or ''
            base_summary_remark = baseline_row.get('base_summary_remark') or ''
            baseline_source = (baseline_row.get('baseline_source') or 'inferred').strip().lower()
            baseline_was_reset = False

            if uploaded_baseline and not baseline_is_materialized:
                base_red_dot = _red_dot_count_from_value(uploaded_baseline.get('base_red_dot')) or 0.0
                base_detail_remarks = uploaded_baseline.get('base_detail_remarks') or ''
                base_summary_remark = uploaded_baseline.get('base_summary_remark') or ''
                baseline_source = 'upload'
                cur.execute("""
                    UPDATE incentive_red_dot_baseline
                    SET base_red_dot = %s,
                        base_detail_remarks = %s,
                        base_summary_remark = %s,
                        baseline_source = %s
                    WHERE LOWER(TRIM(emp_code)) = LOWER(TRIM(%s))
                      AND year = %s
                      AND month = %s
                """, (
                    base_red_dot,
                    base_detail_remarks,
                    base_summary_remark,
                    baseline_source,
                    emp_code,
                    year_value,
                    month_label,
                ))

            if not mistake_rows and baseline_source != 'upload':
                base_red_dot = 0.0
                base_detail_remarks = ''
                base_summary_remark = ''
                baseline_was_reset = True
                cur.execute("""
                    UPDATE incentive_red_dot_baseline
                    SET base_red_dot = %s,
                        base_detail_remarks = %s,
                        base_summary_remark = %s
                    WHERE LOWER(TRIM(emp_code)) = LOWER(TRIM(%s))
                      AND year = %s
                      AND month = %s
                """, (
                    base_red_dot,
                    base_detail_remarks,
                    base_summary_remark,
                    emp_code,
                    year_value,
                    month_label,
                ))

            baseline_texts = set(_extract_alpha_remark_lines(base_detail_remarks or base_summary_remark))
            if baseline_texts and baseline_texts.issubset(mistake_remark_texts):
                base_red_dot = 0.0
                base_detail_remarks = ''
                base_summary_remark = ''
                baseline_was_reset = True
                cur.execute("""
                    UPDATE incentive_red_dot_baseline
                    SET base_red_dot = %s,
                        base_detail_remarks = %s,
                        base_summary_remark = %s
                    WHERE LOWER(TRIM(emp_code)) = LOWER(TRIM(%s))
                      AND year = %s
                      AND month = %s
                """, (
                    base_red_dot,
                    base_detail_remarks,
                    base_summary_remark,
                    emp_code,
                    year_value,
                    month_label,
                ))

            # Repair old baseline rows that were captured after mistake totals had already
            # been applied, which would otherwise double-count the same month.
            if (not baseline_was_reset) and not baseline_is_materialized and baseline_source != 'upload' and abs((base_red_dot + red_dot_total) - stored_month_total) > 0.0001:
                base_red_dot = inferred_base_red_dot
                cur.execute("""
                    UPDATE incentive_red_dot_baseline
                    SET base_red_dot = %s
                    WHERE LOWER(TRIM(emp_code)) = LOWER(TRIM(%s))
                      AND year = %s
                      AND month = %s
                """, (
                    base_red_dot,
                    emp_code,
                    year_value,
                    month_label,
                ))
        else:
            if uploaded_baseline:
                base_red_dot = _red_dot_count_from_value(uploaded_baseline.get('base_red_dot')) or 0.0
                base_detail_remarks = uploaded_baseline.get('base_detail_remarks') or ''
                base_summary_remark = uploaded_baseline.get('base_summary_remark') or ''
                baseline_source = 'upload'
            else:
                base_red_dot = inferred_base_red_dot
                base_detail_remarks = _effective_incentive_remark(detail_row.get('remarks')) if detail_row else ''
                base_summary_remark = _effective_incentive_remark(summary_row.get('remark')) if summary_row else ''
                baseline_source = 'inferred'
            cur.execute("""
                INSERT INTO incentive_red_dot_baseline (
                    emp_code, year, month, base_red_dot, base_detail_remarks, base_summary_remark, baseline_source
                ) VALUES (%s, %s, %s, %s, %s, %s, %s)
                ON DUPLICATE KEY UPDATE
                    base_red_dot = VALUES(base_red_dot),
                    base_detail_remarks = VALUES(base_detail_remarks),
                    base_summary_remark = VALUES(base_summary_remark),
                    baseline_source = VALUES(baseline_source)
            """, (
                emp_code,
                year_value,
                month_label,
                base_red_dot,
                base_detail_remarks,
                base_summary_remark,
                baseline_source,
            ))

        total_red_dot = base_red_dot + red_dot_total
        formatted_red_dot_total = _format_red_dot_count(total_red_dot)
        red_dot_deduction_amount = _red_dot_deduction_from_count(total_red_dot)
        detail_remarks = _merge_red_dot_remarks(base_detail_remarks, sequenced_remarks)
        summary_remarks = _merge_red_dot_remarks(base_summary_remark, sequenced_remarks)
        incentive_amount_for_remark = detail_row.get('incentive_amount') if detail_row else None
        detail_remarks = _finalize_incentive_remarks(
            detail_remarks, incentive_amount_for_remark, year_value, month_label
        )
        summary_remarks = _finalize_incentive_remarks(
            summary_remarks, incentive_amount_for_remark, year_value, month_label
        )

        if detail_row:
            final_bonus_amount = _final_bonus_amount(
                detail_row.get('incentive_amount'),
                detail_row.get('previous_incentive_carry_forward'),
                red_dot_deduction_amount,
                detail_row.get('incentive_deduction_excess_leave'),
            )
            amount_to_disburse, carry_forward_for_month = _amounts_from_nism(
                final_bonus_amount,
                detail_row.get('nism_certificate'),
            )
            cur.execute("""
                UPDATE incentive_detailed_log
                SET red_dot_month = %s,
                    red_dot_deduction_amount = %s,
                    final_bonus_amount = %s,
                    remarks = %s,
                    amount_to_disburse = %s,
                    carry_forward_for_month = %s
                WHERE LOWER(TRIM(emp_code)) = LOWER(TRIM(%s))
                  AND year = %s
                  AND month = %s
            """, (
                formatted_red_dot_total,
                red_dot_deduction_amount,
                final_bonus_amount,
                detail_remarks,
                amount_to_disburse,
                carry_forward_for_month,
                emp_code,
                year_value,
                month_label,
            ))

        cur.execute("""
            UPDATE incentive
            SET red_dot = %s,
                red_dot_deduction = %s,
                remark = %s
            WHERE LOWER(TRIM(emp_code)) = LOWER(TRIM(%s))
              AND year = %s
              AND month = %s
        """, (
            formatted_red_dot_total,
            red_dot_deduction_amount,
            summary_remarks,
            emp_code,
            year_value,
            month_label,
        ))
        conn.commit()
    finally:
        cur.close()


def _materialize_incentive_sheet_red_dots(conn, year, month):
    """Surface red dots that came from an uploaded incentive sheet as editable entries.

    Uploaded incentive sheets store their Red Dot count in the incentive /
    incentive_detailed_log tables plus an incentive_red_dot_baseline row
    (baseline_source='upload'); they never produced a mistake/reddot row, so they
    were invisible in the Red Dot List and View Mistakes.

    For each such employee/month we create ONE combined 'Red Dot' mistake (marked
    source='incentive_sheet') which flows through upsert_reddot_from_mistake into the
    reddot table. The originating baseline is moved to 0 and flagged 'materialized' so
    the red-dot deduction total stays identical (the count simply shifts from the
    baseline bucket into the mistake bucket - no double counting).
    """
    month_label = _normalize_month_label(month)
    try:
        year_value = int(year)
    except (TypeError, ValueError):
        return
    if month_label == '-' or _is_future_incentive_period(year_value, month_label):
        return

    cur = conn.cursor(dictionary=True, buffered=True)
    try:
        _ensure_incentive_red_dot_baseline_table(cur)
        _ensure_mistake_source_column(cur)
        cur.execute("""
            SELECT emp_code, base_red_dot, base_summary_remark, base_detail_remarks
            FROM incentive_red_dot_baseline
            WHERE year = %s
              AND month = %s
              AND baseline_source = 'upload'
              AND base_red_dot > 0
        """, (year_value, month_label))
        pending = cur.fetchall()
    finally:
        cur.close()

    if not pending:
        return

    try:
        month_index = list(month_name).index(month_label)
    except ValueError:
        return
    last_day = calendar.monthrange(year_value, month_index)[1]
    mistake_date = date(year_value, month_index, last_day)

    for base in pending:
        emp_code = (base.get('emp_code') or '').strip()
        if not emp_code:
            continue
        base_count = _red_dot_count_from_value(base.get('base_red_dot')) or 0.0
        if base_count <= 0:
            continue

        cur = conn.cursor(dictionary=True, buffered=True)
        try:
            # Idempotency guard: skip if this sheet red dot was already materialized.
            cur.execute("""
                SELECT id
                FROM mistake
                WHERE LOWER(TRIM(emp_code)) = LOWER(TRIM(%s))
                  AND year = %s
                  AND month = %s
                  AND mistake = 'Red Dot'
                  AND source = 'incentive_sheet'
                LIMIT 1
            """, (emp_code, year_value, month_label))
            if cur.fetchone():
                cur.execute("""
                    UPDATE incentive_red_dot_baseline
                    SET base_red_dot = 0, baseline_source = 'materialized'
                    WHERE emp_code = %s AND year = %s AND month = %s
                """, (base.get('emp_code'), year_value, month_label))
                conn.commit()
                continue

            # Resolve a display name for the mistake row.
            emp_name = ''
            cur.execute(
                "SELECT emp_name FROM emp_info WHERE LOWER(TRIM(emp_code)) = LOWER(TRIM(%s))",
                (emp_code,),
            )
            name_row = cur.fetchone()
            if name_row:
                emp_name = (name_row.get('emp_name') or '').strip()
            if not emp_name:
                cur.execute("""
                    SELECT emp_name FROM incentive
                    WHERE LOWER(TRIM(emp_code)) = LOWER(TRIM(%s))
                      AND year = %s AND month = %s
                    LIMIT 1
                """, (emp_code, year_value, month_label))
                fallback = cur.fetchone()
                if fallback:
                    emp_name = (fallback.get('emp_name') or '').strip()
            emp_name = emp_name or emp_code

            remark = (base.get('base_summary_remark') or base.get('base_detail_remarks') or '').strip()

            # Flag the baseline as materialized BEFORE the reddot re-sync runs so the
            # uploaded baseline is not added on top of the new mistake.
            cur.execute("""
                UPDATE incentive_red_dot_baseline
                SET base_red_dot = 0, baseline_source = 'materialized'
                WHERE emp_code = %s AND year = %s AND month = %s
            """, (base.get('emp_code'), year_value, month_label))

            cur.execute("""
                INSERT INTO mistake (emp_name, emp_code, date, month, year, mistake, impact, remark, source)
                VALUES (%s, %s, %s, %s, %s, 'Red Dot', %s, %s, 'incentive_sheet')
            """, (
                emp_name[:20],
                emp_code,
                mistake_date,
                month_label,
                year_value,
                _format_red_dot_count(base_count),
                remark or None,
            ))
            mistake_id = cur.lastrowid
            conn.commit()
        finally:
            cur.close()

        upsert_reddot_from_mistake(conn, {
            'id': mistake_id,
            'emp_code': emp_code,
            'emp_name': emp_name[:150],
            'date': mistake_date,
            'impact': _format_red_dot_count(base_count),
            'remark': remark,
        })


def _sync_incentive_red_dot_period(conn, year, month):
    month_label = _normalize_month_label(month)
    try:
        year_value = int(year)
    except (TypeError, ValueError):
        return

    _materialize_incentive_sheet_red_dots(conn, year_value, month_label)

    cur = conn.cursor(dictionary=True, buffered=True)
    try:
        _ensure_incentive_red_dot_baseline_table(cur)
        emp_codes = set()

        for sql in (
            """
            SELECT DISTINCT emp_code
            FROM mistake
            WHERE year = %s
              AND month = %s
            """,
            """
            SELECT DISTINCT emp_code
            FROM incentive_detailed_log
            WHERE year = %s
              AND month = %s
            """,
            """
            SELECT DISTINCT emp_code
            FROM incentive
            WHERE year = %s
              AND month = %s
            """,
            """
            SELECT DISTINCT emp_code
            FROM incentive_red_dot_baseline
            WHERE year = %s
              AND month = %s
            """,
        ):
            cur.execute(sql, (year_value, month_label))
            for row in cur.fetchall():
                emp_code = (row.get('emp_code') or '').strip()
                if emp_code:
                    emp_codes.add(emp_code)
    finally:
        cur.close()

    for emp_code in sorted(emp_codes):
        _sync_incentive_red_dot_from_mistakes(conn, emp_code, year_value, month_label)


def upsert_reddot_from_mistake(conn, mistake_row):
    """
    mistake_row must contain: id, emp_code, emp_name, date, impact, remark
    Creates/updates a reddot row keyed by mistake_id.
    """
    # Derive month (full name) and year from date
    d = mistake_row['date']
    if isinstance(d, str):
        # tolerate 'YYYY-MM-DD'
        d = datetime.strptime(d, "%Y-%m-%d").date()
    month_name = calendar.month_name[d.month]
    year_num = d.year

    sql = """
        INSERT INTO reddot (mistake_id, emp_code, emp_name, date, month, year, red_dot, remark)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
        ON DUPLICATE KEY UPDATE
            emp_code = VALUES(emp_code),
            emp_name = VALUES(emp_name),
            date     = VALUES(date),
            month    = VALUES(month),
            year     = VALUES(year),
            red_dot  = VALUES(red_dot),
            remark   = VALUES(remark)
    """

    vals = (
        mistake_row['id'],
        mistake_row['emp_code'],
        mistake_row['emp_name'],
        d,
        month_name,
        year_num,
        _format_red_dot_count(mistake_row.get('impact')),
        mistake_row.get('remark', None),
    )

    cur = conn.cursor()
    cur.execute(sql, vals)
    conn.commit()
    cur.close()
    _sync_incentive_red_dot_from_mistakes(conn, mistake_row['emp_code'], year_num, month_name)

def _f(x, default=0.0):
    try:
        return float(x)
    except (TypeError, ValueError):
        return default


def _clean_leave_remark(value):
    """Normalize optional leave remarks before displaying or storing them."""
    return (value or '').strip()


def _ensure_leave_cancel_enum_support(cursor):
    """Ensure leave status/action enums can store the Cancelled workflow state."""
    target_columns = ('status', 'manager_action', 'admin_action')
    for column_name in target_columns:
        cursor.execute(f"SHOW COLUMNS FROM leave_application LIKE '{column_name}'")
        column_info = cursor.fetchone()
        if not column_info:
            continue

        if isinstance(column_info, dict):
            column_type = str(column_info.get('Type') or column_info.get('type') or '')
        else:
            column_type = str(column_info[1] if len(column_info) > 1 else '')

        if 'enum' in column_type.lower() and "'Cancelled'" not in column_type:
            cursor.execute(
                f"ALTER TABLE leave_application "
                f"MODIFY COLUMN {column_name} "
                "ENUM('Pending', 'Approved', 'Rejected', 'Cancelled') DEFAULT 'Pending'"
            )


def _remove_leave_attendance_records(cursor, leave):
    """Remove attendance rows that were created when an approved leave is revoked."""
    emp_code = leave.get('emp_code')
    from_date = leave.get('from_date')
    to_date = leave.get('to_date')
    day_type = (leave.get('day_type') or '').strip()
    if not emp_code or not from_date or not to_date:
        return

    if day_type == 'Full Day':
        statuses = ('L', 'LEAVE')
    else:
        statuses = ('HD', 'HALF_DAY')

    placeholders = ','.join(['%s'] * len(statuses))
    cursor.execute(
        f"""
        DELETE FROM attendance
        WHERE emp_code = %s
          AND Date BETWEEN %s AND %s
          AND UPPER(Status) IN ({placeholders})
        """,
        (emp_code, from_date, to_date, *statuses)
    )


def _format_leave_combined_trail(leave):
    """Build the action trail shown in leave tables.

    The Admin holds the final decision, so once the Admin has acted that decision
    is authoritative and we show just "Approved by Admin" / "Rejected by Admin".
    While the Admin is still Pending we surface the manager's recommendation so
    the admin can act on it.
    """
    manager_action = (leave.get('manager_action') or 'Pending').strip() or 'Pending'
    admin_action = (leave.get('admin_action') or 'Pending').strip() or 'Pending'
    manager_name = leave.get('manager_name') or 'Manager'

    # Final, authoritative admin decision -> show only that.
    if admin_action in ('Approved', 'Rejected', 'Cancelled'):
        return f'{admin_action} by Admin'

    # Admin not yet acted -> show the manager's recommendation + Admin: Pending.
    manager_label = 'Pending' if manager_action == 'Pending' else f'{manager_action} by {manager_name}'
    return f'Manager: {manager_label} | Admin: Pending'


def _format_leave_action_and_remark(leave):
    """Choose the visible approval trail and most relevant remark for a leave row."""
    status = (leave.get('status') or '').strip()
    manager_action = (leave.get('manager_action') or '').strip()
    admin_action = (leave.get('admin_action') or '').strip()
    manager_remark = _clean_leave_remark(leave.get('manager_remark'))
    admin_remark = _clean_leave_remark(leave.get('admin_remark'))
    trail = _format_leave_combined_trail(leave)

    is_cancelled = int(bool(leave.get('is_cancelled')))
    if is_cancelled or status.lower() == 'cancelled' or admin_action == 'Cancelled':
        return trail, (admin_remark or manager_remark or '-')

    if admin_action in ('Approved', 'Rejected'):
        return trail, (admin_remark or '-')

    if manager_action in ('Approved', 'Rejected', 'Cancelled'):
        return trail, (manager_remark or '-')

    return trail, (manager_remark or admin_remark or '-')

def month_num_from_label(label_or_num: str, fallback: int) -> int:
    if not label_or_num:
        return fallback
    s = str(label_or_num).strip()
    if s.isdigit():
        m = int(s)
        return m if 1 <= m <= 12 else fallback
    names = [m.lower() for m in calendar.month_name]
    return names.index(s.lower()) if s.lower() in names else fallback

def accrual_for_month(target_month: int, l_doj_month: int | None) -> int:
    """
    1,1,2 pattern anchored by STATUS.l_doj month.
    (We still pass only the month number; eligibility is handled in the route.)
    """
    if not l_doj_month or l_doj_month < 1 or l_doj_month > 12:
        anchor = 1
    else:
        anchor = ((l_doj_month - 1) % 3) + 1
    offset = (target_month - anchor) % 3
    return 1 if offset in (0, 1) else 2

def _leave_policy_applies(year_int: int, month_num: int) -> bool:
    return True

def _get_monthly_attendance_aggregates(cur, year_int, month_num, emp_codes=None, status_filter=None, company=None):
    status_sql = _attendance_status_sql('a.Status')
    # Use a half-open date range (>= first of month, < first of next month) instead of
    # YEAR(a.Date)/MONTH(a.Date). Wrapping the column in functions is non-sargable, so it
    # forced a full scan of each employee's entire attendance history. A plain range lets
    # the (emp_code, Date) unique index do an efficient range scan.
    year_int = int(year_int)
    month_num = int(month_num)
    period_start = date(year_int, month_num, 1)
    period_end = date(year_int + 1, 1, 1) if month_num == 12 else date(year_int, month_num + 1, 1)
    params = [period_start, period_end]
    where_clauses = [
        "a.Date >= %s",
        "a.Date < %s",
    ]

    join_sql = ""
    if status_filter and status_filter.lower() != 'all':
        join_sql = "JOIN status s ON a.emp_code = s.emp_code"
        # support Active or Inactive
        if status_filter.lower() == 'active':
            where_clauses.append("s.status = 'Active'")
        else:
            where_clauses.append("s.status = 'Inactive'")
        where_clauses.append("s.is_deleted = 0")

    # Super Admin: optionally scope to a single company
    if company and company != SUPER_ADMIN_ALL:
        join_sql += " JOIN emp_info ei ON a.emp_code = ei.emp_code"
        where_clauses.append("COALESCE(NULLIF(TRIM(ei.company), ''), 'MegaServe') = %s")
        params.append(company)

    if emp_codes is not None:
        if not emp_codes:
            return {}
        placeholders = ','.join(['%s'] * len(emp_codes))
        where_clauses.append(f"a.emp_code IN ({placeholders})")
        params.extend(emp_codes)

    # Hide management/staff logins (admin/manager/super_admin) from the attendance sheet.
    excl_join, excl_where = employee_roster_filter('a.emp_code')
    join_sql += " " + excl_join
    where_clauses.append(excl_where)

    query = f"""
        SELECT
            a.emp_code,
            MAX(a.emp_name) AS emp_name,
            COUNT(CASE WHEN {status_sql} IN ('P', 'WFH') THEN 1 END) AS present_count,
            COUNT(CASE WHEN {status_sql} = 'P' THEN 1 END) AS present_only_count,
            COUNT(CASE WHEN {status_sql} = 'WFH' THEN 1 END) AS wfh_count,
            COUNT(CASE WHEN {status_sql} = 'L' THEN 1 END) AS leave_count,
            COUNT(CASE WHEN {status_sql} = 'HD' THEN 1 END) AS half_day_count,
            COUNT(CASE WHEN {status_sql} = 'HO' THEN 1 END) AS holiday_count
        FROM attendance a
        {join_sql}
        WHERE {' AND '.join(where_clauses)}
        GROUP BY a.emp_code
        ORDER BY a.emp_code
    """
    cur.execute(query, params)
    rows = cur.fetchall() or []

    aggregates = {}
    for row in rows:
        emp_code = row.get('emp_code')
        if not emp_code:
            continue
        aggregates[emp_code] = {
            'emp_code': emp_code,
            'emp_name': row.get('emp_name'),
            'present_count': int(_f(row.get('present_count', 0))),
            'present_only_count': int(_f(row.get('present_only_count', 0))),
            'wfh_count': int(_f(row.get('wfh_count', 0))),
            'leave_count': _f(row.get('leave_count', 0)),
            'half_day_count': _f(row.get('half_day_count', 0)),
            'holiday_count': _f(row.get('holiday_count', 0)),
        }
    return aggregates

def _get_attendance_leave_metrics(cur, emp_code, month_num, year_int):
    aggregates = _get_monthly_attendance_aggregates(cur, year_int, month_num, emp_codes=[emp_code])
    row = aggregates.get(emp_code, {})
    present_count = int(_f(row.get('present_count', 0)))
    full_days = _f(row.get('leave_count', 0))
    half_count = _f(row.get('half_day_count', 0))
    leaves_taken = full_days + (half_count * 0.5)
    return present_count, leaves_taken

def _is_intern_emp_code(emp_code):
    return 'INT' in str(emp_code or '').strip().upper()

def _get_previous_leave_components(cur, emp_code, prev_ym, l_doj, prev_y, prev_m):
    cur.execute("""
        SELECT closing_pl, closing_cl, closing_balance
        FROM leave_summary
        WHERE emp_code=%s AND month_year=%s
    """, (emp_code, prev_ym))
    prev_row = cur.fetchone()
    if prev_row:
        closing_pl = max(0.0, _f(prev_row.get('closing_pl')))
        closing_cl = max(0.0, _f(prev_row.get('closing_cl')))
        split_total = closing_pl + closing_cl
        total_closing = max(0.0, _f(prev_row.get('closing_balance')))
        if split_total <= 0 and total_closing > 0:
            return total_closing, 0.0
        return closing_pl, closing_cl

    fallback_total = 0.0
    l_doj = _coerce_to_date(l_doj)
    if l_doj and date(l_doj.year, l_doj.month, 1) <= date(prev_y, prev_m, 1):
        l_doj_month = l_doj.month
        fallback_total = max(
            0.0,
            _calculate_opening_balance_recursively(cur, emp_code, l_doj, l_doj_month, prev_y, prev_m)
        )
    return fallback_total, 0.0

def _get_existing_leave_components(existing_row, computed_accrued_pl, computed_accrued_cl):
    opening_pl = max(0.0, _f(existing_row.get('opening_pl')))
    opening_cl = max(0.0, _f(existing_row.get('opening_cl')))
    if (opening_pl + opening_cl) <= 0:
        opening_pl = max(0.0, _f(existing_row.get('opening_balance')))
        opening_cl = 0.0

    accrued_pl = max(0.0, _f(existing_row.get('accrued_pl')))
    accrued_cl = max(0.0, _f(existing_row.get('accrued_cl')))
    if (accrued_pl + accrued_cl) <= 0:
        accrued_pl = computed_accrued_pl
        accrued_cl = computed_accrued_cl

    return opening_pl, opening_cl, accrued_pl, accrued_cl

def _parse_manual_fields(raw_value):
    if not raw_value:
        return set()
    try:
        parsed = json.loads(raw_value)
    except Exception:
        return set()
    if isinstance(parsed, list):
        return {str(item).strip() for item in parsed if str(item).strip()}
    return set()

def _calculate_leave_closing(opening_pl, opening_cl, accrued_pl, accrued_cl, leaves_taken):
    closing_pl = max(0.0, opening_pl + accrued_pl)
    closing_cl = max(0.0, opening_cl + accrued_cl)

    remaining_after_cl = closing_cl - leaves_taken
    if remaining_after_cl >= 0:
        closing_cl = remaining_after_cl
        lwp = 0.0
        return closing_pl, closing_cl, lwp

    closing_cl = 0.0
    remaining_after_pl = closing_pl + remaining_after_cl
    if remaining_after_pl >= 0:
        closing_pl = remaining_after_pl
        lwp = 0.0
        return closing_pl, closing_cl, lwp

    return 0.0, 0.0, abs(remaining_after_pl)

def _upsert_leave_summary_row(
    cur,
    emp_code,
    emp_name,
    month_year,
    leaves_taken,
    opening_pl,
    opening_cl,
    accrued_pl,
    accrued_cl,
    closing_pl,
    closing_cl,
    lwp,
    manual_override=0,
    manual_fields=''
):
    opening_balance = opening_pl + opening_cl
    leaves_accrued = accrued_pl + accrued_cl
    closing_balance = closing_pl + closing_cl

    cur.execute("""
        INSERT INTO leave_summary
        (
            emp_code, emp_name, month_year, leaves_taken, opening_balance, leaves_accrued,
            closing_balance, lwp, opening_pl, opening_cl, accrued_pl, accrued_cl, closing_pl, closing_cl, manual_override, manual_fields
        )
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
        ON DUPLICATE KEY UPDATE
            emp_name = VALUES(emp_name),
            leaves_taken = VALUES(leaves_taken),
            opening_balance = VALUES(opening_balance),
            leaves_accrued = VALUES(leaves_accrued),
            closing_balance = VALUES(closing_balance),
            lwp = VALUES(lwp),
            opening_pl = VALUES(opening_pl),
            opening_cl = VALUES(opening_cl),
            accrued_pl = VALUES(accrued_pl),
            accrued_cl = VALUES(accrued_cl),
            closing_pl = VALUES(closing_pl),
            closing_cl = VALUES(closing_cl),
            manual_override = VALUES(manual_override),
            manual_fields = VALUES(manual_fields),
            last_updated = CURRENT_TIMESTAMP
    """, (
        emp_code, emp_name, month_year, leaves_taken, opening_balance, leaves_accrued,
        closing_balance, lwp, opening_pl, opening_cl, accrued_pl, accrued_cl, closing_pl, closing_cl, manual_override, manual_fields
    ))

def _sync_leave_summary_row(cur, emp_code, emp_name, year_int, month_num, l_doj=None, preserve_existing_components=False, respect_manual_fields=True):
    # Normalize l_doj to a real date up front. Production stores it in a DATE column
    # (returns a date), but a stringified value from any other path would otherwise
    # crash the downstream `l_doj.year` access with an AttributeError -> 500.
    l_doj = _coerce_to_date(l_doj)
    month_year = f"{year_int:04d}-{month_num:02d}"
    this_first = date(year_int, month_num, 1)
    prev_last = this_first - timedelta(days=1)
    prev_y, prev_m = prev_last.year, prev_last.month
    prev_ym = f"{prev_y:04d}-{prev_m:02d}"

    present_count, leaves_taken = _get_attendance_leave_metrics(cur, emp_code, month_num, year_int)
    eligible = (not l_doj) or (date(l_doj.year, l_doj.month, 1) <= this_first)
    is_intern = _is_intern_emp_code(emp_code)
    if (not is_intern) and _leave_policy_applies(year_int, month_num) and eligible and present_count >= 13:
        computed_accrued_pl = 1.0
        computed_accrued_cl = 0.5
    else:
        computed_accrued_pl = 0.0
        computed_accrued_cl = 0.0

    cur.execute("""
        SELECT *
        FROM leave_summary
        WHERE emp_code=%s AND month_year=%s
    """, (emp_code, month_year))
    existing_row = cur.fetchone()
    manual_override = int(_f(existing_row.get('manual_override', 0))) if existing_row else 0
    manual_fields = _parse_manual_fields(existing_row.get('manual_fields')) if (existing_row and respect_manual_fields) else set()

    auto_opening_pl, auto_opening_cl = _get_previous_leave_components(cur, emp_code, prev_ym, l_doj, prev_y, prev_m)
    if existing_row and respect_manual_fields and manual_override and not manual_fields:
        legacy_auto_map = {
            'leaves_taken': leaves_taken,
            'opening_pl': auto_opening_pl,
            'opening_cl': auto_opening_cl,
            'accrued_pl': computed_accrued_pl,
            'accrued_cl': computed_accrued_cl,
        }
        for field_name, auto_value in legacy_auto_map.items():
            if abs(_f(existing_row.get(field_name)) - _f(auto_value)) >= 0.01:
                manual_fields.add(field_name)

    opening_pl, opening_cl = auto_opening_pl, auto_opening_cl
    if existing_row and 'opening_pl' in manual_fields:
        opening_pl = max(0.0, _f(existing_row.get('opening_pl')))
    if existing_row and 'opening_cl' in manual_fields:
        opening_cl = max(0.0, _f(existing_row.get('opening_cl')))

    effective_leaves_taken = leaves_taken
    if existing_row and 'leaves_taken' in manual_fields:
        effective_leaves_taken = max(0.0, _f(existing_row.get('leaves_taken')))

    accrued_pl = computed_accrued_pl
    accrued_cl = computed_accrued_cl
    if existing_row and 'accrued_pl' in manual_fields:
        accrued_pl = max(0.0, _f(existing_row.get('accrued_pl')))
    if existing_row and 'accrued_cl' in manual_fields:
        accrued_cl = max(0.0, _f(existing_row.get('accrued_cl')))
    if is_intern:
        accrued_pl = 0.0
        accrued_cl = 0.0
        manual_fields.discard('accrued_pl')
        manual_fields.discard('accrued_cl')

    closing_pl, closing_cl, lwp = _calculate_leave_closing(
        opening_pl,
        opening_cl,
        accrued_pl,
        accrued_cl,
        effective_leaves_taken
    )

    if existing_row and 'closing_pl' in manual_fields:
        closing_pl = max(0.0, _f(existing_row.get('closing_pl')))
    if existing_row and 'closing_cl' in manual_fields:
        closing_cl = max(0.0, _f(existing_row.get('closing_cl')))
    if existing_row and 'lwp' in manual_fields:
        lwp = max(0.0, _f(existing_row.get('lwp')))

    _upsert_leave_summary_row(
        cur,
        emp_code,
        emp_name,
        month_year,
        effective_leaves_taken,
        opening_pl,
        opening_cl,
        accrued_pl,
        accrued_cl,
        closing_pl,
        closing_cl,
        lwp,
        manual_override=1 if manual_fields else 0,
        manual_fields=json.dumps(sorted(manual_fields))
    )

    return {
        'emp_code': emp_code,
        'emp_name': emp_name,
        'month_year': month_year,
        'present_count': present_count,
        'leaves_taken': effective_leaves_taken,
        'opening_balance': opening_pl + opening_cl,
        'leaves_accrued': accrued_pl + accrued_cl,
        'closing_balance': closing_pl + closing_cl,
        'lwp': lwp,
        'opening_pl': opening_pl,
        'opening_cl': opening_cl,
        'accrued_pl': accrued_pl,
        'accrued_cl': accrued_cl,
        'closing_pl': closing_pl,
        'closing_cl': closing_cl
    }

def iter_months(y0: int, m0: int, y1: int, m1: int):
    y, m = y0, m0
    while (y < y1) or (y == y1 and m <= m1):
        yield y, m
        m += 1
        if m > 12:
            m = 1
            y += 1

# ---------- Admin: Leave Balance (ensures data exists, shows table) ----------
def _calculate_opening_balance_recursively(cur, emp_code, l_doj, l_doj_month, target_y, target_m):
    """Computes opening balance by iterating from DOJ up to target year/month."""
    running = 0.0
    l_doj = _coerce_to_date(l_doj)
    if not l_doj:
        return running
    is_intern = _is_intern_emp_code(emp_code)
    for y, m in iter_months(l_doj.year, l_doj.month, target_y, target_m):
        monthly_acc = 0.0 if is_intern else float(accrual_for_month(m, l_doj_month))
        y_iter, m_iter = int(y), int(m)
        cur.execute("""
            SELECT
                COALESCE(SUM(CASE WHEN UPPER(Status) IN ('L','LEAVE') THEN 1 ELSE 0 END),0) AS full_days,
                COALESCE(SUM(CASE WHEN UPPER(Status) IN ('HD','HALF_DAY') THEN 1 ELSE 0 END),0) AS half_count
            FROM attendance
            WHERE emp_code=%s AND MONTH(Date)=%s AND YEAR(Date)=%s
        """, (emp_code, m_iter, y_iter))
        _r = cur.fetchone() or {}
        full_days = int(_f(_r.get('full_days', 0)))
        half_count = int(_f(_r.get('half_count', 0)))
        taken_m = full_days + (half_count * 0.5)
        running += (monthly_acc - taken_m)
        if running < 0:
            running = 0.0
    return running

@app.route('/leave/balance', methods=['GET'])
def leave_balance():
    if 'emp_code' not in session:
        return redirect(url_for('home'))

    _ensure_leave_summary_schema()

    role = session.get('role', '').strip().lower()
    # respect optional ?status=Active|Inactive|all (default Active for admin/manager)
    status_param = (request.args.get('status') or '').strip()
    if not status_param:
        status_param = 'Active'

    # Redirect plain users to their personal leave page; only admin/manager may proceed
    if role == 'user':
        return redirect(url_for('uleave'))
    if role not in ('admin', 'manager'):
        return redirect(url_for('home'))

    # Resolve period
    today = datetime.now()
    year_arg  = request.args.get('year', str(today.year))
    month_arg = request.args.get('month', today.strftime('%B'))
    year_int  = int(year_arg) if str(year_arg).isdigit() else today.year
    month_num = month_num_from_label(month_arg, today.month)
    month_num = max(1, min(12, month_num))
    month_year = f"{year_int:04d}-{month_num:02d}"

    this_first = date(year_int, month_num, 1)
    prev_last  = this_first - timedelta(days=1)
    prev_y, prev_m = prev_last.year, prev_last.month
    prev_ym = f"{prev_y:04d}-{prev_m:02d}"

    conn = mysql.connector.connect(**DB_CONFIG)
    cur  = conn.cursor(dictionary=True, buffered=True)

    # Employees + l_doj (from STATUS) - allow optional ?status=Active|Inactive|all
    status_param = (request.args.get('status') or '').strip() or 'Active'
    excl_join, excl_where = employee_roster_filter('e.emp_code')
    if status_param.lower() == 'all':
        cur.execute(f"""
            SELECT e.emp_code, e.emp_name, s.l_doj
            FROM emp_info e
            JOIN status s ON s.emp_code = e.emp_code
            {excl_join}
            WHERE s.is_deleted = 0
              AND {excl_where}
            ORDER BY e.emp_code
        """)
    else:
        cur.execute(f"""
            SELECT e.emp_code, e.emp_name, s.l_doj
            FROM emp_info e
            JOIN status s ON s.emp_code = e.emp_code
            {excl_join}
            WHERE s.status = %s AND s.is_deleted = 0
              AND {excl_where}
            ORDER BY e.emp_code
        """, (status_param,))
    employees = cur.fetchall() or []

    for emp in employees:
        emp_code = emp['emp_code']
        emp_name = emp['emp_name']
        l_doj = emp.get('l_doj')
        _sync_leave_summary_row(
            cur,
            emp_code,
            emp_name,
            year_int,
            month_num,
            l_doj=l_doj,
            preserve_existing_components=False
        )

    conn.commit()

    # Fetch rows to display with new PL/CL columns
    disp_join, disp_where = employee_roster_filter('ls.emp_code')
    if status_param.lower() == 'all':
        cur.execute(f"""
            SELECT ls.id, ls.emp_code, ls.emp_name, ls.month_year,
                   ls.leaves_taken, ls.opening_balance, ls.leaves_accrued, ls.closing_balance, ls.lwp,
                   ls.opening_pl, ls.opening_cl, ls.accrued_pl, ls.accrued_cl, ls.closing_pl, ls.closing_cl
            FROM leave_summary ls
            JOIN status s ON LOWER(TRIM(s.emp_code)) = LOWER(TRIM(ls.emp_code))
            {disp_join}
            WHERE ls.month_year=%s
              AND s.is_deleted = 0
              AND {disp_where}
            ORDER BY ls.emp_code
        """, (month_year,))
    else:
        cur.execute(f"""
            SELECT ls.id, ls.emp_code, ls.emp_name, ls.month_year,
                   ls.leaves_taken, ls.opening_balance, ls.leaves_accrued, ls.closing_balance, ls.lwp,
                   ls.opening_pl, ls.opening_cl, ls.accrued_pl, ls.accrued_cl, ls.closing_pl, ls.closing_cl
            FROM leave_summary ls
            JOIN status s ON LOWER(TRIM(s.emp_code)) = LOWER(TRIM(ls.emp_code))
            {disp_join}
            WHERE ls.month_year=%s
              AND s.status = %s
              AND s.is_deleted = 0
              AND {disp_where}
            ORDER BY ls.emp_code
        """, (month_year, status_param))
    rows = cur.fetchall() or []

    cur.close()
    conn.close()

    month_label = calendar.month_name[month_num]
    month_names = list(calendar.month_name)[1:]  # Jan..Dec

    return render_template(
        'Admin/leave_balance.html',
        rows=rows,
        year=year_int,
        years=_get_year_list(year_int),
        month_label=month_label,
        month_names=month_names
    )

@app.route('/manager/leave/balance', methods=['GET'])
def manager_leave_balance():
    if 'emp_code' not in session:
        return redirect(url_for('home'))

    _ensure_leave_summary_schema()

    role = session.get('role', '').strip().lower()
    if role != 'manager':
        if role in ('admin', 'super_admin'):
            return redirect(url_for('leave_balance'))
        elif role == 'user':
            return redirect(url_for('uleave'))
        return redirect(url_for('home'))

    manager_code = session['emp_code']

    # Resolve period
    today = datetime.now()
    year_arg  = request.args.get('year', str(today.year))
    month_arg = request.args.get('month', today.strftime('%B'))
    year_int  = int(year_arg) if str(year_arg).isdigit() else today.year
    month_num = month_num_from_label(month_arg, today.month)
    month_num = max(1, min(12, month_num))
    month_year = f"{year_int:04d}-{month_num:02d}"

    this_first = date(year_int, month_num, 1)
    prev_last  = this_first - timedelta(days=1)
    prev_y, prev_m = prev_last.year, prev_last.month
    prev_ym = f"{prev_y:04d}-{prev_m:02d}"

    conn = mysql.connector.connect(**DB_CONFIG)
    cur  = conn.cursor(dictionary=True, buffered=True)

    # Employees reporting to this manager + l_doj (from STATUS)
    status_param = (request.args.get('status') or '').strip() or 'Active'
    excl_join, excl_where = employee_roster_filter('e.emp_code')
    if status_param.lower() == 'all':
        cur.execute(f"""
            SELECT e.emp_code, e.emp_name, s.l_doj
            FROM emp_info e
            JOIN status s ON s.emp_code = e.emp_code
            {excl_join}
            WHERE e.manager_code = %s AND s.is_deleted = 0
              AND {excl_where}
            ORDER BY e.emp_code
        """, (manager_code,))
    else:
        cur.execute(f"""
            SELECT e.emp_code, e.emp_name, s.l_doj
            FROM emp_info e
            JOIN status s ON s.emp_code = e.emp_code
            {excl_join}
            WHERE e.manager_code = %s AND s.status = %s AND s.is_deleted = 0
              AND {excl_where}
            ORDER BY e.emp_code
        """, (manager_code, status_param))
    employees = cur.fetchall() or []

    for emp in employees:
        emp_code = emp['emp_code']
        emp_name = emp['emp_name']
        l_doj = emp.get('l_doj')
        _sync_leave_summary_row(cur, emp_code, emp_name, year_int, month_num, l_doj=l_doj, preserve_existing_components=False)

    conn.commit()

    # Fetch rows to display for this manager's team with new PL/CL columns
    disp_join, disp_where = employee_roster_filter('e.emp_code')
    if status_param.lower() == 'all':
        cur.execute(f"""
            SELECT ls.id, ls.emp_code, ls.emp_name, ls.month_year,
                   ls.leaves_taken, ls.opening_pl, ls.opening_cl, ls.accrued_pl, ls.accrued_cl,
                   ls.closing_pl, ls.closing_cl, ls.lwp
            FROM leave_summary ls
            JOIN emp_info e ON LOWER(TRIM(e.emp_code)) = LOWER(TRIM(ls.emp_code))
            JOIN status s ON LOWER(TRIM(s.emp_code)) = LOWER(TRIM(ls.emp_code))
            {disp_join}
            WHERE ls.month_year=%s
              AND e.manager_code = %s
              AND s.is_deleted = 0
              AND {disp_where}
            ORDER BY ls.emp_code
        """, (month_year, manager_code))
    else:
        cur.execute(f"""
            SELECT ls.id, ls.emp_code, ls.emp_name, ls.month_year,
                   ls.leaves_taken, ls.opening_pl, ls.opening_cl, ls.accrued_pl, ls.accrued_cl,
                   ls.closing_pl, ls.closing_cl, ls.lwp
            FROM leave_summary ls
            JOIN emp_info e ON LOWER(TRIM(e.emp_code)) = LOWER(TRIM(ls.emp_code))
            JOIN status s ON LOWER(TRIM(s.emp_code)) = LOWER(TRIM(ls.emp_code))
            {disp_join}
            WHERE ls.month_year=%s
              AND e.manager_code = %s
              AND s.status = %s
              AND s.is_deleted = 0
              AND {disp_where}
            ORDER BY ls.emp_code
        """, (month_year, manager_code, status_param))
    rows = cur.fetchall() or []

    cur.close()
    conn.close()

    month_label = calendar.month_name[month_num]
    month_names = list(calendar.month_name)[1:]

    return render_template(
        'Manager/leave_balance.html',
        balances=rows,
        month_year=f"{month_label} {year_int}",
        year=year_int,
        years=_get_year_list(year_int),
        month_label=month_label,
        month_names=month_names
    )

# ---------- Admin: Update one leave_summary row (edit all except code/name) ----------
@app.route('/leave/balance/save', methods=['POST'])
def leave_balance_save():
    if 'emp_code' not in session or session.get('role','').lower() != 'admin':
        return redirect(url_for('home'))

    _ensure_leave_summary_schema()

    ids            = request.form.getlist('id[]')
    leaves_taken   = request.form.getlist('leaves_taken[]')
    opening_pl_vals   = request.form.getlist('opening_pl[]')
    opening_cl_vals   = request.form.getlist('opening_cl[]')
    accrued_pl_vals   = request.form.getlist('accrued_pl[]')
    accrued_cl_vals   = request.form.getlist('accrued_cl[]')
    closing_pl_vals   = request.form.getlist('closing_pl[]')
    closing_cl_vals   = request.form.getlist('closing_cl[]')
    lwp_vals          = request.form.getlist('lwp[]')
    # For redirect
    ry = request.form.get('year')   or datetime.now().year
    rm = request.form.get('month')  or calendar.month_name[datetime.now().month]

    conn = mysql.connector.connect(**DB_CONFIG)
    cur  = conn.cursor(dictionary=True, buffered=True)

    for i in range(len(ids)):
        row_id        = ids[i]
        raw_lt        = leaves_taken[i] if i < len(leaves_taken) else ''
        raw_opening_pl = opening_pl_vals[i] if i < len(opening_pl_vals) else ''
        raw_opening_cl = opening_cl_vals[i] if i < len(opening_cl_vals) else ''
        raw_accrued_pl = accrued_pl_vals[i] if i < len(accrued_pl_vals) else ''
        raw_accrued_cl = accrued_cl_vals[i] if i < len(accrued_cl_vals) else ''
        raw_closing_pl = closing_pl_vals[i] if i < len(closing_pl_vals) else ''
        raw_closing_cl = closing_cl_vals[i] if i < len(closing_cl_vals) else ''
        raw_lwp        = lwp_vals[i] if i < len(lwp_vals) else ''

        cur.execute("""
            SELECT ls.*, s.l_doj
            FROM leave_summary ls
            LEFT JOIN status s ON s.emp_code = ls.emp_code
            WHERE ls.id = %s
        """, (row_id,))
        row_meta = cur.fetchone()
        if not row_meta:
            continue

        try:
            year_int, month_num = [int(part) for part in str(row_meta.get('month_year') or '').split('-', 1)]
        except Exception:
            year_int = int(ry) if str(ry).isdigit() else datetime.now().year
            month_num = month_num_from_label(rm, datetime.now().month)

        auto_values = _sync_leave_summary_row(
            cur,
            row_meta['emp_code'],
            row_meta['emp_name'],
            year_int,
            month_num,
            l_doj=row_meta.get('l_doj'),
            preserve_existing_components=False,
            respect_manual_fields=False
        )

        manual_fields = set()

        def _same(a, b):
            return abs(_f(a) - _f(b)) < 0.01

        def _resolve_base_value(raw_value, auto_key):
            if str(raw_value).strip() == '':
                return auto_values[auto_key]
            entered_value = _f(raw_value)
            if not _same(entered_value, auto_values[auto_key]):
                manual_fields.add(auto_key)
            return entered_value

        lt = _resolve_base_value(raw_lt, 'leaves_taken')
        opening_pl = _resolve_base_value(raw_opening_pl, 'opening_pl')
        opening_cl = _resolve_base_value(raw_opening_cl, 'opening_cl')
        accrued_pl = _resolve_base_value(raw_accrued_pl, 'accrued_pl')
        accrued_cl = _resolve_base_value(raw_accrued_cl, 'accrued_cl')
        if _is_intern_emp_code(row_meta.get('emp_code')):
            accrued_pl = 0.0
            accrued_cl = 0.0
            manual_fields.discard('accrued_pl')
            manual_fields.discard('accrued_cl')

        auto_closing_pl, auto_closing_cl, auto_lwp = _calculate_leave_closing(
            opening_pl,
            opening_cl,
            accrued_pl,
            accrued_cl,
            lt
        )

        def _resolve_closing_value(raw_value, field_name, auto_value):
            if str(raw_value).strip() == '':
                return auto_value
            entered_value = _f(raw_value)
            if not _same(entered_value, auto_value):
                manual_fields.add(field_name)
            return entered_value

        closing_pl = _resolve_closing_value(raw_closing_pl, 'closing_pl', auto_closing_pl)
        closing_cl = _resolve_closing_value(raw_closing_cl, 'closing_cl', auto_closing_cl)
        lwp = _resolve_closing_value(raw_lwp, 'lwp', auto_lwp)
        opening = opening_pl + opening_cl
        accrued = accrued_pl + accrued_cl
        closing = closing_pl + closing_cl
        manual_override = 1 if manual_fields else 0

        cur.execute("""
            UPDATE leave_summary
               SET leaves_taken=%s,
                   opening_balance=%s,
                   leaves_accrued=%s,
                   closing_balance=%s,
                   lwp=%s,
                   opening_pl=%s,
                   opening_cl=%s,
                   accrued_pl=%s,
                   accrued_cl=%s,
                   closing_pl=%s,
                   closing_cl=%s,
                   manual_override=%s,
                   manual_fields=%s
             WHERE id=%s
        """, (
            lt, opening, accrued, closing, lwp,
            opening_pl, opening_cl, accrued_pl, accrued_cl,
            closing_pl, closing_cl,
            manual_override, json.dumps(sorted(manual_fields)),
            row_id
        ))

    conn.commit()
    cur.close()
    conn.close()

    flash("Saved changes.", "success")
    return redirect(url_for('leave_balance', year=ry, month=rm))

@app.route('/leave/balance/delete', methods=['POST'])
def leave_balance_delete():
    if 'emp_code' not in session or session.get('role', '').lower() != 'admin':
        return redirect(url_for('home'))

    _ensure_leave_summary_schema()

    selected_ids = [sid for sid in request.form.getlist('selected[]') if str(sid).strip()]
    ry = request.form.get('year') or datetime.now().year
    rm = request.form.get('month') or calendar.month_name[datetime.now().month]

    if not selected_ids:
        flash("Please select at least one balance row to delete.", "error")
        return redirect(url_for('leave_balance', year=ry, month=rm))

    conn = mysql.connector.connect(**DB_CONFIG)
    cur = conn.cursor()
    try:
        format_strings = ','.join(['%s'] * len(selected_ids))
        cur.execute(f"DELETE FROM leave_summary WHERE id IN ({format_strings})", tuple(selected_ids))
        conn.commit()
        flash(f"Deleted {cur.rowcount} check balance record(s).", "success")
    except Exception as e:
        conn.rollback()
        flash(f"Failed to delete selected balance rows: {e}", "error")
    finally:
        cur.close()
        conn.close()

    return redirect(url_for('leave_balance', year=ry, month=rm))

@app.route('/manager/leave/balance/delete', methods=['POST'])
def manager_leave_balance_delete():
    if 'emp_code' not in session or session.get('role', '').lower() != 'manager':
        return redirect(url_for('home'))

    _ensure_leave_summary_schema()

    manager_code = session.get('manager_code') or session.get('emp_code')
    selected_ids = [sid for sid in request.form.getlist('selected[]') if str(sid).strip()]
    ry = request.form.get('year') or datetime.now().year
    rm = request.form.get('month') or calendar.month_name[datetime.now().month]

    if not selected_ids:
        flash("Please select at least one balance row to delete.", "error")
        return redirect(url_for('manager_leave_balance', year=ry, month=rm))

    conn = mysql.connector.connect(**DB_CONFIG)
    cur = conn.cursor()
    try:
        format_strings = ','.join(['%s'] * len(selected_ids))
        cur.execute(f"""
            DELETE ls
            FROM leave_summary ls
            JOIN emp_info e ON LOWER(TRIM(e.emp_code)) = LOWER(TRIM(ls.emp_code))
            WHERE ls.id IN ({format_strings})
              AND e.manager_code = %s
        """, tuple(selected_ids + [manager_code]))
        conn.commit()
        flash(f"Deleted {cur.rowcount} team balance record(s).", "success")
    except Exception as e:
        conn.rollback()
        flash(f"Failed to delete selected balance rows: {e}", "error")
    finally:
        cur.close()
        conn.close()

    return redirect(url_for('manager_leave_balance', year=ry, month=rm))

# ---------- Export Check Balance (Admin) ----------
@app.route('/api/leave-balance/export/admin', methods=['GET'])
def export_check_balance_admin():
    """Export check balance for all employees to Excel (Admin only)"""
    if 'emp_code' not in session or session.get('role','').lower() != 'admin':
        return jsonify({"error": "Unauthorized"}), 403
    
    try:
        # Get parameters
        year_arg = request.args.get('year', str(datetime.now().year))
        month_arg = request.args.get('month', datetime.now().strftime('%B'))
        year_int = int(year_arg) if str(year_arg).isdigit() else datetime.now().year
        month_num = month_num_from_label(month_arg, datetime.now().month)
        month_num = max(1, min(12, month_num))
        month_year = f"{year_int:04d}-{month_num:02d}"
        
        # Query data with new PL/CL columns
        conn = mysql.connector.connect(**DB_CONFIG)
        cur = conn.cursor(dictionary=True, buffered=True)
        
        cur.execute("""
            SELECT 
                ls.emp_code, ls.emp_name, ls.month_year,
                ls.leaves_taken, ls.opening_pl, ls.opening_cl, ls.accrued_pl, ls.accrued_cl,
                ls.closing_pl, ls.closing_cl, ls.lwp
            FROM leave_summary ls
            JOIN status s ON LOWER(TRIM(s.emp_code)) = LOWER(TRIM(ls.emp_code))
            WHERE ls.month_year=%s
              AND s.status=%s
              AND s.is_deleted=0
            ORDER BY ls.emp_code
        """, (month_year, 'Active'))
        rows = cur.fetchall() or []
        
        cur.close()
        conn.close()
        
        # Convert to DataFrame
        df = pd.DataFrame(rows)
        
        if len(df) > 0:
            # Format numeric columns to 1 decimal
            for col in ['leaves_taken', 'opening_pl', 'opening_cl', 'accrued_pl', 'accrued_cl', 'closing_pl', 'closing_cl', 'lwp']:
                df[col] = df[col].apply(lambda x: float(x) if x is not None else 0)
            
            # Rename columns for export
            df = df.rename(columns={
                'emp_code': 'Employee Code',
                'emp_name': 'Employee Name',
                'leaves_taken': 'Leave Taken',
                'opening_pl': 'Opening PL',
                'opening_cl': 'Opening CL',
                'accrued_pl': 'Accrued PL',
                'accrued_cl': 'Accrued CL',
                'closing_pl': 'Closing PL',
                'closing_cl': 'Closing CL',
                'lwp': 'LWP'
            })
            
            # Select only export columns in required order
            df = df[['Employee Code', 'Employee Name', 'Leave Taken', 'Opening PL', 'Opening CL', 
                     'Accrued PL', 'Accrued CL', 'Closing PL', 'Closing CL', 'LWP']]
        else:
            # Empty dataframe with headers
            df = pd.DataFrame(columns=['Employee Code', 'Employee Name', 'Leave Taken', 'Opening PL', 'Opening CL',
                                      'Accrued PL', 'Accrued CL', 'Closing PL', 'Closing CL', 'LWP'])
        
        # Generate filename
        timestamp = datetime.now().strftime('%Y%m%d_%H%M')
        filename = f'check_balance_admin_{timestamp}.xlsx'
        
        # Create Excel file in memory
        output = io.BytesIO()
        with pd.ExcelWriter(output, engine='openpyxl') as writer:
            df.to_excel(writer, sheet_name='Check Balance', index=False)
            
            # Format the workbook
            workbook = writer.book
            worksheet = writer.sheets['Check Balance']
            
            # Set column widths for all 10 columns
            column_widths = [15, 25, 14, 12, 12, 12, 12, 12, 12, 10]
            for i, width in enumerate(column_widths, 1):
                worksheet.column_dimensions[chr(64 + i)].width = width
            
            # Format numeric columns
            from openpyxl.styles import numbers
            for row in worksheet.iter_rows(min_row=2, max_row=len(df) + 1):
                for idx, cell in enumerate(row):
                    if idx in [2, 3, 4, 5, 6, 7, 8, 9]:  # All numeric columns except Employee Code and Name
                        cell.number_format = '0.0'
        
        output.seek(0)
        
        return send_file(
            output,
            mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
            as_attachment=True,
            download_name=filename
        )
    
    except Exception as e:
        print(f"Export failed: {str(e)}")
        traceback.print_exc()
        return jsonify({"error": f"Export failed: {str(e)}"}), 500

# ---------- Export Check Balance (Manager) ----------
@app.route('/api/leave-balance/export/manager', methods=['GET'])
def export_check_balance_manager():
    """Export check balance for team employees to Excel (Manager only)"""
    if 'emp_code' not in session or session.get('role','').lower() != 'manager':
        return jsonify({"error": "Unauthorized"}), 403
    
    try:
        manager_code = session['emp_code']
        
        # Get parameters
        year_arg = request.args.get('year', str(datetime.now().year))
        month_arg = request.args.get('month', datetime.now().strftime('%B'))
        year_int = int(year_arg) if str(year_arg).isdigit() else datetime.now().year
        month_num = month_num_from_label(month_arg, datetime.now().month)
        month_num = max(1, min(12, month_num))
        month_year = f"{year_int:04d}-{month_num:02d}"
        
        # Query data with new PL/CL columns (scoped to manager's team)
        conn = mysql.connector.connect(**DB_CONFIG)
        cur = conn.cursor(dictionary=True, buffered=True)
        
        cur.execute("""
            SELECT 
                ls.emp_code, ls.emp_name, ls.month_year,
                ls.leaves_taken, ls.opening_pl, ls.opening_cl, ls.accrued_pl, ls.accrued_cl,
                ls.closing_pl, ls.closing_cl, ls.lwp
            FROM leave_summary ls
            JOIN emp_info e ON LOWER(TRIM(e.emp_code)) = LOWER(TRIM(ls.emp_code))
            JOIN status s ON LOWER(TRIM(s.emp_code)) = LOWER(TRIM(ls.emp_code))
            WHERE ls.month_year=%s
              AND e.manager_code=%s
              AND s.status=%s
              AND s.is_deleted=0
            ORDER BY ls.emp_code
        """, (month_year, manager_code, 'Active'))
        rows = cur.fetchall() or []
        
        cur.close()
        conn.close()
        
        # Convert to DataFrame
        df = pd.DataFrame(rows)
        
        if len(df) > 0:
            # Format numeric columns to 1 decimal
            for col in ['leaves_taken', 'opening_pl', 'opening_cl', 'accrued_pl', 'accrued_cl', 'closing_pl', 'closing_cl', 'lwp']:
                df[col] = df[col].apply(lambda x: float(x) if x is not None else 0)
            
            # Rename columns for export
            df = df.rename(columns={
                'emp_code': 'Employee Code',
                'emp_name': 'Employee Name',
                'leaves_taken': 'Leave Taken',
                'opening_pl': 'Opening PL',
                'opening_cl': 'Opening CL',
                'accrued_pl': 'Accrued PL',
                'accrued_cl': 'Accrued CL',
                'closing_pl': 'Closing PL',
                'closing_cl': 'Closing CL',
                'lwp': 'LWP'
            })
            
            # Select only export columns in required order
            df = df[['Employee Code', 'Employee Name', 'Leave Taken', 'Opening PL', 'Opening CL', 
                     'Accrued PL', 'Accrued CL', 'Closing PL', 'Closing CL', 'LWP']]
        else:
            # Empty dataframe with headers
            df = pd.DataFrame(columns=['Employee Code', 'Employee Name', 'Leave Taken', 'Opening PL', 'Opening CL',
                                      'Accrued PL', 'Accrued CL', 'Closing PL', 'Closing CL', 'LWP'])
        
        # Generate filename
        timestamp = datetime.now().strftime('%Y%m%d_%H%M')
        filename = f'check_balance_manager_{manager_code}_{timestamp}.xlsx'
        
        # Create Excel file in memory
        output = io.BytesIO()
        with pd.ExcelWriter(output, engine='openpyxl') as writer:
            df.to_excel(writer, sheet_name='Check Balance', index=False)
            
            # Format the workbook
            workbook = writer.book
            worksheet = writer.sheets['Check Balance']
            
            # Set column widths for all 10 columns
            column_widths = [15, 25, 14, 12, 12, 12, 12, 12, 12, 10]
            for i, width in enumerate(column_widths, 1):
                worksheet.column_dimensions[chr(64 + i)].width = width
            
            # Format numeric columns
            from openpyxl.styles import numbers
            for row in worksheet.iter_rows(min_row=2, max_row=len(df) + 1):
                for idx, cell in enumerate(row):
                    if idx in [2, 3, 4, 5, 6, 7, 8, 9]:  # All numeric columns except Employee Code and Name
                        cell.number_format = '0.0'
        
        output.seek(0)
        
        return send_file(
            output,
            mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
            as_attachment=True,
            download_name=filename
        )
    
    except Exception as e:
        print(f"Export failed: {str(e)}")
        traceback.print_exc()
        return jsonify({"error": f"Export failed: {str(e)}"}), 500

# ---------- DOJ: List + Bulk Update (Admin) ----------

def _admin_required():
    if not session.get('role') == 'admin':
        return False
    return True

@app.route('/admin/doj/data', methods=['GET'])
def admin_doj_data():
    if not _admin_required():
        return jsonify({"error": "Unauthorized"}), 403

    comp_sql, comp_params = super_admin_company_filter('e.company')
    excl_join, excl_where = employee_roster_filter('e.emp_code')
    with get_db_connection() as conn:
        cur = conn.cursor(dictionary=True, buffered=True)
        cur.execute("""
            SELECT
              e.emp_code,
              e.emp_name,
              DATE_FORMAT(e.doj, '%Y-%m-%d')             AS doj,
              DATE_FORMAT(d.c_doj, '%Y-%m-%d')           AS c_doj,
              DATE_FORMAT(d.ins_start, '%Y-%m-%d')       AS ins_start,
              DATE_FORMAT(d.algo_start, '%Y-%m-%d')      AS algo_start,
              d.current_algo_allocation,
              DATE_FORMAT(d.last_algo_paid_date, '%Y-%m-%d') AS last_algo_paid_date
            FROM emp_info e
            JOIN status s ON e.emp_code = s.emp_code
            LEFT JOIN doj d ON e.emp_code = d.emp_code""" + excl_join + """
            WHERE s.status = 'Active' AND s.is_deleted = 0""" + comp_sql + """
              AND """ + excl_where + """
            ORDER BY e.emp_code
        """, comp_params)
        rows = cur.fetchall()

    apply_doj_derived_fields(rows)
    return jsonify({"rows": rows})


# Allowed columns to update (emp_code, emp_name are read-only)
DOJ_UPDATABLE_COLS = {
    "doj": "DATE",
    "c_doj": "DATE",
    "ins_start": "DATE",
    "algo_start": "DATE",
    "current_algo_allocation": "INT",
    "last_algo_paid_date": "DATE"
}

def _parse_value(col, val):
    """Cast incoming string to the right type (DATE/INT) or None for blanks."""
    if val in (None, "", "null", "None"):
        return None
    typ = DOJ_UPDATABLE_COLS.get(col)
    if typ == "INT":
        try:
            return int(val)
        except Exception:
            return None
    if typ == "DATE":
        # Accept ISO (YYYY-MM-DD)
        try:
            return datetime.strptime(val, "%Y-%m-%d").date()
        except Exception:
            return None
    return val

@app.route('/admin/doj/update', methods=['POST'])
def admin_doj_update():
    if not _admin_required():
        return jsonify({"error": "Unauthorized"}), 403

    data = request.json or {}
    rows = data.get('rows', [])
    updated_count = 0

    with get_db_connection() as conn:
        cur = conn.cursor()
        for r in rows:
            emp_code = r.get('emp_code')
            if not emp_code: continue

            # Filter out non-updatable or invalid columns
            updates = {k: v for k, v in r.items() if k in DOJ_UPDATABLE_COLS}
            if not updates: continue

            # When DOJ changes, auto-recompute the derived dates so the
            # incentive start (DOJ + 3 months) and algo start (DOJ + 6 months)
            # reflect automatically. Explicit overrides in the same payload win.
            if 'doj' in updates:
                doj_val = _parse_value('doj', updates['doj'])
                if doj_val:
                    c_doj, ins_start, algo_start = calculate_doj_related_dates(doj_val)
                    updates.setdefault('c_doj', c_doj.strftime('%Y-%m-%d'))
                    updates.setdefault('ins_start', ins_start.strftime('%Y-%m-%d'))
                    updates.setdefault('algo_start', algo_start.strftime('%Y-%m-%d'))
                    updates.setdefault('current_algo_allocation', calculate_algo_allocation(algo_start))

            # Get name from emp_info to ensure it's synced if missing in DOJ
            cur.execute("SELECT emp_name FROM emp_info WHERE emp_code = %s", (emp_code,))
            emp_res = cur.fetchone()
            emp_name = emp_res[0] if emp_res else "Unknown"

            cols = ["emp_code", "emp_name"] + list(updates.keys())
            placeholders = ["%s"] * len(cols)
            vals = [emp_code, emp_name] + [_parse_value(k, updates[k]) for k in updates.keys()]
            
            # Use ON DUPLICATE KEY UPDATE to handle newly synced directory employees
            update_stmt = ", ".join([f"{k}=VALUES({k})" for k in updates.keys()])
            sql = f"INSERT INTO doj ({', '.join(cols)}) VALUES ({', '.join(placeholders)}) ON DUPLICATE KEY UPDATE {update_stmt}"

            cur.execute(sql, vals)
            updated_count += cur.rowcount
            
            # Also update doj in emp_info if 'doj' was provided
            if 'doj' in updates:
                cur.execute("UPDATE emp_info SET doj = %s WHERE emp_code = %s", (_parse_value('doj', updates['doj']), emp_code))

        conn.commit()

    return jsonify({"status": "ok", "updated": updated_count})

@app.route('/admin/doj/recompute', methods=['POST'])
def admin_doj_recompute():
    """Backfill derived DOJ fields for existing records.

    Recomputes, from the canonical emp_info.doj and based on the considered
    joining month, for every employee that has a DOJ:
      - c_doj (considered joining month, 1st day)
      - ins_start (c_doj + 3 months)
      - algo_start (c_doj + 6 months)
      - current_algo_allocation (₹2L doubling every 6 months, capped at ₹32L)
    Creates a doj row when missing. The last-paid field is untouched.
    """
    if not _admin_required():
        return jsonify({"error": "Unauthorized"}), 403

    today = datetime.now().date()
    updated = 0
    with get_db_connection() as conn:
        cur = conn.cursor(dictionary=True, buffered=True)
        cur.execute("SELECT emp_code, emp_name, doj FROM emp_info WHERE doj IS NOT NULL")
        employees = cur.fetchall()

        wcur = conn.cursor()
        for emp in employees:
            doj = emp.get('doj')
            if not doj:
                continue
            c_doj, ins_start, algo_start = calculate_doj_related_dates(doj)
            allocation = calculate_algo_allocation(algo_start, today)
            wcur.execute("""
                INSERT INTO doj (emp_code, emp_name, doj, c_doj, ins_start, algo_start, current_algo_allocation)
                VALUES (%s, %s, %s, %s, %s, %s, %s)
                ON DUPLICATE KEY UPDATE
                    doj=VALUES(doj), c_doj=VALUES(c_doj),
                    ins_start=VALUES(ins_start), algo_start=VALUES(algo_start),
                    current_algo_allocation=VALUES(current_algo_allocation)
            """, (emp['emp_code'], emp['emp_name'], doj, c_doj, ins_start, algo_start, allocation))
            updated += 1
        conn.commit()

    return jsonify({"status": "ok", "updated": updated})

@app.route('/admin/doj/delete', methods=['POST'])
def admin_doj_delete():
    if not _admin_required():
        return jsonify({"error": "Unauthorized"}), 403
    
    data = request.json or {}
    emp_codes = data.get('emp_codes', [])
    if not emp_codes:
        return jsonify({"error": "No codes provided"}), 400
    
    with get_db_connection() as conn:
        cur = conn.cursor()
        format_strings = ','.join(['%s'] * len(emp_codes))
        cur.execute(f"DELETE FROM doj WHERE emp_code IN ({format_strings})", tuple(emp_codes))
        count = cur.rowcount
        conn.commit()
        
    return jsonify({"status": "ok", "count": count})

@app.route('/manager/doj/data', methods=['GET'])
def manager_doj_data():
    if session.get('role') != 'manager':
        return jsonify({"error": "Unauthorized"}), 403

    manager_code = session.get('manager_code')
    if not manager_code:
        return jsonify({"error": "Manager code not found"}), 403

    excl_join, excl_where = employee_roster_filter('e.emp_code')
    try:
        with get_db_connection() as conn:
            cur = conn.cursor(dictionary=True, buffered=True)
            # Get DOJ data only for manager's subordinates
            cur.execute("""
                SELECT
                  d.emp_code,
                  d.emp_name,
                  DATE_FORMAT(COALESCE(e.doj, d.doj), '%Y-%m-%d') AS doj,
                  DATE_FORMAT(d.c_doj, '%Y-%m-%d')             AS c_doj,
                  DATE_FORMAT(d.ins_start, '%Y-%m-%d')         AS ins_start,
                  DATE_FORMAT(d.algo_start, '%Y-%m-%d')        AS algo_start,
                  d.current_algo_allocation,
                  DATE_FORMAT(d.last_algo_paid_date, '%Y-%m-%d') AS last_algo_paid_date
                FROM doj d
                JOIN emp_info e ON d.emp_code = e.emp_code
                JOIN status s ON e.emp_code = s.emp_code""" + excl_join + """
                WHERE e.manager_code = %s AND s.status = 'Active' AND s.is_deleted = 0
                  AND """ + excl_where + """
                ORDER BY d.emp_code
            """, (manager_code,))
            rows = cur.fetchall()
        apply_doj_derived_fields(rows)
        return jsonify({"rows": rows})
    except Exception as e:
        print("[MANAGER_DOJ_DATA_ERROR]", e)
        return jsonify({"error": str(e)}), 500

@app.route('/manager/doj/update', methods=['POST'])
def manager_doj_update():
    if session.get('role') != 'manager':
        return jsonify({"error": "Unauthorized"}), 403

    manager_code = session.get('manager_code')
    if not manager_code:
        return jsonify({"error": "Manager code not found"}), 403

    try:
        payload = request.get_json()
        if not payload or "rows" not in payload:
            return jsonify({"error": "Invalid payload"}), 400

        updated = 0
        with get_db_connection() as conn:
            cur = conn.cursor()

            for row in payload["rows"]:
                emp_code = row.get("emp_code")
                if not emp_code:
                    continue

                # Verify this employee belongs to the manager
                cur.execute("SELECT 1 FROM emp_info WHERE emp_code = %s AND manager_code = %s", 
                          (emp_code, manager_code))
                if not cur.fetchone():
                    continue  # Skip employees not under this manager

                # When DOJ changes, auto-recompute derived dates so incentive
                # start (DOJ + 3 months) and algo start (DOJ + 6 months) reflect
                # automatically. Explicit overrides in the same payload win.
                row = dict(row)
                if 'doj' in row:
                    doj_val = _parse_value('doj', row.get('doj'))
                    if doj_val:
                        c_doj, ins_start, algo_start = calculate_doj_related_dates(doj_val)
                        row.setdefault('c_doj', c_doj.strftime('%Y-%m-%d'))
                        row.setdefault('ins_start', ins_start.strftime('%Y-%m-%d'))
                        row.setdefault('algo_start', algo_start.strftime('%Y-%m-%d'))
                        row.setdefault('current_algo_allocation', calculate_algo_allocation(algo_start))

                # Build SET clause only from allowed columns present in payload
                sets, params = [], []
                for col in DOJ_UPDATABLE_COLS.keys():
                    if col in row:
                        sets.append(f"{col} = %s")
                        params.append(_parse_value(col, row.get(col)))

                if sets:
                    params.append(emp_code)
                    cur.execute(f"UPDATE doj SET {', '.join(sets)} WHERE emp_code = %s", params)
                    updated += 1

            conn.commit()

        return jsonify({"status": "ok", "updated": updated})
    except Exception as e:
        print("[MANAGER_DOJ_UPDATE_ERROR]", e)
        return jsonify({"error": str(e)}), 500

@app.route('/admin/doj')
@app.route('/doj')
def doj_page():
    role = session.get('role')
    if role not in ['admin', 'super_admin', 'manager']:
        return redirect(url_for('home'))
    template = 'Admin/doj.html' if role in ('admin', 'super_admin') else 'Manager/doj.html'
    super_admin = _is_super_admin()
    companies = []
    selected_company = ''
    if super_admin:
        selected_company = get_selected_company()
        with mysql.connector.connect(**DB_CONFIG) as conn:
            cur = conn.cursor(dictionary=True, buffered=True)
            companies = get_company_list(cur)
    return render_template(template, is_super_admin=super_admin,
                           companies=companies, selected_company=selected_company)

# ===================== STATUS PAGE + APIs =====================

@app.route('/status')
def status_page():
    role = session.get('role')
    if role not in ['admin', 'super_admin', 'manager']:
        return redirect(url_for('home'))
    template = 'Admin/status.html' if role in ('admin', 'super_admin') else 'Manager/status.html'
    super_admin = _is_super_admin()
    companies = []
    selected_company = ''
    if super_admin:
        selected_company = get_selected_company()
        with mysql.connector.connect(**DB_CONFIG) as conn:
            cur = conn.cursor(dictionary=True, buffered=True)
            companies = get_company_list(cur)
    return render_template(template, is_super_admin=super_admin,
                           companies=companies, selected_company=selected_company)


@app.route('/admin/status/data', methods=['GET'])
def admin_status_data():
    # page fetches here; return clean JSON always
    if session.get('role') not in ('admin', 'super_admin'):
        return jsonify({"error": "Unauthorized"}), 403

    try:
        comp_sql, comp_params = super_admin_company_filter('e.company')
        comp_join = " LEFT JOIN emp_info e ON st.emp_code = e.emp_code" if comp_sql else ""
        excl_join, excl_where = employee_roster_filter('st.emp_code')
        with mysql.connector.connect(**DB_CONFIG) as conn:
            cur = conn.cursor(dictionary=True, buffered=True)
            # Return all columns, but dates normalized to YYYY-MM-DD
            cur.execute("""
                SELECT
                    st.emp_code AS emp_code,
                    st.emp_name AS emp_name,
                    DATE_FORMAT(st.doj,   '%Y-%m-%d') AS doj,
                    DATE_FORMAT(st.c_doj, '%Y-%m-%d') AS c_doj,
                    DATE_FORMAT(st.l_doj, '%Y-%m-%d') AS l_doj,
                    st.status AS status
                FROM status st""" + comp_join + excl_join + """
                WHERE st.is_deleted = 0""" + comp_sql + """
                  AND """ + excl_where + """
                ORDER BY st.emp_code
            """, comp_params)
            rows = cur.fetchall()
        return jsonify({"rows": rows})
    except Exception as e:
        # Surface the reason to the UI instead of hanging at "Loading..."
        print("[STATUS_DATA_ERROR]", e)
        return jsonify({"error": str(e)}), 500


# ---- Only these two fields are editable from the UI ----
STATUS_UPDATABLE_COLS = {
    "l_doj":  "DATE",
    "status": "ENUM",  # 'Active' | 'Inactive'
}

def _parse_status_value(col, val):
    """Coerce incoming JSON values to DB types consistently."""
    if val in (None, "", "null", "None"):
        return None

    kind = STATUS_UPDATABLE_COLS.get(col)
    if kind == "ENUM":
        return "Inactive" if str(val).strip() == "Inactive" else "Active"
    if kind == "DATE":
        # Accept 'YYYY-MM-DD'
        from datetime import datetime
        try:
            return datetime.strptime(val, "%Y-%m-%d").date()
        except Exception:
            return None
    return val


@app.route('/admin/status/update', methods=['POST'])
def admin_status_update():
    if session.get('role') != 'admin':
        return jsonify({"error": "Unauthorized"}), 403

    payload = request.get_json(silent=True) or {}
    rows = payload.get('rows')
    if not isinstance(rows, list):
        return jsonify({"error": "Invalid payload"}), 400

    updated = 0
    conn = mysql.connector.connect(**DB_CONFIG)
    cur = conn.cursor()
    try:
        for r in rows:
            code = (r.get('emp_code') or '').strip()
            if not code:
                continue

            sets, params = [], []
            # Only apply fields that are present and editable
            for col in STATUS_UPDATABLE_COLS:
                if col in r:
                    sets.append(f"{col}=%s")
                    params.append(_parse_status_value(col, r.get(col)))

            if not sets:
                continue

            params.append(code)
            cur.execute(
                f"UPDATE status SET {', '.join(sets)} WHERE emp_code=%s",
                tuple(params)
            )
            updated += cur.rowcount

        conn.commit()
    finally:
        cur.close()
        conn.close()

    return jsonify({"status": "ok", "updated": updated})

@app.route('/admin/status/delete', methods=['POST'])
def admin_status_delete():
    if session.get('role') != 'admin':
        return jsonify({"error": "Unauthorized"}), 403

    try:
        data = request.get_json()
        emp_codes = data.get('emp_codes', [])
        if not emp_codes:
            return jsonify({"error": "No users selected"}), 400

        with mysql.connector.connect(**DB_CONFIG) as conn:
            cur = conn.cursor()
            format_strings = ','.join(['%s'] * len(emp_codes))
            cur.execute(f"""
                UPDATE status 
                SET is_deleted = 1, deleted_at = NOW() 
                WHERE emp_code IN ({format_strings})
            """, tuple(emp_codes))
            conn.commit()
        return jsonify({"success": True, "message": f"Successfully deleted {cur.rowcount} user(s)."})
    except Exception as e:
        print("[ADMIN_STATUS_DELETE_ERROR]", e)
        return jsonify({"error": str(e)}), 500

@app.route('/manager/status/data', methods=['GET'])
def manager_status_data():
    if session.get('role') != 'manager':
        return jsonify({"error": "Unauthorized"}), 403

    manager_code = session.get('manager_code')
    if not manager_code:
        return jsonify({"error": "Manager code not found"}), 403

    excl_join, excl_where = employee_roster_filter('e.emp_code')
    try:
        with mysql.connector.connect(**DB_CONFIG) as conn:
            cur = conn.cursor(dictionary=True, buffered=True)
            # Return status data only for manager's subordinates
            cur.execute("""
                SELECT
                    s.emp_code,
                    s.emp_name,
                    DATE_FORMAT(s.doj,   '%Y-%m-%d') AS doj,
                    DATE_FORMAT(s.c_doj, '%Y-%m-%d') AS c_doj,
                    DATE_FORMAT(s.l_doj, '%Y-%m-%d') AS l_doj,
                    s.status
                FROM status s
                JOIN emp_info e ON s.emp_code = e.emp_code""" + excl_join + """
                WHERE e.manager_code = %s AND s.is_deleted = 0
                  AND """ + excl_where + """
                ORDER BY s.emp_code
            """, (manager_code,))
            rows = cur.fetchall()
        return jsonify({"rows": rows})
    except Exception as e:
        print("[MANAGER_STATUS_DATA_ERROR]", e)
        return jsonify({"error": str(e)}), 500

@app.route('/manager/status/update', methods=['POST'])
def manager_status_update():
    if session.get('role') != 'manager':
        return jsonify({"error": "Unauthorized"}), 403

    manager_code = session.get('manager_code')
    if not manager_code:
        return jsonify({"error": "Manager code not found"}), 403

    try:
        payload = request.get_json()
        if not payload or "rows" not in payload:
            return jsonify({"error": "Invalid payload"}), 400

        updated = 0
        with mysql.connector.connect(**DB_CONFIG) as conn:
            cur = conn.cursor()

            for row in payload["rows"]:
                emp_code = row.get("emp_code")
                if not emp_code:
                    continue

                # Verify this employee belongs to the manager
                cur.execute("SELECT 1 FROM emp_info WHERE emp_code = %s AND manager_code = %s", 
                          (emp_code, manager_code))
                if not cur.fetchone():
                    continue  # Skip employees not under this manager

                # Build SET clause only from allowed columns present in payload
                sets, params = [], []
                for col in STATUS_UPDATABLE_COLS.keys():
                    if col in row:
                        sets.append(f"{col} = %s")
                        params.append(_parse_status_value(col, row.get(col)))

                if sets:
                    params.append(emp_code)
                    cur.execute(f"UPDATE status SET {', '.join(sets)} WHERE emp_code = %s", params)
                    updated += 1

            conn.commit()
        return jsonify({"status": "ok", "updated": updated})
    except Exception as e:
        print("[MANAGER_STATUS_UPDATE_ERROR]", e)
        return jsonify({"error": str(e)}), 500

@app.route('/manager/status/delete', methods=['POST'])
def manager_status_delete():
    if session.get('role') != 'manager':
        return jsonify({"error": "Unauthorized"}), 403

    manager_code = session.get('manager_code')
    try:
        data = request.get_json()
        emp_codes = data.get('emp_codes', [])
        if not emp_codes:
            return jsonify({"error": "No users selected"}), 400

        with mysql.connector.connect(**DB_CONFIG) as conn:
            cur = conn.cursor()
            # Verify these employees belong to this manager
            format_strings = ','.join(['%s'] * len(emp_codes))
            cur.execute(f"""
                SELECT emp_code FROM emp_info 
                WHERE emp_code IN ({format_strings}) AND manager_code = %s
            """, tuple(emp_codes + [manager_code]))
            authorized_codes = [row[0] for row in cur.fetchall()]

            if not authorized_codes:
                return jsonify({"error": "You don't have permission to delete these users."}), 403

            auth_format_strings = ','.join(['%s'] * len(authorized_codes))
            cur.execute(f"""
                UPDATE status 
                SET is_deleted = 1, deleted_at = NOW() 
                WHERE emp_code IN ({auth_format_strings})
            """, tuple(authorized_codes))
            conn.commit()
        return jsonify({"success": True, "message": f"Successfully deleted {cur.rowcount} user(s)."})
    except Exception as e:
        print("[MANAGER_STATUS_DELETE_ERROR]", e)
        return jsonify({"error": str(e)}), 500

@app.route('/admin/status/backfill')
def status_backfill():
    """One-time helper to populate/refresh `status` from emp_info/doj tables."""
    if session.get('role') != 'admin':
        return "Unauthorized", 403

    conn = mysql.connector.connect(**DB_CONFIG)
    cur = conn.cursor()
    try:
        # NOTE: adjust the joined table/column names if your 'doj' table differs.
        cur.execute("""
            INSERT INTO status (emp_code, emp_name, doj, c_doj, l_doj, status)
            SELECT ei.emp_code, ei.emp_name, ei.doj, d.c_doj, d.c_doj, 'Active'
            FROM emp_info ei
            LEFT JOIN doj d USING (emp_code)
            ON DUPLICATE KEY UPDATE
              emp_name = VALUES(emp_name),
              doj      = VALUES(doj),
              c_doj    = VALUES(c_doj),
              l_doj    = VALUES(l_doj)
        """)
        conn.commit()
        return "Backfill done."
    finally:
        cur.close()
        conn.close()


# ==================== MANAGER VISIBILITY ENDPOINTS ====================
# These endpoints provide managers with the same visibility as admins for their subordinates

# -------------------- Manager Salary View --------------------
@app.route('/manager/salary', methods=['GET'])
def manager_salary():
    if 'emp_code' not in session or session.get('role') != 'manager':
        return redirect(url_for('home'))

    manager_code = session.get('manager_code')
    if not manager_code:
        flash("Manager code not found.", "error")
        return redirect(url_for('home'))

    year = request.args.get('year')
    month = request.args.get('month')
    salary_data = []

    if year and month:
        try:
            conn = mysql.connector.connect(**DB_CONFIG)
            cursor = conn.cursor(dictionary=True, buffered=True)
            
            # Get subordinates' emp_codes
            cursor.execute("SELECT emp_code FROM emp_info WHERE manager_code = %s", (manager_code,))
            sub_emp_codes = [row['emp_code'] for row in cursor.fetchall()]
            if not sub_emp_codes:
                sub_emp_codes = ['']
            
            # Get subordinates' salary data
            cursor.execute(f"""
                SELECT emp_code, emp_name, incentive, algo, base_salary, final_salary
                FROM salary
                WHERE year = %s AND month = %s AND emp_code IN ({','.join(['%s'] * len(sub_emp_codes))})
            """, [int(year), int(month)] + sub_emp_codes)
            salary_data = cursor.fetchall()
            
            cursor.close()
            conn.close()
        except mysql.connector.Error as err:
            flash(f"Database Error: {err}", "error")

    return render_template('Manager/salary.html', salary_data=salary_data, year=year, month=month)

# -------------------- Manager Salary Full View --------------------
@app.route('/manager/salary/view-full')
def manager_view_full_salary():
    if 'emp_code' not in session or session.get('role') != 'manager':
        return redirect(url_for('home'))

    manager_code = session.get('manager_code')
    if not manager_code:
        flash("Manager code not found.", "error")
        return redirect(url_for('home'))

    year = request.args.get('year')
    month = request.args.get('month')

    try:
        conn = mysql.connector.connect(**DB_CONFIG)
        cursor = conn.cursor(dictionary=True, buffered=True)
        
        # Get subordinates' emp_codes
        cursor.execute("SELECT emp_code FROM emp_info WHERE manager_code = %s", (manager_code,))
        sub_emp_codes = [row['emp_code'] for row in cursor.fetchall()]
        if not sub_emp_codes:
            sub_emp_codes = ['']
        
        cursor.execute(f"""
            SELECT emp_code, emp_name, incentive, ins_desc, algo, algo_desc, base_salary, final_salary
            FROM salary
            WHERE year = %s AND month = %s AND emp_code IN ({','.join(['%s'] * len(sub_emp_codes))})
        """, [int(year), int(month)] + sub_emp_codes)
        full_data = cursor.fetchall()
        
        cursor.close()
        conn.close()
    except mysql.connector.Error as err:
        flash(f"Database Error: {err}", "error")
        full_data = []

    return render_template('Manager/view_full_salary.html', full_data=full_data, year=year, month=month)

# -------------------- Manager Incentive View --------------------
@app.route('/manager/incentive', methods=['GET'])
def manager_incentive():
    if 'emp_code' not in session or session.get('role') != 'manager':
        return redirect(url_for('home'))

    manager_code = session.get('manager_code') or session.get('emp_code')
    if not manager_code:
        flash("Manager code not found.", "error")
        return redirect(url_for('home'))

    now = datetime.now()
    year = request.args.get('year') or str(now.year)
    month = request.args.get('month') or now.strftime('%B')
    month_label = month
    if month and str(month).isdigit():
        month_num = int(month)
        if 1 <= month_num <= 12:
            month_label = month_name[month_num]
    incentive_data = []

    if year and month_label:
        try:
            conn = mysql.connector.connect(**DB_CONFIG)
            cursor = conn.cursor(dictionary=True, buffered=True)
            incentive_data = _fetch_incentive_overview_rows(cursor, year, month_label, manager_code=manager_code)
            
            cursor.close()
            conn.close()
        except mysql.connector.Error as err:
            flash(f"Database Error: {err}", "error")

    return render_template(
        'Manager/incentive.html',
        incentive_data=incentive_data,
        year=year,
        month=month_label,
        current_year=datetime.now().year,
        years=_get_year_list()
    )

# -------------------- Manager Incentive Full View --------------------
@app.route('/manager/incentive/view-full')
def manager_view_full_incentive():
    if 'emp_code' not in session or session.get('role') != 'manager':
        return redirect(url_for('home'))

    manager_code = session.get('manager_code') or session.get('emp_code')
    if not manager_code:
        flash("Manager code not found.", "error")
        return redirect(url_for('home'))

    now = datetime.now()
    year = request.args.get('year') or str(now.year)
    month = request.args.get('month') or now.strftime('%B')
    month_label = month
    if month and str(month).isdigit():
        month_num = int(month)
        if 1 <= month_num <= 12:
            month_label = month_name[month_num]

    try:
        conn = mysql.connector.connect(**DB_CONFIG)
        cursor = conn.cursor(dictionary=True, buffered=True)

        status_param = (request.args.get('status') or '').strip() or 'Active'
        if status_param.lower() == 'all':
            cursor.execute("""
                SELECT e.emp_code
                FROM emp_info e
                LEFT JOIN status s
                    ON LOWER(TRIM(e.emp_code)) = LOWER(TRIM(s.emp_code))
                WHERE LOWER(TRIM(COALESCE(e.manager_code, ''))) = LOWER(TRIM(%s))
                  AND s.is_deleted = 0
                ORDER BY e.emp_code ASC
            """, (manager_code,))
        elif status_param.lower() == 'active':
            cursor.execute("""
                SELECT e.emp_code
                FROM emp_info e
                LEFT JOIN status s
                    ON LOWER(TRIM(e.emp_code)) = LOWER(TRIM(s.emp_code))
                WHERE LOWER(TRIM(COALESCE(e.manager_code, ''))) = LOWER(TRIM(%s))
                  AND (s.emp_code IS NULL OR (s.status = 'Active' AND s.is_deleted = 0))
                ORDER BY e.emp_code ASC
            """, (manager_code,))
        else:
            cursor.execute("""
                SELECT e.emp_code
                FROM emp_info e
                JOIN status s ON LOWER(TRIM(e.emp_code)) = LOWER(TRIM(s.emp_code))
                WHERE LOWER(TRIM(COALESCE(e.manager_code, ''))) = LOWER(TRIM(%s))
                  AND s.status = %s AND s.is_deleted = 0
                ORDER BY e.emp_code ASC
            """, (manager_code, status_param))
        team_emp_codes = [row.get('emp_code') for row in cursor.fetchall() if row.get('emp_code')]
        full_data = _fetch_incentive_detail_rows(cursor, year, month_label, emp_codes=team_emp_codes, status_filter=status_param) if team_emp_codes else []

        cursor.close()
        conn.close()
    except mysql.connector.Error as err:
        flash(f"Database Error: {err}", "error")
        full_data = []

    return render_template(
        'Manager/incentive_detailed_log.html',
        full_data=full_data,
        year=year,
        month=month_label,
        previous_incentive_month=_previous_incentive_period(year, month_label)[1],
        carry_forward_month=_next_incentive_period(year, month_label)[1],
    )


@app.route('/manager/incentive/export-detailed')
def export_incentive_detailed_manager():
    if 'emp_code' not in session or session.get('role') != 'manager':
        return redirect(url_for('home'))

    flash('Manager detailed incentive export is unavailable right now.', 'error')
    return redirect(url_for('manager_incentive'))


@app.route('/manager/incentive/remarks/update', methods=['POST'])
def manager_update_incentive_remarks():
    if 'emp_code' not in session or session.get('role') != 'manager':
        return jsonify({'success': False, 'message': 'Unauthorized'}), 403

    return jsonify({'success': False, 'message': 'Manager incentive editing is unavailable right now.'}), 403

# -------------------- Manager Algo View --------------------
@app.route('/manager/algo', methods=['GET'])
def manager_algo():
    if 'emp_code' not in session or session.get('role') != 'manager':
        return redirect(url_for('home'))

    manager_code = session.get('manager_code') or session.get('emp_code')
    if not manager_code:
        flash("Manager code not found.", "error")
        return redirect(url_for('home'))

    year = request.args.get('year')
    month = request.args.get('month')
    algo_data = []

    if year and month:
        try:
            conn = mysql.connector.connect(**DB_CONFIG)
            cursor = conn.cursor(dictionary=True, buffered=True)
            
            # Get subordinates' emp_codes
            cursor.execute("SELECT emp_code FROM emp_info WHERE manager_code = %s", (manager_code,))
            sub_emp_codes = [row['emp_code'] for row in cursor.fetchall()]
            if not sub_emp_codes:
                sub_emp_codes = ['']
            
            cursor.execute(f"""
                SELECT emp_code, emp_name, return_amt
                FROM algo
                WHERE year = %s AND month = %s AND emp_code IN ({','.join(['%s'] * len(sub_emp_codes))})
            """, [int(year), month] + sub_emp_codes)
            algo_data = cursor.fetchall()
            
            cursor.close()
            conn.close()
        except mysql.connector.Error as err:
            flash(f"Database Error: {err}", "error")

    return render_template(
        'Manager/algo.html',
        algo_data=algo_data,
        year=year,
        month=month,
        current_year=datetime.now().year,
        years=_get_year_list()
    )

# -------------------- Manager Algo Full View --------------------
@app.route('/manager/algo/view-full')
def manager_view_full_algo():
    if 'emp_code' not in session or session.get('role') != 'manager':
        return redirect(url_for('home'))

    manager_code = session.get('manager_code') or session.get('emp_code')
    if not manager_code:
        flash("Manager code not found.", "error")
        return redirect(url_for('home'))

    year = request.args.get('year')
    month = request.args.get('month')

    try:
        conn = mysql.connector.connect(**DB_CONFIG)
        cursor = conn.cursor(dictionary=True, buffered=True)
        
        # Get subordinates' emp_codes
        cursor.execute("SELECT emp_code FROM emp_info WHERE manager_code = %s", (manager_code,))
        sub_emp_codes = [row['emp_code'] for row in cursor.fetchall()]
        if not sub_emp_codes:
            sub_emp_codes = ['']
        
        cursor.execute(f"""
            SELECT * FROM algo
            WHERE year = %s AND month = %s AND emp_code IN ({','.join(['%s'] * len(sub_emp_codes))})
        """, [int(year), month] + sub_emp_codes)
        full_data = cursor.fetchall()
        
        cursor.close()
        conn.close()
    except mysql.connector.Error as err:
        flash(f"Database Error: {err}", "error")
        full_data = []

    return render_template('Manager/view_full_algo.html', full_data=full_data, year=year, month=month)

# -------------------- Manager Attendance View --------------------
@app.route('/manager/today_attendance/<status>')
def today_attendance_details(status):
    if 'emp_code' not in session or session.get('role') != 'manager':
        return redirect(url_for('home'))

    _ensure_attendance_schema()

    manager_code = session.get('manager_code') or session.get('emp_code')
    status_map = {'P': 'Present', 'HD': 'Half Day', 'L': 'Leave', 'WFH': 'Work From Home'}
    full_status_name = status_map.get(status.upper(), 'Unknown')

    try:
        conn = mysql.connector.connect(**DB_CONFIG)
        cursor = conn.cursor(dictionary=True)

        # Get sub-employees (Active only)
        cursor.execute("""
            SELECT e.emp_code 
            FROM emp_info e
            JOIN status s ON e.emp_code = s.emp_code
            WHERE e.manager_code = %s AND s.status = 'Active' AND s.is_deleted = 0
        """, (manager_code,))
        sub_emp_codes = [row['emp_code'] for row in cursor.fetchall()]

        attendance_list = []
        if sub_emp_codes:
            # Fetch details for today
            emp_placeholders = ','.join(['%s'] * len(sub_emp_codes))
            query = """
                SELECT a.emp_code, e.emp_name, a.Status, e.department
                FROM attendance a
                JOIN emp_info e ON a.emp_code = e.emp_code
                WHERE a.Date = CURDATE() AND {status_sql} = %s AND a.emp_code IN ({emp_placeholders})
            """.format(
                status_sql=_attendance_status_sql('a.Status'),
                emp_placeholders=emp_placeholders
            )
            
            cursor.execute(query, [_normalize_attendance_status(status)] + sub_emp_codes)
            attendance_list = cursor.fetchall()
            _normalize_attendance_records(attendance_list, 'Status')

        cursor.close()
        conn.close()

        return render_template('Manager/today_attendance_details.html', 
                               attendance_list=attendance_list, 
                               status_name=full_status_name,
                               status_code=status.upper())
    except Exception as e:
        print(f"[TODAY_ATTENDANCE_ERROR] {e}")
        flash("Error fetching attendance details.", "error")
        return redirect(url_for('dashboard'))

@app.route('/manager/attendance/view', methods=['GET'])
def manager_attendance_view():
    if 'emp_code' not in session or session.get('role') != 'manager':
        return redirect(url_for('home'))

    _ensure_attendance_schema()

    manager_code = session.get('manager_code') or session.get('emp_code')
    if not manager_code:
        flash("Manager code not found.", "error")
        return redirect(url_for('home'))

    year = request.args.get('year')
    month = request.args.get('month')
    emp_code_filter = request.args.get('emp_code')
    attendance_data = []

    try:
        conn = mysql.connector.connect(**DB_CONFIG)
        cursor = conn.cursor(dictionary=True, buffered=True)
        
        # Get subordinates' emp_codes
        cursor.execute("SELECT emp_code FROM emp_info WHERE manager_code = %s", (manager_code,))
        sub_emp_codes = [row['emp_code'] for row in cursor.fetchall()]
        if not sub_emp_codes:
            sub_emp_codes = ['']
        
        if year and month:
            month_num = int(month)
            if emp_code_filter and emp_code_filter in sub_emp_codes:
                cursor.execute("""
                    SELECT emp_code, emp_name, Date, Status, Month, Year
                    FROM attendance
                    WHERE emp_code = %s AND MONTH(Date) = %s AND YEAR(Date) = %s
                    ORDER BY Date ASC
                """, (emp_code_filter, month_num, int(year)))
            else:
                cursor.execute(f"""
                    SELECT emp_code, emp_name, Date, Status, Month, Year
                    FROM attendance
                    WHERE MONTH(Date) = %s AND YEAR(Date) = %s AND emp_code IN ({','.join(['%s'] * len(sub_emp_codes))})
                    ORDER BY emp_code, Date ASC
                """, [month_num, int(year)] + sub_emp_codes)
            
            attendance_data = cursor.fetchall()
            _normalize_attendance_records(attendance_data, 'Status')
        
        cursor.close()
        conn.close()
    except mysql.connector.Error as err:
        flash(f"Database Error: {err}", "error")

    return render_template('Manager/attendance_view.html', 
                         attendance_data=attendance_data, 
                         year=year, 
                         month=month,
                         emp_code_filter=emp_code_filter)



# -------------------- Manage Requests (Admin/Manager) --------------------
@app.route('/admin/manage_requests')
@app.route('/manager/manage_requests')
@app.route('/manage_requests')
def manage_requests():
    if 'emp_code' not in session or session.get('role') not in ['admin', 'super_admin', 'manager']:
        return redirect(url_for('home'))

    if not _request_workflow_ready():
        flash('Request workflow database columns are not ready. Please run the latest migration on production.', 'error')
        return redirect(url_for('dashboard'))

    role = session['role']
    conn = mysql.connector.connect(**DB_CONFIG)
    cursor = conn.cursor(dictionary=True, buffered=True)

    requests_list = []
    counts = {'total': 0, 'pending': 0, 'approved': 0, 'rejected': 0}
    super_admin = _is_super_admin()
    companies = []
    selected_company = ''

    if role in ('admin', 'super_admin'):
        # Admin / Super Admin sees ALL requests (Super Admin optionally scoped to a company)
        if super_admin:
            selected_company = get_selected_company()
            companies = get_company_list(cursor)
        comp_sql, comp_params = super_admin_company_filter('ei.company')
        cursor.execute("""
            SELECT ur.*
            FROM user_requests ur
            JOIN status s ON ur.emp_code = s.emp_code
            LEFT JOIN emp_info ei ON ur.emp_code = ei.emp_code
            WHERE s.status = 'Active' AND s.is_deleted = 0""" + comp_sql + """
            ORDER BY ur.created_at DESC
        """, comp_params)
        requests_list = _filter_visible_request_queue(cursor.fetchall())
    
    elif role == 'manager':
        # Manager sees only subordinates' requests
        manager_code = session.get('manager_code')
        
        if manager_code:
            # Get subordinates (Active only)
            cursor.execute("""
                SELECT e.emp_code 
                FROM emp_info e
                JOIN status s ON e.emp_code = s.emp_code
                WHERE e.manager_code = %s AND s.status = 'Active' AND s.is_deleted = 0
            """, (manager_code,))
            sub_emp_codes = [row['emp_code'] for row in cursor.fetchall()]
            
            if sub_emp_codes:
                placeholders = ','.join(['%s'] * len(sub_emp_codes))
                cursor.execute(f"""
                    SELECT * FROM user_requests 
                    WHERE emp_code IN ({placeholders})
                    ORDER BY created_at DESC
                """, sub_emp_codes)
                requests_list = _filter_visible_request_queue(cursor.fetchall())

    counts = {
        'total': len(requests_list),
        'pending': sum(1 for req in requests_list if req.get('status') == 'Pending'),
        'approved': sum(1 for req in requests_list if req.get('status') == 'Approved'),
        'rejected': sum(1 for req in requests_list if req.get('status') == 'Rejected'),
    }
    
    cursor.close()
    conn.close()

    return render_template('Admin/manage_requests.html', requests=requests_list, counts=counts,
                           is_super_admin=super_admin, companies=companies,
                           selected_company=selected_company)

@app.route('/request_action/<action>/<int:request_id>', methods=['POST'])
def request_action(action, request_id):
    if 'emp_code' not in session or session.get('role') not in ['admin', 'manager']:
        return redirect(url_for('home'))

    if not _request_workflow_ready():
        flash('Request workflow database columns are not ready. Please run the latest migration on production.', 'error')
        return redirect(url_for('manage_requests'))

    submitted_action = (request.form.get('action_type') or action or '').strip().lower()
    action = submitted_action or action
    if action not in ['approve', 'reject']:
        flash('Invalid action.', 'error')
        return redirect(url_for('manage_requests'))

    role = session['role']
    new_action_status = 'Approved' if action == 'approve' else 'Rejected'
    action_by_name = session.get('emp_name') or session.get('emp_code')
    remark = (request.form.get('remark') or '').strip()
    id_column = _request_workflow_id_column()
    if not id_column:
        flash('Request workflow database identifier is not ready. Please run the latest migration on production.', 'error')
        return redirect(url_for('manage_requests'))
    id_column_sql = _request_workflow_quoted_column(id_column)

    conn = mysql.connector.connect(**DB_CONFIG)
    cursor = conn.cursor(dictionary=True, buffered=True)
    
    try:
        # 1) Fetch current request details
        cursor.execute(f"SELECT * FROM user_requests WHERE {id_column_sql} = %s", (request_id,))
        req = cursor.fetchone()
        if not req:
            flash('Request not found.', 'error')
            return redirect(url_for('manage_requests'))
        _normalize_request_row(req)

        emp_code = req['emp_code']
        emp_name = req['emp_name']
        title = req['request_title']

        if role == 'manager':
            manager_code = session.get('manager_code') or session.get('emp_code')
            cursor.execute("SELECT manager_code FROM emp_info WHERE emp_code = %s", (emp_code,))
            emp_row = cursor.fetchone()
            if not emp_row or (emp_row.get('manager_code') or '').strip() != (manager_code or '').strip():
                flash('You can only take action on your team requests.', 'error')
                return redirect(url_for('manage_requests'))

            if not _request_is_pending(req):
                flash('This request is no longer pending.', 'error')
                return redirect(url_for('manage_requests'))

            if not _request_manager_pending(req):
                flash('Manager action is already recorded for this request.', 'error')
                return redirect(url_for('manage_requests'))

            if not _request_admin_pending(req):
                flash('Request already finalized by Admin.', 'error')
                return redirect(url_for('manage_requests'))

        elif role in ('admin', 'super_admin'):
            if not _request_is_pending(req) or not _request_admin_pending(req):
                flash('This request is already finalized.', 'error')
                return redirect(url_for('manage_requests'))

        # 2) Handle action based on role
        if role == 'manager':
            # Manager action is preliminary
            cursor.execute(f"""
                UPDATE user_requests 
                SET manager_action = %s, manager_approved_by = %s, manager_remark = %s, action_date = NOW()
                WHERE {id_column_sql} = %s
                  AND status = 'Pending'
                  AND manager_action = 'Pending'
                  AND admin_action = 'Pending'
            """, (new_action_status, action_by_name, remark, request_id))

            if cursor.rowcount == 0:
                conn.rollback()
                flash('Could not update request. It may already be processed.', 'error')
                return redirect(url_for('manage_requests'))
            conn.commit()
            
            # Notifications for Manager action
            subject = f"Manager {new_action_status}: {title} ({emp_name})"
            body_user = f"""
            <p>Hi {emp_name}, your manager has <b>{new_action_status}</b> your request. Final approval from Admin is still pending.</p>
            <p>Remark: {remark if remark else 'No specific remark'}</p>
            """
            body_admin = f"""
            <p>Manager {action_by_name} has <b>{new_action_status}</b> a request from {emp_name}. Please take final action.</p>
            <p>Remark: {remark if remark else 'No specific remark'}</p>
            """
            
            # Fetch User Email
            cursor.execute("SELECT pmail FROM user WHERE emp_code = %s", (emp_code,))
            u_row = cursor.fetchone()
            if u_row and u_row['pmail']:
                send_email(u_row['pmail'], subject, body_user)
            
            # Notify Admins
            for mail in HR_EMAIL:
                send_email(mail, subject, body_admin)

        elif role in ('admin', 'super_admin'):
            # Admin / Super Admin action is final
            cursor.execute(f"""
                UPDATE user_requests 
                SET admin_action = %s, admin_approved_by = %s, admin_remark = %s, 
                    status = %s, action_by = %s, action_date = NOW()
                WHERE {id_column_sql} = %s
                  AND status = 'Pending'
                  AND admin_action = 'Pending'
            """, (new_action_status, action_by_name, remark, new_action_status, action_by_name, request_id))

            if cursor.rowcount == 0:
                conn.rollback()
                flash('Could not update request. It may already be finalized.', 'error')
                return redirect(url_for('manage_requests'))
            conn.commit()
            
            # Final Notifications
            subject = f"Final Decision: Request {new_action_status} - {title}"
            body_common = f"""
            <p>Final decision has been taken on the request: <b>{title}</b></p>
            <p>Status: <b>{new_action_status}</b></p>
            <p>Actioned By: Admin ({action_by_name})</p>
            <p>Remark: {remark if remark else 'No specific remark'}</p>
            """
            
            # Notify User
            cursor.execute("SELECT pmail FROM user WHERE emp_code = %s", (emp_code,))
            u_row = cursor.fetchone()
            if u_row and u_row['pmail']:
                send_email(u_row['pmail'], subject, body_common)
            
            # Notify Manager
            cursor.execute("""
                SELECT u.pmail 
                FROM user u 
                JOIN emp_info e ON u.emp_code = e.manager_code 
                WHERE e.emp_code = %s
            """, (emp_code,))
            m_row = cursor.fetchone()
            if m_row and m_row['pmail']:
                send_email(m_row['pmail'], subject, body_common)

        flash(f'Request {new_action_status.lower()} successfully.', 'success')

    except Exception as e:
        print(f"[REQUEST_ACTION_ERROR] {e}")
        flash(f'Error updating request: {e}', 'error')
    finally:
        cursor.close()
        conn.close()

    return redirect(url_for('manage_requests'))


# -------------------- Run Server --------------------
if __name__ == '__main__':
    app.run(debug=True)
