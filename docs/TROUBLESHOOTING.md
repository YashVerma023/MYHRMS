# HRMS Troubleshooting Guide

## Table of Contents
- [Installation Issues](#installation-issues)
- [Database Problems](#database-problems)
- [Authentication Issues](#authentication-issues)
- [Email Configuration](#email-configuration)
- [File Upload Problems](#file-upload-problems)
- [Performance Issues](#performance-issues)
- [Production Errors](#production-errors)

---

## Installation Issues

### Python Version Mismatch

**Problem:** `ImportError: No module named 'xyz'` or compatibility errors

**Solutions:**
```bash
# Check Python version
python --version  # Should be 3.11+

# Use specific Python version
python3.11 -m venv env

# Upgrade pip
python -m pip install --upgrade pip

# Reinstall all dependencies
pip install -r requirements.txt --force-reinstall
```

### MySQL InstallationFailed

**Problem:** MySQL service not starting or installation fails

**Windows:**
```powershell
# Check MySQL service
Get-Service MySQL*

# Start MySQL service
Start-Service MySQL80

# Reset MySQL password
mysqld --init-file=C:\mysql-init.txt
```

**Linux:**
```bash
# Check status
sudo systemctl status mysql

# Start MySQL
sudo systemctl start mysql

# Enable auto-start
sudo systemctl enable mysql

# Check logs
sudo tail -f /var/log/mysql/error.log
```

### Dependencies Installation Fails

**Problem:** `error: Microsoft Visual C++ 14.0 is required` (Windows)

**Solution:**
```powershell
# Install Build Tools
# Download from: https://visualstudio.microsoft.com/visual-cpp-build-tools/

# Or use pre-compiled wheels
pip install --only-binary :all: mysqlclient
```

**Problem:** `gcc: command not found` (Linux)

**Solution:**
```bash
sudo apt install build-essential python3-dev libmysqlclient-dev
```

---

## Database Problems

### Connection Refused

**Problem:** `Can't connect to MySQL server on 'localhost'`

**Diagnosis:**
```bash
# Check if MySQL is running
sudo systemctl status mysql

# Check port
netstat -an | grep 3306

# Test connection
mysql -u root -p -h localhost
```

**Solutions:**

1. **Check .env configuration:**
```env
# Correct format
DATABASE_URL=mysql://username:password@localhost:3306/base

# Common mistakes:
# ❌ mysql://localhost/base (missing user/password/port)
# ❌ mysql://user:pass@localhost/base (missing port)
```

2. **Firewall blocking:**
```bash
# Ubuntu
sudo ufw allow 3306/tcp

# Check firewall
sudo ufw status
```

3. **MySQL not binding to correct interface:**
```ini
# /etc/mysql/mysql.conf.d/mysqld.cnf
[mysqld]
bind-address = 0.0.0.0  # or 127.0.0.1
port = 3306
```

### Database Does Not Exist

**Problem:** `Unknown database 'base'`

**Solution:**
```bash
# Login to MySQL
mysql -u root -p

# Create database
CREATE DATABASE base CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;

# Grant permissions
GRANT ALL PRIVILEGES ON base.* TO 'hrms_user'@'localhost';
FLUSH PRIVILEGES;

# Run schema setup
python db_schema_setup.py
```

### Access Denied for User

**Problem:** `Access denied for user 'hrms_user'@'localhost'`

**Solutions:**

1. **Reset user password:**
```sql
ALTER USER 'hrms_user'@'localhost' IDENTIFIED BY 'new_password';
FLUSH PRIVILEGES;
```

2. **Create user if not exists:**
```sql
CREATE USER 'hrms_user'@'localhost' IDENTIFIED BY 'password';
GRANT ALL PRIVILEGES ON base.* TO 'hrms_user'@'localhost';
FLUSH PRIVILEGES;
```

3. **Update .env:**
```env
DATABASE_URL=mysql://hrms_user:new_password@localhost:3306/base
```

### Table Already Exists

**Problem:** `Table 'emp_info' already exists`

**Solutions:**

1. **Drop and recreate:**
```sql
DROP DATABASE base;
CREATE DATABASE base CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
```

2. **Or skip existing tables** (modify `db_schema_setup.py`)

### Trigger Errors

**Problem:** `Trigger already exists` or trigger not working

**Solution:**
```sql
-- Drop all triggers
DROP TRIGGER IF EXISTS trg_emp_info_ai_status;
DROP TRIGGER IF EXISTS trg_emp_info_au_status;
DROP TRIGGER IF EXISTS trg_doj_ai_status;
DROP TRIGGER IF EXISTS trg_doj_au_status;

-- Re-run setup
python db_schema_setup.py
```

---

## Authentication Issues

### Login Not Working

**Problem:** "Invalid credentials" even with correct password

**Diagnosis:**
```python
# Test directly in Python
from config import DB_CONFIG
import mysql.connector

conn = mysql.connector.connect(**DB_CONFIG)
cursor = conn.cursor(dictionary=True)
cursor.execute("SELECT * FROM user WHERE pmail = 'admin@gmail.com'")
user = cursor.fetchone()
print(user)  # Check password field
```

**Solutions:**

1. **Check credentials:**
```sql
SELECT emp_code, pmail, password FROM user WHERE pmail = 'admin@gmail.com';
```

2. **Reset admin password:**
```sql
UPDATE user SET password = 'admin987' WHERE emp_code = 'admin';
```

3. **Check role capitalization:**
```sql
-- Role should be lowercase
UPDATE user SET Role = 'admin' WHERE emp_code = 'admin';
UPDATE user SET Role = 'user' WHERE emp_code != 'admin';
```

### Session Not Persisting

**Problem:** Redirected to login after navigating

**Solutions:**

1. **Check SECRET_KEY:**
```env
# .env must have valid secret key
FLASK_SECRET_KEY=your-long-random-string-here
```

2. **Generate new secret:**
```python
import secrets
print(secrets.token_hex(32))
```

3. **Check session configuration:**
```python
# app.py
app.secret_key = APP_CONFIG['SECRET_KEY']
# Ensure this is set before any routes
```

### Unauthorized After Login

**Problem:** Redirected even after successful login

**Check:**
```python
# In Python console
from flask import Flask
app = Flask(__name__)
app.secret_key = 'test'

with app.test_request_context():
    from flask import session
    session['emp_code'] = 'VTY00003'
    session['role'] = 'user'
    print(session)  # Should show data
```

---

## Email Configuration

### Email Not Sending

**Problem:** No emails received for leave/password reset

**Diagnosis:**
```python
# Test email directly
from login import send_email

result = send_email('test@example.com', 'Test Subject', 'Test Body')
print(f"Email sent: {result}")
```

**Solutions:**

1. **Gmail App Password not set:**
```
1. Enable 2FA: https://myaccount.google.com/security
2. Generate App Password: https://myaccount.google.com/apppasswords
3. Update .env with 16-character password
```

2. **Less Secure Apps:**
```
Gmail no longer supports "less secure apps" - MUST use App Password
```

3. **SMTP Settings:**
```env
# Correct Gmail settings
EMAIL_ADDRESS=your-email@gmail.com
EMAIL_PASSWORD=abcd efgh ijkl mnop  # App password (no spaces in code)

# Remove spaces when using:
EMAIL_PASSWORD=abcdefghijklmnop
```

4. **Firewall blocking port 587:**
```bash
# Test SMTP connection
telnet smtp.gmail.com 587

# If fails, check firewall
sudo ufw allow out 587/tcp
```

5. **Check HR_EMAIL format:**
```env
# Correct
HR_EMAIL=hr@company.com,admin@company.com

# Wrong
HR_EMAIL=hr@company.com, admin@company.com  # No spaces!
```

### Email Links Not Working

**Problem:** Leave approval links don't work

**Check:**
1. `FLASK_SECRET_KEY` is consistent
2. Links expire after time limit
3. Token signing is working

**Test:**
```python
from itsdangerous import URLSafeTimedSerializer

secret = 'your-secret-key'
ts = URLSafeTimedSerializer(secret, salt='leave-email-action')

# Create token
token = ts.dumps({'id': 123, 'action': 'approve'})
print(token)

# Verify token
data = ts.loads(token, max_age=86400)  # 24 hours
print(data)
```

---

## File Upload Problems

### File Upload Too Large

**Problem:** `413 Request Entity Too Large`

**Solutions:**

1. **Increase Flask limit:**
```python
# app.py
app.config['MAX_CONTENT_LENGTH'] = 50 * 1024 * 1024  # 50MB
```

2. **Nginx limit:**
```nginx
# /etc/nginx/sites-available/hrms
client_max_body_size 50M;
```

3. **Gunicorn timeout:**
```python
# gunicorn_config.py
timeout = 120  # 2 minutes for large uploads
```

### Excel File Not Processing

**Problem:** Error reading Excel file

**Solutions:**

1. **Check file format:**
```python
# Must be .xlsx (not .xls)
pip install openpyxl  # Required for .xlsx
```

2. **Validate Excel columns:**
```python
import pandas as pd
df = pd.read_excel('incentive.xlsx')
print(df.columns.tolist())  # Check column names
```

3. **Fix column name mismatches:**
```
Excel header: "Emp Code"
Expected: "emp_code"

Solution: Normalize in Excel or code handles it
```

4. **Check for empty rows:**
```python
# Remove empty rows
df = df.dropna(how='all')
```

### Upload Directory Permissions

**Problem:** `Permission denied` when uploading

**Solution:**
```bash
# Create uploads directory
mkdir -p /var/www/hrms/uploads

# Set permissions
sudo chown -R www-data:www-data /var/www/hrms/uploads
sudo chmod -R 755 /var/www/hrms/uploads
```

---

## Performance Issues

### Slow Page Load

**Problem:** Pages taking too long to load

**Diagnosis:**
```bash
# Enable query logging
# In MySQL config:
general_log = 1
general_log_file = /var/log/mysql/query.log
slow_query_log = 1
long_query_time = 2
```

**Solutions:**

1. **Add database indexes:**
```sql
CREATE INDEX idx_attendance_emp_date ON attendance(emp_code, Date);
CREATE INDEX idx_leave_status ON leave_application(status);
CREATE INDEX idx_salary_period ON salary(year, month);
```

2. **Optimize queries:**
```python
# Instead of N+1 queries:
for emp in employees:
    attendance = get_attendance(emp.id)  # N queries

# Use JOIN:
SELECT e.*, a.* FROM emp_info e
LEFT JOIN attendance a ON e.emp_code = a.emp_code
```

3. **Enable caching:**
```python
from functools import lru_cache

@lru_cache(maxsize=128)
def get_employee(emp_code):
    # Cached for repeated calls
    pass
```

4. **Increase Gunicorn workers:**
```python
# gunicorn_config.py
workers = 8  # More workers for concurrent requests
worker_class = "gthread"
threads = 4
```

### High Memory Usage

**Problem:** Application consuming too much RAM

**Solutions:**

1. **Limit query results:**
```python
# Add pagination
cursor.execute("SELECT * FROM attendance LIMIT 100 OFFSET 0")
```

2. **Close connections:**
```python
# Always close database connections
try:
    conn = mysql.connector.connect(**DB_CONFIG)
    # ... operations
finally:
    conn.close()
```

3. **Reduce Gunicorn workers:**
```python
# gunicorn_config.py
workers = 4  # Reduce if memory limited
max_requests = 1000  # Restart workers periodically
```

---

## Production Errors

### 502 Bad Gateway (Nginx)

**Problem:** Nginx can't reach Gunicorn

**Check:**
```bash
# Is Gunicorn running?
ps aux | grep gunicorn

# Check Gunicorn logs
tail -f /var/log/hrms/error.log

# Test Gunicorn directly
curl http://127.0.0.1:8080/
```

**Solutions:**

1. **Start Gunicorn:**
```bash
gunicorn -c gunicorn_config.py run:app
```

2. **Check bind address:**
```python
# gunicorn_config.py
bind = "127.0.0.1:8080"  # Match Nginx proxy_pass
```

3. **Restart services:**
```bash
sudo supervisorctl restart hrms
sudo systemctl reload nginx
```

### Application Not Starting

**Problem:** Gunicorn fails to start

**Check logs:**
```bash
# Gunicorn error log
tail -f /var/log/hrms/error.log

# Supervisor log
tail -f /var/log/supervisor/hrms.log

# System log
sudo journalctl -u supervisor -n 50
```

**Common Issues:**

1. **Import error:**
```
Solution: Check PYTHONPATH and virtual environment
```

2. **Port already in use:**
```bash
# Find process using port 8080
lsof -i :8080

# Kill process
kill -9 <PID>
```

3. **Permission issues:**
```bash
# Fix ownership
sudo chown -R www-data:www-data /var/www/hrms
```

### SSL Certificate Errors

**Problem:** HTTPS not working

**Solutions:**

1. **Install/renew certificate:**
```bash
sudo certbot --nginx -d hrms.company.com

# Test renewal
sudo certbot renew --dry-run

# Force renewal
sudo certbot renew --force-renewal
```

2. **Check Nginx SSL config:**
```nginx
ssl_certificate /etc/letsencrypt/live/hrms.company.com/fullchain.pem;
ssl_certificate_key /etc/letsencrypt/live/hrms.company.com/privkey.pem;
```

---

## Debug Mode

### Enable Debug Logging

```python
# app.py
import logging

logging.basicConfig(
    level=logging.DEBUG,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler('debug.log'),
        logging.StreamHandler()
    ]
)

app.logger.setLevel(logging.DEBUG)
```

### Database Query Debugging

```python
# Enable MySQL query logging
conn = mysql.connector.connect(**DB_CONFIG)
cursor = conn.cursor()

# Print executed queries
original_execute = cursor.execute
def debug_execute(query, params=None):
    print(f"SQL: {query}")
    print(f"Params: {params}")
    return original_execute(query, params)

cursor.execute = debug_execute
```

---

## Getting Help

If issues persist:

1. **Check logs:**
   - `/var/log/hrms/error.log`
   - `/var/log/nginx/error.log`
   - `/var/log/mysql/error.log`

2. **Enable debug mode temporarily:**
   ```env
   FLASK_DEBUG=True
   ```

3. **Test components independently:**
   - Database connection
   - Email sending
   - File uploads

4. **Contact support:**
   - Email: hr@megaserve.tech
   - Developer: yash.verma@megaserve.tech

---

For more help, see:
- [INSTALLATION.md](INSTALLATION.md)
- [CONFIGURATION.md](CONFIGURATION.md)
- [API_REFERENCE.md](API_REFERENCE.md)
