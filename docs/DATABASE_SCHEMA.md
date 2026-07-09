# HRMS Database Schema Documentation

## Table of Contents
- [Overview](#overview)
- [Database Diagram](#database-diagram)
- [Table Definitions](#table-definitions)
- [Relationships](#relationships)
- [Triggers](#triggers)
- [Indexes](#indexes)
- [Sample Queries](#sample-queries)

---

## Overview

**Database:** `base`  
**Charset:** `utf8mb4`  
**Collation:** `utf8mb4_unicode_ci`  
**Engine:** `InnoDB`

The HRMS database consists of 15 tables managing employee information, attendance, leave, salary, incentives, performance tracking, and 0DTE data.

---

## Database Diagram

```mermaid
erDiagram
    USER ||--|| EMP_INFO : authenticates
    EMP_INFO ||--|| DOJ : has
    EMP_INFO ||--|| STATUS : has
    EMP_INFO ||--|| B_SALARY : has
    EMP_INFO ||--o{ ATTENDANCE : records
    EMP_INFO ||--o{ LEAVE_APPLICATION : submits
    EMP_INFO ||--o{ LEAVE_SUMMARY : tracks
    EMP_INFO ||--o{ SALARY : receives
    EMP_INFO ||--o{ INCENTIVE : earns
    EMP_INFO ||--o{ INCENTIVE_PENDING : pending
    EMP_INFO ||--o{ ALGO : allocated
    EMP_INFO ||--o{ MISTAKE : commits
    MISTAKE ||--|| REDDOT : creates
    ODTE {
        id int PK
        date date
        index_value varchar
        created_at timestamp
        updated_at timestamp
    }
```

---

## Table Definitions

### 1. user (Authentication)

Stores user login credentials and access roles.

```sql
CREATE TABLE user (
    emp_code VARCHAR(20) PRIMARY KEY,
    emp_name VARCHAR(100) NOT NULL,
    pmail VARCHAR(100),              -- Personal/login email
    Role VARCHAR(100),               -- 'admin' or 'user'
    password VARCHAR(250)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
```

**Columns:**
| Column | Type | Constraints | Description |
|--------|------|-------------|-------------|
| emp_code | VARCHAR(20) | PRIMARY KEY | Unique employee identifier |
| emp_name | VARCHAR(100) | NOT NULL | Employee full name |
| pmail | VARCHAR(100) | | Personal email for login |
| Role | VARCHAR(100) | | Access level (admin/user) |
| password | VARCHAR(250) | | User password (plaintext - should be hashed) |

**Default Data:**
- Admin: emp_code='admin', password='admin987'
- User: emp_code='VTY00003', password='user123'

**Security Note:** Passwords are currently stored in plaintext. Implement bcrypt/argon2 hashing!

---

### 1.5. odte (0DTE Index Data)

Stores 0DTE (Zero Days to Expiration) index values with dates.

```sql
CREATE TABLE odte (
    id INT AUTO_INCREMENT PRIMARY KEY,
    date DATE NOT NULL,
    index_value VARCHAR(50) NOT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
```

**Columns:**
| Column | Type | Constraints | Description |
|--------|------|-------------|-------------|
| id | INT | AUTO_INCREMENT PRIMARY KEY | Unique record identifier |
| date | DATE | NOT NULL | Date of the index value |
| index_value | VARCHAR(50) | NOT NULL | The 0DTE index value |
| created_at | TIMESTAMP | DEFAULT CURRENT_TIMESTAMP | Record creation timestamp |
| updated_at | TIMESTAMP | DEFAULT CURRENT_TIMESTAMP ON UPDATE | Last update timestamp |

---

### 2. emp_info (Employee Information)

Comprehensive employee master data.

```sql
CREATE TABLE emp_info (
    emp_code VARCHAR(20) PRIMARY KEY,
    emp_name VARCHAR(100) NOT NULL,
    company VARCHAR(100),
    doj DATE,                        -- Date of Joining
    department VARCHAR(50),
    position VARCHAR(50),
    mail VARCHAR(100),               -- Official email
    contact VARCHAR(20),
    dob DATE,                        -- Date of Birth
    pan VARCHAR(20),
    aadhar VARCHAR(20),
    pmail VARCHAR(100),              -- Personal email
    pcontact VARCHAR(20),
    bankname VARCHAR(100),
    account_no VARCHAR(30),
    ifsc_code VARCHAR(20)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
```

**Columns:**
| Column | Type | Description |
|--------|------|-------------|
| emp_code | VARCHAR(20) | Primary key, employee ID |
| emp_name | VARCHAR(100) | Full name |
| company | VARCHAR(100) | Company name |
| doj | DATE | Date of joining |
| department | VARCHAR(50) | Department (HR, IT, Sales, etc.) |
| position | VARCHAR(50) | Job title |
| mail | VARCHAR(100) | Official company email |
| contact | VARCHAR(20) | Official contact number |
| dob | DATE | Date of birth |
| pan | VARCHAR(20) | PAN card number |
| aadhar | VARCHAR(20) | Aadhar card number |
| pmail | VARCHAR(100) | Personal email |
| pcontact | VARCHAR(20) | Personal contact |
| bankname | VARCHAR(100) | Bank name |
| account_no | VARCHAR(30) | Bank account number |
| ifsc_code | VARCHAR(20) | IFSC code |

**Triggers:** Auto-syncs to `status` table on INSERT/UPDATE

---

### 3. doj (Date of Joining Details)

Tracks employee joining dates and eligibility for benefits.

```sql
CREATE TABLE doj (
    emp_code VARCHAR(20) PRIMARY KEY,
    emp_name VARCHAR(100),
    doj DATE,                        -- Original DOJ
    c_doj DATE,                      -- Calculated DOJ (1st of month)
    ins_start DATE,                  -- Incentive start date (c_doj + 3 months)
    algo_start DATE,                 -- Algo start date (c_doj + 6 months)
    current_algo_allocation INT DEFAULT 200000,
    last_algo_paid_date DATE DEFAULT NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
```

**Business Logic:**
- If DOJ day <= 15: c_doj = 1st of same month
- If DOJ day > 15: c_doj = 1st of next month
- ins_start = c_doj + 3 months
- algo_start = c_doj + 6 months

**Columns:**
| Column | Type | Default | Description |
|--------|------|---------|-------------|
| emp_code | VARCHAR(20) | | Primary key |
| emp_name | VARCHAR(100) | | Employee name |
| doj | DATE | | Actual joining date |
| c_doj | DATE | | Calculated DOJ (normalized) |
| ins_start | DATE | | Incentive eligibility start |
| algo_start | DATE | | Algo eligibility start |
| current_algo_allocation | INT | 200000 | Current algo amount |
| last_algo_paid_date | DATE | NULL | Last algo payment date |

---

### 4. status (Employee Status)

Tracks employee active/inactive status with key dates.

```sql
CREATE TABLE status (
    emp_code VARCHAR(20) PRIMARY KEY,
    emp_name VARCHAR(100),
    doj DATE,
    c_doj DATE,
    l_doj DATE,                      -- Last DOJ (for leave calculation)
    status ENUM('Active','Inactive') DEFAULT 'Active'
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
```

**Auto-Updated:** Via triggers from `emp_info` and `doj` tables

---

### 5. attendance (Daily Attendance)

Records daily attendance for all employees.

```sql
CREATE TABLE attendance (
    emp_code VARCHAR(20),
    emp_name VARCHAR(100),
    Date DATE,
    Status VARCHAR(20),              -- 'P', 'L', 'HD', 'HO'
    Month VARCHAR(10),               -- 'January', 'February', etc.
    Year INT
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
```

**Status Codes:**
- **P** - Present
- **L** - Leave
- **HD** - Half Day
- **HO** - Holiday

**Composite Key:** (emp_code, Date)

**Recommended Index:**
```sql
CREATE INDEX idx_attendance_emp_date ON attendance(emp_code, Date);
CREATE INDEX idx_attendance_month_year ON attendance(Month, Year);
```

---

### 6. leave_application (Leave Requests)

Stores all leave applications with approval workflow.

```sql
CREATE TABLE leave_application (
    id INT AUTO_INCREMENT PRIMARY KEY,
    emp_code VARCHAR(10) NOT NULL,
    emp_name VARCHAR(100) NOT NULL,
    month_year VARCHAR(7) NOT NULL,  -- Format: 'YYYY-MM'
    leave_count INT NOT NULL,        -- Can be 0.5 for half-day
    from_date DATE NOT NULL,
    to_date DATE NOT NULL,
    leave_type ENUM('Casual', 'Sick') NOT NULL,
    day_type ENUM('Full Day', 'Half Day') NOT NULL,
    reason TEXT,
    status ENUM('Pending', 'Approved', 'Rejected') DEFAULT 'Pending',
    applied_on TIMESTAMP DEFAULT CURRENT_TIMESTAMP
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
```

**Leave Types:**
- **Casual** - Planned leave
- **Sick** - Medical leave

**Workflow:**
1. Employee submits → Status = 'Pending'
2. Email sent to HR with approve/reject links
3. Admin approves/rejects
4. Email notification sent to employee

**Recommended Indexes:**
```sql
CREATE INDEX idx_leave_emp_month ON leave_application(emp_code, month_year);
CREATE INDEX idx_leave_status ON leave_application(status);
```

---

### 7. leave_summary (Monthly Leave Balance)

Tracks monthly leave accrual and consumption.

```sql
CREATE TABLE leave_summary (
    id INT AUTO_INCREMENT PRIMARY KEY,
    emp_code VARCHAR(10) NOT NULL,
    emp_name VARCHAR(100) NOT NULL,
    month_year VARCHAR(7) NOT NULL,  -- Format: 'YYYY-MM'
    leaves_taken INT NOT NULL,
    leaves_accrued INT NOT NULL,
    opening_balance FLOAT NOT NULL,
    closing_balance FLOAT NOT NULL,
    lwp FLOAT NOT NULL,              -- Leave Without Pay
    last_updated TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (emp_code, month_year)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
```

**Accrual Pattern (1,1,2):**
- Month matching l_doj: 1 leave
- Next month: 1 leave
- Third month: 2 leaves
- Pattern repeats

**Calculation:**
```
closing_balance = opening_balance + leaves_accrued - leaves_taken
lwp = MAX(0, leaves_taken - (opening_balance + leaves_accrued))
```

---

### 8. b_salary (Base Salary)

Stores base salary for each employee.

```sql
CREATE TABLE b_salary (
    emp_code VARCHAR(10) PRIMARY KEY,
    emp_name VARCHAR(100) NOT NULL,
    base_salary FLOAT DEFAULT 25000.0
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
```

**Default:** 25,000 per employee

---

### 9. salary (Monthly Salary Records)

Complete monthly salary breakdown.

```sql
CREATE TABLE salary (
    emp_code VARCHAR(10) NOT NULL,
    emp_name VARCHAR(100) NOT NULL,
    company VARCHAR(20),
    year INT,
    month VARCHAR(20),               -- 'January', 'February', etc.
    incentive FLOAT,
    ins_desc TEXT,                   -- Incentive description
    algo FLOAT,
    algo_desc TEXT,                  -- Algo description
    base_salary FLOAT,
    final_salary FLOAT               -- base + incentive + algo
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
```

**Calculation:**
```
final_salary = base_salary + incentive + algo
```

**Data Import:** Via Excel upload

---

### 10. incentive (Performance Incentives)

Detailed monthly incentive calculations.

```sql
CREATE TABLE incentive (
    emp_code VARCHAR(20),
    emp_name VARCHAR(100),
    company VARCHAR(20),
    year INT,
    month VARCHAR(10),
    bonus_average FLOAT,
    bonus_amount FLOAT,
    red_dot INT,                     -- Penalty count
    policy TEXT,
    red_dot_deduction FLOAT,         -- Penalty amount
    nism_certificate TEXT,           -- 'Yes' or 'No'
    nism_amount FLOAT,               -- NISM bonus
    final_amount FLOAT,              -- Net incentive
    remark TEXT
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
```

**Calculation:**
```
final_amount = bonus_amount - red_dot_deduction + nism_amount
```

**Data Import:** Via Excel upload based on template

---

### 11. incentive_pending (Pending Incentives)

Tracks incentives on hold.

```sql
CREATE TABLE incentive_pending (
    id INT AUTO_INCREMENT PRIMARY KEY,
    emp_code VARCHAR(10),
    amount FLOAT,
    reason VARCHAR(255) DEFAULT 'NISM certificate missing',
    date_added DATE,
    FOREIGN KEY (emp_code) REFERENCES emp_info(emp_code)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
```

**Common Reasons:**
- NISM certificate missing
- Performance review pending
- Documentation incomplete

---

### 12. algo (Algorithm Allocations)

Tracks algo-based allocations and returns.

```sql
CREATE TABLE algo (
    emp_code VARCHAR(20),
    emp_name VARCHAR(100),
    company VARCHAR(20),
    year INT,
    month VARCHAR(10),
    amount_allocated FLOAT,          -- Amount given to employee
    return_amt FLOAT,                -- Return/profit generated
    remark TEXT
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
```

**Data Import:** Via Excel upload

---

### 13. mistake (Employee Mistakes)

Logs employee mistakes/violations.

```sql
CREATE TABLE mistake (
    id INT PRIMARY KEY AUTO_INCREMENT,
    emp_name VARCHAR(20),
    emp_code VARCHAR(10),
    date DATE,
    month VARCHAR(10),
    year INT,
    mistake ENUM('Red Dot', 'Algo') NOT NULL,
    impact INT,                      -- Financial impact value
    remark TEXT
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
```

**Mistake Types:**
- **Red Dot**: Performance/policy violations
- **Algo**: Algorithm-related mistakes

**Triggers:** Auto-creates record in `reddot` table

---

### 14. reddot (Red Dot Penalties)

Detailed red dot penalty tracking.

```sql
CREATE TABLE reddot (
    id INT AUTO_INCREMENT PRIMARY KEY,
    mistake_id INT NOT NULL,         -- FK to mistake.id
    emp_code VARCHAR(50) NOT NULL,
    emp_name VARCHAR(150) NOT NULL,
    date DATE NOT NULL,
    month VARCHAR(20) NOT NULL,
    year INT NOT NULL,
    red_dot INT NOT NULL DEFAULT 0,  -- Penalty points
    remark TEXT NULL,
    UNIQUE KEY uq_reddot_mistake (mistake_id),
    KEY idx_reddot_emp_period (emp_code, year, month),
    KEY idx_reddot_date (date)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
```

**Auto-Updated:** Via `upsert_reddot_from_mistake()` function

---

## Relationships

### Primary Relationships

```
user.emp_code → emp_info.emp_code (1:1)
emp_info.emp_code → doj.emp_code (1:1)
emp_info.emp_code → status.emp_code (1:1)
emp_info.emp_code → b_salary.emp_code (1:1)
emp_info.emp_code → attendance.emp_code (1:N)
emp_info.emp_code → leave_application.emp_code (1:N)
emp_info.emp_code → salary.emp_code (1:N)
emp_info.emp_code → incentive.emp_code (1:N)
emp_info.emp_code → algo.emp_code (1:N)
emp_info.emp_code → mistake.emp_code (1:N)
mistake.id → reddot.mistake_id (1:1)
```

### Foreign Key Constraints

Currently, the schema uses **logical relationships** without explicit FOREIGN KEY constraints (for flexibility). Recommended to add:

```sql
-- Add FK constraints for data integrity
ALTER TABLE user 
  ADD CONSTRAINT fk_user_emp 
  FOREIGN KEY (emp_code) REFERENCES emp_info(emp_code) 
  ON DELETE CASCADE ON UPDATE CASCADE;

ALTER TABLE attendance 
  ADD CONSTRAINT fk_attendance_emp 
  FOREIGN KEY (emp_code) REFERENCES emp_info(emp_code) 
  ON DELETE CASCADE ON UPDATE CASCADE;

-- Similar for other tables...
```

---

## Triggers

### 1. trg_emp_info_ai_status

Auto-creates/updates status record when employee is added.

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

### 2. trg_emp_info_au_status

Updates status when employee info is modified.

```sql
CREATE TRIGGER trg_emp_info_au_status
AFTER UPDATE ON emp_info
FOR EACH ROW
INSERT INTO status (emp_code, emp_name, doj, status)
VALUES (NEW.emp_code, NEW.emp_name, NEW.doj,
        COALESCE((SELECT s.status FROM status s WHERE s.emp_code=NEW.emp_code),'Active'))
ON DUPLICATE KEY UPDATE
    emp_name = VALUES(emp_name),
    doj = VALUES(doj);
```

### 3. trg_doj_ai_status & trg_doj_au_status

Sync DOJ table changes to status table.

---

## Indexes

### Recommended Performance Indexes

```sql
-- Attendance
CREATE INDEX idx_attendance_emp_date ON attendance(emp_code, Date);
CREATE INDEX idx_attendance_period ON attendance(Month, Year);
CREATE INDEX idx_attendance_status ON attendance(Status);

-- Leave Application
CREATE INDEX idx_leave_emp_month ON leave_application(emp_code, month_year);
CREATE INDEX idx_leave_status ON leave_application(status);
CREATE INDEX idx_leave_dates ON leave_application(from_date, to_date);

-- Leave Summary
CREATE INDEX idx_leave_summary_emp_month ON leave_summary(emp_code, month_year);

-- Salary
CREATE INDEX idx_salary_emp_period ON salary(emp_code, year, month);
CREATE INDEX idx_salary_period ON salary(year, month);

-- Incentive
CREATE INDEX idx_incentive_emp_period ON incentive(emp_code, year, month);
CREATE INDEX idx_incentive_period ON incentive(year, month);

-- Algo
CREATE INDEX idx_algo_emp_period ON algo(emp_code, year, month);

-- Mistake
CREATE INDEX idx_mistake_emp ON mistake(emp_code);
CREATE INDEX idx_mistake_date ON mistake(date);

-- Reddot (already has indexes)
```

---

## Sample Queries

### 1. Get Employee Full Profile

```sql
SELECT 
    e.*,
    d.c_doj, d.ins_start, d.algo_start,
    s.status,
    b.base_salary,
    u.pmail, u.Role
FROM emp_info e
LEFT JOIN doj d ON e.emp_code = d.emp_code
LEFT JOIN status s ON e.emp_code = s.emp_code
LEFT JOIN b_salary b ON e.emp_code = b.emp_code
LEFT JOIN user u ON e.emp_code = u.emp_code
WHERE e.emp_code = 'VTY00003';
```

### 2. Monthly Attendance Summary

```sql
SELECT 
    emp_code,
    emp_name,
    COUNT(CASE WHEN Status = 'P' THEN 1 END) AS present_days,
    COUNT(CASE WHEN Status = 'L' THEN 1 END) AS leave_days,
    COUNT(CASE WHEN Status = 'HD' THEN 1 END) AS half_days,
    COUNT(CASE WHEN Status = 'HO' THEN 1 END) AS holidays
FROM attendance
WHERE Month = 'January' AND Year = 2026
GROUP BY emp_code, emp_name;
```

### 3. Pending Leave Requests

```sql
SELECT 
    id, emp_code, emp_name,
    from_date, to_date,
    leave_type, day_type,
    reason, applied_on
FROM leave_application
WHERE status = 'Pending'
ORDER BY applied_on ASC;
```

### 4. Monthly Salary Report

```sql
SELECT 
    s.emp_code, s.emp_name, s.company,
    s.base_salary, s.incentive, s.algo, s.final_salary,
    s.month, s.year
FROM salary s
WHERE s.year = 2026 AND s.month = 'January'
ORDER BY s.emp_code;
```

### 5. Employee Leave Balance

```sql
SELECT 
    emp_code, emp_name, month_year,
    opening_balance,
    leaves_accrued,
    leaves_taken,
    closing_balance,
    lwp
FROM leave_summary
WHERE emp_code = 'VTY00003'
ORDER BY month_year DESC
LIMIT 12;
```

### 6. Red Dot Summary by Employee

```sql
SELECT 
    r.emp_code, r.emp_name,
    COUNT(*) AS total_red_dots,
    SUM(r.red_dot) AS total_points,
    r.month, r.year
FROM reddot r
WHERE r.year = 2026
GROUP BY r.emp_code, r.emp_name, r.month, r.year
ORDER BY total_points DESC;
```

---

## Data Maintenance

### Backup Strategy

```bash
# Daily backup
mysqldump -u root -p base > backup_$(date +%Y%m%d).sql

# Weekly backup with compression
mysqldump -u root -p base | gzip > backup_$(date +%Y%m%d).sql.gz
```

### Cleanup Old Data

```sql
-- Archive data older than 3 years
DELETE FROM attendance WHERE Year < YEAR(CURDATE()) - 3;
DELETE FROM salary WHERE year < YEAR(CURDATE()) - 3;

-- Or create archive tables
CREATE TABLE attendance_archive LIKE attendance;
INSERT INTO attendance_archive SELECT * FROM attendance WHERE Year < 2023;
DELETE FROM attendance WHERE Year < 2023;
```

---

## Database Optimization

### Configuration Tuning

```ini
# my.cnf / my.ini
[mysqld]
innodb_buffer_pool_size = 2G
innodb_log_file_size = 512M
max_connections = 200
query_cache_size = 128M
query_cache_type = 1
```

### Analyze Tables

```sql
-- Run monthly
ANALYZE TABLE emp_info, attendance, leave_application, salary;
OPTIMIZE TABLE attendance, salary, incentive;
```

---

For schema setup, run:
```bash
python db_schema_setup.py
```

For more information, see:
- [ARCHITECTURE.md](ARCHITECTURE.md) - System design
- [API_REFERENCE.md](API_REFERENCE.md) - API endpoints
- [DEVELOPER_GUIDE.md](DEVELOPER_GUIDE.md) - Development guidelines
