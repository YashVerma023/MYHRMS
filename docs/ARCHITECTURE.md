# HRMS Architecture Documentation

## Table of Contents
- [System Overview](#system-overview)
- [Architecture Diagram](#architecture-diagram)
- [Technology Stack](#technology-stack)
- [Design Patterns](#design-patterns)
- [Module Architecture](#module-architecture)
- [Database Architecture](#database-architecture)
- [Security Architecture](#security-architecture)
- [Scalability Considerations](#scalability-considerations)

---

## System Overview

The HRMS (Human Resource Management System) is a monolithic web application built using the Flask framework following MVC (Model-View-Controller) architectural pattern. The system is designed to manage all aspects of human resource operations including employee management, attendance tracking, leave management, payroll processing, and performance monitoring.

### High-Level Architecture

```mermaid
graph TB
    subgraph "Client Layer"
        WB[Web Browser]
    end
    
    subgraph "Presentation Layer"
        HTML[HTML Templates]
        CSS[CSS Styles]
        JS[JavaScript]
    end
    
    subgraph "Application Layer"
        FLASK[Flask Application]
        AUTH[Authentication Module]
        EMPL[Employee Module]
        ATTR[Attendance Module]
        LEAV[Leave Module]
        SALA[Salary Module]
        INCE[Incentive Module]
        ALGO[Algo Module]
    end
    
    subgraph "Data Layer"
        MYSQL[(MySQL Database)]
    end
    
    subgraph "External Services"
        SMTP[SMTP Email Server]
    end
    
    WB --> HTML
    WB --> CSS
    WB --> JS
    HTML --> FLASK
    
    FLASK --> AUTH
    FLASK --> EMPL
    FLASK --> ATTR
    FLASK --> LEAV
    FLASK --> SALA
    FLASK --> INCE
    FLASK --> ALGO
    
    AUTH --> MYSQL
    EMPL --> MYSQL
    ATTR --> MYSQL
    LEAV --> MYSQL
    SALA --> MYSQL
    INCE --> MYSQL
    ALGO --> MYSQL
    
    LEAV --> SMTP
    AUTH --> SMTP
```

---

## Architecture Diagram

### System Context Diagram

```mermaid
C4Context
    Person(admin, "Admin User", "HR Administrator")
    Person(employee, "Employee User", "Company Employee")
    
    System(hrms, "HRMS", "Human Resource Management System")
    
    System_Ext(email, "Email Service", "Gmail SMTP")
    System_Ext(db, "Database", "MySQL Database")
    
    Rel(admin, hrms, "Manages employees, processes payroll")
    Rel(employee, hrms, "Views info, applies leaves")
    Rel(hrms, email, "Sends notifications")
    Rel(hrms, db, "Reads/Writes data")
```

### Container Diagram

```mermaid
graph TB
    subgraph "Browser"
        UI[Web UI<br/>HTML/CSS/JavaScript]
    end
    
    subgraph "Application Server"
        WEB[Web Application<br/>Flask + Gunicorn]
        CONFIG[Configuration<br/>config.py]
        LOGIN[Auth Module<br/>login.py]
        SCHEMA[DB Schema<br/>db_schema_setup.py]
    end
    
    subgraph "Data Store"
        DB[(MySQL<br/>Database)]
    end
    
    subgraph "File System"
        UPLOADS[/Uploads<br/>Excel Files/]
        STATIC[/Static Files<br/>CSS, JS, Templates/]
    end
    
    UI --> WEB
    WEB --> CONFIG
    WEB --> LOGIN
    WEB --> SCHEMA
    WEB --> DB
    WEB --> UPLOADS
    WEB --> STATIC
```

---

## Technology Stack

### Backend Technologies

| Component | Technology | Version | Purpose |
|-----------|-----------|---------|---------|
| **Framework** | Flask | 3.1.1 | Web application framework |
| **WSGI Server** | Gunicorn | 23.0.0 | Production HTTP server |
| **Python** | Python | 3.11+ | Programming language |
| **Database Driver** | mysql-connector-python | 9.4.0 | MySQL database connectivity |

### Data Processing

| Component | Technology | Version | Purpose |
|-----------|-----------|---------|---------|
| **Data Manipulation** | pandas | 2.3.1 | Excel data processing |
| **Excel Files** | openpyxl | 3.1.5 | Excel file handling |
| **Numeric Computing** | numpy | 2.3.2 | Numerical operations |

### Frontend Technologies

| Component | Technology | Purpose |
|-----------|-----------|---------|
| **Templating** | Jinja2 | 3.1.6 | Dynamic HTML rendering |
| **Styling** | Custom CSS | - | User interface styling |
| **Scripting** | Vanilla JavaScript | - | Client-side interactivity |

### Security & Authentication

| Component | Technology | Version | Purpose |
|-----------|-----------|---------|---------|
| **Password Hashing** | Werkzeug | 3.1.3 | Password utilities |
| **Token Generation** | itsdangerous | 2.2.0 | Signed tokens |
| **Session Management** | Flask Sessions | - | User session handling |

### Infrastructure

| Component | Technology | Purpose |
|-----------|-----------|---------|
| **Database** | MySQL | 8.0+ | Data persistence |
| **Web Server** | Nginx | Latest | Reverse proxy (production) |
| **Containerization** | Docker | Latest | Application containerization |
| **Process Manager** | Supervisor | Latest | Process monitoring |

---

## Design Patterns

### 1. MVC Pattern (Model-View-Controller)

```
┌─────────────┐
│   Model     │ ← Database entities (MySQL tables)
└──────┬──────┘
       │
┌──────▼──────┐
│ Controller  │ ← Flask routes and business logic (app.py)
└──────┬──────┘
       │
┌──────▼──────┐
│    View     │ ← HTML templates (Jinja2)
└─────────────┘
```

**Implementation:**
- **Model:** MySQL database schema, ORM-like queries
- **View:** Jinja2 templates in `templates/` directory
- **Controller:** Flask route handlers in `app.py` and `login.py`

### 2. Blueprint Pattern

```python
# login.py - Authentication Blueprint
from flask import Blueprint

auth_bp = Blueprint('auth', __name__)

@auth_bp.route('/login', methods=['POST'])
def login():
    # Authentication logic
    pass

# Registered in app.py
app.register_blueprint(auth_bp)
```

**Purpose:** Modularizes the application, separating authentication logic.

### 3. Context Manager Pattern

```python
@contextmanager
def get_db_connection():
    conn = mysql.connector.connect(**DB_CONFIG)
    try:
        yield conn
    finally:
        conn.close()

# Usage
with get_db_connection() as conn:
    cursor = conn.cursor()
    # Database operations
```

**Purpose:** Ensures proper resource management and connection cleanup.

### 4. Decorator Pattern

```python
def login_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if 'emp_code' not in session:
            return redirect(url_for('home'))
        return f(*args, **kwargs)
    return decorated_function

@app.route('/dashboard')
@login_required
def dashboard():
    # Protected route
    pass
```

**Purpose:** Implements cross-cutting concerns like authentication.

### 5. Factory Pattern

```python
def create_app(config=None):
    app = Flask(__name__)
    app.config.from_object(config or APP_CONFIG)
    
    # Register blueprints
    app.register_blueprint(auth_bp)
    
    # Initialize extensions
    # ...
    
    return app
```

**Purpose:** Creates configurable application instances.

---

## Module Architecture

### 1. Authentication Module (`login.py`)

```mermaid
graph TD
    A[User Login Request] --> B{Validate Credentials}
    B -->|Valid| C[Create Session]
    B -->|Invalid| D[Return Error]
    C --> E[Set Session Variables]
    E --> F[Redirect to Dashboard]
    
    G[Password Reset Request] --> H{Email exists?}
    H -->|Yes| I[Generate OTP]
    H -->|No| J[Return Error]
    I --> K[Send Email]
    K --> L[Store OTP in Session]
```

**Key Components:**
- Login validation
- Session management
- Password reset with OTP
- Email notifications

### 2. Employee Module

```mermaid
graph LR
    A[Employee CRUD] --> B[Create]
    A --> C[Read]
    A --> D[Update]
    A --> E[Delete]
    
    B --> F[emp_info table]
    C --> F
    D --> F
    E --> F
    
    F --> G[Trigger]
    G --> H[status table]
    G --> I[doj table]
```

**Features:**
- Complete employee lifecycle management
- Search and filter capabilities
- Bulk operations
- Automatic status synchronization via triggers

### 3. Attendance Module

```mermaid
sequenceDiagram
    Admin->>+System: Mark Attendance
    System->>+Database: Check existing records
    Database-->>-System: Return results
    System->>+Database: Insert/Update attendance
    Database-->>-System: Confirmation
    System->>+System: Calculate month/year
    System-->>-Admin: Success message
```

**Features:**
- Daily attendance marking
- Multiple status support (P/L/HD/HO)
- Calendar view
- Monthly summaries
- Employee-wise reports

### 4. Leave Management Module

```mermaid
stateDiagram-v2
    [*] --> Pending: Employee applies
    Pending --> Approved: Admin approves
    Pending --> Rejected: Admin rejects
    Approved --> [*]
    Rejected --> [*]
    
    note right of Pending
        - Send notification to HR
        - Send receipt to employee
    end note
    
    note right of Approved
        - Update leave_summary
        - Send approval email
        - Deduct from balance
    end note
```

**Features:**
- Leave application workflow
- Email notifications
- One-click approval/rejection
- Leave balance tracking
- Accrual calculations

### 5. Salary Module

```mermaid
graph TD
    A[Excel Upload] --> B[Parse File]
    B --> C[Validate Data]
    C --> D{Valid?}
    D -->|Yes| E[Import to Database]
    D -->|No| F[Return Errors]
    E --> G[Calculate Final Salary]
    G --> H[Store in salary table]
```

**Components:**
- Base salary management
- Excel import functionality
- Salary calculation
- Integration with incentive and algo modules

---

## Database Architecture

### Entity Relationship Diagram

```mermaid
erDiagram
    USER ||--o{ EMP_INFO : has
    EMP_INFO ||--|| DOJ : has
    EMP_INFO ||--|| STATUS : has
    EMP_INFO ||--o{ ATTENDANCE : records
    EMP_INFO ||--o{ LEAVE_APPLICATION : applies
    EMP_INFO ||--o{ LEAVE_SUMMARY : has
    EMP_INFO ||--o{ SALARY : receives
    EMP_INFO ||--|| B_SALARY : has
    EMP_INFO ||--o{ INCENTIVE : receives
    EMP_INFO ||--o{ ALGO : allocated
    EMP_INFO ||--o{ MISTAKE : commits
    MISTAKE ||--|| REDDOT : creates
    
    USER {
        string emp_code PK
        string emp_name
        string pmail
        string Role
        string password
    }
    
    EMP_INFO {
        string emp_code PK
        string emp_name
        string company
        date doj
        string department
        string position
    }
    
    ATTENDANCE {
        string emp_code FK
        date Date
        string Status
        string Month
        int Year
    }
    
    LEAVE_APPLICATION {
        int id PK
        string emp_code FK
        date from_date
        date to_date
        string leave_type
        string status
    }
    
    SALARY {
        string emp_code FK
        int year
        string month
        float base_salary
        float final_salary
    }
```

### Database Triggers

```sql
-- Auto-sync emp_info to status table
CREATE TRIGGER trg_emp_info_ai_status
AFTER INSERT ON emp_info
FOR EACH ROW
INSERT INTO status (emp_code, emp_name, doj, status)
VALUES (NEW.emp_code, NEW.emp_name, NEW.doj, 'Active')
ON DUPLICATE KEY UPDATE
    emp_name = VALUES(emp_name),
    doj = VALUES(doj);
```

**Purpose:** Maintains data consistency across related tables.

---

## Security Architecture

### Authentication Flow

```mermaid
sequenceDiagram
    User->>+Login Page: Enter credentials
    Login Page->>+Server: POST /login
    Server->>+Database: Query user table
    Database-->>-Server: User record
    Server->>Server: Validate password
    alt Password valid
        Server->>Server: Create session
        Server->>Session Store: Store emp_code, role
        Server-->>-Login Page: Redirect to dashboard
        Login Page-->>-User: Show dashboard
    else Password invalid
        Server-->>Login Page: Error message
        Login Page-->>User: Show error
    end
```

### Session Management

```python
# Session data structure
session = {
    'emp_code': 'VTY00003',
    'emp_name': 'John Doe',
    'role': 'user'  # or 'admin'
}

# Session timeout: Browser session (default)
# Secure: HTTPS recommended
# HttpOnly: Prevents XSS attacks
```

### Role-Based Access Control (RBAC)

```mermaid
graph TD
    A[User Request] --> B{Check Session}
    B -->|No Session| C[Redirect to Login]
    B -->|Has Session| D{Check Role}
    D -->|Admin| E[Allow Admin Features]
    D -->|User| F[Allow User Features]
    E --> G[Dashboard, Employee CRUD, etc]
    F --> H[Profile, Leave, Attendance]
```

**Access Matrix:**

| Feature | Admin | User |
|---------|-------|------|
| Dashboard | ✅ Full | ✅ Personal |
| Employee Management | ✅ CRUD | ✅ View Own |
| Attendance | ✅ Mark All | ✅ View Own |
| Leave Management | ✅ Approve/Reject | ✅ Apply Only |
| Salary | ✅ Process All | ✅ View Own |
| Incentive | ✅ Manage All | ❌ No Access |
| Algo | ✅ Manage All | ❌ No Access |
| Reports | ✅ All Reports | ✅ Personal Only |

---

## Scalability Considerations

### Current Limitations

1. **Monolithic Architecture**
   - Single application server
   - Difficult to scale individual components
   
2. **Session State**
   - Server-side sessions
   - Load balancing challenges

3. **Database**
   - Single MySQL instance
   - No read replicas

### Scaling Strategies

#### Horizontal Scaling

```
┌─────────────┐
│Load Balancer│
└──────┬──────┘
       │
  ┌────┴────┬────────┬────────┐
  │         │        │        │
┌─▼──┐   ┌─▼──┐  ┌─▼──┐  ┌─▼──┐
│App1│   │App2│  │App3│  │App4│
└─┬──┘   └─┬──┘  └─┬──┘  └─┬──┘
  │        │       │       │
  └────────┴───────┴───────┴─────┐
                                 │
                          ┌──────▼──────┐
                          │Shared Session│
                          │    Redis    │
                          └──────┬──────┘
                                 │
                          ┌──────▼──────┐
                          │   MySQL     │
                          │  (Master)   │
                          └─────────────┘
```

#### Vertical Scaling

- Increase CPU cores (4 → 8 → 16)
- Increase RAM (8GB → 16GB → 32GB)
- Use SSD storage
- Optimize MySQL configuration

#### Database Scaling

```
Master-Slave Replication:

┌────────┐      Writes      ┌────────┐
│  App   │─────────────────►│ Master │
└────┬───┘                  └───┬────┘
     │                          │
     │      Reads               │ Replication
     │    ┌──────────┬──────────┤
     ├───►│ Slave 1  │ Slave 2  │
          └──────────┴──────────┘
```

### Caching Strategy

```python
from functools import lru_cache

@lru_cache(maxsize=128)
def get_employee_info(emp_code):
    # Cache employee data
    pass

# Or use Redis for distributed caching
```

### Performance Optimization

1. **Database Indexing**
   ```sql
   CREATE INDEX idx_attendance_emp_date ON attendance(emp_code, Date);
   CREATE INDEX idx_leave_emp_month ON leave_application(emp_code, month_year);
   ```

2. **Query Optimization**
   - Use joins instead of multiple queries
   - Implement pagination
   - Limit result sets

3. **Connection Pooling**
   ```python
   from mysql.connector import pooling
   
   connection_pool = pooling.MySQLConnectionPool(
       pool_name="hrms_pool",
       pool_size=10,
       **DB_CONFIG
   )
   ```

---

## Monitoring & Logging

### Application Logging

```python
import logging

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler('/var/log/hrms/app.log'),
        logging.StreamHandler()
    ]
)
```

### Metrics to Monitor

- Request rate
- Response time
- Error rate
- Database query time
- Active sessions
- Memory/CPU usage

---

## Future Architecture Recommendations

1. **Microservices Migration**
   - Separate services for Employee, Attendance, Leave, Salary
   - API Gateway
   - Service mesh

2. **API-First Design**
   - RESTful API
   - Separate frontend (React/Vue)
   - Mobile app support

3. **Event-Driven Architecture**
   - Message queue (RabbitMQ/Kafka)
   - Async processing
   - Real-time notifications

4. **Containerization**
   - Kubernetes orchestration
   - Auto-scaling
   - Zero-downtime deployments

---

**For more details, see:**
- [DATABASE_SCHEMA.md](DATABASE_SCHEMA.md) - Detailed database structure
- [API_REFERENCE.md](API_REFERENCE.md) - API endpoints
- [DEVELOPER_GUIDE.md](DEVELOPER_GUIDE.md) - Development guidelines
