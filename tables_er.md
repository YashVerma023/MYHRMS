# HRMS — Entity-Relationship (ER) Diagram & Table Relationships

> **Source of truth:** `db_schema_setup.py` (`EMP_INFO_COLUMNS`, `USER_REQUEST_COLUMNS`, `TABLE_SCHEMAS`, `TRIGGERS`) + the runtime table `incentive_red_dot_baseline` created in `app.py:460`. Generated 2026-07-07.
>
> **Read this first — the integrity reality:** this schema has **exactly one database-enforced foreign key** (`incentive_pending.emp_code -> emp_info.emp_code`). *Every other relationship below is "by convention"* — the columns line up and the application joins on them, but MySQL does **not** enforce them. Two relationships are kept in sync by **triggers** (`emp_info`/`doj -> status`). So the diagram shows how the app *treats* the tables as connected, not what the database guarantees. (See the caveats at the end and `system_design.md` DAT-01…DAT-03.)

---

## 1. The big picture

`emp_info` is the **hub**: its `emp_code` is the primary key that (almost) every other table carries as its link column. Employees and managers both live in `emp_info` — a manager is just an employee whose `emp_code` appears in other employees' `manager_code`.

- **Link column for ~90% of relationships:** `emp_code` (⚠ but its type drifts — `VARCHAR(20)/(10)/(50)`; feedback uses `employee_code`).
- **Payroll tables** are keyed by the **composite** `(emp_code, year, month)`.
- **Manager scoping** uses `emp_info.manager_code` -> `emp_info.emp_code` (a self-reference).
- **Two login tables:** `user` (all roles, keyed by `emp_code`) and `manager_credentials` (managers only, keyed by `manager_code`).

---

## 2. ER diagram

