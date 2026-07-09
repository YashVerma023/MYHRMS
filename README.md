# HRMS - Human Resource Management System

[![Python](https://img.shields.io/badge/Python-3.11+-blue.svg)](https://www.python.org/)
[![Flask](https://img.shields.io/badge/Flask-3.1.1-green.svg)](https://flask.palletsprojects.com/)
[![MySQL](https://img.shields.io/badge/MySQL-8.0+-orange.svg)](https://www.mysql.com/)
[![License](https://img.shields.io/badge/License-Proprietary-red.svg)]()

> A comprehensive, production-ready Human Resource Management System built with Flask and MySQL, designed to streamline employee management, attendance tracking, leave management, payroll processing, and performance monitoring.

## 📋 Table of Contents

- [Features](#-features)
- [Quick Start](#-quick-start)
- [System Architecture](#-system-architecture)
- [Documentation](#-documentation)
- [Technology Stack](#-technology-stack)
- [Project Structure](#-project-structure)
- [Installation](#-installation)
- [Configuration](#-configuration)
- [Usage](#-usage)
- [API Reference](#-api-reference)
- [Contributing](#-contributing)
- [Security](#-security)
- [Support](#-support)

## ✨ Features

### Core Modules

#### 🔐 Authentication & Authorization
- Secure login system with role-based access control (Admin/User)
- Password reset functionality with OTP verification via email
- Session management with secure token handling
- Multi-level access permissions

#### 👥 Employee Management
- Complete employee lifecycle management (CRUD operations)
- Comprehensive employee profiles with personal and professional details
- Advanced search and filtering capabilities
- Bulk operations support (delete, update)
- Bank account and identification (PAN, Aadhar) management

#### 📅 Attendance Management
- Daily attendance marking (Present/Leave/Half-Day/Holiday)
- Monthly attendance calendar view
- Attendance summary reports
- Employee-wise and date-wise attendance tracking
- Automated month/year tracking

#### 🏖️ Leave Management
- Leave application system (Casual/Sick Leave)
- Full-day and half-day leave support
- Multi-level approval workflow
- Email notifications for leave requests and approvals
- Leave balance tracking with accrual system
- Monthly leave summary with opening/closing balances
- LWP (Leave Without Pay) calculation
- Email-based approval/rejection (one-click action links)

#### 💰 Salary Management
- Base salary configuration per employee
- Monthly salary calculation and processing
- Integration with incentive and algo modules
- Salary history tracking
- Excel-based bulk salary upload
- Final salary computation with deductions

#### 🎁 Incentive Management
- Performance-based incentive calculations
- NISM certificate tracking and bonuses
- Red Dot penalty system integration
- Policy-based incentive rules
- Monthly incentive reports
- Excel template support for bulk upload
- Pending incentive tracking

#### 📊 Algo Management
- Algorithm-based allocation tracking
- Return amount monitoring
- Monthly algo settlements
- Historical algo data
- Excel-based data import/export

#### ⚠️ Mistake & Red Dot Tracking
- Employee mistake logging
- Red Dot penalty system
- Impact assessment (financial penalties)
- Monthly mistake reports
- Integration with incentive deductions

#### 📈 Dashboard & Analytics
- **Admin Dashboard:**
  - Daily attendance summary
  - Monthly leave statistics
  - Pending leave requests count
  - Previous month salary total
  - Algo allocation summary
  - Tuesday/Thursday leave analytics
  
- **User Dashboard:**
  - Personal monthly attendance summary
  - Leave applications count
  - Last month incentive
  - Last month salary
  - Quick access to common tasks

## 🚀 Quick Start

### Prerequisites
- Python 3.11 or higher
- MySQL 8.0 or higher
- pip (Python package manager)

### Installation

```bash
# Clone the repository
git clone <repository-url>
cd HRMS

# Install dependencies
pip install -r requirements.txt

# Set up environment variables
cp .env.example .env
# Edit .env with your database credentials

# Initialize database
python db_schema_setup.py

# Run the application
python run.py
```

The application will be available at `http://localhost:8080`

## 🏗️ System Architecture

```
┌─────────────────┐
│   Frontend      │
│   (HTML/CSS/JS) │
└────────┬────────┘
         │
┌────────▼────────┐
│   Flask App     │
│   (Python 3.11) │
└────────┬────────┘
         │
┌────────▼────────┐
│   MySQL DB      │
│   (Relational)  │
└─────────────────┘
```

### Technology Stack

- **Backend:** Flask 3.1.1 (Python)
- **Database:** MySQL 8.0+ with MySQL Connector
- **Authentication:** Flask Sessions with itsdangerous
- **Email:** SMTP (Gmail)
- **File Processing:** pandas, openpyxl
- **Production Server:** Gunicorn
- **Deployment:** Docker support

## 📂 Project Structure

```
HRMS/
├── app.py                  # Main application file (2,824 lines)
├── config.py               # Configuration management
├── login.py                # Authentication blueprint
├── db_schema_setup.py      # Database schema and initialization
├── run.py                  # Application entry point
├── requirements.txt        # Python dependencies
├── Dockerfile              # Docker configuration
├── docker-compose.yml      # Docker compose setup
│
├── templates/              # HTML templates
│   ├── login.html
│   ├── reset_password.html
│   ├── Admin/              # Admin-specific templates
│   │   ├── index.html
│   │   ├── employee.html
│   │   ├── attendance.html
│   │   ├── leave.html
│   │   ├── salary.html
│   │   ├── incentive.html
│   │   └── algo.html
│   └── User/               # User-specific templates
│       ├── index.html
│       ├── employee.html
│       ├── uattendance.html
│       └── uleave.html
│
├── static/                 # Static files
│   ├── style.css
│   ├── Admin/              # Admin assets
│   ├── user/               # User assets
│   ├── scripts/            # JavaScript files
│   └── temp/               # Excel templates
│       ├── incentive.xlsx
│       └── salary.xlsx
│
├── uploads/                # File upload directory
│
└── docs/                   # Documentation (generated)
    ├── ARCHITECTURE.md
    ├── INSTALLATION.md
    ├── API_REFERENCE.md
    ├── DATABASE_SCHEMA.md
    ├── CONFIGURATION.md
    ├── USER_GUIDE.md
    ├── DEVELOPER_GUIDE.md
    ├── DEPLOYMENT.md
    └── TROUBLESHOOTING.md
```

## 📚 Documentation

For detailed documentation, please refer to:

- **[Installation Guide](docs/INSTALLATION.md)** - Detailed setup instructions
- **[Configuration Guide](docs/CONFIGURATION.md)** - Environment and system configuration
- **[Architecture Guide](docs/ARCHITECTURE.md)** - System design and patterns
- **[API Reference](docs/API_REFERENCE.md)** - Complete API endpoint documentation
- **[Database Schema](docs/DATABASE_SCHEMA.md)** - Database structure and relationships
- **[User Guide](docs/USER_GUIDE.md)** - End-user manual
- **[Developer Guide](docs/DEVELOPER_GUIDE.md)** - Development and contribution guide
- **[Deployment Guide](docs/DEPLOYMENT.md)** - Production deployment instructions
- **[Troubleshooting](docs/TROUBLESHOOTING.md)** - Common issues and solutions

## 💻 Technology Stack

### Backend
- **Flask 3.1.1** - Web framework
- **mysql-connector-python 9.4.0** - MySQL database driver
- **Gunicorn 23.0.0** - WSGI HTTP server
- **python-dotenv 1.1.1** - Environment variable management
- **itsdangerous 2.2.0** - Secure token generation

### Data Processing
- **pandas 2.3.1** - Data manipulation
- **openpyxl 3.1.5** - Excel file processing
- **numpy 2.3.2** - Numerical operations

### Email & Validation
- **email-validator 2.2.0** - Email validation
- **dnspython 2.7.0** - DNS toolkit

### Security
- **Werkzeug 3.1.3** - Security utilities
- **Flask sessions** - Secure session management

### Development & Testing
- **pytest 8.4.1** - Testing framework
- **pytest plugins** - Testing utilities

## ⚙️ Configuration

### Environment Variables

Create a `.env` file in the project root:

```env
# Database Configuration
DATABASE_URL=mysql://user:password@localhost:3306/base

# Alternative: Cloud SQL Unix Socket
# DB_USER=your_user
# DB_PASS=your_password
# DB_NAME=base
# INSTANCE_CONNECTION_NAME=project:region:instance

# Flask Configuration
FLASK_SECRET_KEY=your-secret-key-change-this
FLASK_PORT=8080
FLASK_HOST=0.0.0.0
FLASK_DEBUG=False

# Email Configuration
EMAIL_ADDRESS=hradmin@megaserve.tech
EMAIL_PASSWORD=your-app-specific-password
HR_EMAIL=hr@example.com
```

### Database Setup

```bash
# Run database initialization
python db_schema_setup.py
```

This will create:
- Database schema
- All required tables
- Database triggers
- Default admin and user accounts

## 📖 Usage

### Admin Operations

1. **Login** as admin
2. **Dashboard** - View system-wide statistics
3. **Employee Management**
   - Add new employees
   - Update employee details
   - Search and filter employees
   - Bulk delete operations
   
4. **Attendance Management**
   - Mark daily attendance
   - View monthly summaries
   - Employee-wise attendance reports

5. **Leave Management**
   - Approve/reject leave requests
   - View leave history
   - Email-based quick actions

6. **Salary Processing**
   - Upload salary data via Excel
   - Generate salary reports
   - View salary history

7. **Incentive Management**
   - Upload incentive data
   - Track NISM certificates
   - Manage red dot deductions

### User Operations

1. **Login** with user credentials
2. **View Dashboard** - Personal statistics
3. **Profile** - View personal information
4. **Attendance** - Check monthly attendance
5. **Apply Leave** - Submit leave requests
6. **View Leave Balance** - Track available leaves
7. **Salary Slips** - View salary history

## 🔗 API Reference

See [API_REFERENCE.md](docs/API_REFERENCE.md) for complete API documentation.

### Key Endpoints

```
Authentication:
POST   /login                 - User login
POST   /reset-password        - Password reset
GET    /logout                - User logout

Employee:
GET    /employee              - List/view employees
POST   /employee/add          - Add new employee
POST   /employee/update       - Update employee
POST   /employee/delete       - Delete employees

Attendance:
GET    /attendance            - Attendance page
POST   /attendance/mark       - Mark attendance
GET    /attendance/view       - View attendance summary

Leave:
GET    /leave                 - Admin leave page
GET    /uleave                - User leave page
POST   /uleave                - Apply for leave

Salary/Incentive/Algo:
GET    /salary                - Salary management
POST   /admin/salary/upload   - Upload salary data
GET    /incentive             - Incentive management
GET    /algo                  - Algo management
```

## 🤝 Contributing

### Development Setup

```bash
# Create virtual environment
python -m venv env
source env/bin/activate  # On Windows: env\Scripts\activate

# Install dependencies
pip install -r requirements.txt

# Run in development mode
export FLASK_DEBUG=True
python run.py
```

### Code Style
- Follow PEP 8 guidelines
- Use meaningful variable names
- Add docstrings to functions
- Comment complex logic
- Keep functions focused and small

### Pull Request Process
1. Fork the repository
2. Create a feature branch
3. Make your changes
4. Write/update tests
5. Submit pull request

## 🔒 Security

### Security Features
- ✅ Session-based authentication
- ✅ Role-based access control
- ✅ SQL injection prevention (parameterized queries)
- ✅ XSS protection
- ✅ CSRF protection
- ✅ Secure password handling (change to hashing recommended)
- ✅ Email verification for password reset

### Security Recommendations
- ⚠️ **Use password hashing** (bcrypt/argon2) instead of plain text
- ⚠️ **Enable HTTPS** in production
- ⚠️ **Implement rate limiting** for login attempts
- ⚠️ **Regular security audits**
- ⚠️ **Keep dependencies updated**
- ⚠️ **Rotate email credentials** regularly
- ⚠️ **Use environment variables** for all secrets

## 📊 Database

The system uses MySQL with the following main tables:

- `user` - User authentication
- `emp_info` - Employee information
- `doj` - Date of joining and algo tracking
- `status` - Employee status
- `attendance` - Daily attendance records
- `leave_application` - Leave requests
- `leave_summary` - Monthly leave balances
- `salary` - Salary records
- `b_salary` - Base salary
- `incentive` - Incentive records
- `incentive_pending` - Pending incentives
- `algo` - Algo allocations
- `mistake` - Employee mistakes
- `reddot` - Red dot penalties

See [DATABASE_SCHEMA.md](docs/DATABASE_SCHEMA.md) for detailed schema documentation.

## 🐛 Troubleshooting

Common issues and solutions can be found in [TROUBLESHOOTING.md](docs/TROUBLESHOOTING.md).

### Quick Fixes

**Database Connection Issues:**
```bash
# Check MySQL service
sudo systemctl status mysql

# Verify credentials in .env
cat .env | grep DB_
```

**Port Already in Use:**
```bash
# Change port in .env
FLASK_PORT=8081
```

**Module Import Errors:**
```bash
# Reinstall dependencies
pip install -r requirements.txt --force-reinstall
```

## 📞 Support

For support and questions:
- **Email:** hr@megaserve.tech
- **Developer:** yash.verma@megaserve.tech

## 📄 License

Proprietary - MegaServeTech
© 2026 MegaServeTech. All rights reserved.

---

**Built with ❤️ by the MegaServeTech Team**
