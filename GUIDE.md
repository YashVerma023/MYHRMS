# HRMS - Complete Guide

**MegaServeTech Human Resource Management System**  
Version 1.0 | © 2026 MegaServeTech

---

## 📑 Quick Navigation

- [System Overview](#system-overview)
- [Quick Start](#quick-start)
- [Installation](#installation)
- [Configuration](#configuration)
- [User Guide](#user-guide)
- [Admin Features](#admin-features)
- [Database Schema](#database-schema)
- [API Reference](#api-reference)
- [Troubleshooting](#troubleshooting)

---

## System Overview

### What is HRMS?

A comprehensive, production-ready Human Resource Management System built with Flask and MySQL, designed to streamline employee management, attendance tracking, leave management, payroll processing, and performance monitoring.

### Key Features

✅ **Employee Management** - Complete lifecycle management  
✅ **Attendance Tracking** - Daily attendance with calendar view  
✅ **Leave Management** - Application, approval, balance tracking  
✅ **Salary Processing** - Base salary + incentives + algo  
✅ **Incentive Management** - Performance-based calculations  
✅ **Algo Management** - Algorithm allocation tracking  
✅ **Manager Dashboard** - Team management capabilities  
✅ **Red Dot System** - Mistake and penalty tracking  
✅ **Email Notifications** - Automated workflows  

### Technology Stack

- **Backend:** Python 3.11+ with Flask 3.1.1
- **Database:** MySQL 8.0+
- **Authentication:** Session-based with role-based access
- **Email:** SMTP (Gmail)
- **File Processing:** pandas, openpyxl for Excel uploads

### User Roles

1. **Admin** - Full system access, employee management, approvals
2. **Manager** - Team management, subordinate tracking
3. **User** - Personal dashboard, leave applications, attendance view

---

## Quick Start

### Prerequisites

- Python 3.11 or higher
- MySQL 8.0 or higher
- pip (Python package manager)

### Installation (5 Minutes)

```bash
# 1. Navigate to project directory
cd c:\Users\ADMIN\Downloads\HRMSTesting

# 2. Install dependencies
pip install -r requirements.txt

# 3. Configure environment (.env file must exist with database credentials)

# 4. Initialize database
python db_schema_setup.py

# 5. Run application
python run.py
```

**Access:** http://localhost:8080

### Default Credentials

**Admin:**
- Email: admin@gmail.com
- Password: admin987

**User (Sample):**
- Email: yash.verma@megaserve.tech
- Password: user123

**Manager:**
- ops@megaserve.tech → OPS001
- dt@megaserve.tech → DT001
- tech@megaserve.tech → TECH001
- bt@megaserve.tech → BT001

> ⚠️ **Security:** Change default passwords immediately after first login!

---

## Installation

### Windows Installation

#### Step 1: Install Python & MySQL

```powershell
# Download and install Python 3.11+ from python.org
# Download and install MySQL 8.0+ from mysql.com

# Verify installations
python --version
mysql --version
```

#### Step 2: Setup Project

```powershell
# Navigate to project
cd c:\Users\ADMIN\Downloads\HRMSTesting

# Create virtual environment (optional but recommended)
python -m venv .venv
.venv\Scripts\activate

# Install dependencies
pip install -r requirements.txt
```

#### Step 3: Configure Database

```powershell
# Create MySQL database
mysql -u root -p
```

```sql
CREATE DATABASE base CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
EXIT;
```

#### Step 4: Configure Environment

Edit `.env` file with your settings:

```env
# Database Configuration
DATABASE_URL=mysql://root:your_password@localhost:3306/base

# Flask Configuration
FLASK_SECRET_KEY=your-secure-random-key-here
FLASK_PORT=8080
FLASK_HOST=0.0.0.0
FLASK_DEBUG=True

# Email Configuration (Gmail)
EMAIL_ADDRESS=hradmin@megaserve.tech
EMAIL_PASSWORD=your-app-specific-password
HR_EMAIL=hr@megaserve.tech
```

#### Step 5: Initialize Database

```powershell
# Run database setup script
python db_schema_setup.py
```

This creates all tables, triggers, and default users.

#### Step 6: Start Application

```powershell
# Run the application
python run.py
```

Application runs at: **http://localhost:8080**

### Linux/Ubuntu Installation

```bash
# Update system
sudo apt update && sudo apt upgrade -y

# Install Python 3.11+
sudo apt install python3.11 python3.11-venv python3-pip

# Install MySQL
sudo apt install mysql-server mysql-client
sudo mysql_secure_installation

# Clone/navigate to project
cd /path/to/hrms

#  Create virtual environment
python3.11 -m venv env
source env/bin/activate

# Install dependencies
pip install -r requirements.txt

# Create database
sudo mysql
CREATE DATABASE base CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
EXIT;

# Configure .env file
nano .env

# Initialize database
python db_schema_setup.py

# Run application
python run.py
```

---

## Configuration

### Environment Variables (.env)

#### Database Settings

```env
DATABASE_URL=mysql://user:password@host:port/database
```

Alternative format for Cloud SQL:
```env
DB_USER=your_user
DB_PASS=your_password
DB_NAME=base
INSTANCE_CONNECTION_NAME=project:region:instance
```

#### Flask Settings

```env
FLASK_SECRET_KEY=generate-secure-64-char-key
FLASK_PORT=8080
FLASK_HOST=0.0.0.0
FLASK_DEBUG=False  # Set to False in production!
```

Generate secret key:
```python
import secrets
print(secrets.token_hex(32))
```

#### Email Settings (Gmail)

```env
EMAIL_ADDRESS=your-email@gmail.com
EMAIL_PASSWORD=your-16-char-app-password
HR_EMAIL=hr@example.com,admin@example.com
```

To get Gmail app password:
1. Enable 2FA on Gmail account
2. Go to: https://myaccount.google.com/apppasswords
3. Create app password for "Mail"
4. Copy 16-character password to .env

### File Structure

```
HRMSTesting/
├── app.py                  # Main application (170KB, all routes)
├── run.py                  # Entry point
├── config.py               # Configuration loader
├── db_schema_setup.py      # Database initialization
├── requirements.txt        # Python dependencies
├── .env                    # Environment variables
│
├── templates/              # HTML templates
│   ├── login.html
│   ├── reset_password.html
│   ├── Admin/              # Admin panel templates
│   ├── Manager/            # Manager panel templates
│   └── User/               # User panel templates
│
├── static/                 # CSS, JS, images
│   ├── modern-ui.css
│   ├── Admin/
│   ├── Manager/
│   └── User/
│
└── uploads/                # File upload directory
```

---

## User Guide

### First Time Login

1. Open browser → http://localhost:8080
2. Enter email and password
3. Click "Login"

### Password Reset

1. Click "Forgot Password" on login page
2. Enter your email
3. Check email for 6-digit OTP (expires in 15 min)
4. Enter OTP and new password
5. Click "Reset Password"

---

## Admin Features

### Dashboard Overview

Access: Admin Login → Dashboard

**Displays:**
- Today's attendance summary (P/L/HD/HO counts)
- Monthly leave applications
- Pending leave requests
- Previous month salary total
- Previous month algo allocation
- Tuesday/Thursday leave statistics

### Employee Management

#### Add New Employee

1. Navigate to **Employees** → **Add Employee**
2. Fill required fields:
   - Employee Code (e.g., VTY00010)
   - Full Name
   - Company
   - Date of Joining
   - Department
   - Position
   - Official Email
   - Contact Number
3. Fill optional fields:
   - DOB, PAN, Aadhar
   - Personal email & contact
   - Bank details (Name, Account No, IFSC)
4. Click **Save**

#### Search & Filter

- Use search box to filter by code, name, department, company
- Real-time results

#### Update Employee

1. Find employee in list
2. Click **Edit**
3. Modify fields
4. Click **Update**

> Changing emp_code updates all related records automatically

#### Delete Employees

1. Select employees using checkboxes
2. Click **Delete Selected**
3. Confirm deletion

### Attendance Management

#### Mark Daily Attendance

1. Go to **Attendance** → **Mark Attendance**
2. Select date (defaults to today)
3. For each employee, select:
   - **P** - Present
   - **L** - Leave
   - **HD** - Half Day
   - **HO** - Holiday
4. Click **Submit Attendance**

#### View Monthly Summary

1. **Attendance** → **View Attendance**
2. Select Month and Year
3. View summary table:
   - Employee details
   - Present days
   - Leave days
   - Half days
   - Holidays

#### View Individual Attendance

1. Click employee name in summary
2. See calendar view with color-coded days
3. View monthly statistics

### Leave Management

#### View Pending Requests

**Leave Management** page shows:
- Employee details
- Leave dates (from → to)
- Leave type (Casual/Sick)
- Day type (Full/Half)
- Reason
- Applied date

#### Approve/Reject Leaves

**Method 1: Email (Quick)**
1. Receive email notification
2. Click "Approve" or "Reject" button
3. Action applied instantly
4. Employee receives notification

**Method 2: Dashboard**
1. Go to **Leave Management**
2. Find request
3. Click **Approve** or **Reject**
4. Employee notified via email

#### Manage Leave Balances

1. **Leave** → **Leave Balance**
2. Select Month and Year
3. View/edit for each employee:
   - Opening Balance
   - Leaves Accrued (1, 1, 2 pattern)
   - Leaves Taken
   - Closing Balance
   - LWP (Leave Without Pay)
4. Make adjustments
5. **Save Changes**

**Leave Accrual Pattern:** 1 leave, 1 leave, 2 leaves (repeating cycle based on joining month)

### Salary Management

#### Upload Salary Data

1. **Salary Management**
2. **Download Template**
3. Fill Excel with:
   - Employee Code, Name, Company
   - Year, Month
   - Base Salary
   - Incentive, Incentive Description
   - Algo, Algo Description
   - Final Salary
4. **Upload Salary File**
5. Select file → Submit

> Duplicate month/year data is rejected

#### View Salary Reports

1. Select Year and Month
2. View salary breakdown for all employees
3. Export or print

#### Manage Base Salaries

1. **Salary** → **Base Salary**
2. Click **Edit** next to employee
3. Enter new base salary
4. Save (Default: ₹25,000)

### Incentive Management

#### Upload Incentive Data

1. **Incentive Management**
2. Download template
3. Fill Excel:
   - Employee details
   - Bonus Average & Amount
   - Red Dot count & deduction
   - NISM Certificate (Yes/No)
   - NISM Amount
   - Final Amount
   - Remarks
4. Upload file

**Calculation:**
```
final_amount = bonus_amount - red_dot_deduction + nism_amount
```

### Algo Management

1. **Algo Management**
2. Upload Excel template with:
   - Amount Allocated
   - Return Amount
   - Month/Year
3. Track performance

### Mistake & Red Dot Tracking

#### Log Mistake

1. **Mistakes** → **Add Mistake**
2. Fill form:
   - Select Employee
   - Date
   - Mistake Type (Red Dot/Algo)
   - Financial Impact
   - Remarks
3. Submit

> Red dots auto-added to penalty table

#### Manage Red Dots

1. **Red Dot Management**
2. View penalty list
3. Edit values
4. Add remarks

---

## User Features

### Personal Dashboard

**Access:** User Login → Dashboard

**View:**
- Monthly attendance summary
- Leaves applied this month
- Last month's incentive
- Last month's salary

### View Profile

1. Click **Profile** or **Employee Info**
2. View complete details:
   - Personal information
   - Contact details
   - Bank information
   - Employment details

> Users cannot edit their own profile. Contact HR for changes.

### View Attendance

1. **My Attendance**
2. Select Month and Year
3. View calendar with color-coded attendance

**Color Legend:**
- 🟢 Green = Present (P)
- 🔴 Red = Leave (L)
- 🟡 Yellow = Half Day (HD)
- 🔵 Blue = Holiday (HO)

### Apply for Leave

1. **Leave** → **Apply Leave**
2. Fill application:
   - From Date
   - To Date (same for single day)
   - Leave Type: Casual or Sick
   - Day Type: Full Day or Half Day
   - Reason
3. **Submit Application**

**What Happens:**
1. You receive confirmation email
2. HR receives notification with approve/reject buttons
3. You get email when HR acts
4. Status updates in leave history

### Check Leave Balance

1. **Leave** section
2. View current month:
   - Opening Balance
   - Leaves Accrued
   - Leaves Taken
   - Updated Balance

**Calculation:** `Balance = Opening + Accrued - Taken`

### View Salary & Incentive

1. **Insights**
2. Select Month and Year
3. View breakdown:
   - Base Salary
   - Incentive details
   - Algo allocation
   - Final salary

---

## Database Schema

### Database Configuration

- **Name:** `base`
- **Charset:** `utf8mb4`
- **Collation:** `utf8mb4_unicode_ci`
- **Engine:** InnoDB

### Core Tables

#### 1. user (Authentication)

```sql
CREATE TABLE user (
    emp_code VARCHAR(20) PRIMARY KEY,
    emp_name VARCHAR(100) NOT NULL,
    pmail VARCHAR(100),              -- Personal/login email
    Role VARCHAR(100),               -- 'admin', 'manager', or 'user'
    password VARCHAR(250)
);
```

**Default Accounts:**
- admin / admin987
- VTY00003 / user123

> ⚠️ **Security Note:** Passwords currently plaintext. Implement bcrypt hashing!

#### 2. emp_info (Employee Information)

```sql
CREATE TABLE emp_info (
    emp_code VARCHAR(20) PRIMARY KEY,
    emp_name VARCHAR(100) NOT NULL,
    company VARCHAR(100),
    doj DATE,
    department VARCHAR(50),
    position VARCHAR(50),
    mail VARCHAR(100),               -- Official email
    contact VARCHAR(20),
    dob DATE,
    pan VARCHAR(20),
    aadhar VARCHAR(20),
    pmail VARCHAR(100),              -- Personal email
    pcontact VARCHAR(20),
    bankname VARCHAR(100),
    account_no VARCHAR(30),
    ifsc_code VARCHAR(20)
);
```

#### 3. doj (Date of Joining Details)

```sql
CREATE TABLE doj (
    emp_code VARCHAR(20) PRIMARY KEY,
    emp_name VARCHAR(100),
    doj DATE,
    c_doj DATE,                      -- Calculated DOJ (1st of month)
    ins_start DATE,                  -- Incentive start (c_doj + 3 months)
    algo_start DATE,                 -- Algo start (c_doj + 6 months)
    current_algo_allocation INT DEFAULT 200000,
    last_algo_paid_date DATE
);
```

**Business Logic:**
- If DOJ day ≤ 15: c_doj = 1st of same month
- If DOJ day > 15: c_doj = 1st of next month
- ins_start = c_doj + 3 months
- algo_start = c_doj + 6 months

#### 4. status (Employee Status)

```sql
CREATE TABLE status (
    emp_code VARCHAR(20) PRIMARY KEY,
    emp_name VARCHAR(100),
    doj DATE,
    c_doj DATE,
    l_doj DATE,                      -- Last DOJ for leave calculation
    status ENUM('Active','Inactive') DEFAULT 'Active'
);
```

**Auto-updated** via triggers from emp_info and doj

#### 5. attendance (Daily Attendance)

```sql
CREATE TABLE attendance (
    emp_code VARCHAR(20),
    emp_name VARCHAR(100),
    Date DATE,
    Status VARCHAR(20),              -- 'P', 'L', 'HD', 'HO'
    Month VARCHAR(10),               -- 'January', 'February', etc.
    Year INT
);
```

**Status Codes:**
- **P** = Present
- **L** = Leave
- **HD** = Half Day
- **HO** = Holiday

#### 6. leave_application (Leave Requests)

```sql
CREATE TABLE leave_application (
    id INT AUTO_INCREMENT PRIMARY KEY,
    emp_code VARCHAR(10) NOT NULL,
    emp_name VARCHAR(100) NOT NULL,
    month_year VARCHAR(7) NOT NULL,  -- 'YYYY-MM'
    leave_count INT NOT NULL,         -- Can be 0.5 for half-day
    from_date DATE NOT NULL,
    to_date DATE NOT NULL,
    leave_type ENUM('Casual', 'Sick') NOT NULL,
    day_type ENUM('Full Day', 'Half Day') NOT NULL,
    reason TEXT,
    status ENUM('Pending', 'Approved', 'Rejected') DEFAULT 'Pending',
    applied_on TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
```

#### 7. leave_summary (Monthly Leave Balance)

```sql
CREATE TABLE leave_summary (
    id INT AUTO_INCREMENT PRIMARY KEY,
    emp_code VARCHAR(10) NOT NULL,
    emp_name VARCHAR(100) NOT NULL,
    month_year VARCHAR(7) NOT NULL,
    leaves_taken INT NOT NULL,
    leaves_accrued INT NOT NULL,
    opening_balance FLOAT NOT NULL,
    closing_balance FLOAT NOT NULL,
    lwp FLOAT NOT NULL,              -- Leave Without Pay
    last_updated TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (emp_code, month_year)
);
```

**Calculation:**
```
closing_balance = opening_balance + leaves_accrued - leaves_taken
lwp = MAX(0, leaves_taken - (opening_balance + leaves_accrued))
```

#### 8. b_salary (Base Salary)

```sql
CREATE TABLE b_salary (
    emp_code VARCHAR(10) PRIMARY KEY,
    emp_name VARCHAR(100) NOT NULL,
    base_salary FLOAT DEFAULT 25000.0
);
```

#### 9. salary (Monthly Salary Records)

```sql
CREATE TABLE salary (
    emp_code VARCHAR(10) NOT NULL,
    emp_name VARCHAR(100) NOT NULL,
    company VARCHAR(20),
    year INT,
    month VARCHAR(20),
    incentive FLOAT,
    ins_desc TEXT,
    algo FLOAT,
    algo_desc TEXT,
    base_salary FLOAT,
    final_salary FLOAT               -- base + incentive + algo
);
```

#### 10. incentive (Performance Incentives)

```sql
CREATE TABLE incentive (
    emp_code VARCHAR(20),
    emp_name VARCHAR(100),
    company VARCHAR(20),
    year INT,
    month VARCHAR(10),
    bonus_average FLOAT,
    bonus_amount FLOAT,
    red_dot INT,
    policy TEXT,
    red_dot_deduction FLOAT,
    nism_certificate TEXT,           -- 'Yes' or 'No'
    nism_amount FLOAT,
    final_amount FLOAT,
    remark TEXT
);
```

#### 11. algo (Algorithm Allocations)

```sql
CREATE TABLE algo (
    emp_code VARCHAR(20),
    emp_name VARCHAR(100),
    company VARCHAR(20),
    year INT,
    month VARCHAR(10),
    amount_allocated FLOAT,
    return_amt FLOAT,
    remark TEXT
);
```

#### 12. mistake (Employee Mistakes)

```sql
CREATE TABLE mistake (
    id INT PRIMARY KEY AUTO_INCREMENT,
    emp_name VARCHAR(20),
    emp_code VARCHAR(10),
    date DATE,
    month VARCHAR(10),
    year INT,
    mistake ENUM('Red Dot', 'Algo') NOT NULL,
    impact INT,
    remark TEXT
);
```

#### 13. reddot (Red Dot Penalties)

```sql
CREATE TABLE reddot (
    id INT AUTO_INCREMENT PRIMARY KEY,
    mistake_id INT NOT NULL,
    emp_code VARCHAR(50) NOT NULL,
    emp_name VARCHAR(150) NOT NULL,
    date DATE NOT NULL,
    month VARCHAR(20) NOT NULL,
    year INT NOT NULL,
    red_dot INT NOT NULL DEFAULT 0,
    remark TEXT NULL,
    UNIQUE KEY uq_reddot_mistake (mistake_id)
);
```

### Database Triggers

#### trg_emp_info_ai_status

Auto-creates status record when employee added:

```sql
CREATE TRIGGER trg_emp_info_ai_status
AFTER INSERT ON emp_info
FOR EACH ROW
INSERT INTO status (emp_code, emp_name, doj, status)
VALUES (NEW.emp_code, NEW.emp_name, NEW.doj, 'Active')
ON DUPLICATE KEY UPDATE
    emp_name = VALUES(emp_name),
    doj = VALUES(doj);
```

---

## API Reference

### Authentication Endpoints

#### POST /login
**Description:** User login  
**Request Body:**
```json
{
  "email": "user@example.com",
  "password": "password123"
}
```
**Response:**
- Success: Redirect to dashboard (admin/manager/user)
- Failure: Error message

#### POST /reset-password
**Description:** Password reset with OTP  
**Request Body:**
```json
{
  "email": "user@example.com",
  "otp": "123456",
  "new_password": "newpass123"
}
```

#### GET /logout
**Description:** User logout  
**Response:** Redirect to login page

### Employee Endpoints

#### GET /employee
**Description:** List/view employees  
**Access:** Admin, Manager

#### POST /employee/add
**Description:** Add new employee  
**Request Body:** Form data with employee fields  
**Access:** Admin, Manager

#### POST /employee/update
**Description:** Update employee  
**Request Body:** Form data with updated fields  
**Access:** Admin, Manager

#### POST /employee/delete
**Description:** Delete employees  
**Request Body:**
```json
{
  "emp_codes": ["VTY001", "VTY002"]
}
```
**Access:** Admin

### Attendance Endpoints

#### GET /attendance
**Description:** Attendance page  
**Access:** Admin, Manager

#### POST /attendance/mark
**Description:** Mark attendance  
**Request Body:**
```json
{
  "date": "2026-02-16",
  "attendance": {
    "VTY001": "P",
    "VTY002": "L"
  }
}
```

#### GET /attendance/view
**Description:** View attendance summary  
**Query Params:** `month`, `year`

### Leave Endpoints

#### GET /leave
**Description:** Admin leave page  
**Access:** Admin, Manager

#### GET /uleave
**Description:** User leave page  
**Access:** User

#### POST /uleave
**Description:** Apply for leave  
**Request Body:**
```json
{
  "from_date": "2026-02-20",
  "to_date": "2026-02-21",
  "leave_type": "Casual",
  "day_type": "Full Day",
  "reason": "Personal work"
}
```

#### POST /leave/approve
**Description:** Approve leave  
**Request Body:** `leave_id`

#### POST /leave/reject
**Description:** Reject leave  
**Request Body:** `leave_id`

### Salary/Incentive/Algo Endpoints

#### GET /salary
**Description:** Salary management  
**Access:** Admin

#### POST /admin/salary/upload
**Description:** Upload salary Excel  
**Request:** Multipart file upload

#### GET /incentive
**Description:** Incentive management  
**Access:** Admin

#### POST /admin/incentive/upload
**Description:** Upload incentive Excel

#### GET /algo
**Description:** Algo management

#### POST /admin/algo/upload
**Description:** Upload algo Excel

---

## Troubleshooting

### Common Issues

#### 1. Database Connection Failed

**Error:** `Can't connect to MySQL server`

**Solutions:**
```bash
# Check MySQL is running
# Windows:
net start MySQL80

# Linux:
sudo systemctl status mysql
sudo systemctl start mysql

# Test connection
mysql -u root -p -e "SELECT 1;"

# Verify .env credentials
```

#### 2. Port Already in Use

**Error:** `Address already in use: 8080`

**Solutions:**
```bash
# Windows - Find process using port
netstat -ano | findstr :8080
taskkill /PID <process_id> /F

# Linux
lsof -i :8080
kill -9 <process_id>

# Or change port in .env
FLASK_PORT=8081
```

#### 3. Module Import Errors

**Error:** `ModuleNotFoundError: No module named 'flask'`

**Solutions:**
```bash
# Reinstall dependencies
pip install -r requirements.txt --force-reinstall

# Verify virtual environment is activated
# Windows:
.venv\Scripts\activate

# Linux:
source env/bin/activate
```

#### 4. Email Not Sending

**Error:** OTP not received

**Solutions:**
- Verify Gmail app password (16 characters)
- Check EMAIL_ADDRESS and EMAIL_PASSWORD in .env
- Enable "Less secure app access" (if needed)
- Test email credentials manually

#### 5.Leave Application Not Working

**Symptoms:** Leave form submission fails

**Solutions:**
- Check database `leave_application` table exists
- Verify emp_code exists in emp_info
- Check leave balance in leave_summary
- Review browser console for JavaScript errors

#### 6. Excel Upload Fails

**Error:** File upload rejected

**Solutions:**
- Use correct template format
- Check column headers match exactly
- Verify date formats (YYYY-MM-DD)
- Ensure no duplicate emp_code for same month
- File size should be < 10MB

#### 7. Attendance Not Displaying

**Symptoms:** Blank calendar or missing data

**Solutions:**
```sql
-- Check if attendance records exist
SELECT * FROM attendance 
WHERE emp_code = 'VTY00003' 
  AND Month = 'February' 
  AND Year = 2026;

-- Verify month/year format
-- Month should be full name: 'January', 'February', etc.
```

#### 8. Password Reset OTP Not Working

**Symptoms:** OTP invalid or expired

**Solutions:**
- OTP expires in 15 minutes
- Request new OTP
- Check email spam folder
- Verify EMAIL_ADDRESS in .env is correct
- Check email server logs

### Database Errors

#### Unread Result Error

**Error:** `Unread result found`

**Solution:** Already fixed via buffered cursors in code

#### Duplicate Entry Error

**Error:** `Duplicate entry 'VTY001' for key 'PRIMARY'`

**Solution:** Employee code already exists. Use different code or update existing.

#### Foreign Key Constraint

**Error:** `Cannot delete or update a parent row`

**Solution:** Delete related records first or use CASCADE delete

### Performance Issues

#### Slow Page Loading

**Solutions:**
```sql
-- Add indexes
CREATE INDEX idx_attendance_emp_date ON attendance(emp_code, Date);
CREATE INDEX idx_leave_emp_month ON leave_application(emp_code, month_year);

-- Optimize tables
OPTIMIZE TABLE attendance, salary, incentive;

-- Update MySQL configuration
# my.cnf / my.ini
innodb_buffer_pool_size = 2G
query_cache_size = 128M
```

### Security Issues

#### Suspicious Login Attempts

**Actions:**
1. Change admin password immediately
2. Check user access logs
3. Enable IP whitelisting
4. Implement rate limiting

### Getting Help

- **Email:** hr@megaserve.tech
- **Developer:** yash.verma@megaserve.tech
- **Emergency:** Contact office

---

## Best Practices

### For Admins

**Daily Tasks:**
- Mark attendance before noon
- Check pending leave requests
- Respond to employee queries

**Monthly Tasks:**
- Review attendance summary
- Upload salary data by 1st of next month
- Upload incentive and algo data
- Verify leave balances
- Backup database

**Security:**
- Change password regularly
- Don't share admin credentials
- Log out after use
- Review user access periodically

### For Users

**Leave Applications:**
- Apply at least 2 days in advance (casual leave)
- Provide clear reasons
- Check leave balance before applying
- Keep email confirmations

**Attendance:**
- Check attendance regularly
- Report discrepancies immediately

**Security:**
- Don't share password
- Log out from shared computers
- Use strong passwords

---

## System Requirements

### Minimum

- **OS:** Windows 10/11, Ubuntu 20.04+, macOS 12+
- **CPU:** 2 cores
- **RAM:** 4 GB
- **Storage:** 10 GB
- **Python:** 3.11+
- **MySQL:** 8.0+

### Recommended

- **OS:** Ubuntu 22.04 LTS or Windows Server 2019+
- **CPU:** 4+ cores
- **RAM:** 8 GB+
- **Storage:** 50 GB SSD
- **Python:** 3.11+
- **MySQL:** 8.0+ with optimized configuration

---

## Dependencies

```txt
Flask==3.1.1
mysql-connector-python==9.4.0
pandas==2.3.1
openpyxl==3.1.5
python-dotenv==1.1.1
Gunicorn==23.0.0
email-validator==2.2.0
Werkzeug==3.1.3
itsdangerous==2.2.0
```

---

## License

Proprietary - MegaServeTech  
© 2026 MegaServeTech. All rights reserved.

---

## Contact & Support

- **Email:** hr@megaserve.tech
- **Developer:** yash.verma@megaserve.tech
- **Company:** MegaServeTech

---

**Built with ❤️ by the MegaServeTech Team**

*Last Updated: February 2026*