```mermaid
erDiagram
    %% ---------- HUB ----------
    emp_info {
        varchar emp_code PK
        varchar emp_name
        varchar company
        date    doj
        varchar department
        varchar manager_code FK "-> emp_info.emp_code (self)"
        varchar assigned_position
        varchar custom_position
        varchar mail
        varchar contact
        date    dob
        varchar profile_pic
    }

    %% ---------- IDENTITY / MASTER (1:1 by emp_code) ----------
    user {
        varchar emp_code PK
        varchar emp_name
        varchar pmail
        varchar Role
        varchar password
    }
    manager_credentials {
        varchar manager_code PK "= a manager's emp_code (convention)"
        varchar password
    }
    status {
        varchar emp_code PK
        varchar emp_name
        date    doj
        date    c_doj
        date    l_doj
        enum    status "Active/Inactive"
        int     is_deleted
        datetime deleted_at
    }
    doj {
        varchar emp_code PK
        varchar emp_name
        date    doj
        date    c_doj
        date    ins_start
        date    algo_start
        int     current_algo_allocation
        date    last_algo_paid_date
    }
    b_salary {
        varchar emp_code PK
        varchar emp_name
        float   base_salary
    }
    profile_picture_store {
        varchar emp_code PK
        varchar filename
        varchar content_type
        blob    image_data
        timestamp updated_at
    }

    %% ---------- ATTENDANCE & LEAVE (1:N by emp_code) ----------
    attendance {
        bigint  id PK
        varchar emp_code FK
        varchar emp_name
        date    Date "UNIQUE(emp_code, Date)"
        varchar Status
        varchar Month
        int     Year
    }
    leave_application {
        int     id PK
        varchar emp_code FK
        varchar emp_name
        varchar month_year
        decimal leave_count
        date    from_date
        date    to_date
        varchar leave_type
        varchar day_type
        enum    manager_action
        enum    admin_action
        enum    status
        varchar manager_approved_by
        varchar admin_approved_by
        int     is_cancelled
    }
    leave_summary {
        int     id PK
        varchar emp_code FK
        varchar emp_name
        varchar month_year "UNIQUE(emp_code, month_year)"
        decimal leaves_taken
        decimal leaves_accrued
        decimal opening_balance
        decimal closing_balance
        float   lwp
        decimal opening_pl
        decimal opening_cl
        decimal closing_pl
        decimal closing_cl
        tinyint manual_override
        text    manual_fields
    }

    %% ---------- PAYROLL (1:N by emp_code + year + month) ----------
    salary {
        varchar emp_code FK
        varchar emp_name
        varchar company
        int     year
        varchar month
        float   incentive
        float   algo
        float   base_salary
        float   final_salary
    }
    algo {
        varchar emp_code FK
        varchar emp_name
        varchar company
        int     year
        varchar month
        float   amount_allocated
        float   return_amt
        text    remark
    }
    incentive {
        varchar emp_code FK
        varchar emp_name
        varchar company
        int     year
        varchar month
        float   bonus_average
        float   bonus_amount
        decimal red_dot
        text    policy
        float   red_dot_deduction
        text    nism_certificate
        float   nism_amount
        float   final_amount
        text    remark
    }
    incentive_detailed_log {
        int     id PK
        varchar emp_code FK
        varchar emp_name
        int     year
        varchar month "UNIQUE(emp_code, year, month)"
        text    policy
        float   incentive_amount
        float   red_dot_deduction_amount
        float   working_days
        float   previous_incentive_carry_forward
        float   final_bonus_amount
        float   amount_to_disburse
        float   carry_forward_for_month
    }
    incentive_red_dot_baseline {
        varchar emp_code PK
        int     year PK
        varchar month PK
        decimal base_red_dot
        text    base_detail_remarks
        text    base_summary_remark
        varchar baseline_source "upload/inferred/materialized"
    }
    incentive_pending {
        int     id PK
        varchar emp_code FK "REAL foreign key -> emp_info"
        float   amount
        varchar reason
        date    date_added
    }

    %% ---------- MISTAKES / RED DOT ----------
    mistake {
        int     id PK
        varchar emp_name
        varchar emp_code FK
        date    date
        varchar month
        int     year
        enum    mistake "Red Dot/Algo"
        decimal impact
        text    remark
    }
    reddot {
        int     id PK
        int     mistake_id FK "-> mistake.id, UNIQUE (1:1)"
        varchar emp_code FK
        varchar emp_name
        date    date
        varchar month
        int     year
        decimal red_dot
        text    remark
    }

    %% ---------- REQUESTS ----------
    user_requests {
        int     id PK
        varchar emp_code FK
        varchar emp_name
        varchar request_title
        text    request_description
        varchar manager_action
        varchar admin_action
        varchar status
        varchar action_by
        datetime action_date
    }

    %% ---------- FEEDBACK ----------
    feedback_tracking {
        int     id PK
        varchar employee_code FK "note: employee_code, not emp_code"
        varchar employee_name
        varchar manager_code FK "-> emp_info.emp_code"
        varchar feedback_cycle
        date    due_date
        date    trigger_date
        enum    status "Pending/Completed"
        varchar completed_by
        datetime completed_on
    }
    feedback_mail {
        int     id PK
        varchar mail_id
        varchar role
        varchar emp_code FK "UNIQUE(mail_id, role, emp_code)"
    }
    feedback_mail_log {
        int     id PK
        varchar emp_code FK
        varchar cycle_label
        date    milestone_date
        date    trigger_date
        timestamp sent_at
    }

    %% ---------- STANDALONE (no employee link) ----------
    odte {
        int     id PK
        date    date
        varchar index_value
        timestamp created_at
    }

    %% ================= RELATIONSHIPS =================
    %% Solid line ( -- ) = DB-enforced FK. Dashed ( .. ) = by convention / trigger.

    %% Self-reference: a manager (emp_info row) has many reports
    emp_info ||..o{ emp_info : "manager_code -> emp_code"

    %% Identity / master — one-to-one on emp_code
    emp_info ||..o| user                  : "emp_code (login identity)"
    emp_info ||..o| status                : "emp_code (TRIGGER-synced)"
    emp_info ||..o| doj                   : "emp_code"
    doj      ||..o| status                : "emp_code (TRIGGER-synced)"
    emp_info ||..o| b_salary              : "emp_code"
    emp_info ||..o| profile_picture_store : "emp_code"
    emp_info ||..o| manager_credentials   : "manager_code = emp_code (convention)"

    %% Attendance & leave — one-to-many on emp_code
    emp_info ||..o{ attendance        : "emp_code (+Date unique/day)"
    emp_info ||..o{ leave_application : "emp_code"
    emp_info ||..o{ leave_summary     : "emp_code (+month_year unique)"

    %% Payroll — one-to-many on (emp_code, year, month)
    emp_info ||..o{ salary                     : "emp_code+year+month"
    emp_info ||..o{ algo                       : "emp_code+year+month"
    emp_info ||..o{ incentive                  : "emp_code+year+month"
    emp_info ||..o{ incentive_detailed_log     : "emp_code+year+month"
    emp_info ||..o{ incentive_red_dot_baseline : "emp_code+year+month"
    emp_info ||--o{ incentive_pending          : "emp_code (ENFORCED FK)"

    %% Mistakes / red dot
    emp_info ||..o{ mistake : "emp_code"
    mistake  ||..o| reddot  : "mistake_id (1:1, unique)"
    emp_info ||..o{ reddot  : "emp_code"

    %% Requests
    emp_info ||..o{ user_requests : "emp_code"

    %% Feedback
    emp_info ||..o{ feedback_tracking : "employee_code (+manager_code)"
    emp_info ||..o{ feedback_mail     : "emp_code (recipient config)"
    emp_info ||..o{ feedback_mail_log : "emp_code (send log)"
```

