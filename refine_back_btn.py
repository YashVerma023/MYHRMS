import os, re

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

BACK_BTN_HTML = '<button type="button" onclick="goBack()" class="btn-back">← Back</button>'

def process_file(f):
    if not os.path.exists(f):
        print(f"Skipping {f} (not found)")
        return
    
    with open(f, 'r', encoding='utf-8') as fh:
        content = fh.read()
    
    # 1. Add data-role to body
    content = re.sub(r'<body([^>]*)>', r'<body\1 data-role="{{ session.get(\'role\', \'user\') }}">', content, count=1)
    
    # 2. Remove duplicate Back to Dashboard or extra back buttons in header-actions
    # Pattern: look for header-actions and clean out specific anchors/buttons
    # We want to keep ONLY our standardized button.
    
    def clean_header_actions(match):
        actions = match.group(1)
        # Remove any existing "Back to Dashboard" or "← Back" or "← Dashboard" anchors/buttons
        actions = re.sub(r'<a[^>]*href="{{ url_for\(\'dashboard\'\) }}"[^>]*>.*?Dashboard.*?</a>', '', actions, flags=re.IGNORECASE | re.DOTALL)
        actions = re.sub(r'<a[^>]*href="{{ url_for\(\'dashboard\'\) }}"[^>]*>.*?←.*?</a>', '', actions, flags=re.IGNORECASE | re.DOTALL)
        actions = re.sub(r'<a[^>]*>.*?&larr;.*?Back.*?</a>', '', actions, flags=re.IGNORECASE | re.DOTALL)
        actions = re.sub(r'<button[^>]*class="btn-back"[^>]*>.*?</button>', '', actions, flags=re.IGNORECASE | re.DOTALL)
        
        # Add the standardized button at the BEGINNING of actions
        new_actions = f'\n          {BACK_BTN_HTML}\n          ' + actions.strip()
        return f'<div class="header-actions">{new_actions}\n        </div>'

    # Special case for today_attendance_details which might not use header-actions
    if 'today_attendance_details.html' in f:
        # It uses .back-btn directly as an anchor/button usually
        content = re.sub(r'<button[^>]*class="back-btn"[^>]*>.*?</button>', BACK_BTN_HTML, content, flags=re.IGNORECASE | re.DOTALL)
        content = re.sub(r'<a[^>]*class="back-btn"[^>]*>.*?</a>', BACK_BTN_HTML, content, flags=re.IGNORECASE | re.DOTALL)
    else:
        content = re.sub(r'<div class="header-actions">(.*?)</div>', clean_header_actions, content, flags=re.DOTALL)

    # 3. Ensure global-ui.js is included and remove inline goBack if present
    # Remove inline goBack script
    content = re.sub(r'<script>\s*function goBack\(\) {.*?}\s*</script>', '', content, flags=re.DOTALL)
    
    if 'global-ui.js' not in content:
        script_tag = '\n  <script src="{{ url_for(\'static\', filename=\'scripts/global-ui.js\') }}"></script>\n</body>'
        content = content.replace('</body>', script_tag)
    
    with open(f, 'w', encoding='utf-8') as fh:
        fh.write(content)
    print(f"Processed {f}")

for f in files:
    process_file(f)
