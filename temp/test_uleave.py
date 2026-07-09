from datetime import date, timedelta
import sys, os
# ensure project root is on path so `import app` works when running from temp/
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
from app import app
from config import DB_CONFIG
import mysql.connector


def run_tests():
    client = app.test_client()

    # Set up a fake logged-in session
    with client.session_transaction() as sess:
        sess['emp_code'] = 'ZZTEST001'
        sess['role'] = 'user'
        sess['emp_name'] = 'ZZ Test'

    # 1) Past date -> should be rejected
    past = (date.today() - timedelta(days=1)).strftime('%Y-%m-%d')
    resp = client.post('/uleave', data={
        'from_date': past,
        'to_date': past,
        'leave_type': 'Casual',
        'day_type': 'Full Day',
        'reason': 'Testing past date'
    }, follow_redirects=True)
    text = resp.get_data(as_text=True)
    print('Past-date test status:', resp.status_code)
    print('Past-date response contains validation message:', 'Cannot apply for past dates' in text)

    # 2) Duplicate/overlap test: insert an existing leave for tomorrow, then try to apply
    tomorrow_date = date.today() + timedelta(days=1)
    tom_str = tomorrow_date.strftime('%Y-%m-%d')
    month_year = tomorrow_date.strftime('%Y-%m')

    conn = None
    try:
        conn = mysql.connector.connect(**DB_CONFIG)
        cur = conn.cursor()
        # Insert a test leave row for this emp in the same month
        cur.execute("""
            INSERT INTO leave_application
            (emp_code, emp_name, month_year, leave_count, from_date, to_date, leave_type, day_type, reason, status)
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
        """, ('ZZTEST001', 'ZZ Test', month_year, 1, tom_str, tom_str, 'Casual', 'Full Day', 'Pre-insert', 'Pending'))
        conn.commit()
        inserted_id = cur.lastrowid
        print('Inserted test leave id:', inserted_id)

        # Now attempt to apply for the same date (should be rejected)
        resp2 = client.post('/uleave', data={
            'from_date': tom_str,
            'to_date': tom_str,
            'leave_type': 'Casual',
            'day_type': 'Full Day',
            'reason': 'Testing duplicate date'
        }, follow_redirects=True)
        text2 = resp2.get_data(as_text=True)
        print('Duplicate-date test status:', resp2.status_code)
        print('Duplicate-date response contains validation message:', 'already applied' in text2 or 'already applied for' in text2)

    except Exception as e:
        print('DB setup for duplicate test failed:', e)
    finally:
        # Cleanup inserted row if possible
        try:
            if conn:
                cur.execute("DELETE FROM leave_application WHERE emp_code=%s AND month_year=%s AND reason=%s", ('ZZTEST001', month_year, 'Pre-insert'))
                conn.commit()
                cur.close()
                conn.close()
        except Exception:
            pass


if __name__ == '__main__':
    run_tests()
