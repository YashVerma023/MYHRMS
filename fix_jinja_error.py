import os

files = [
    'templates/Admin/admin_reddot.html',
    'templates/Admin/algo.html',
    'templates/Admin/attendance.html',
    'templates/Admin/attendance_user.html',
    'templates/Admin/base_salary.html',
    'templates/Admin/doj.html',
    'templates/Admin/employee.html',
    'templates/Admin/incentive.html',
    'templates/Admin/leave.html',
    'templates/Admin/leave_balance.html',
    'templates/Admin/leaves_on_odte.html',
    'templates/Admin/manage_requests.html',
    'templates/Admin/odte.html',
    'templates/Admin/salary.html',
    'templates/Admin/status.html',
    'templates/Admin/today_attendance_details.html',
    'templates/Admin/view_attendance.html',
    'templates/Admin/view_full_algo.html',
    'templates/Admin/view_full_incentive.html',
    'templates/Admin/view_full_salary.html',
    'templates/Admin/view_mistake.html',
    'templates/Manager/attendance.html',
    'templates/Manager/attendance_user.html',
    'templates/Manager/attendance_view.html',
    'templates/Manager/doj.html',
    'templates/Manager/employee.html',
    'templates/Manager/leave.html',
    'templates/Manager/leave_balance.html',
    'templates/Manager/status.html',
    'templates/Manager/today_attendance_details.html',
    'templates/Manager/view_attendance.html',
    'templates/Manager/view_mistake.html',
    'templates/User/employee.html',
    'templates/User/insight.html',
    'templates/User/uattendance.html',
    'templates/User/uleave.html',
    'templates/User/uleave_apply.html',
    'templates/User/uleave_history.html',
    'templates/User/urequest.html',
    'templates/User/urequest_apply.html',
]

def fix_file(f):
    if not os.path.exists(f):
        return
    with open(f, 'r', encoding='utf-8') as fh:
        content = fh.read()
    
    # Remove the backslashes from the session.get call
    new_content = content.replace("session.get(\\'role\\', \\'user\\')", "session.get('role', 'user')")
    # Also check for single backslash just in case
    new_content = new_content.replace("session.get(\'role\', \'user\')", "session.get('role', 'user')")

    if new_content != content:
        with open(f, 'w', encoding='utf-8') as fh:
            fh.write(new_content)
        print(f"Fixed {f}")

for f in files:
    fix_file(f)