**Legend**
- **Solid line (`||--o{`)** = relationship the database actually enforces. Only one exists: `incentive_pending -> emp_info`.
- **Dashed line (`||..o{`)** = logical relationship maintained by the **application** (and, where noted, by **triggers**). MySQL does not enforce it — orphaned rows are possible.
- `||--o|` / `||..o|` = one-to-**zero-or-one** · `||..o{` = one-to-**many** · the self-loop on `emp_info` is the manager->reports hierarchy.
- `PK` primary key · `FK` link column (logical unless the label says ENFORCED) · `UNIQUE(...)` composite uniqueness that acts as the natural key.

---

## 3. Relationship reference table

| # | Parent | Child | Link column(s) | Cardinality | Enforced by | Notes |
|---|--------|-------|----------------|-------------|-------------|-------|
| 1 | `emp_info.emp_code` | `emp_info.manager_code` | `manager_code -> emp_code` | 1 : N | convention | Manager hierarchy (self-reference). Used by every manager-scoped query. |
| 2 | `emp_info.emp_code` | `user.emp_code` | `emp_code` | 1 : 0..1 | convention | Login identity + `Role`. Login reads `user` by `pmail`. |
| 3 | `emp_info.emp_code` | `manager_credentials.manager_code` | `emp_code = manager_code` | 1 : 0..1 | convention | Separate manager password store. |
| 4 | `emp_info.emp_code` | `status.emp_code` | `emp_code` | 1 : 0..1 | **TRIGGER** | `trg_emp_info_ai/au_status` auto-insert/update `status`. Holds `is_deleted` soft-delete flag. |
| 5 | `emp_info.emp_code` | `doj.emp_code` | `emp_code` | 1 : 0..1 | convention | Dates of joining / algo start. |
| 6 | `doj.emp_code` | `status.emp_code` | `emp_code` | 1 : 0..1 | **TRIGGER** | `trg_doj_ai/au_status` push `c_doj`/`l_doj` into `status`. |
| 7 | `emp_info.emp_code` | `b_salary.emp_code` | `emp_code` | 1 : 0..1 | convention | Base salary master. |
| 8 | `emp_info.emp_code` | `profile_picture_store.emp_code` | `emp_code` | 1 : 0..1 | convention | Profile photo blob. |
| 9 | `emp_info.emp_code` | `attendance.emp_code` | `emp_code` (+`Date`) | 1 : N | convention | `UNIQUE(emp_code, Date)` -> one row per employee per day. |
| 10 | `emp_info.emp_code` | `leave_application.emp_code` | `emp_code` | 1 : N | convention | Two-level workflow (`manager_action`, `admin_action`). |
| 11 | `emp_info.emp_code` | `leave_summary.emp_code` | `emp_code` (+`month_year`) | 1 : N | convention | `UNIQUE(emp_code, month_year)` -> one row per employee per month. |
| 12 | `emp_info.emp_code` | `salary` | `emp_code`+`year`+`month` | 1 : N | convention | ⚠ no PK/unique — duplicate rows possible (DAT-02). |
| 13 | `emp_info.emp_code` | `algo` | `emp_code`+`year`+`month` | 1 : N | convention | ⚠ no PK/unique. |
| 14 | `emp_info.emp_code` | `incentive` | `emp_code`+`year`+`month` | 1 : N | convention | ⚠ no PK/unique. |
| 15 | `emp_info.emp_code` | `incentive_detailed_log` | `emp_code`+`year`+`month` | 1 : N | convention | `UNIQUE(emp_code, year, month)` — the computed audit log. |
| 16 | `emp_info.emp_code` | `incentive_red_dot_baseline` | `emp_code`+`year`+`month` | 1 : N | convention | Runtime table (`app.py:460`); `PRIMARY KEY(emp_code, year, month)`. |
| 17 | `emp_info.emp_code` | `incentive_pending.emp_code` | `emp_code` | 1 : N | **✅ FOREIGN KEY** | The only DB-enforced FK in the whole schema. |
| 18 | `emp_info.emp_code` | `mistake.emp_code` | `emp_code` | 1 : N | convention | Red-dot / algo mistakes (drive incentive deductions). |
| 19 | `mistake.id` | `reddot.mistake_id` | `mistake_id` | 1 : 1 | convention | `UNIQUE(mistake_id)` mirrors each `Red Dot` mistake into `reddot`. |
| 20 | `emp_info.emp_code` | `reddot.emp_code` | `emp_code` | 1 : N | convention | Also indexed by `(emp_code, year, month)`. |
| 21 | `emp_info.emp_code` | `user_requests.emp_code` | `emp_code` | 1 : N | convention | Two-level request workflow. |
| 22 | `emp_info.emp_code` | `feedback_tracking.employee_code` | **`employee_code`** | 1 : N | convention | ⚠ column named `employee_code`, not `emp_code`. Also carries `manager_code`. |
| 23 | `emp_info.emp_code` | `feedback_mail.emp_code` | `emp_code` | 1 : N | convention | Feedback-recipient configuration. |
| 24 | `emp_info.emp_code` | `feedback_mail_log.emp_code` | `emp_code` | 1 : N | convention | Log of feedback mails sent. |
| — | *(none)* | `odte` | — | standalone | — | 0DTE index values by date; not linked to any employee. |

