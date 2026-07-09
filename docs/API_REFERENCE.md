# HRMS API Reference

> Complete API documentation for the HRMS (Human Resource Management System)

## Table of Contents
- [Authentication](#authentication)
- [Employee Management](#employee-management)
- [Attendance](#attendance)
- [Leave Management](#leave-management)
- [Salary Management](#salary-management)
- [Incentive Management](#incentive-management)
- [Algo Management](#algo-management)
- [Mistake & Red Dot](#mistake--red-dot)
- [Reports & Analytics](#reports--analytics)

---

## Base URL

```
Local: http://localhost:8080
Production: https://hrms.company.com
```

## Authentication

All API endpoints require session-based authentication. Users must login first.

### POST /login

**Description:** Authenticate user and create session

**Request:**
```http
POST /login
Content-Type: application/x-www-form-urlencoded

username=user@example.com&password=user123
```

**Response:**
```http
HTTP/1.1 302 Found
Location: /dashboard
Set-Cookie: session=...; HttpOnly; Path=/
```

**Errors:**
- `401`: Invalid credentials

### POST /reset-password

**Description:** Request OTP for password reset

**Request:**
```http
POST /reset-password
Content-Type: application/x-www-form-urlencoded

email=user@example.com
```

**Response:**
```json
{
  "message": "OTP sent to your email"
}
```

### GET /logout

**Description:** End user session

**Response:**
```http
HTTP/1.1 302 Found
Location: /
```

---

## Employee Management

### GET /employee

**Description:** View employee list (admin) or personal profile (user)

**Authorization:** Any authenticated user

**Query Parameters:**
- `q` (string, optional): Search query (admin only)

**Response (Admin):**
```json
{
  "employees": [
    {
      "emp_code": "VTY00003",
      "emp_name": "John Doe",
      "department": "IT",
      "position": "Developer",
      "mail": "john@company.com",
      "contact": "+1234567890"
    }
  ]
}
```

**Response (User):**
```json
{
  "profile": {
    "emp_code": "VTY00003",
    "emp_name": "John Doe",
    "dob": "1990-01-15",
    "pan": "ABCDE1234F",
    "account_no": "1234567890"
  }
}
```

### POST /employee/add

**Description:** Add new employee

**Authorization:** Admin only

**Request:**
```http
POST /employee/add
Content-Type: application/x-www-form-urlencoded

emp_code=VTY00010&emp_name=Jane Smith&company=CompanyA&
doj=2026-01-15&department=HR&position=Manager&
mail=jane@company.com&contact=1234567890&
pmail=jane@personal.com&bankname=Bank of America&
account_no=9876543210&ifsc_code=BOFA0001234
```

**Response:**
```json
{
  "message": "Employee added to emp_info.",
  "status": "success"
}
```

### POST /employee/update

**Description:** Update employee details

**Authorization:** Admin only

**Request:**
```http
POST /employee/update
Content-Type: application/x-www-form-urlencoded

original_emp_code=VTY00010&emp_code=VTY00010&
emp_name=Jane Smith Updated&position=Senior Manager
```

**Response:**
```json
{
  "message": "Employee details updated successfully!"
}
```

### POST /employee/delete

**Description:** Delete multiple employees

**Authorization:** Admin only

**Request:**
```http
POST /employee/delete
Content-Type: application/x-www-form-urlencoded

selected[]=VTY00010&selected[]=VTY00011
```

**Response:**
```json
{
  "message": "Selected employees deleted successfully."
}
```

### GET /employee/fetch/{emp_code}

**Description:** Get employee details by code

**Authorization:** Admin only

**URL Parameters:**
- `emp_code` (string): Employee code

**Response:**
```json
{
  "emp_code": "VTY00003",
  "emp_name": "John Doe",
  "company": "MegaServeTech",
  "doj": "2024-01-15",
  "department": "IT",
  "position": "Developer",
  "mail": "john@megaserve.tech",
  "contact": "1234567890"
}
```

---

## Attendance

### GET /attendance

**Description:** View attendance marking page

**Authorization:** Admin only

**Response:** HTML page with employee list

### POST /attendance/mark

**Description:** Mark daily attendance for all employees

**Authorization:** Admin only

**Request:**
```http
POST /attendance/mark
Content-Type: application/x-www-form-urlencoded

date=2026-01-15&
status_VTY00001=P&
status_VTY00002=L&
status_VTY00003=HD
```

**Status Codes:**
- `P`: Present
- `L`: Leave
- `HD`: Half Day
- `HO`: Holiday

**Response:**
```json
{
  "message": "Attendance submitted successfully."
}
```

### GET /attendance/view

**Description:** View monthly attendance summary

**Authorization:** Admin only

**Query Parameters:**
- `month` (string): Month name or number (1-12)
- `year` (int): Year (e.g., 2026)

**Response:**
```json
{
  "summary": [
    {
      "emp_code": "VTY00003",
      "emp_name": "John Doe",
      "Present": 20,
      "Leave_c": 2,
      "Half_day": 1,
      "Holiday": 4
    }
  ],
  "month_name": "January",
  "year": 2026
}
```

### GET /attendance/user/{emp_code}

**Description:** View individual employee attendance

**Authorization:** Admin only

**URL Parameters:**
- `emp_code` (string): Employee code

**Query Parameters:**
- `month` (int): Month (1-12)
- `year` (int): Year

**Response:** HTML calendar view

### GET /uattendance

**Description:** View personal attendance (User)

**Authorization:** User only

**Response:** HTML calendar showing personal attendance

---

## Leave Management

### GET /leave

**Description:** View leave management page (Admin)

**Authorization:** Admin only

**Response:** HTML with pending leaves and leave summary

### GET /uleave

**Description:** View/apply for leave (User)

**Authorization:** User only

**Response:** HTML showing leave balance and application form

### POST /uleave

**Description:** Submit leave application

**Authorization:** User only

**Request:**
```http
POST /uleave
Content-Type: application/x-www-form-urlencoded

from_date=2026-02-01&to_date=2026-02-03&
leave_type=Casual&day_type=Full Day&
reason=Family function
```

**Response:**
```http
HTTP/1.1 302 Found
Location: /uleave
```

**Side Effects:**
- Sends email notification to HR
- Sends receipt email to employee
- Creates entry with status='Pending'

### GET /leave/action/{token}

**Description:** Approve/reject leave via email link

**Authorization:** Signed token (from email)

**URL Parameters:**
- `token` (string): Signed token containing leave_id and action

**Response:**
```http
HTTP/1.1 200 OK
Content-Type: text/html

<!-- Minimal HTML showing action result -->
```

### POST /approve_leave/{leave_id}

**Description:** Approve leave request

**Authorization:** Admin only

**URL Parameters:**
- `leave_id` (int): Leave application ID

**Response:**
```json
{
  "message": "Leave approved successfully."
}
```

### POST /reject_leave/{leave_id}

**Description:** Reject leave request

**Authorization:** Admin only

**URL Parameters:**
- `leave_id` (int): Leave application ID

**Response:**
```json
{
  "message": "Leave rejected successfully."
}
```

### GET /leave/balance

**Description:** View/manage monthly leave balances

**Authorization:** Admin only

**Query Parameters:**
- `month` (string): Month name
- `year` (int): Year

**Response:** HTML table with editable leave balances

### POST /leave/balance/save

**Description:** Update leave balance entries

**Authorization:** Admin only

**Request:**
```http
POST /leave/balance/save
Content-Type: application/x-www-form-urlencoded

id[]=1&id[]=2&
leaves_taken[]=2&leaves_taken[]=3&
opening_balance[]=5.0&opening_balance[]=6.0&
leaves_accrued[]=1&leaves_accrued[]=1&
year=2026&month=January
```

**Response:**
```json
{
  "message": "Saved changes."
}
```

---

## Salary Management

### GET /salary

**Description:** View salary management page

**Authorization:** Admin only

**Query Parameters:**
- `year` (int): Year
- `month` (string): Month name

**Response:** HTML page showing salary data

### POST /admin/salary/upload

**Description:** Upload salary data via Excel

**Authorization:** Admin only

**Request:**
```http
POST /admin/salary/upload
Content-Type: multipart/form-data

salary_file=@salary_january_2026.xlsx
```

**Excel Columns Required:**
- emp_code
- emp_name
- company
- year
- month
- incentive
- ins_desc
- algo
- algo_desc
- base_salary
- final_salary

**Response:**
```json
{
  "message": "Salary data uploaded successfully"
}
```

**Errors:**
- `400`: Duplicate data exists, missing columns
- `500`: File processing error

### GET /salary/template

**Description:** Download salary Excel template

**Authorization:** Admin only

**Response:**
```http
HTTP/1.1 200 OK
Content-Type: application/vnd.openxmlformats-officedocument.spreadsheetml.sheet
Content-Disposition: attachment; filename=salary.xlsx

[Binary Excel file]
```

### GET /base_salary

**Description:** View/edit base salaries

**Authorization:** Admin only

**Response:** HTML table with base salary data

### POST /base-salary/update/{emp_code}

**Description:** Update employee base salary

**Authorization:** Admin only

**Request:**
```http
POST /base-salary/update/VTY00003
Content-Type: application/x-www-form-urlencoded

base_salary=30000.00
```

**Response:**
```json
{
  "message": "Base salary updated successfully!"
}
```

---

## Incentive Management

### GET /incentive

**Description:** View incentive data

**Authorization:** Admin only

**Query Parameters:**
- `year` (int): Year
- `month` (string): Month name

**Response:** HTML showing incentive summary

### POST /admin/incentive/upload

**Description:** Upload incentive data via Excel

**Authorization:** Admin only

**Request:**
```http
POST /admin/incentive/upload
Content-Type: multipart/form-data

incentive_file=@incentive_jan_2026.xlsx
```

**Excel Columns:**
- emp_code, emp_name, company, year, month
- bonus_average, bonus_amount
- red_dot, policy, red_dot_deduction
- nism_certificate, nism_amount
- final_amount, remark

**Response:**
```json
{
  "message": "Incentive data uploaded successfully"
}
```

### GET /incentive/preview

**Description:** Preview incentive data for month/year

**Authorization:** Admin only

**Query Parameters:**
- `year` (int)
- `month` (string)

**Response:**
```json
[
  {
    "emp_code": "VTY00003",
    "emp_name": "John Doe",
    "amount": 5000.00
  }
]
```

### GET /incentive/template

**Description:** Download incentive Excel template

**Authorization:** Admin only

**Response:** Excel file download

---

## Algo Management

### GET /algo

**Description:** View algo allocation data

**Authorization:** Admin only

**Query Parameters:**
- `year` (int)
- `month` (string)

**Response:** HTML showing algo data

### POST /admin/algo/upload

**Description:** Upload algo data via Excel

**Authorization:** Admin only

**Request:**
```http
POST /admin/algo/upload
Content-Type: multipart/form-data

algo_file=@algo_january_2026.xlsx
```

**Excel Columns:**
- emp_code, emp_name, company, year, month
- amount_allocated, return_amt, remark

**Response:**
```json
{
  "message": "Algo data uploaded successfully"
}
```

---

## Mistake & Red Dot

### GET /mistake

**Description:** View mistake log

**Authorization:** Admin only

**Response:** HTML table of mistakes

### POST /mistake/add

**Description:** Add new mistake entry

**Authorization:** Admin only

**Request:**
```http
POST /mistake/add
Content-Type: application/x-www-form-urlencoded

emp_code=VTY00003&date=2026-01-15&
mistake=Red Dot&impact=500&remark=Late submission
```

**Response:**
```json
{
  "message": "Mistake added successfully."
}
```

### GET /reddot

**Description:** View red dot penalty list

**Authorization:** Admin only

**Response:** HTML table

### POST /api/reddot/update/{id}

**Description:** Update red dot entry

**Authorization:** Admin only

**Request:**
```http
POST /api/reddot/update/123
Content-Type: application/json

{
  "red_dot": 2,
  "remark": "Updated penalty"
}
```

**Response:**
```json
{
  "message": "Red Dot entry updated."
}
```

---

## Reports & Analytics

### GET /dashboard

**Description:** View dashboard

**Authorization:** Any authenticated user

**Response (Admin):**
```json
{
  "attendance_summary": {
    "P": 150,
    "L": 10,
    "HD": 5
  },
  "month_leaves": 45,
  "pending_leaves": 12,
  "salary_total": 1500000.00,
  "algo_total": 250000.00
}
```

**Response (User):**
```json
{
  "month_attendance": {
    "P": 20,
    "L": 2,
    "HD": 1
  },
  "user_month_leaves": 2,
  "user_last_incentive": 5000.00,
  "user_last_salary": 35000.00
}
```

### POST /get_attendance_list

**Description:** Get employees with specific attendance status

**Authorization:** Admin only

**Request:**
```json
{
  "status": "P"
}
```

**Response:**
```json
[
  {
    "emp_name": "John Doe",
    "emp_code": "VTY00003"
  }
]
```

### GET /uinsight

**Description:** View personal salary/incentive insights

**Authorization:** User only

**Query Parameters:**
- `year` (int)
- `month` (string)

**Response:** HTML showing salary breakdown

---

## Error Responses

### Standard Error Format

```json
{
  "error": "Error message description",
  "status": "error"
}
```

### HTTP Status Codes

- `200`: Success
- `302`: Redirect
- `400`: Bad Request (invalid data)
- `401`: Unauthorized (not logged in)
- `403`: Forbidden (insufficient permissions)
- `404`: Not Found
- `500`: Internal Server Error

---

## Rate Limiting

Currently not implemented. Recommended for production:
- Login: 5 requests/minute
- API endpoints: 100 requests/minute
- File uploads: 10 requests/hour

---

## Authentication Flow

```
1. POST /login → Create session
2. GET /dashboard → Session validated
3. POST /employee/add → Session + role check
4. GET /logout → Session destroyed
```

---

For more information, see:
- [USER_GUIDE.md](USER_GUIDE.md) - End-user documentation
- [DEVELOPER_GUIDE.md](DEVELOPER_GUIDE.md) - Development guide
- [ARCHITECTURE.md](ARCHITECTURE.md) - System architecture
