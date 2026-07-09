# HRMS Developer Guide

> Guide for developers contributing to the HRMS project

## Table of Contents
- [Development Setup](#development-setup)
- [Code Structure](#code-structure)
- [Development Workflow](#development-workflow)
- [Coding Standards](#coding-standards)
- [Testing](#testing)
- [Contributing](#contributing)
- [Release Process](#release-process)

---

## Development Setup

### Prerequisites

- Python 3.11+
- MySQL 8.0+
- Git
- Code editor (VS Code recommended)

### Initial Setup

```bash
# Clone repository
git clone <repository-url>
cd HRMS

# Create virtual environment
python -m venv env

# Activate (Windows)
env\Scripts\activate

# Activate (Linux/Mac)
source env/bin/activate

# Install dependencies
pip install -r requirements.txt

# Create .env from example
cp .env.example .env

# Edit .env with your local settings
nano .env

# Setup database
mysql -u root -p < schema.sql
python db_schema_setup.py

# Run development server
python run.py
```

### Development Environment Variables

```env
DATABASE_URL=mysql://root:password@localhost:3306/base_dev
FLASK_SECRET_KEY=dev-secret-key-not-for-production
FLASK_DEBUG=True
FLASK_PORT=8080
EMAIL_ADDRESS=test@example.com
EMAIL_PASSWORD=test
HR_EMAIL=dev@localhost
```

### Recommended VS Code Extensions

- Python (Microsoft)
- Pylance
- MySQL (Jun Han)
- GitLens
- Auto Rename Tag
- Prettier

---

## Code Structure

### Directory Organization

```
HRMS/
├── app.py              # Main application (2824 lines)
├── config.py           # Configuration management
├── login.py            # Authentication blueprint
├── db_schema_setup.py  # Database initialization
├── run.py              # Application entry point
├── requirements.txt    # Dependencies
├── templates/          # Jinja2 templates
│   ├── Admin/          # Admin views
│   └── User/           # User views
├── static/             # Static assets
│   ├── Admin/
│   ├── user/
│   ├── scripts/
│   └── style.css
├── uploads/            # User uploads
└── docs/               # Documentation
```

### Key Files

#### app.py

Main Flask application with all routes and business logic.

**Structure:**
```python
# Imports
# Context managers & utilities
# Flask app initialization
# Routes by module:
#   - Authentication
#   - Employee management
#   - Attendance
#   - Leave management
#   - Salary
#   - Incentive
#   - Algo
#   - Mistakes
# Helper functions
```

#### config.py

Manages configuration from environment variables.

```python
DB_CONFIG = {
    'host': ...,
    'user': ...,
    'password': ...,
    'database': ...
}

APP_CONFIG = {
    'PORT': ...,
    'HOST': ...,
    'DEBUG': ...,
    'SECRET_KEY': ...
}
```

#### login.py

Authentication blueprint with login, logout, password reset.

```python
auth_bp = Blueprint('auth', __name__)

@auth_bp.route('/login', methods=['POST'])
def login():
    # Authentication logic
```

---

## Development Workflow

### Feature Development

1. **Create feature branch:**
```bash
git checkout -b feature/new-feature-name
```

2. **Make changes:**
```python
# Add route
@app.route('/new_feature')
def new_feature():
    # Implementation
```

3. **Test locally:**
```bash
python run.py
# Test in browser
```

4. **Commit changes:**
```bash
git add .
git commit -m "Add: new feature description"
```

5. **Push and create PR:**
```bash
git push origin feature/new-feature-name
```

### Database Changes

If modifying schema:

1. **Update `db_schema_setup.py`:**
```python
TABLE_SCHEMAS['new_table'] = """
    CREATE TABLE IF NOT EXISTS new_table (
        id INT AUTO_INCREMENT PRIMARY KEY,
        ...
    )
"""
```

2. **Create migration script:**
```sql
-- migrations/001_add_new_table.sql
CREATE TABLE new_table (...);
```

3. **Test migration:**
```bash
mysql -u root -p base_dev < migrations/001_add_new_table.sql
```

4. **Document in DATABASE_SCHEMA.md**

### Adding New Routes

**Pattern:**
```python
@app.route('/module/action', methods=['GET', 'POST'])
def module_action():
    # Authentication check
    if 'emp_code' not in session:
        return redirect(url_for('home'))
    
    # Role check (if admin-only)
    if session.get('role') != 'admin':
        return redirect(url_for('dashboard'))
    
    # GET request handling
    if request.method == 'GET':
        # Fetch data
        conn = mysql.connector.connect(**DB_CONFIG)
        cursor = conn.cursor(dictionary=True)
        cursor.execute("SELECT ...")
        data = cursor.fetchall()
        cursor.close()
        conn.close()
        
        return render_template('template.html', data=data)
    
    # POST request handling
    elif request.method == 'POST':
        # Process form data
        value = request.form.get('field_name')
        
        # Database operation
        conn = mysql.connector.connect(**DB_CONFIG)
        cursor = conn.cursor()
        cursor.execute("INSERT INTO ...", (value,))
        conn.commit()
        cursor.close()
        conn.close()
        
        flash("Success message", "success")
        return redirect(url_for('module_action'))
```

---

## Coding Standards

### Python Style Guide (PEP 8)

```python
# Imports
import standard_library
import third_party
from local_app import module

# Constants
UPLOAD_FOLDER = 'uploads'
MAX_FILE_SIZE = 20 * 1024 * 1024

# Functions
def calculate_salary(base, incentive, algo):
    """Calculate total salary.
    
    Args:
        base (float): Base salary
        incentive (float): Monthly incentive
        algo (float): Algo allocation
        
    Returns:
        float: Total salary
    """
    return base + incentive + algo

# Classes (if adding)
class EmployeeService:
    """Service for employee operations."""
    
    def __init__(self, db_config):
        self.db_config = db_config
    
    def get_employee(self, emp_code):
        """Fetch employee by code."""
        pass
```

### Database Queries

**Always use parameterized queries:**

```python
# ✅ Correct
cursor.execute("SELECT * FROM user WHERE emp_code = %s", (emp_code,))

# ❌ Wrong (SQL injection risk)
cursor.execute(f"SELECT * FROM user WHERE emp_code = '{emp_code}'")
```

**Always close connections:**

```python
# Method 1: Try-finally
try:
    conn = mysql.connector.connect(**DB_CONFIG)
    cursor = conn.cursor()
    # Operations
finally:
    cursor.close()
    conn.close()

# Method 2: Context manager
with get_db_connection() as conn:
    cursor = conn.cursor()
    # Operations
```

### Error Handling

```python
try:
    conn = mysql.connector.connect(**DB_CONFIG)
    cursor = conn.cursor()
    cursor.execute("INSERT INTO ...", (values,))
    conn.commit()
    flash("Success!", "success")
except mysql.connector.Error as err:
    flash(f"Database error: {err}", "error")
    print(f"[ERROR] {err}")
except Exception as e:
    flash(f"Unexpected error: {e}", "error")
    print(f"[EXCEPTION] {traceback.format_exc()}")
finally:
    cursor.close()
    conn.close()
```

---

## Testing

### Manual Testing Checklist

For each feature:

- [ ] Login as admin - Feature works
- [ ] Login as user - Correct permissions
- [ ] Submit valid data - Success
- [ ] Submit invalid data - Proper error messages
- [ ] Database updated correctly
- [ ] Email notifications sent (if applicable)
- [ ] UI responsive on mobile
- [ ] No console errors

### Unit Testing (Recommended Addition)

```python
# tests/test_employee.py
import unittest
from app import app

class TestEmployeeRoutes(unittest.TestCase):
    def setUp(self):
        self.app = app.test_client()
        self.app.testing = True
    
    def test_employee_list(self):
        # Login first
        response = self.app.post('/login', data={
            'username': 'admin@gmail.com',
            'password': 'admin987'
        })
        
        # Test employee page
        response = self.app.get('/employee')
        self.assertEqual(response.status_code, 200)
    
    def test_add_employee(self):
        # Test employee creation
        pass
```

Run tests:
```bash
python -m pytest tests/
```

---

## Contributing

### Pull Request Guidelines

1. **Branch Naming:**
   - `feature/description` - New features
   - `bugfix/description` - Bug fixes
   - `hotfix/description` - Urgent fixes
   - `docs/description` - Documentation

2. **Commit Messages:**
   ```
   Type: Short description (50 chars)
   
   Detailed explanation if needed (wrap at 72 chars)
   ```
   
   Types: Add, Update, Fix, Remove, Refactor, Docs

3. **PR Description:**
   - What: What does this PR do?
   - Why: Why is this change needed?
   - How: How was it implemented?
   - Testing: How was it tested?
   - Screenshots: (if UI changes)

### Code Review Checklist

- [ ] Code follows project standards
- [ ] No hardcoded credentials
- [ ] Database queries use parameters
- [ ] Error handling present
- [ ] No console.log/print statements (except logging)
- [ ] Works on Chrome, Firefox, Safari
- [ ] Mobile responsive
- [ ] Documentation updated

---

## Debugging

### Enable Debug Mode

```bash
# .env
FLASK_DEBUG=True

# Or run with:
FLASK_DEBUG=1 python run.py
```

### Debug Database Queries

```python
# Print queries before execution
def debug_query(cursor, query, params=None):
    print(f"SQL: {query}")
    print(f"Params: {params}")
    cursor.execute(query, params)

# Use in code
debug_query(cursor, "SELECT * FROM user WHERE emp_code = %s", (code,))
```

### Flask Debug Toolbar (Optional)

```bash
pip install flask-debugtoolbar
``python
from flask_debugtoolbar import DebugToolbarExtension

app.config['DEBUG_TB_ENABLED'] = True
toolbar = DebugToolbarExtension(app)
```

---

## Deployment

See [DEPLOYMENT.md](DEPLOYMENT.md) for production deployment.

### Quick Deploy (Development)

```bash
# Pull latest
git pull origin main

# InstallUpdates
pip install -r requirements.txt

# Run migrations (if any)
python db_migrate.py

# Restart server
supervisorctl restart hrms
```

---

## Common Development Tasks

### Add New Excel Upload Feature

1. Create template in `static/temp/`
2. Add download route:
```python
@app.route('/module/template')
def download_template():
    return send_file('static/temp/template.xlsx', as_attachment=True)
```

3. Add upload route:
```python
@app.route('/module/upload', methods=['POST'])
def upload_data():
    file = request.files['file']
    df = pd.read_excel(file)
    # Process and insert
```

### Add Email Notification

```python
from login import send_email

subject = "Notification Subject"
body = f"""
<p>Hello {user_name},</p>
<p>Your action has been completed.</p>
"""

send_email(user_email, subject, body)
```

### Add New Dashboard Widget

1. Query data in route:
```python
cursor.execute("SELECT COUNT(*) AS count FROM table")
count = cursor.fetchone()['count']
```

2. Pass to template:
```python
return render_template('dashboard.html', count=count)
```

3. Display in HTML:
```html
<div class="widget">
    <h3>{{ count }}</h3>
    <p>Description</p>
</div>
```

---

## Performance Optimization

### Database Optimization

```python
# Use indexes
cursor.execute("CREATE INDEX idx_name ON table(column)")

# Limit results
cursor.execute("SELECT * FROM table LIMIT 100")

# Use joins instead of multiple queries
cursor.execute("""
    SELECT e.*, a.status
    FROM emp_info e
    LEFT JOIN attendance a ON e.emp_code = a.emp_code
""")
```

### Caching

```python
from functools import lru_cache

@lru_cache(maxsize=128)
def get_employee_count():
    # Expensive query
    return count
```

---

## Resources

- **Flask Docs:** https://flask.palletsprojects.com/
- **MySQL Connector:** https://dev.mysql.com/doc/connector-python/
- **Jinja2:** https://jinja.palletsprojects.com/
- **PEP 8:** https://pep8.org/

---

For more information:
- [ARCHITECTURE.md](ARCHITECTURE.md)
- [API_REFERENCE.md](API_REFERENCE.md)
- [DATABASE_SCHEMA.md](DATABASE_SCHEMA.md)
