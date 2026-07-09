# HRMS Installation Guide

## Table of Contents
- [System Requirements](#system-requirements)
- [Installation Methods](#installation-methods)
- [Local Development Setup](#local-development-setup)
- [Docker Installation](#docker-installation)
- [Production Setup](#production-setup)
- [Database Setup](#database-setup)
- [Post-Installation](#post-installation)
- [Verification](#verification)

## System Requirements

### Minimum Requirements
- **OS:** Windows 10/11, Ubuntu 20.04+, macOS 12+
- **CPU:** 2 cores
- **RAM:** 4 GB
- **Storage:** 10 GB free space
- **Python:** 3.11 or higher
- **MySQL:** 8.0 or higher

### Recommended Requirements
- **OS:** Ubuntu 22.04 LTS or Windows Server 2019+
- **CPU:** 4+ cores
- **RAM:** 8 GB or more
- **Storage:** 50 GB SSD
- **Python:** 3.11+
- **MySQL:** 8.0+ with optimized configuration

## Installation Methods

### Method 1: Local Development Setup (Recommended for Development)
Best for development and testing.

### Method 2: Docker Installation
Quick setup with containerization.

### Method 3: Production Setup
Secure, optimized setup for production environments.

---

## Local Development Setup

### Step 1: Install Prerequisites

#### Windows
```powershell
# Install Python 3.11+
# Download from https://www.python.org/downloads/

# Install MySQL
# Download from https://dev.mysql.com/downloads/installer/

# Verify installations
python --version
mysql --version
```

#### Ubuntu/Debian
```bash
# Update package list
sudo apt update

# Install Python 3.11+
sudo apt install python3.11 python3.11-venv python3-pip

# Install MySQL
sudo apt install mysql-server mysql-client

# Secure MySQL installation
sudo mysql_secure_installation

# Verify installations
python3.11 --version
mysql --version
```

#### macOS
```bash
# Install Homebrew if not installed
/bin/bash -c "$(curl -fsSL https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh)"

# Install Python
brew install python@3.11

# Install MySQL
brew install mysql

# Start MySQL
brew services start mysql

# Verify
python3.11 --version
mysql --version
```

### Step 2: Clone Repository

```bash
# Clone the repository
git clone <repository-url> hrms
cd hrms

# Or if you have the source already
cd H:\YASH\HRMS\HRMS
```

### Step 3: Create Virtual Environment

```bash
# Create virtual environment
python -m venv env

# Activate virtual environment
# On Windows:
env\Scripts\activate

# On Linux/macOS:
source env/bin/activate
```

### Step 4: Install Dependencies

```bash
# Upgrade pip
python -m pip install --upgrade pip

# Install required packages
pip install -r requirements.txt

# Verify installation
pip list
```

### Step 5: Configure Environment

```bash
# Copy example environment file
cp .env.example .env

# Edit .env file with your settings
# On Windows:
notepad .env

# On Linux/macOS:
nano .env
```

**Configure the following in `.env`:**

```env
# Database Configuration
DATABASE_URL=mysql://root:your_mysql_password@localhost:3306/base

# Flask Configuration
FLASK_SECRET_KEY=generate-a-secure-random-key-here
FLASK_PORT=8080
FLASK_HOST=0.0.0.0
FLASK_DEBUG=True

# Email Configuration (Gmail)
EMAIL_ADDRESS=your-email@gmail.com
EMAIL_PASSWORD=your-app-specific-password
HR_EMAIL=hr@example.com,admin@example.com
```

> **Generate a secure secret key:**
> ```python
> import secrets
> print(secrets.token_hex(32))
> ```

### Step 6: Set Up Database

```bash
# Create database
mysql -u root -p
```

```sql
-- In MySQL prompt
CREATE DATABASE base CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
EXIT;
```

```bash
# Run database setup script
python db_schema_setup.py
```

This script will:
- Create all required tables
- Set up database triggers
- Insert default admin and user accounts
- Initialize the schema

### Step 7: Run the Application

```bash
# Start development server
python run.py
```

The application should now be running at:
- **URL:** http://localhost:8080
- **Login page:** http://localhost:8080/

---

## Docker Installation

### Prerequisites
- Docker Desktop (Windows/macOS) or Docker Engine (Linux)
- Docker Compose

### Step 1: Install Docker

#### Windows/macOS
1. Download Docker Desktop from https://www.docker.com/products/docker-desktop
2. Install and start Docker Desktop
3. Verify: `docker --version`

#### Linux
```bash
# Install Docker
curl -fsSL https://get.docker.com -o get-docker.sh
sudo sh get-docker.sh

# Start Docker
sudo systemctl start docker
sudo systemctl enable docker

# Add user to docker group
sudo usermod -aG docker $USER

# Verify
docker --version
```

### Step 2: Configure Environment

```bash
# Create .env file
cp .env.example .env

# Edit configuration
nano .env
```

### Step 3: Build and Run

```bash
# Build Docker image
docker build -t hrms:latest .

# Run with Docker Compose
docker-compose up -d

# Or run individual container
docker run -d \
  --name hrms \
  -p 8080:8080 \
  --env-file .env \
  hrms:latest
```

### Step 4: Initialize Database

```bash
# Access container
docker exec -it hrms bash

# Run database setup
python db_schema_setup.py

# Exit container
exit
```

### Step 5: Access Application

- **URL:** http://localhost:8080

### Docker Management Commands

```bash
# View logs
docker-compose logs -f

# Stop application
docker-compose down

# Restart application
docker-compose restart

# Rebuild image
docker-compose build --no-cache
```

---

## Production Setup

### Step 1: Prepare Server

```bash
# Update system
sudo apt update && sudo apt upgrade -y

# Install required packages
sudo apt install -y python3.11 python3.11-venv python3-pip \
  nginx mysql-server git supervisor ufw
```

### Step 2: Secure MySQL

```bash
# Run security script
sudo mysql_secure_installation

# Create database and user
sudo mysql
```

```sql
CREATE DATABASE base CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
CREATE USER 'hrms_user'@'localhost' IDENTIFIED BY 'strong_password_here';
GRANT ALL PRIVILEGES ON base.* TO 'hrms_user'@'localhost';
FLUSH PRIVILEGES;
EXIT;
```

### Step 3: Deploy Application

```bash
# Create app directory
sudo mkdir -p /var/www/hrms
cd /var/www/hrms

# Clone repository
sudo git clone <repository-url> .

# Set permissions
sudo chown -R www-data:www-data /var/www/hrms

# Create virtual environment
sudo -u www-data python3.11 -m venv env
sudo -u www-data env/bin/pip install -r requirements.txt
```

### Step 4: Configure Environment

```bash
# Create production .env
sudo nano /var/www/hrms/.env
```

```env
DATABASE_URL=mysql://hrms_user:strong_password_here@localhost:3306/base
FLASK_SECRET_KEY=production-secret-key-64-characters-long
FLASK_PORT=8080
FLASK_HOST=127.0.0.1
FLASK_DEBUG=False
```

### Step 5: Initialize Database

```bash
sudo -u www-data /var/www/hrms/env/bin/python db_schema_setup.py
```

### Step 6: Configure Gunicorn

Create `/var/www/hrms/gunicorn_config.py`:

```python
bind = "127.0.0.1:8080"
workers = 4
worker_class = "sync"
worker_connections = 1000
timeout = 30
keepalive = 2
errorlog = "/var/log/hrms/error.log"
accesslog = "/var/log/hrms/access.log"
loglevel = "info"
```

### Step 7: Configure Supervisor

Create `/etc/supervisor/conf.d/hrms.conf`:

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

```bash
# Create log directory
sudo mkdir -p /var/log/hrms
sudo chown www-data:www-data /var/log/hrms

# Reload supervisor
sudo supervisorctl reread
sudo supervisorctl update
sudo supervisorctl start hrms
```

### Step 8: Configure Nginx

Create `/etc/nginx/sites-available/hrms`:

```nginx
server {
    listen 80;
    server_name your-domain.com;

    client_max_body_size 20M;

    location / {
        proxy_pass http://127.0.0.1:8080;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
    }

    location /static {
        alias /var/www/hrms/static;
        expires 30d;
    }
}
```

```bash
# Enable site
sudo ln -s /etc/nginx/sites-available/hrms /etc/nginx/sites-enabled/
sudo nginx -t
sudo systemctl reload nginx
```

### Step 9: Configure Firewall

```bash
# Allow SSH, HTTP, HTTPS
sudo ufw allow 22/tcp
sudo ufw allow 80/tcp
sudo ufw allow 443/tcp
sudo ufw enable
```

### Step 10: SSL Certificate (Optional but Recommended)

```bash
# Install Certbot
sudo apt install certbot python3-certbot-nginx

# Get certificate
sudo certbot --nginx -d your-domain.com

# Auto-renewal test
sudo certbot renew --dry-run
```

---

## Database Setup

### Manual Database Setup

If `db_schema_setup.py` fails, you can set up manually:

```bash
# Connect to MySQL
mysql -u root -p

# Create database
CREATE DATABASE base CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
USE base;

# Import schema (if you have SQL dump)
SOURCE /path/to/schema.sql;
```

### Database Tables Created

The setup script creates the following tables:
- `user` - Authentication
- `emp_info` - Employee information
- `doj` - Date of joining records
- `status` - Employee status
- `attendance` - Attendance records
- `leave_application` - Leave requests
- `leave_summary` - Leave balances
- `salary` - Salary records
- `b_salary` - Base salary
- `incentive` - Incentive data
- `incentive_pending` - Pending incentives
- `algo` - Algo allocations
- `mistake` - Mistakes log
- `reddot` - Red dot penalties

---

## Post-Installation

### Change Default Credentials

```bash
# Login as admin
# Navigate to user management
# Change passwords for:
# - admin@gmail.com
# - yash.verma@megaserve.tech
```

### Configure Email

Setup Gmail App Password:
1. Enable 2FA on Gmail
2. Go to: https://myaccount.google.com/apppasswords
3. Create app password for "Mail"
4. Update `.env` with the password

### Create First Employee

1. Login as admin
2. Navigate to Employee Management
3. Add employee with all details
4. Create corresponding user account

---

## Verification

### Health Checks

```bash
# Check if application is running
curl http://localhost:8080/

# Check database connection
python -c "from config import DB_CONFIG; import mysql.connector; mysql.connector.connect(**DB_CONFIG).close(); print('✅ Database OK')"

# Check logs
tail -f /var/log/hrms/error.log
```

### Test Login

1. Open browser: http://localhost:8080
2. Login with admin credentials
3. Verify dashboard loads
4. Check all menu items

### Test Features

- ✅ Employee creation
- ✅ Attendance marking
- ✅ Leave application
- ✅ File upload (incentive/salary)

---

## Troubleshooting Installation

### Python Version Issues
```bash
# Check Python version
python --version

# Use specific version
python3.11 -m venv env
```

### MySQL Connection Failed
```bash
# Check MySQL is running
sudo systemctl status mysql

# Test connection
mysql -u root -p -e "SELECT 1;"
```

### Port Already in Use
```bash
# Check what's using port 8080
# Windows:
netstat -ano | findstr :8080

# Linux:
lsof -i :8080

# Change port in .env
FLASK_PORT=8081
```

### Permission Errors
```bash
# Fix ownership
sudo chown -R $USER:$USER /path/to/hrms

# Fix permissions
chmod -R 755 /path/to/hrms
```

---

## Next Steps

After installation:
- Read [CONFIGURATION.md](CONFIGURATION.md) for system configuration
- Check [USER_GUIDE.md](USER_GUIDE.md) for usage instructions
- Review [SECURITY.md](SECURITY.md) for security best practices
- See [TROUBLESHOOTING.md](TROUBLESHOOTING.md) for common issues

---

**Installation complete! 🎉**
