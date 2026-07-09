import mysql.connector
from config import DB_CONFIG
import app as A

YEAR, MONTH, EMP = 2026, 'April', 'INT001'

def conn():
    return mysql.connector.connect(**DB_CONFIG)

def cleanup(c):
    cur = c.cursor()
    cur.execute("DELETE FROM reddot WHERE emp_code=%s AND year=%s AND month=%s", (EMP, YEAR, MONTH))
    cur.execute("DELETE FROM mistake WHERE emp_code=%s AND year=%s AND month=%s", (EMP, YEAR, MONTH))
    cur.execute("DELETE FROM incentive WHERE emp_code=%s AND year=%s AND month=%s", (EMP, YEAR, MONTH))
    cur.execute("DELETE FROM incentive_detailed_log WHERE emp_code=%s AND year=%s AND month=%s", (EMP, YEAR, MONTH))
    cur.execute("DELETE FROM incentive_red_dot_baseline WHERE emp_code=%s AND year=%s AND month=%s", (EMP, YEAR, MONTH))
    c.commit(); cur.close()

def seed_upload(c, red_dot=2):
    cur = c.cursor()
    A._ensure_mistake_source_column(cur)
    A._ensure_incentive_red_dot_baseline_table(cur)
    cur.execute("INSERT INTO incentive (emp_code,emp_name,company,year,month,bonus_average,bonus_amount,red_dot,policy,red_dot_deduction,nism_certificate,nism_amount,final_amount,remark) VALUES (%s,'Saksham Gupta','MegaServe',%s,%s,3,6000,%s,'',%s,'',0,0,'sheet remark')",
                (EMP, YEAR, MONTH, red_dot, red_dot * 1000))
    cur.execute("INSERT INTO incentive_detailed_log (emp_code,emp_name,year,month,policy,incentive_amount,red_dot_month,red_dot_deduction_amount,absent_days,absent_days_gt_1_5,working_days,incentive_deduction_excess_leave,previous_incentive_carry_forward,final_bonus_amount,remarks,nism_certificate,amount_to_disburse,carry_forward_for_month) VALUES (%s,'Saksham Gupta',%s,%s,'',6000,%s,%s,0,0,22,0,0,0,'sheet remark','',0,0)",
                (EMP, YEAR, MONTH, str(red_dot), red_dot * 1000))
    cur.execute("INSERT INTO incentive_red_dot_baseline (emp_code,year,month,base_red_dot,base_detail_remarks,base_summary_remark,baseline_source) VALUES (%s,%s,%s,%s,'sheet remark','sheet remark','upload')",
                (EMP, YEAR, MONTH, red_dot))
    c.commit(); cur.close()

def snap(c, tag):
    cur = c.cursor(dictionary=True)
    cur.execute("SELECT id,impact,source,remark FROM mistake WHERE emp_code=%s AND year=%s AND month=%s ORDER BY id", (EMP, YEAR, MONTH))
    mis = cur.fetchall()
    cur.execute("SELECT id,mistake_id,red_dot,remark FROM reddot WHERE emp_code=%s AND year=%s AND month=%s ORDER BY id", (EMP, YEAR, MONTH))
    rd = cur.fetchall()
    cur.execute("SELECT red_dot_month,red_dot_deduction_amount FROM incentive_detailed_log WHERE emp_code=%s AND year=%s AND month=%s", (EMP, YEAR, MONTH))
    det = cur.fetchone()
    cur.execute("SELECT base_red_dot,baseline_source FROM incentive_red_dot_baseline WHERE emp_code=%s AND year=%s AND month=%s", (EMP, YEAR, MONTH))
    bl = cur.fetchone()
    cur.close()
    print("--- %s ---" % tag)
    print(" mistakes:", mis)
    print(" reddot  :", rd)
    print(" detail  :", det)
    print(" baseline:", bl)
    return mis, rd, det, bl

def reddot_list_query(c):
    cur = c.cursor(dictionary=True, buffered=True)
    where = ['r.year=%s', 'r.month=%s', 'r.red_dot>0', "(s.emp_code IS NULL OR (s.status='Active' AND s.is_deleted=0))"]
    cur.execute("SELECT r.id,r.emp_code,r.red_dot FROM reddot r LEFT JOIN status s ON LOWER(TRIM(r.emp_code))=LOWER(TRIM(s.emp_code)) WHERE %s AND r.emp_code=%%s" % ' AND '.join(where), (YEAR, MONTH, EMP))
    rows = cur.fetchall(); cur.close(); return rows

c = conn()
cleanup(c)