---

## 4. Clusters at a glance

**Identity & master data** (one row per employee, joined on `emp_code`):
`emp_info` -> `user`, `manager_credentials`, `status`, `doj`, `b_salary`, `profile_picture_store`.
`status` is special — it is **auto-maintained by triggers** from both `emp_info` and `doj`, and it is the table that carries the `is_deleted` / `status` (Active/Inactive) flags the rest of the app filters on.

**Attendance & leave** (many rows per employee):
`attendance` (one per day, `UNIQUE(emp_code, Date)`), `leave_application` (each application, two-level approval), `leave_summary` (one per month, `UNIQUE(emp_code, month_year)`).

**Payroll** (many rows per employee, natural key `emp_code + year + month`):
`salary`, `algo`, `incentive` (⚠ none have a PK/unique key), `incentive_detailed_log` (unique, the computed log), `incentive_red_dot_baseline` (runtime), `incentive_pending` (the one real FK).

**Mistakes -> red dot -> incentive:** `mistake` rows of type `Red Dot` are mirrored 1:1 into `reddot` via `mistake_id`; `reddot` counts feed the incentive red-dot deduction.

**Requests:** `user_requests` — same two-level (`manager_action` -> `admin_action`) pattern as leave.

**Feedback:** `feedback_tracking` (per-employee per-cycle, keyed on `employee_code`), `feedback_mail` (recipient config), `feedback_mail_log` (send log).

**Standalone:** `odte` (0DTE index values by date — no employee relationship).

---

## 5. How the joins are actually written in code

Because there are almost no FKs and `emp_code` values are dirty, the application joins defensively — e.g. the employee listing:

```sql
SELECT ...
FROM emp_info
LEFT JOIN status s  ON LOWER(TRIM(s.emp_code)) = LOWER(TRIM(emp_info.emp_code))
LEFT JOIN user   u  ON LOWER(TRIM(u.emp_code)) = LOWER(TRIM(emp_info.emp_code))
WHERE emp_info.manager_code = %s   -- manager scoping
```

Manager scoping everywhere is `SELECT emp_code FROM emp_info WHERE manager_code = %s`, then an `IN (...)` over the results.

---

## 6. Integrity caveats (why this diagram is "logical", not "guaranteed")

These are the reasons the relationships above are fragile — each is tracked in `system_design.md`:

1. **Only 1 enforced FK** (`incentive_pending -> emp_info`). Deleting an employee (`DELETE FROM emp_info` / `user`) leaves orphaned rows across attendance, leave, salary, incentive, mistake, reddot, requests, feedback — nothing stops it (DAT-04).
2. **`emp_code` type drift:** `VARCHAR(20)` in `emp_info`/`status`/`doj`/`user`/`attendance`/`algo`/`incentive`; `VARCHAR(10)` in `leave_application`/`leave_summary`/`b_salary`/`salary`/`mistake`/`incentive_pending`; `VARCHAR(50)` in `reddot`/feedback tables; `VARCHAR(100)` in the runtime baseline. This blocks real FK creation and can truncate long codes (DAT-03).
3. **`feedback_tracking` uses `employee_code`**, not `emp_code` — the one naming exception; easy to miss when joining.
4. **`salary` / `algo` / `incentive` have no primary key or unique key** — re-uploading a period inserts duplicate rows; dedup is application-only (DAT-02).
5. **`LOWER(TRIM(emp_code))` joins (~100 places)** are non-sargable and exist only because padded/case-inconsistent codes were allowed in — they defeat every index (DAT-03).
6. **The manager link is a bare string** (`emp_info.manager_code`), not validated against `emp_info.emp_code`; a typo silently gives a manager an empty team.
7. **`reddot.mistake_id -> mistake.id` is UNIQUE but not an FK** — deleting a `mistake` row does not cascade to `reddot`.

> **Target (see `system_design.md` Phase 2):** normalize `emp_code` to one type + `TRIM` the data, add `UNIQUE(emp_code, year, month)` + `id` PKs to the payroll tables, then add real foreign keys (`ON UPDATE CASCADE` where the rename flow needs it) or documented orphan-detection — at which point this ER diagram becomes an *enforced* one.
