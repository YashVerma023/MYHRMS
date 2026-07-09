# HRMS Deployment Guide

> Production deployment guide for the HRMS system

## Table of Contents
- [Deployment Options](#deployment-options)
- [Server Preparation](#server-preparation)
- [Database Setup](#database-setup)
- [Application Deployment](#application-deployment)
- [Web Server Configuration](#web-server-configuration)
- [SSL/TLS Setup](#ssltls-setup)
- [Monitoring & Maintenance](#monitoring--maintenance)

---

## Deployment Options

### Option 1: Traditional VM/VPS (Recommended)
- Ubuntu 22.04 LTS server
- Nginx + Gunicorn
- MySQL 8.0
- Supervisor for process management

### Option 2: Docker Deployment
- Docker + Docker Compose
- Containerized application
- Easier scaling

### Option 3: Cloud Platform
- Google Cloud Platform (App Engine / Cloud Run)
- AWS (EC2 / ECS / Elastic Beanstalk)
- Azure (App Service)

---

## Server Preparation

### Minimum Requirements
- **CPU:** 2 cores
- **RAM:** 4 GB
- **Storage:** 20 GB
- **OS:** Ubuntu 22.04 LTS (recommended)

### Recommended Requirements
- **CPU:** 4+ cores
- **RAM:** 8 GB+
- **Storage:** 50 GB SSD
- **OS:** Ubuntu 22.04 LTS

### Initial Server Setup

```bash
# Update system
sudo apt update && sudo apt upgrade -y

# Install required packages
sudo apt install -y python3.11 python3.11-venv python3-pip \
  mysql-server nginx git supervisor certbot python3-certbot-nginx \
  ufw fail2ban

# Configure firewall
sudo ufw allow 22/tcp   # SSH
sudo ufw allow 80/tcp   # HTTP
sudo ufw allow 443/tcp  # HTTPS
sudo ufw enable

# Start services
sudo systemctl start mysql nginx supervisor
sudo systemctl enable mysql nginx supervisor
```

---

## Database Setup

### Install and Configure MySQL

```bash
# Secure MySQL installation
sudo mysql_secure_installation

# Login to MySQL
sudo mysql -u root -p
```

### Create Database and User

```sql
-- Create database
CREATE DATABASE base CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;

-- Create user
CREATE USER 'hrms_prod'@'localhost' IDENTIFIED BY 'STRONG_PASSWORD_HERE';

-- Grant privileges
GRANT ALL PRIVILEGES ON base.* TO 'hrms_prod'@'localhost';
FLUSH PRIVILEGES;

-- Verify
SHOW DATABASES;
SELECT user, host FROM mysql.user;

EXIT;
```

### Optimize MySQL Configuration

```bash
sudo nano /etc/mysql/mysql.conf.d/mysqld.cnf
```

Add/modify:
```ini
[mysqld]
# Performance
innodb_buffer_pool_size = 2G
innodb_log_file_size = 512M
max_connections = 200

# Query cache
query_cache_size = 128M
query_cache_type = 1

# Logs
slow_query_log = 1
slow_query_log_file = /var/log/mysql/slow.log
long_query_time = 2
```

Restart MySQL:
```bash
sudo systemctl restart mysql
```

---

## Application Deployment

### 1. Create Application Directory

```bash
# Create directory
sudo mkdir -p /var/www/hrms
cd /var/www/hrms

# Clone repository
sudo git clone <REPOSITORY_URL> .

# Set ownership
sudo chown -R www-data:www-data /var/www/hrms
```

### 2. Set Up Virtual Environment

```bash
# Create virtual environment
sudo -u www-data python3.11 -m venv env

# Activate environment
sudo -u www-data /var/www/hrms/env/bin/pip install --upgrade pip

# Install dependencies
sudo -u www-data /var/www/hrms/env/bin/pip install -r requirements.txt
```

### 3. Configure Environment

```bash
# Create .env file
sudo -u www-data nano /var/www/hrms/.env
```

Add production configuration:
```env
# Database
DATABASE_URL=mysql://hrms_prod:STRONG_PASSWORD@localhost:3306/base

# Flask
FLASK_SECRET_KEY=GENERATE_SECURE_64_CHAR_STRING_HERE
FLASK_PORT=8080
FLASK_HOST=127.0.0.1
FLASK_DEBUG=False

# Email
EMAIL_ADDRESS=noreply@company.com
EMAIL_PASSWORD=app_specific_password
HR_EMAIL=hr@company.com,admin@company.com
```

> **Generate SECRET_KEY:**
> ```python
> import secrets
> print(secrets.token_hex(32))
> ```

### 4. Initialize Database

```bash
# Run database setup
sudo -u www-data /var/www/hrms/env/bin/python db_schema_setup.py

# Verify tables created
mysql -u hrms_prod -p base -e "SHOW TABLES;"
```

### 5. Configure Gunicorn

Create `gunicorn_config.py`:

```bash
sudo nano /var/www/hrms/gunicorn_config.py
```

Add configuration:
```python
import multiprocessing

# Bind to localhost (Nginx will proxy)
bind = "127.0.0.1:8080"

# Workers
workers = multiprocessing.cpu_count() * 2 + 1
worker_class = "sync"
worker_connections = 1000
timeout = 60
keepalive = 2

# Logging
accesslog = "/var/log/hrms/access.log"
errorlog = "/var/log/hrms/error.log"
loglevel = "info"

# Process
proc_name = "hrms"
pidfile = "/var/run/hrms.pid"
user = "www-data"
group = "www-data"
```

### 6. Create Log Directory

```bash
sudo mkdir -p /var/log/hrms
sudo chown www-data:www-data /var/log/hrms
```

---

## Web Server Configuration

### Configure Supervisor

Create supervisor configuration:

```bash
sudo nano /etc/supervisor/conf.d/hrms.conf
```

Add:
```ini
[program:hrms]
command=/var/www/hrms/env/bin/gunicorn -c /var/www/hrms/gunicorn_config.py run:app
directory=/var/www/hrms
user=www-data
autostart=true
autorestart=true
redirect_stderr=true
stdout_logfile=/var/log/hrms/supervisor.log
environment=PATH="/var/www/hrms/env/bin"
```

Apply configuration:
```bash
sudo supervisorctl reread
sudo supervisorctl update
sudo supervisorctl start hrms

# Check status
sudo supervisorctl status hrms
```

### Configure Nginx

Create Nginx site configuration:

```bash
sudo nano /etc/nginx/sites-available/hrms
```

Add configuration:
```nginx
server {
    listen 80;
    server_name hrms.company.com www.hrms.company.com;

    # Security headers
    add_header X-Frame-Options "SAMEORIGIN" always;
    add_header X-Content-Type-Options "nosniff" always;
    add_header X-XSS-Protection "1; mode=block" always;

    # File upload limit
    client_max_body_size 20M;

    # Logging
    access_log /var/log/nginx/hrms_access.log;
    error_log /var/log/nginx/hrms_error.log;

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

    # Static files
    location /static {
        alias /var/www/hrms/static;
        expires 30d;
        add_header Cache-Control "public, immutable";
    }

    # Uploads (protected)
    location /uploads {
        internal;
        alias /var/www/hrms/uploads;
    }
}
```

Enable site:
```bash
sudo ln -s /etc/nginx/sites-available/hrms /etc/nginx/sites-enabled/
sudo nginx -t
sudo systemctl reload nginx
```

---

## SSL/TLS Setup

### Install Let's Encrypt SSL

```bash
# Install Certbot (if not already installed)
sudo apt install certbot python3-certbot-nginx -y

# Obtain certificate
sudo certbot --nginx -d hrms.company.com -d www.hrms.company.com

# Follow prompts:
# - Enter email address
# - Agree to terms
# - Choose redirect option (2 - Redirect HTTP to HTTPS)

# Test auto-renewal
sudo certbot renew --dry-run
```

### Auto-Renewal Setup

Certbot automaticallysets up a renewal timer. Verify:

```bash
sudo systemctl status certbot.timer
```

Manual renewal (if needed):
```bash
sudo certbot renew
sudo systemctl reload nginx
```

---

## Monitoring & Maintenance

### Set Up Log Rotation

```bash
sudo nano /etc/logrotate.d/hrms
```

Add:
```
/var/log/hrms/*.log {
    daily
    rotate 14
    compress
    delaycompress
    notifempty
    create 0640 www-data www-data
    sharedscripts
    postrotate
        supervisorctl restart hrms > /dev/null
    endscript
}
```

### Database Backups

Create backup script:

```bash
sudo nano /usr/local/bin/backup-hrms-db.sh
```

Add:
```bash
#!/bin/bash
BACKUP_DIR="/var/backups/hrms"
DATE=$(date +%Y%m%d_%H%M%S)
MYSQL_USER="hrms_prod"
MYSQL_PASS="PASSWORD"
MYSQL_DB="base"

mkdir -p $BACKUP_DIR

# Backup database
mysqldump -u $MYSQL_USER -p$MYSQL_PASS $MYSQL_DB | gzip > $BACKUP_DIR/hrms_$DATE.sql.gz

# Remove backups older than 30 days
find $BACKUP_DIR -type f -mtime +30 -delete

echo "Backup completed: hrms_$DATE.sql.gz"
```

Make executable:
```bash
sudo chmod +x /usr/local/bin/backup-hrms-db.sh
```

Schedule daily backup:
```bash
sudo crontab -e
```

Add:
```
0 2 * * * /usr/local/bin/backup-hrms-db.sh >> /var/log/hrms/backup.log 2>&1
```

### Application Monitoring

Install monitoring tools:

```bash
# htop for system monitoring
sudo apt install htop

# Monitor system
htop

# Monitor logs in real-time
tail -f /var/log/hrms/error.log
tail -f /var/log/nginx/hrms_error.log

# Check Gunicorn processes
ps aux | grep gunicorn

# Monitor Supervisor
sudo supervisorctl status
```

### Health Check Script

Create health check:

```bash
sudo nano /usr/local/bin/hrms-healthcheck.sh
```

Add:
```bash
#!/bin/bash

# Check if application responds
HTTP_CODE=$(curl -s -o /dev/null -w "%{http_code}" http://localhost:8080/)

if [ "$HTTP_CODE" != "200" ] && [ "$HTTP_CODE" != "302" ]; then
    echo "ALERT: HRMS not responding (HTTP $HTTP_CODE)"
    # Restart application
    supervisorctl restart hrms
    # Send alert email (configure sendmail)
    echo "HRMS restarted at $(date)" | mail -s "HRMS Alert" admin@company.com
fi
```

Schedule check every 5 minutes:
```bash
sudo crontab -e
```

Add:
```
*/5 * * * * /usr/local/bin/hrms-healthcheck.sh
```

---

## Deployment Checklist

### Pre-Deployment
- [ ] Server provisioned and secured
- [ ] Domain DNS configured
- [ ] MySQL installed and configured
- [ ] Application code reviewed and tested
- [ ] Environment variables configured
- [ ] SSL certificate configured

### Deployment
- [ ] Code deployed to server
- [ ] Virtual environment created
- [ ] Dependencies installed
- [ ] Database initialized
- [ ] Gunicorn configured
- [ ] Supervisor configured
- [ ] Nginx configured
- [ ] SSL enabled

### Post-Deployment
- [ ] Application accessible via HTTPS
- [ ] Login functionality working
- [ ] Database connections successful
- [ ] Email notifications working
- [ ] File uploads functional
- [ ] Logs being written
- [ ] Backups scheduled
- [ ] Monitoring configured
- [ ] Load testing completed

### Security
- [ ] Firewall configured
- [ ] Fail2ban enabled
- [ ] Strong passwords set
- [ ] Debug mode disabled
- [ ] Secret key changed
- [ ] Database user has minimal privileges
- [ ] File permissions correct
- [ ] Security headers configured

---

## Troubleshooting Deployment

### Application Won't Start

Check logs:
```bash
sudo tail -f /var/log/hrms/error.log
sudo tail -f /var/log/supervisor/hrms.log
```

Common issues:
- Import errors → Check Python path
- Permission denied → Fix ownership/permissions
- Port in use → Change port or kill process

### 502 Bad Gateway

```bash
# Check if Gunicorn is running
sudo supervisorctl status hrms

# Restart if needed
sudo supervisorctl restart hrms

# Check Nginx configuration
sudo nginx -t

# Reload Nginx
sudo systemctl reload nginx
```

### Database Connection Issues

```bash
# Test database connection
mysql -u hrms_prod -p base -e "SELECT 1;"

# Check DATABASE_URL in .env
cat /var/www/hrms/.env | grep DATABASE_URL
```

---

## Updating the Application

### Standard Update Process

```bash
# 1. Backup database
/usr/local/bin/backup-hrms-db.sh

# 2. Pull latest code
cd /var/www/hrms
sudo -u www-data git pull origin main

# 3. Update dependencies
sudo -u www-data /var/www/hrms/env/bin/pip install -r requirements.txt --upgrade

# 4. Run migrations (if any)
sudo -u www-data /var/www/hrms/env/bin/python db_migrate.py

# 5. Restart application
sudo supervisorctl restart hrms

# 6. Verify
curl -I https://hrms.company.com
```

### Rollback Procedure

```bash
# 1. Revert code
sudo -u www-data git revert HEAD
# or
sudo -u www-data git reset --hard <previous-commit-hash>

# 2. Restore database (if needed)
gunzip < /var/backups/hrms/hrms_YYYYMMDD.sql.gz | mysql -u hrms_prod -p base

# 3. Restart
sudo supervisorctl restart hrms
```

---

## Production Optimization

### MySQL Tuning

```bash
# Install MySQL Tuner
sudo apt install mysqltuner

# Run tuner
sudo mysqltuner

# Apply recommendations
```

### Enable Gzip Compression

Add to Nginx config:
```nginx
gzip on;
gzip_vary on;
gzip_types text/plain text/css application/json application/javascript text/xml;
gzip_min_length 1000;
```

### Enable HTTP/2

```nginx
listen 443 ssl http2;
```

---

##Conclusion

Your HRMS application is now deployed in production! 

For issues, see:
- [TROUBLESHOOTING.md](TROUBLESHOOTING.md)
- [CONFIGURATION.md](CONFIGURATION.md)
- [INSTALLATION.md](INSTALLATION.md)

**Support:** hr@megaserve.tech