print("\n== TEST 1: materialize sheet red dot (2.0) ==")
seed_upload(c, 2)
A._materialize_incentive_sheet_red_dots(c, YEAR, MONTH)
mis, rd, det, bl = snap(c, "after materialize")
assert len(mis) == 1 and float(mis[0]['impact']) == 2 and mis[0]['source'] == 'incentive_sheet', "mistake not created"
assert len(rd) == 1 and float(rd[0]['red_dot']) == 2, "reddot not created"
assert float(det['red_dot_month']) == 2 and float(det['red_dot_deduction_amount']) == 2000, "detail total changed"
assert float(bl['base_red_dot']) == 0 and bl['baseline_source'] == 'materialized', "baseline not flagged"
print("PASS: list shows:", reddot_list_query(c))

print("\n== TEST 2: re-sync idempotency ==")
A._sync_incentive_red_dot_period(c, YEAR, MONTH)
mis, rd, det, bl = snap(c, "after re-sync")
assert len(mis) == 1, "duplicate mistake on re-sync"
assert float(det['red_dot_month']) == 2 and float(det['red_dot_deduction_amount']) == 2000, "double counted"
print("PASS")

print("\n== TEST 3: edit 2.0 -> 3.0 ==")
cur = c.cursor(dictionary=True)
cur.execute("SELECT id,mistake_id FROM reddot WHERE emp_code=%s AND year=%s AND month=%s", (EMP, YEAR, MONTH)); ex = cur.fetchone()
cur.execute("UPDATE reddot SET red_dot=%s,remark=%s WHERE id=%s", (A._format_red_dot_count(3), 'edited', ex['id']))
cur.execute("UPDATE mistake SET impact=%s,remark=%s WHERE id=%s", (A._format_red_dot_count(3), 'edited', ex['mistake_id']))
c.commit(); cur.close()
A._sync_incentive_red_dot_from_mistakes(c, EMP, YEAR, MONTH)
mis, rd, det, bl = snap(c, "after edit->3")
assert float(det['red_dot_month']) == 3 and float(det['red_dot_deduction_amount']) == 3000, "edit not reflected"
print("PASS")

print("\n== TEST 4: edit down 3.0 -> 0.5 ==")
cur = c.cursor(dictionary=True)
cur.execute("SELECT id,mistake_id FROM reddot WHERE emp_code=%s AND year=%s AND month=%s", (EMP, YEAR, MONTH)); ex = cur.fetchone()
cur.execute("UPDATE reddot SET red_dot=%s WHERE id=%s", (A._format_red_dot_count(0.5), ex['id']))
cur.execute("UPDATE mistake SET impact=%s WHERE id=%s", (A._format_red_dot_count(0.5), ex['mistake_id']))
c.commit(); cur.close()
A._sync_incentive_red_dot_from_mistakes(c, EMP, YEAR, MONTH)
mis, rd, det, bl = snap(c, "after edit->0.5")
assert float(det['red_dot_month']) == 0.5 and float(det['red_dot_deduction_amount']) == 500, "edit-down wrong: %s" % det
print("PASS")

print("\n== TEST 5: delete ==")
cur = c.cursor(dictionary=True)
cur.execute("SELECT id,mistake_id FROM reddot WHERE emp_code=%s AND year=%s AND month=%s", (EMP, YEAR, MONTH)); ex = cur.fetchone()
cur.execute("DELETE FROM reddot WHERE id=%s", (ex['id'],))
cur.execute("DELETE FROM mistake WHERE id=%s AND mistake='Red Dot'", (ex['mistake_id'],))
c.commit(); cur.close()
A._sync_incentive_red_dot_from_mistakes(c, EMP, YEAR, MONTH)
mis, rd, det, bl = snap(c, "after delete")
assert len(rd) == 0, "reddot not deleted"
assert float(det['red_dot_month']) == 0 and float(det['red_dot_deduction_amount']) == 0, "delete didn't zero: %s" % det
print("PASS")

print("\n== TEST 6: not resurrected ==")
A._sync_incentive_red_dot_period(c, YEAR, MONTH)
mis, rd, det, bl = snap(c, "after re-sync post-delete")
assert len(rd) == 0 and float(det['red_dot_month']) == 0, "resurrected"
print("PASS")

print("\n== TEST 7: re-upload re-materializes ==")
cur = c.cursor()
cur.execute("DELETE r FROM reddot r JOIN mistake m ON r.mistake_id=m.id WHERE m.year=%s AND m.month=%s AND m.source='incentive_sheet' AND m.emp_code=%s", (YEAR, MONTH, EMP))
cur.execute("DELETE FROM mistake WHERE year=%s AND month=%s AND source='incentive_sheet' AND emp_code=%s", (YEAR, MONTH, EMP))
c.commit(); cur.close()
seed_upload(c, 4)
A._materialize_incentive_sheet_red_dots(c, YEAR, MONTH)
mis, rd, det, bl = snap(c, "after re-upload(4)")
assert len(rd) == 1 and float(rd[0]['red_dot']) == 4, "re-upload didn't materialize 4"
assert float(det['red_dot_month']) == 4 and float(det['red_dot_deduction_amount']) == 4000, "re-upload total wrong"
print("PASS")

cleanup(c)
c.close()
print("\nALL TESTS PASSED")
