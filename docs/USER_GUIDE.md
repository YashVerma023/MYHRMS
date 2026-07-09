# HRMS User Guide

> Complete guide for end-users of the HRMS system

## Table of Contents
- [Getting Started](#getting-started)
- [Admin Features](#admin-features)
- [User Features](#user-features)
- [Common Tasks](#common-tasks)
- [Best Practices](#best-practices)

---

## Getting Started

### First Login

1. **Open your browser** and navigate to the HRMS URL

2. **Enter credentials:**
   - Email: Your official email address
   - Password: Provided by HR admin

3. **Click Login**

4. **Change Password** (recommended):
   - Click "Forgot Password" on login page
   - Enter your email
   - Check email for OTP
   - Enter OTP and new password

---

## Admin Features

### Dashboard

**Access:** Login as admin → Dashboard

**Information Displayed:**
- Today's attendance summary (Present/Leave/Half-Day)
- Monthly leave applications count
- Pending leave requests
- Previous month's salary total
- Previous month's algo allocation
- Tuesday/Thursday leave statistics

### Employee Management

#### Add New Employee

1. Navigate to **Employees** → **Add Employee**
2. Fill in required fields:
   - Employee Code (e.g., VTY00010)
   - Full Name
   - Company
   - Date of Joining
   - Department
   - Position
   - Official Email
   - Contact Number
3. Fill optional fields:
   - Date of Birth
   - PAN Card Number
   - Aadhar Number
   - Personal Email & Contact
   - Bank Details (Name, Account Number, IFSC)
4. Click **Save**

#### Search Employees

1. Go to **Employees**
2. Use search box to filter by:
   - Employee Code
   - Name
   - Department
   - Company
3. Results update in real-time

#### Update Employee

1. Find employee in list
2. Click **Edit** button
3. Modify fields
4. Click **Update**

> **Note:** Changing employee code will update all related records

#### Delete Employees

1. Select employees using checkboxes
2. Click **Delete Selected**
3. Confirm deletion
4. Records are permanently removed

### Attendance Management

#### Mark Daily Attendance

1. Navigate to **Attendance** → **Mark Attendance**
2. Select date (defaults to today)
3. For each employee, select status:
   - **P** - Present
   - **L** - Leave
   - **HD** - Half Day
   - **HO** - Holiday
4. Click **Submit Attendance**

> **Tip:** Attendance is auto-saved with month/year for easy reporting

#### View Monthly Summary

1. Go to **Attendance** → **View Attendance**
2. Select Month and Year
3. View summary table showing:
   - Employee Code & Name
   - Present days
   - Leave days
   - Half days
   - Holidays

#### View  Individual Attendance

1. In attendance summary, click employee name
2. See calendar view with:
   - Color-coded days
   - Monthly statistics
   - Detailed breakdown

### Leave Management

#### View Pending Requests

1. Go to **Leave Management**
2. See pending requests table with:
   - Employee details
   - Leave dates
   - Leave type (Casual/Sick)
   - Reason
   - Applied date

#### Approve/Reject Leaves

**Method 1: Email (Quick)**
1. Receive email notification
2. Click "Approve" or "Reject" button
3. Action applied instantly

**Method 2: Dashboard**
1. Go to **Leave Management**
2. Find request in pending list
3. Click **Approve** or **Reject**
4. Employee receives email notification

#### Manage Leave Balances

1. Navigate to **Leave** → **Leave Balance**
2. Select Month and Year
3. View/edit for each employee:
   - Opening Balance
   - Leaves Accrued (monthly)
   - Leaves Taken
   - Closing Balance
   - LWP (Leave Without Pay)
4. Make adjustments as needed
5. Click **Save Changes**

> **Accrual Pattern:** 1 leave, 1 leave, 2 leaves (repeating cycle based on joining month)

### Salary Management

#### Upload Salary Data

1. Go to **Salary Management**
2. Download template: Click **Download Template**
3. Fill Excel sheet with:
   - Employee Code, Name, Company
   - Year, Month
   - Base Salary
   - Incentive, Incentive Description
   - Algo, Algo Description
   - Final Salary
4. Save Excel file
5. Click **Upload Salary File**
6. Select file
7. Submit

> **Note:** Duplicate month/year data is rejected

#### View Salary Reports

1. Select Year and Month
2. View salary breakdown for all employees
3. Export or print as needed

#### Manage Base Salaries

1. Go to **Salary** → **Base Salary**
2. View list of all employees
3. Click **Edit** next to employee
4. Enter new base salary
5. Save

### Incentive Management

#### Upload Incentive Data

1. Navigate to **Incentive Management**
2. Download template
3. Fill Excel with:
   - Employee details
   - Bonus Average & Amount
   - Red Dot count & deduction
   - NISM Certificate (Yes/No)
   - NISM Amount
   - Final Amount
   - Remarks
4. Upload file

#### View Incentive Reports

1. Select Month and Year
2. View summary or detailed view
3. Check NISM status
4. Review red dot deductions

### Algo Management

1. Go to **Algo Management**
2. Upload algo data via Excel template
3. View returns and allocations
4. Track performance by month

### Mistake & Red Dot Tracking

#### Log Mistake

1. Navigate to **Mistakes**
2. Click **Add Mistake**
3. Fill form:
   - Select Employee
   - Select Date
   - Mistake Type (Red Dot/Algo)
   - Financial Impact
   - Remarks
4. Submit

> **Auto-Action:** Red Dots are automatically added to penalty table

#### Manage Red Dots

1. Go to **Red Dot Management**
2. View penalty list
3. Edit red dot values as needed
4. Add remarks for documentation

---

## User Features

### Personal Dashboard

**Access:** Login as user → Dashboard

**View:**
- Monthly attendance summary
- Leaves applied this month
- Last month's incentive
- Last month's salary

### View Profile

1. Click **Profile** or **Employee Info**
2. See your complete details:
   - Personal information
   - Contact details
   - Bank information
   - Employment details

> **Note:** Users cannot edit their own profile. Contact HR for changes.

### View Attendance

1. Go to **My Attendance**
2. Select Month and Year
3. View calendar with:
   - Color-coded attendance
   - Monthly summary
   - Present/Leave/Half-day counts

**Color Legend:**
- 🟢 Green = Present
- 🔴 Red = Leave
- 🟡 Yellow = Half Day
- 🔵 Blue = Holiday

### Apply for Leave

1. Navigate to **Leave** → **Apply Leave**
2. Fill leave application:
   - **From Date:** Start date
   - **To Date:** End date (same for single day)
   - **Leave Type:** Casual or Sick
   - **Day Type:** Full Day or Half Day
   - **Reason:** Detailed explanation
3. Click **Submit Application**

**What Happens Next:**
1. You receive confirmation email
2. HR receives notification with approve/reject buttons
3. You get email when HR takes action
4. Status updates in your leave history

### Check Leave Balance

1. Go to **Leave** section
2. View current month's balance:
   - Opening Balance
   - Leaves Accrued this month
   - Leaves Taken
   - Updated Balance

> **Leave Calculation:** Balance = Opening + Accrued - Taken

### View Salary & Incentive

1. Navigate to **Insights**
2. Select Month and Year
3. View breakdown:
   - Base Salary
   - Incentive details
   - Algo allocation
   - Final salary

---

## Common Tasks

### Password Reset

1. Go to login page
2. Click **Forgot Password**
3. Enter your email address
4. Click **Send OTP**
5. Check email for 6-digit code
6. Enter OTP on the page
7. Enter new password
8. Confirm new password
9. Click **Reset Password**

> **Security:** OTP expires after 15 minutes

### Attendance Queries

**I was marked Leave but I was present:**
1. Contact HR immediately
2. Provide proof if needed
3. Admin will correct attendance

**My attendance is missing:**
1. Check if date was marked
2. Contact HR with date details
3. Admin will add attendance

### Leave Queries

**My leave application is pending for days:**
1. Contact HR via email
2. Check if HR received notification
3. HR can manually process

**I want to cancel leave application:**
1. Contact HR immediately
2. Admin can reject the application
3. Submit new application if needed

**Leave balance seems wrong:**
1. Check with HR
2. Admin can adjust balance
3. View previous months for history

### Salary Queries

**Salary not showing:**
1. Check if data uploaded for that month
2. Contact HR/Finance
3. Admin will upload data

**Salary amount incorrect:**
1. Contact HR with discrepancy details
2. Admin will verify and correct
3. Re-upload corrected data if needed

---

## Best Practices

### For Admins

1. **Daily Tasks:**
   - Mark attendance before noon
   - Check pending leave requests
   - Respond to employee queries

2. **Monthly Tasks:**
   - Review attendance summary
   - Upload salary data by 1st of next month
   - Upload incentive data
   - Verify leave balances

3. **Data Management:**
   - Keep Excel templates updated
   - Backup database monthly
   - Cross-verify uploaded data
   - Maintain audit logs

4. **Security:**
   - Change password regularly
   - Don't share admin credentials
   - Log out after use
   - Review user access periodically

### For Users

1. **Leave Applications:**
   - Apply at least 2 days in advance (casual leave)
   - Provide clear reasons
   - Check leave balance before applying
   - Keep email confirmations

2. **Attendance:**
   - Check attendance regularly
   - Report discrepancies immediately
   - Keep proof for remote work days

3. **Profile:**
   - Keep personal email updated
   - Inform HR of contact changes
   - Update bank details when needed

4. **Security:**
   - Don't share password
   - Log out from shared computers
   - Change password if compromised
   - Use strong passwords

---

## Keyboard Shortcuts

- **Ctrl + S:** Save forms (where applicable)
- **Ctrl + F:** Search in tables
- **Esc:** Close modals/popups
- **Tab:** Navigate form fields

---

## Mobile Usage

The HRMS is mobile-responsive. Access from phone/tablet:

1. Open browser
2. Navigate to HRMS URL
3. Login normally
4. Interface adapts to screen size

**Recommended:** Use landscape mode for better table viewing

---

## Getting Help

### In-App Help

- Hover over (?) icons for tooltips
- Check field labels for guidance
- Red asterisk (*) = required field

### Contact Support

- **Email:** hr@megaserve.tech
- **Phone:** Contact HR department
- **Emergency:** Call office number

### Training

New users should complete onboarding with HR to learn:
- Basic navigation
- Common workflows
- Data entry standards
- Company policies

---

For technical documentation, see:
- [INSTALLATION.md](INSTALLATION.md)
- [API_REFERENCE.md](API_REFERENCE.md)
- [TROUBLESHOOTING.md](TROUBLESHOOTING.md)
