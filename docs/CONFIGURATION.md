# HRMS Configuration Guide

## Table of Contents
- [Environment Variables](#environment-variables)
- [Database Configuration](#database-configuration)
- [Email Configuration](#email-configuration)
- [Application Configuration](#application-configuration)
- [Production Configuration](#production-configuration)
- [Docker Configuration](#docker-configuration)
- [Security Configuration](#security-configuration)

---

## Environment Variables

Create a `.env` file in the project root directory:

```env
# ===== DATABASE CONFIGURATION =====

# Method 1: Standard TCP Connection (Recommended for Local/Production)
DATABASE_URL=mysql://username:password@host:port/database_name
# Example: DATABASE_URL=mysql://hrms_user:SecureP@ss123@localhost:3306/base

# Method 2: Cloud SQL Unix Socket (Google Cloud Platform)
# DB_USER=hrms_user
# DB_PASS=your_password
# DB_NAME=base
# INSTANCE_CONNECTION_NAME=project-id:region:instance-name
# Example: INSTANCE_CONNECTION_NAME=my-project:us-central1:hrms-db

# ===== FLASK APPLICATION CONFIGURATION =====

# Secret key for session encryption (MUST BE CHANGED in production)
FLASK_SECRET_KEY=change-this-to-a-64-character-random-string-in-production

# Application port
FLASK_PORT=8080

# Application host (0.0.0.0 for all interfaces, 127.0.0.1 for localhost only)
FLASK_HOST=0.0.0.0

# Debug mode (True for development, False for production)
FLASK_DEBUG=True

# ===== EMAIL CONFIGURATION =====

# SMTP Email settings (Gmail example)
EMAIL_ADDRESS=hradmin@megaserve.tech
EMAIL_PASSWORD=your-app-specific-password

# HR email recipients (comma-separated)
HR_EMAIL=hr@example.com,admin@example.com,manager@example.com

# ===== UPLOAD CONFIGURATION (Optional) =====

# Maximum upload file size (in bytes)
MAX_UPLOAD_SIZE=20971520  # 20MB

# Allowed upload extensions
ALLOWED_EXTENSIONS=xlsx,xls
```

---

## Database Configuration

### config.py Structure

The `config.py` file handles database configuration with automatic fallback:

```python
import os
from dotenv import load_dotenv
from urllib.parse import urlparse

load_dotenv()

# Priority 1: Cloud SQL Unix Socket
if all([os.getenv("DB_USER"), os.getenv("DB_PASS"), 
        os.getenv("DB_NAME"), os.getenv("INSTANCE_CONNECTION_NAME")]):
    DB_CONFIG = {
        'user': os.getenv("DB_USER"),
        'password': os.getenv("DB_PASS"),
        'database': os.getenv("DB_NAME"),
        'unix_socket': f"/cloudsql/{os.getenv('INSTANCE_CONNECTION_NAME')}"
    }
# Priority 2: TCP Connection via DATABASE_URL
else:
    database_url = os.getenv("DATABASE_URL")
    url = urlparse(database_url)
    DB_CONFIG = {
        'host': url.hostname,
        'user': url.username,
        'password': url.password,
        'database': url.path.lstrip('/'),
        'port': url.port or 3306
    }
```

### Local MySQL Setup

1. **Install MySQL:**
   ```bash
   # Ubuntu
   sudo apt install mysql-server -y
   
   # Windows: Download from https://dev.mysql.com/downloads/installer/
   ```

2. **Create Database:**
   ```bash
   mysql -u root -p
   ```
   ```sql
   CREATE DATABASE base CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
   CREATE USER 'hrms_user'@'localhost' IDENTIFIED BY 'YourStrongPassword123!';
   GRANT ALL PRIVILEGES ON base.* TO 'hrms_user'@'localhost';
   FLUSH PRIVILEGES;
   EXIT;
   ```

3. **Update .env:**
   ```env
   DATABASE_URL=mysql://hrms_user:YourStrongPassword123!@localhost:3306/base
   ```

### Remote MySQL Setup

```env
# Remote server
DATABASE_URL=mysql://username:password@remote-host:3306/base

# AWS RDS example
DATABASE_URL=mysql://admin:password@hrms-db.123456.us-east-1.rds.amazonaws.com:3306/base

# Google Cloud SQL example (TCP)
DATABASE_URL=mysql://root:password@34.123.45.67:3306/base
```

### Connection Pooling (Optional)

For better performance, implement connection pooling:

```python
from mysql.connector import pooling

connection_pool = pooling.MySQLConnectionPool(
    pool_name="hrms_pool",
    pool_size=10,
    pool_reset_session=True,
    **DB_CONFIG
)

def get_db_connection():
    return connection_pool.get_connection()
```

---

## Email Configuration

### Gmail SMTP Setup

1. **Enable 2-Factor Authentication:**
   - Go to: https://myaccount.google.com/security
   - Enable 2-Step Verification

2. **Generate App Password:**
   - Visit: https://myaccount.google.com/apppasswords
   - Select "Mail" and generate password
   - Copy the 16-character password

3. **Update .env:**
   ```env
   EMAIL_ADDRESS=your-email@gmail.com
   EMAIL_PASSWORD=abcd efgh ijkl mnop  # App-specific password
   HR_EMAIL=hr@company.com,admin@company.com
   ```

### Custom SMTP Server

```python
# In login.py, update:
def send_email(to_email, subject, body):
    smtp_server = "smtp.yourcompany.com"  # Your SMTP server
    smtp_port = 587  # or 465 for SSL
    sender_email = os.getenv('EMAIL_ADDRESS')
    sender_password = os.getenv('EMAIL_PASSWORD')
    # ... rest of the code
```

### Email Configuration in .env

```env
# Office 365 Example
EMAIL_ADDRESS=noreply@company.com
EMAIL_PASSWORD=your-password
SMTP_SERVER=smtp.office365.com
SMTP_PORT=587

# SendGrid Example
EMAIL_ADDRESS=apikey
EMAIL_PASSWORD=SG.your-sendgrid-api-key
SMTP_SERVER=smtp.sendgrid.net
SMTP_PORT=587
```

---

## Application Configuration

### Flask App Settings

```python
# config.py - APP_CONFIG dictionary
APP_CONFIG = {
    'PORT': int(os.getenv('FLASK_PORT', 8080)),
    'HOST': os.getenv('FLASK_HOST', '0.0.0.0'),
    'DEBUG': os.getenv('FLASK_DEBUG', 'True').lower() == 'true',
    'SECRET_KEY': os.getenv('FLASK_SECRET_KEY', 'default-insecure-key'),
    'DATABASE_URL': os.getenv('DATABASE_URL')
}
```

### Generate Secure Secret Key

```python
# Generate a strong secret key
import secrets
print(secrets.token_hex(32))  # 64-character hex string
```

Update `.env`:
```env
FLASK_SECRET_KEY=9a8b7c6d5e4f3a2b1c0d9e8f7a6b5c4d3e2f1a0b9c8d7e6f5a4b3c2d1e0f1a2b
```

### Session Configuration

```python
# app.py
app.config['SESSION_COOKIE_SECURE'] = True  # HTTPS only
app.config['SESSION_COOKIE_HTTPONLY'] = True  # Prevent XSS
app.config['SESSION_COOKIE_SAMESITE'] = 'Lax'  # CSRF protection
app.config['PERMANENT_SESSION_LIFETIME'] = timedelta(hours=24)
```

### File Upload Configuration

```python
# app.py
UPLOAD_FOLDER = 'uploads'
ALLOWED_EXTENSIONS = {'xlsx', 'xls'}
MAX_CONTENT_LENGTH = 20 * 1024 * 1024  # 20MB

app.config['UPLOAD_FOLDER'] = UPLOAD_FOLDER
app.config['MAX_CONTENT_LENGTH'] = MAX_CONTENT_LENGTH
```

---

## Production Configuration

### .env for Production

```env
# ===== PRODUCTION CONFIGURATION =====

# Database (use strong credentials)
DATABASE_URL=mysql://hrms_prod:VeryStrongP@ssw0rd!@localhost:3306/base

# Flask (CRITICAL: Change these!)
FLASK_SECRET_KEY=GENERATE-A-UNIQUE-64-CHAR-STRING-HERE
FLASK_PORT=8080
FLASK_HOST=127.0.0.1  # Only bind to localhost (Nginx will proxy)
FLASK_DEBUG=False  # MUST be False in production

# Email
EMAIL_ADDRESS=noreply@company.com
EMAIL_PASSWORD=your-production-app-password
HR_EMAIL=hr@company.com,ceo@company.com

# Security
FLASK_ENV=production
```

### Gunicorn Configuration

Create `gunicorn_config.py`:

```python
import multiprocessing

# Server socket
bind = "127.0.0.1:8080"
backlog = 2048

# Worker processes
workers = multiprocessing.cpu_count() * 2 + 1  # Recommended formula
worker_class = "sync"
worker_connections = 1000
timeout = 30
keepalive = 2

# Logging
accesslog = "/var/log/hrms/access.log"
errorlog = "/var/log/hrms/error.log"
loglevel = "info"
access_log_format = '%(h)s %(l)s %(u)s %(t)s "%(r)s" %(s)s %(b)s "%(f)s" "%(a)s"'

# Process naming
proc_name = "hrms"

# Server mechanics
daemon = False
pidfile = "/var/run/hrms.pid"
umask = 0
user = "www-data"
group = "www-data"
tmp_upload_dir = None

# SSL (if terminating here instead of Nginx)
# keyfile = "/path/to/key.pem"
# certfile = "/path/to/cert.pem"
```

Run with:
```bash
gunicorn -c gunicorn_config.py run:app
```

### Nginx Configuration

`/etc/nginx/sites-available/hrms`:

```nginx
server {
    listen 80;
    server_name hrms.company.com;
    
    # Redirect HTTP to HTTPS
    return 301 https://$server_name$request_uri;
}

server {
    listen 443 ssl http2;
    server_name hrms.company.com;

    # SSL Configuration
    ssl_certificate /etc/letsencrypt/live/hrms.company.com/fullchain.pem;
    ssl_certificate_key /etc/letsencrypt/live/hrms.company.com/privkey.pem;
    ssl_protocols TLSv1.2 TLSv1.3;
    ssl_ciphers HIGH:!aNULL:!MD5;
    ssl_prefer_server_ciphers on;
    
    # Security headers
    add_header Strict-Transport-Security "max-age=31536000; includeSubDomains" always;
    add_header X-Frame-Options "SAMEORIGIN" always;
    add_header X-Content-Type-Options "nosniff" always;
    add_header X-XSS-Protection "1; mode=block" always;

    # File upload limit
    client_max_body_size 20M;

    # Proxy to Gunicorn
    location / {
        proxy_pass http://127.0.0.1:8080;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_redirect off;
        
        # Timeouts
        proxy_connect_timeout 60s;
        proxy_send_timeout 60s;
        proxy_read_timeout 60s;
    }

    # Static files (bypass Gunicorn)
    location /static {
        alias /var/www/hrms/static;
        expires 30d;
        add_header Cache-Control "public, immutable";
    }

    # Uploads
    location /uploads {
        alias /var/www/hrms/uploads;
        internal;  # Only accessible via application
    }

    # Logs
    access_log /var/log/nginx/hrms_access.log;
    error_log /var/log/nginx/hrms_error.log;
}
```

---

## Docker Configuration

### docker-compose.yml

```yaml
version: '3.8'

services:
  app:
    build: .
    container_name: hrms_app
    restart: always
    ports:
      - "8080:8080"
    environment:
      - DATABASE_URL=${DATABASE_URL}
      - FLASK_SECRET_KEY=${FLASK_SECRET_KEY}
      - FLASK_DEBUG=${FLASK_DEBUG}
      - EMAIL_ADDRESS=${EMAIL_ADDRESS}
      - EMAIL_PASSWORD=${EMAIL_PASSWORD}
      - HR_EMAIL=${HR_EMAIL}
    volumes:
      - ./uploads:/app/uploads
      - ./static:/app/static
    depends_on:
      - db
    networks:
      - hrms_network

  db:
    image: mysql:8.0
    container_name: hrms_db
    restart: always
    environment:
      MYSQL_ROOT_PASSWORD: ${DB_ROOT_PASSWORD}
      MYSQL_DATABASE: base
      MYSQL_USER: hrms_user
      MYSQL_PASSWORD: ${DB_PASSWORD}
    volumes:
      - mysql_data:/var/lib/mysql
      - ./db_schema_setup.py:/docker-entrypoint-initdb.d/setup.py
    ports:
      - "3306:3306"
    networks:
      - hrms_network

  nginx:
    image: nginx:alpine
    container_name: hrms_nginx
    restart: always
    ports:
      - "80:80"
      - "443:443"
    volumes:
      - ./nginx.conf:/etc/nginx/nginx.conf:ro
      - ./static:/usr/share/nginx/html/static:ro
      - ./certs:/etc/nginx/certs:ro
    depends_on:
      - app
    networks:
      - hrms_network

volumes:
  mysql_data:

networks:
  hrms_network:
    driver: bridge
```

### .env for Docker

```env
# Docker Environment
DATABASE_URL=mysql://hrms_user:secure_password@db:3306/base
DB_ROOT_PASSWORD=root_secure_password
DB_PASSWORD=secure_password

FLASK_SECRET_KEY=your-64-char-secret-key
FLASK_DEBUG=False
FLASK_PORT=8080
FLASK_HOST=0.0.0.0

EMAIL_ADDRESS=hrabmin@company.com
EMAIL_PASSWORD=app-specific-password
HR_EMAIL=hr@company.com
```

---

## Security Configuration

### Password Hashing (Recommended Upgrade)

Currently, passwords are stored in plaintext. **Upgrade to bcrypt:**

1. **Install bcrypt:**
   ```bash
   pip install bcrypt
   ```

2. **Update login.py:**
   ```python
   import bcrypt
   
   # On registration/password change:
   hashed = bcrypt.hashpw(password.encode('utf-8'), bcrypt.gensalt())
   cursor.execute("UPDATE user SET password = %s WHERE ...", (hashed,))
   
   # On login:
   if user and bcrypt.checkpw(password.encode('utf-8'), user['password'].encode('utf-8')):
       # Login successful
   ```

### CORS Configuration (if building API)

```python
from flask_cors import CORS

app = Flask(__name__)
CORS(app, resources={
    r"/*": {
        "origins": ["https://company.com"],
        "methods": ["GET", "POST", "PUT", "DELETE"],
        "allow_headers": ["Content-Type", "Authorization"]
    }
})
```

### Rate Limiting

```python
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address

limiter = Limiter(
    app,
    key_func=get_remote_address,
    default_limits=["200 per day", "50 per hour"]
)

@app.route('/login', methods=['POST'])
@limiter.limit("5 per minute")
def login():
    # Login logic
```

---

## Configuration Checklist

### Development
- [ ] `.env` file created with local settings
- [ ] MySQL database created and accessible
- [ ] Database schema initialized (`python db_schema_setup.py`)
- [ ] Gmail app password generated
- [ ] Debug mode enabled (`FLASK_DEBUG=True`)

### Production
- [ ] Strong `FLASK_SECRET_KEY` generated
- [ ] Debug mode disabled (`FLASK_DEBUG=False`)
- [ ] Production database credentials set
- [ ] HTTPS/SSL configured
- [ ] Firewall rules configured
- [ ] Nginx reverse proxy set up
- [ ] Gunicorn configured
- [ ] Log rotation enabled
- [ ] Backup strategy implemented
- [ ] Monitoring tools configured

---

## Troubleshooting Configuration

### Database Connection Issues

```python
# Test database connection
from config import DB_CONFIG
import mysql.connector

try:
    conn = mysql.connector.connect(**DB_CONFIG)
    print("✅ Database connection successful!")
    conn.close()
except Exception as e:
    print(f"❌ Database error: {e}")
```

### Email Configuration Test

```python
# Test email sending
from login import send_email

if send_email("test@example.com", "Test Email", "This is a test"):
    print("✅ Email sent successfully!")
else:
    print("❌ Email failed!")
```

---

For more information, see:
- [INSTALLATION.md](INSTALLATION.md) - Installation guide
- [DEPLOYMENT.md](DEPLOYMENT.md) - Deployment procedures
- [TROUBLESHOOTING.md](TROUBLESHOOTING.md) - Common issues
