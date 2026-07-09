# HRMS — System Design & Phase-Wise Modernization Plan

> **Status:** Living design document · **Created:** 2026-07-07 · **Target repo:** the deployed HRMS Flask + MySQL application (root contains `app.py`, `login.py`, `db_schema_setup.py`, `config.py`, `templates/`, `static/`).
>
> **Audience:** This document is written to be executed by an engineer *or an LLM coding agent*, one phase at a time. Every phase is self-contained, ordered so that **no working flow breaks**, and ends with explicit **acceptance criteria** and a **rollback** note. File paths and line numbers refer to the codebase as audited on 2026-07-07; re-`grep` before editing because line numbers drift as you apply earlier phases.

---

## 0. How to use this document

1. **Read Part 1 (Context)** to understand what the system is and how it is built.
2. **Read Part 2 (Issue Catalog)** — this is the "what is currently wrong and how to fix it" reference. Every issue has an ID (e.g. `SEC-01`), a severity, a location, and a resolution. Phases in Part 4 reference these IDs.
3. **Read Part 3 (Target Architecture)** — the folder structure and module design we are converging on.
4. **Execute Part 4 (Phases)** in order. Each phase says exactly what to **add**, **modify**, **merge**, and **delete**. Do one phase, verify it, commit it, then move on.
5. **Part 5 (UI/UX)** is the front-end plan — layout and style only, the existing colour palette is preserved.
6. **Appendices** hold the raw inventories: dead-code deletion list, duplication merge map, and the full route table.

**Golden rules for every phase**
- The app is **already deployed and in daily use**. Prefer additive, backward-compatible changes. Never change a route's URL or a template's rendered output without a compatibility shim.
- **Never print or commit secret values.** Where this document references a credential (SMTP password, DB password, secret key), it names the *location* so you can rotate it — it never reproduces the value.
- After each phase, run the app end-to-end for at least one role (Admin, Manager, User) before committing.
- Keep `app.py` importable at every step. The decomposition (Phase 6) moves code out of `app.py` gradually via blueprints; `app.py` remains the composition root.

---

# PART 1 — PROJECT CONTEXT

## 1.1 What the system does

A multi-tenant-ish **Human Resource Management System** for an organization ("MegaServe") with four roles:

| Role | Portal templates | Capability |
|------|------------------|------------|
| **Admin** | `templates/Admin/` (28 files) | Full CRUD on employees, attendance, leave approval, incentive/algo/salary uploads and processing, red-dot mistakes, requests, feedback. |
| **Super Admin** | served through Admin views + `templates/SuperAdmin/index.html` | Admin powers **plus** cross-company visibility and a company picker. Logs in as role `admin` with a session flag `is_super_admin`. |
| **Manager** | `templates/Manager/` (19 files) | Read/approve scoped to their own team (subordinates whose `emp_info.manager_code` = the manager's code). |
| **User (Employee)** | `templates/User/` (13 files) | Self-service: view attendance, apply/cancel leave, raise requests, view incentive/insights, complete feedback. |

**Core domains:** Employees, Attendance, Leave (two-level approval: manager → admin), Incentive (percentage → slab amount, red-dot deductions, NISM policy, carry-forward remarks), Algo allocation, Salary, User Requests (two-level workflow), Feedback (DOJ-anniversary mail cycle), and authentication/password-reset.

## 1.2 Technology stack

- **Backend:** Python 3.11 (Docker) / 3.12 (dev), Flask 3.1.1, served by Gunicorn (`gunicorn run:app`).
- **DB:** MySQL 8.0 via `mysql-connector-python` 9.4.0. Connection target is either a Cloud SQL unix socket or a TCP `DATABASE_URL` (`config.py`).
- **Data/Excel:** pandas (unpinned) + openpyxl for incentive/algo/salary upload/export.
- **Auth/tokens:** Werkzeug password hashing, `itsdangerous` timed serializers for email action links.
- **Email:** raw `smtplib` to Gmail SMTP, called synchronously inside request handlers.
- **Frontend:** server-rendered Jinja2 (65 templates), vanilla JS (`static/scripts/global-ui.js` + a few page scripts), one main stylesheet `static/modern-ui.css` (2,135 lines, the real design system).
- **Deploy:** Docker + `docker-compose.yml`; production documented as Gunicorn on Cloud Run.

## 1.3 Repository map (current)

```
HRMS/
├── app.py                  # 13,186 lines · 143 routes · THE MONOLITH (core of the project)
├── login.py                # auth blueprint (login, reset-password), send_email(), role normalization
├── db_schema_setup.py      # 1,029 lines · 22 CREATE TABLEs + embedded ALTER/UPDATE migrations + triggers + seed users
├── config.py               # env parsing → DB_CONFIG, APP_CONFIG
├── run.py                  # entry point: runs DDL + seeding at import, then app.run(debug=True)
├── feedback_service.py     # feedback business logic (Flask-context-free) + signed tokens
├── feedback_scheduler.py   # DOJ-anniversary feedback mail scheduling
├── config/env/.env         # ⚠ SECRETS COMMITTED (see SEC-08)
├── requirements.txt        # prod + test deps mixed; pandas unpinned
├── Dockerfile              # COPY . . ; CMD gunicorn run:app
├── docker-compose.yml      # ⚠ hardcoded MySQL password (see SEC-08)
├── templates/{Admin,Manager,SuperAdmin,User}/ + login.html, reset_password.html, feedback_complete.html
├── static/{modern-ui.css, style.css, Admin/*, user/*, scripts/*, uploads/, temp/}
├── docs/                   # 9 markdown docs (partly stale, duplicated by GUIDE.md)
├── uploads/                # ⚠ real HR spreadsheet committed (see HYG-03)
├── temp/                   # ⚠ ~1.5 MB committed .pyc junk + a live-DB test script (see HYG-02)
├── _rd_test.py, check_db.py, migrate_requests.py          # dev/one-off scripts in root
├── fix_jinja_error.py, fix_unicode.py, refine_back_btn.py # already-applied codemods (dead)
└── popup.html, GUIDE.md, README.md
```

## 1.4 How a request flows today

1. Gunicorn imports `run:app` → `run.py` executes `create_database()`, `create_tables()`, `create_triggers()`, `insert_default_users()`, `update_user_passwords()`, `insert_manager_credentials()` **at import time**, then imports `app`.
2. `app = Flask(__name__)` is built at module level (`app.py:2069`), `secret_key` from `APP_CONFIG` (`app.py:2070`), 30-day permanent sessions (`app.py:2071`), `ProxyFix` + `PREFERRED_URL_SCHEME='https'` (`app.py:2073-2079`), auth blueprint registered (`app.py:2081`).
3. On **every request**, `@app.before_request _normalize_session_context` (`app.py:2098-2111`) normalizes `session['role']` **and** calls `_ensure_core_schema()` → `create_tables()` (runs DDL in the request path).
4. Each route hand-rolls its own auth (`if 'emp_code' not in session ...`), opens a **raw** `mysql.connector.connect(**DB_CONFIG)`, runs inline SQL, and manually closes the connection.

## 1.5 Data model (22 tables + 1 runtime table)

Created by `db_schema_setup.py` (`TABLE_SCHEMAS`, lines 66-349): `emp_info`, `doj`, `leave_application`, `leave_summary`, `algo`, `attendance`, `b_salary`, `incentive`, `incentive_detailed_log`, `incentive_pending`, `status`, `profile_picture_store`, `salary`, `mistake`, `reddot`, `user`, `manager_credentials`, `odte`, `feedback_mail`, `feedback_tracking`, `feedback_mail_log`, `user_requests`. A 23rd, `incentive_red_dot_baseline`, is created at runtime (`app.py:460`).

**Structural facts that matter for the plan:**
- **Only one foreign key exists** in the whole schema (`incentive_pending.emp_code → emp_info`, `db_schema_setup.py:205`). Referential integrity is maintained by an 11-table manual UPDATE loop on rename (`app.py:3461-3467`) and DB triggers.
- `emp_code` type drifts: `VARCHAR(20)` / `(10)` / `(50)` / `(100)` across tables → blocks FK creation and can truncate.
- `algo`, `incentive`, `salary` have **no primary key and no unique constraint** → duplicate rows on re-upload.
- Money is `FLOAT` in `salary`/`incentive`/`algo`/`b_salary` (only red-dot/impact were migrated to `DECIMAL`).
- Joins use `LOWER(TRIM(emp_code))` on both sides in **~100 places** → non-sargable, defeats every index.

---

# PART 2 — ISSUE CATALOG (what is wrong, and how to fix it)

Issues are grouped by class. Severity: **P0** = fix immediately (security/data-loss/live 500s), **P1** = high, **P2** = medium, **P3** = low/cleanup. The "Fix" line is the resolution; the phase that executes it is noted in brackets.

> Verification note: findings were produced by 8 parallel readers over the whole codebase and cross-checked. The five findings that completed adversarial verification (`SEC-01` fetch PII, `SEC-04` hardcoded SMTP, `REL-01` dashboard leak, `DEAD-01` /superadmin, `SEC-03` CSRF) were all **confirmed with high confidence**. Structural facts (`.env` committed, 125 raw connections, no template inheritance, `debug=True`, secret-key fallback) were verified first-hand.

## 2.1 Security (SEC)

| ID | Sev | Location | Problem | Fix (phase) |
|----|-----|----------|---------|-------------|
| **SEC-01** | P0 | `app.py:3322` `fetch_employee` | `/employee/fetch/<emp_code>` has **no auth** — returns `SELECT * FROM emp_info` as JSON to anyone. `/api/check_emp_code` (`app.py:2327`) similarly lets anyone enumerate valid codes. | Add auth/role guard; select only needed columns. [P3, P5] |
| **SEC-02** | P0 | `app.py:5440`, `app.py:6530` | `/admin/incentive/upload` and `/admin/salary/upload` have **no auth** — an anonymous POST can DELETE + overwrite payroll data. | Add `@roles_required('admin')`. [P3, P5] |
| **SEC-03** | P0 | all POST routes | **Zero CSRF protection** anywhere (`grep csrf` = 0 hits). With cookie-only auth, a cross-site form can delete employees. | Flask-WTF `CSRFProtect` app-wide + `SESSION_COOKIE_SAMESITE`. [P4] |
| **SEC-04** | P0 | `login.py:99-100`, `app.py:3022-3024` | **Hardcoded Gmail SMTP app-password** in source (two copies). Also hardcoded HR recipient addresses. | Move to env; **rotate the credential**; purge from history. [P0, P4] |
| **SEC-05** | P0 | `login.py:205` `reset_password` | New password written to `user` table in **plaintext** (`generate_password_hash` never called, though imported). | Hash on reset; migrate existing plaintext rows. [P4] |
| **SEC-06** | P0 | `login.py:231-234` | Password-reset **OTP stored in the client-readable session cookie** (Flask cookies are signed, not encrypted) → decode your own cookie, read OTP, take over any account by email. | Store OTP server-side (table/redis) with TTL + attempt limit. [P4] |
| **SEC-07** | P1 | `login.py:157` | Login accepts **plaintext-equality** password as a permanent fallback (`stored_password != password`). Combined with SEC-05 the system converges on plaintext. | Remove fallback; re-hash legacy rows on first successful verify. [P4] |
| **SEC-08** | P0 | `.env`, `env`, `docker-compose.yml:9,17` | **Secrets committed to git**: `.env` (Flask secret key, `DATABASE_URL` with DB password, `EMAIL_PASSWORD`) is tracked; a second stale `env` file too; `docker-compose.yml` hardcodes the MySQL root password. | `git rm --cached`; rotate all; `.gitignore` + `.dockerignore`; purge history. [P0] |
| **SEC-09** | P1 | `db_schema_setup.py:858,890,927`, `run.py:6` | **Hardcoded seed credentials**, and `update_user_passwords()` **resets admin/user passwords to hardcoded defaults on every boot** (any rotation is silently undone). Defaults also published in `GUIDE.md:84`. | Delete `update_user_passwords`; seed from env once; rotate. [P0, P2] |
| **SEC-10** | P1 | `app.py:9863,9903` | Cron endpoints fall back to a **hardcoded shared secret** and accept it via `?key=` (lands in logs); non-constant-time compare. | Fail-closed if `CRON_SECRET` unset; header-only; `hmac.compare_digest`. [P4] |
| **SEC-11** | P1 | `app.py:8262` `submit_mistake`, `app.py:8866` `get_attendance_list` | **No auth** — anyone can POST fabricated red-dot mistakes (which drive incentive deductions) or read today's attendance. | Add role guards. [P3, P5] |
| **SEC-12** | P1 | `app.py:7779,8056,8138` | Leave approve/reject via **GET** and a no-login signed email link that mutates state on GET (prefetchers/scanners auto-trigger); result silently discarded. | POST-only + confirmation page; surface result. [P4] |
| **SEC-13** | P2 | `config.py:42` | `SECRET_KEY` has a hardcoded fallback and `FLASK_DEBUG` defaults to `True`; this key also signs email-action tokens. | Raise if unset; default DEBUG false. [P0/P4] |
| **SEC-14** | P2 | `app.py:2071` | 30-day sessions with **no `SESSION_COOKIE_SECURE`/`SAMESITE`** despite TLS-proxy deploy. | Set cookie hardening flags. [P4] |
| **SEC-15** | P2 | many | Raw exception text (`str(e)`) returned/flashed to clients across ~30 endpoints → leaks SQL/schema detail. | Log server-side, return generic message. [P5, P7] |

## 2.2 Reliability & resource leaks (REL)

| ID | Sev | Location | Problem | Fix (phase) |
|----|-----|----------|---------|-------------|
| **REL-01** | P1 | `app.py` (system-wide) | **125 raw `mysql.connector.connect(**DB_CONFIG)`** call sites, **no pooling**. AST classification: 1 never closes (`view_monthly_attendance` `app.py:4034`), 66 close only on the straight-line/happy path (leak on any exception), only 25 fully protected. Under Gunicorn this exhausts MySQL `max_connections`. | Central pooled `get_db()` + transaction context managers; convert all call sites. [P1] |
| **REL-02** | P1 | `app.py:2405, 2899, 3763, 4041, 6040, 6592, 6424, 3569, 3635, 3704, 7512, 9196, 11310, 11431, 11539, 12556…` | Named leak paths: dashboard early-return, superadmin, attendance/monthly manager branch, all three upload handlers on exception, profile routes, `leave()`, `view_base_salary` POST, leave-balance routes, manager view routes. | Same as REL-01 (context managers eliminate the class). [P1] |
| **REL-03** | P1 | `app.py:3852` `mark_attendance` | DELETE+INSERT-per-employee loop with a single trailing `commit()` and **no try/except/rollback** → mid-loop error 500s and leaks. | Wrap in transaction context manager. [P1] |
| **REL-04** | P2 | `app.py:7747` `_apply_leave_decision`; `app.py:8028` `leave_revoke` | **Non-atomic**: status commit, then attendance mark + commit, then summary sync on a *third* connection. Partial failure → "Approved" leave with no attendance rows; failure only `print()`-ed. | One transaction across status+attendance+summary. [P1, P6] |
| **REL-05** | P2 | `config.py`/`run.py`/`before_request` | **DDL runs in the request path** and on every boot (`_ensure_core_schema` → `create_tables`; `_ensure_attendance_schema` rewrites+dedups all attendance rows; `_ensure_incentive_red_dot_baseline_table` mid-transaction causes implicit COMMIT). Races across workers; migration failures swallowed with `print()`. | Move all schema work to a versioned deploy-time migration; app verifies version and refuses to boot on mismatch. [P2] |
| **REL-06** | P2 | `app.py:11277,11400,6980,8200` | GET pages perform **heavy writes**: `/leave/balance` recomputes+UPSERTs `leave_summary` for every employee on each view, with `O(employees × months-since-DOJ)` queries. | Move sync to POST/scheduled job; render read-only; batch aggregates. [P6] |
| **REL-07** | P2 | `app.py:6779` and around | **Naive local time** (`datetime.now()`, `date.today()`) mixed with DB `CURDATE()` on a UTC container for an IST workforce → day/month boundaries shift 5.5 h. | One `zoneinfo('Asia/Kolkata')` time helper; pass computed dates into SQL. [P6] |
| **REL-08** | P2 | `app.py:13123,13126,13159` `request_action`; `login.py send_email` | **Synchronous SMTP inside requests** — an unreachable mail server hangs/500s approvals *after* the DB commit. Also raw `remark` interpolated into HTML email bodies (HTML injection). | Queue/async email; `html.escape` bodies. [P6] |

## 2.3 Data integrity (DAT)

| ID | Sev | Location | Problem | Fix (phase) |
|----|-----|----------|---------|-------------|
| **DAT-01** | P1 | `db_schema_setup.py:512-525` | `auto_migrate_emp_info_columns()` **DROPs any `emp_info` column not in the code dict** on every boot → a column added by a DBA or newer deploy is silently destroyed with its data. | Never auto-DROP; log unknown columns; explicit migration only. [P2] |
| **DAT-02** | P1 | `db_schema_setup.py` | `algo`/`incentive`/`salary` have **no PK/unique** → duplicate rows on re-upload. `upload_algo` (`app.py:6380`) has no dedup at all. | Add `UNIQUE(emp_code, year, month)` + `id` PK after dedup backfill; make uploads idempotent. [P2, P6] |
| **DAT-03** | P2 | schema-wide | `emp_code`/`emp_name` type drift; only 1 FK; `LOWER(TRIM())` joins. | Normalize types, TRIM values, add indexes/FKs. [P2] |
| **DAT-04** | P2 | `app.py:3334,9552` | Employee/user **hard-DELETE** with no soft-delete and no dependent-row cleanup (orphans across ~11 tables), despite a `status.is_deleted` convention existing. | Soft-delete + dependent handling; restrict to admin. [P6] |
| **DAT-05** | P2 | `app.py:6791` | Duplicate-leave overlap check uses `is_cancelled = 0`, but the rest of the code treats `NULL` as not-cancelled → legacy NULL rows invisible → overlapping leave slips through. | Use `(is_cancelled IS NULL OR is_cancelled = 0)`. [P6] |
| **DAT-06** | P3 | `db_schema_setup.py:15` | `create_database()` hardcodes DB name `base`, ignoring `DB_NAME`/`DATABASE_URL`. | Use `DB_CONFIG['database']`. [P2] |
| **DAT-07** | P3 | money columns | `FLOAT` payroll math accumulates rounding error. | Migrate to `DECIMAL(12,2)`. [P2] |

## 2.4 Live bugs (BUG)

| ID | Sev | Location | Problem | Fix (phase) |
|----|-----|----------|---------|-------------|
| **BUG-01** | P0 | `app.py:12578` | `/manager/salary` renders `Manager/salary.html` which **does not exist** → `TemplateNotFound` 500 for every manager. | Create shared salary template / point to Admin template. [P3, P7] |
| **BUG-02** | P0 | `app.py:12617` | `/manager/salary/view-full` renders nonexistent `Manager/view_full_salary.html` → 500. Also `app.py:12604` `int(None)` TypeError when params absent. | Same shared-template fix + default period. [P3, P7] |
| **BUG-03** | P1 | `static/scripts/global-ui.js:202` | `stabilizeSidebar()` **deletes the Feedback nav links** on `/feedback/admin` (they aren't in the hardcoded allow-list). | Remove `stabilizeSidebar`; server-render one sidebar. [P7] |
| **BUG-04** | P1 | `templates/SuperAdmin/index.html:34` | Mobile menu button calls **undefined `toggleSidebar()`** (page never loads `global-ui.js`) → mobile nav fully broken. | Load global JS / inherit base layout. [P7] |
| **BUG-05** | P1 | `app.py:2636-2637, 2665-2666` | Dashboard 0DTE queries embed unescaped `'%Y-%m-01'` alongside bound params → driver-dependent `unsupported format character` 500. Sibling `/superadmin` query already escapes as `%%`. | Escape `%%` or compute month in Python. [P6] |
| **BUG-06** | P2 | `app.py:9234` `initialize_base_salaries` | Uses `mysql.connection` (no such attribute) → `AttributeError` if ever called. Dead. | Delete. [P5] |
| **BUG-07** | P2 | `app.py:3203` `uleave_cancel` | Mixes `ok`/`success` JSON keys; on missing-column path a *cancel* is silently recorded as `Rejected`. | Standardize envelope; record cancel distinctly. [P6] |
| **BUG-08** | P2 | `app.py:9502,9558` | `admin_users_update`/`_delete` build a notification email body but **never send it** (dead code that misleads). | Send it or delete the block. [P5] |
| **BUG-09** | P2 | `app.py:7215` `/urequest` POST | Duplicate submission path that INSERTs like `urequest_apply` but **sends no notifications** and reads different field names. | Keep one endpoint; make `/urequest` read-only. [P5, P6] |
| **BUG-10** | P3 | `app.py:8641` | Orphaned unreachable `try/except` fragment referencing undefined names (torso of a deleted helper). | Delete. [P5] |
| **BUG-11** | P3 | `app.py:3529` | Duplicate unreachable `return` in `update_employee`. | Delete. [P5] |
| **BUG-12** | P2 | `templates/*` (7 vars) | Templates use **undefined CSS custom properties** (`--shadow` ×12, `--text-primary`, `--card-bg`, `--shadow-sm/-lg`, `--bg-subtle/-muted`) → silently dropped declarations. | Add aliases to `:root` (no palette change). [P7] |

## 2.5 Dead code (DEAD)

| ID | Location | What | Action (phase) |
|----|----------|------|----------------|
| **DEAD-01** | `app.py:2894-2983` | `/superadmin` route gates on role literal `'superadmin'` the normalizer **never produces** → unreachable ~90-line duplicate of `dashboard()`. | Delete route. [P5] |
| **DEAD-02** | `app.py:11033` | `_get_existing_leave_components` never called. | Delete. [P5] |
| **DEAD-03** | `app.py:11126` | `preserve_existing_components` param accepted (8 call sites) but never used in body. | Remove param + call args. [P5] |
| **DEAD-04** | `app.py:12733-12747` | Two permanent "unavailable" manager-incentive stub routes. | Delete + hide UI links. [P5] |
| **DEAD-05** | `app.py:10920` | `_leave_policy_applies` unconditionally returns `True`. | Delete + inline. [P5] |
| **DEAD-06** | `app.py:12508` | `status_backfill` one-time GET migration still routable; **overwrites `l_doj`** on re-run. | Delete after Phase 2. [P2, P5] |
| **DEAD-07** | `app.py` imports | Dead/duplicate imports: `subprocess`, `randint`, `hmac`, `hashlib`, `URLSafeSerializer`, `check_password_hash`, `connect/errorcode`; `calendar`, `traceback`, `datetime`, `month_name` imported twice; in-function re-imports. | Clean imports (isort/flake8). [P5] |
| **DEAD-08** | `static/Admin/*.css` (10), `static/user/*.css` (5), `static/scripts/employee.js` | ~82 KB CSS + 1 JS referenced by **0 templates**. | Delete. [P7] |
| **DEAD-09** | `templates/Manager/login.html`, `templates/User/uleave.html`, `templates/Admin/view_full_incentive.html`, `templates/Manager/view_full_incentive.html`, root `popup.html` | Templates rendered by **no route**. | Delete. [P7] |
| **DEAD-10** | root scripts | `fix_jinja_error.py`, `fix_unicode.py` (hardcodes a foreign machine path), `refine_back_btn.py` (not idempotent), `popup.html` — already-applied/one-off, imported by nothing. | Delete. [P0] |
| **DEAD-11** | `temp/*.pyc.*`, `temp/pycache_check/` | ~1.5 MB committed bytecode junk from another machine. | `git rm -r`; gitignore. [P0] |

## 2.6 Duplication (DUP) — merge targets

The single biggest source of `app.py`'s size. Full map in **Appendix B**. Headlines:
- **`incentive` ≈ `algo` ≈ `salary`** upload/preview/view-full/export flows are near-identical (same connect boilerplate, same `safe_float`/`safe_int` defined twice verbatim, same read_excel→normalize→insert→commit skeleton, same BytesIO→ExcelWriter→send_file skeleton).
- **`dashboard()` computes each KPI three times** (admin/company/manager variants); **`/superadmin` duplicates the whole thing a fourth time**.
- **Admin/ vs Manager/ route pairs**: leave, DOJ, status, salary, incentive, algo, attendance views are copy-pasted with only a scope predicate differing. Six copies of the "fetch subordinate emp_codes then `IN(...)`" block, including the `['']` empty-team sentinel hack.
- **Connection/cursor boilerplate** repeated in ~120 routes.
- **The `user_requests` and `leave_summary` schema migrations exist twice** (in `db_schema_setup.py` *and* in `app.py` `_ensure_*`).

## 2.7 Project hygiene (HYG)

| ID | Location | Problem | Action (phase) |
|----|----------|---------|----------------|
| **HYG-01** | `Dockerfile:18` | `COPY . .` with **no `.dockerignore`** bakes `.env`, `.git`, `temp/`, `uploads/`, `.venv` into every image. | Add `.dockerignore`. [P0] |
| **HYG-02** | `_rd_test.py`, `temp/test_uleave.py` | "Tests" run **destructive SQL against the production `DB_CONFIG`** at import (no `__main__` guard on `_rd_test.py`). | Move to `tests/` with isolated DB; guard. [P8] |
| **HYG-03** | `uploads/…xlsx` | Real employee-benefits spreadsheet committed because uploads write into the repo tree. | `git rm --cached`; move uploads outside repo. [P0, P2] |
| **HYG-04** | `requirements.txt` | pandas unpinned; `pytest`/`pluggy`/`iniconfig`/`Pygments` shipped to prod; no `tests/`, no CI. | Pin pandas; split prod/dev; add CI. [P8] |
| **HYG-05** | working tree | **12 uncommitted modified files** (incl. `app.py`, `.env`) — production diverges from git HEAD. | Commit/revert drift; deploy-from-tag. [P0] |
| **HYG-06** | `GUIDE.md` + `docs/` | Triplicated, drifting docs; `GUIDE.md` publishes default credentials and stale paths. | Single source in `docs/`; strip credentials. [P8] |

## 2.8 Divergent sources of truth (split-brain) — the most debugging-hostile class

> This section was added after the team spotted the email-config duplication. It is the single most dangerous *class* of bug in this codebase for the long run: the same fact is defined in **two or more places that can silently drift**, and **the copy you would naturally read or edit is usually NOT the one that runs**. Result: "I changed it and nothing happened," prod behaving differently from the code in front of you, and payroll numbers that depend on which code path computed them. These defeat debugging because the evidence lies.

**General fix pattern (apply to every row below):** pick ONE source, make everything else *read* it (import a constant / read one env var), delete the shadow copies, and add a startup self-check that fails loudly if two sources disagree. The email fix (SPLIT-01) is the worked example.

| ID | The fact | Defined in (divergent copies) | Which one actually wins | Why dangerous long-term | Fix |
|----|----------|-------------------------------|-------------------------|-------------------------|-----|
| **SPLIT-01** ✅*fixed* | Email sender + HR recipients | `.env` (`yash.verma…`, dead) · `app.py:3022-3024` (`hradmin`, `EMAIL_ADDRESS`/`PASSWORD` dead, `HR_EMAIL` live) · `login.py:99-100` (`hradmin`, **the only sender that authenticates**) | `login.py` for the sender; `app.py:3024` for recipients. Both `.env` and app.py's `EMAIL_ADDRESS`/`PASSWORD` were dead. | Editing `.env` or app.py's globals to change the sender does nothing — mail still goes out from `login.py`'s hardcoded creds. | **Done:** single `config.EMAIL_CONFIG` (env-driven, safe fallbacks); `login.send_email` and `app.HR_EMAIL` both read it; dead copies removed. |
| **SPLIT-02** | Which DB + which password | `.env:8` `…root:welcome987@localhost/base` · `docker-compose.yml:9` `…root:Welcome987@db/base` (+ container created with `Welcome987` at `:17`) | Inside compose, the compose env var overrides `.env` (python-dotenv does not override existing env). Locally, `.env` wins. | **Passwords are case-sensitive: `welcome987` ≠ `Welcome987`.** Running the app locally against a compose-created DB fails auth; the host also differs (`localhost` vs `db`). A classic "works in the container, 500s on my machine." | One canonical `DATABASE_URL`; compose should reference the same value, not restate it. Reconcile the password case now. |
| **SPLIT-03** | *All* app config (the phantom `env` file) | `env` (no dot) defines `DB_HOST`, `DB_USER`, `DB_PASSWORD`, `DB_NAME`, `DB_PORT`, `SECRET_KEY` | **Nothing** — `config.py` reads `DB_PASS` (not `DB_PASSWORD`), `FLASK_SECRET_KEY` (not `SECRET_KEY`), and never reads `DB_HOST`/`DB_PORT`. The whole file is dead. | It *looks* like the real config, so someone will "fix production" by editing `env`, change nothing, and burn an afternoon. The one-word name mismatches (`DB_PASS` vs `DB_PASSWORD`) are the trap. It also holds a 3rd dead copy of the email creds. | Delete `env` (rotate its secrets first). Standardize env-var names in one documented list. |
| **SPLIT-04** | Debug mode | `config.py:41` `APP_CONFIG['DEBUG']` (env-driven) · `run.py:11` `app.run(debug=True)` · `app.py:13189` `app.run(debug=True)` | The **hardcoded `True`** wins; `APP_CONFIG['DEBUG']` is never passed to `app.run`. | `FLASK_DEBUG=False` in the environment is a no-op — you *think* debug is off in prod, but any direct `python run.py`/`app.py` exposes the Werkzeug RCE console. The config knob is a decoy. | `app.run(debug=APP_CONFIG['DEBUG'])`; default `DEBUG` false (see SEC-13). |
| **SPLIT-05** | Payroll numbers (incentive/leave) | Persisted in `incentive_detailed_log` by the admin upload pipeline · **recomputed in Python** at read time by `_get_user_incentive_full_record_rows` (`app.py:9029`) and the leave engine | Whichever code path the viewer hits — admin sees persisted values, the user "insight" page shows recomputed ones. | **Two implementations of the same money math that can disagree.** A rule change in one place (policy multiplier, NISM carry-forward, red-dot deduction) silently makes the employee-facing number differ from the admin-facing number. This is the most financially dangerous split. | One engine (`services/incentive_engine.py`, Phase 6) computes once; persist and read the same values everywhere. |
| **SPLIT-06** | The DB schema | `db_schema_setup.py` (`TABLE_SCHEMAS` + embedded ALTERs) · `app.py` runtime `_ensure_*` functions (attendance, leave_summary, request_workflow, red-dot, enum) | Depends on boot path: `run.py` runs the former; the Gunicorn/`before_request` path runs a subset. The `user_requests`/`leave_summary` migrations exist byte-similar in **both**. | The schema your DB actually has depends on *how the process was started*. Triggers get installed via `run.py` but **not** via the Gunicorn path — so the emp_info→status auto-sync silently exists or doesn't. | Versioned migrations, one runner, run once at deploy (Phase 2). |
| **SPLIT-07** | "Which manager am I" | `session['emp_code']` · `session['manager_code']` · `session.get('manager_code') or session.get('emp_code')` — three conventions across manager routes | Per-route; they only agree when the two session keys happen to be equal. | The same manager sees a populated team on one page, an empty team on another, and a 403 on a third, with no error — scoping filters just match nothing. | One `get_current_manager_code()` helper resolved at login (Phase 5/6). |
| **SPLIT-08** | Role identity | Stored role string · `normalize_role()` output · per-route literal checks (`'superadmin'` vs `'super_admin'` vs `'admin'` + `is_super_admin` flag) | `normalize_role` collapses super-admin to `'admin'`; the `is_super_admin` session flag is the real gate. Literal `'superadmin'`/`'super_admin'` checks are dead. | `/superadmin` (`app.py:2894`) is unreachable dead code because it checks a string the normalizer never emits; other routes carry dead branches that mislead every future reader. | One `Role` enum + decorators; gate super-admin only via the flag (Phase 5). |
| **SPLIT-09** | Navigation menu | 57 hand-copied HTML sidebars · a hardcoded config inside `global-ui.js:55-175` (SVG paths duplicated a *third* time) | The JS **rewrites** the server-rendered sidebar on load and wins — and deletes any link not in its allow-list (kills the Feedback nav, BUG-03). | Nav is maintained in two places that disagree; a Flask route rename breaks the JS links with no `url_for` safety. | One server-rendered `_sidebar.html` from a nav config; delete `stabilizeSidebar` (Phase 7). |
| **SPLIT-10** | Token-signing secret fallback | `config.py:42` fallback `'your-secure-secret-key-1234567890'` · `app.py:2214` fallback `'change-me'` | The real `SECRET_KEY` (so fallbacks don't fire today) — but the two *constants* differ. | If `SECRET_KEY` ever becomes unset, sessions and leave-action tokens would be signed with different keys and feedback tokens would `KeyError` — an inconsistent, hard-to-diagnose auth failure. | Fail fast when `SECRET_KEY` is missing (SEC-13); never embed fallback secrets. |
| **SPLIT-11** | "Month" representation | English name strings (`'January'`) requiring `FIELD(month,'January',…)` ordering in some queries · numeric month · `_normalize_month_label` conversions scattered | Mixed per query. | Sorting/comparison bugs and constant re-normalization; a data row with `'Jan'` vs `'January'` sorts or matches differently depending on which code touches it. | Store `(year, month_num)` integers; format for display only (Phase 6). |

**Standing rule for the codebase (add to the developer guide):** a value that must be consistent — a credential, a URL, a business constant, a menu, a computed number — gets **exactly one definition**. Everything else imports or queries it. If you find yourself copy-pasting a value or a formula, stop and extract it. Add a boot-time assertion that compares any unavoidable duplicate (e.g. compose vs `.env`) and refuses to start on mismatch.

---

# PART 3 — TARGET ARCHITECTURE

## 3.1 Target folder structure

The user's explicit goal: **"make all database-related code under a folder `database`, and like that for the rest"**, with `app.py` remaining the core. We keep `app.py` as the composition root and peel domains out into packages incrementally.

```
HRMS/
├── wsgi.py                     # NEW · production entry: `from app import app` ONLY (no DDL, no seeding)
├── app.py                      # SHRINKS · app factory + blueprint registration + shared wiring (core)
├── config/                     # NEW package (was config.py)
│   ├── __init__.py             #   app config, feature flags
│   └── settings.py             #   env parsing (DB, mail, secret) — raises on missing required
│
├── database/                   # NEW · "all database-related code under a folder" (user's request)
│   ├── __init__.py
│   ├── pool.py                 #   single MySQLConnectionPool sized to workers×threads
│   ├── session.py              #   context managers: read_cursor(), transaction()
│   ├── schema.py               #   EMP_INFO_COLUMNS, USER_REQUEST_COLUMNS, table DDL (from db_schema_setup.py)
│   ├── migrations/             #   versioned, numbered migrations + a runner (replaces runtime _ensure_*)
│   │   ├── 0001_baseline.sql
│   │   ├── 0002_emp_code_types.sql
│   │   └── runner.py
│   └── repositories/           #   SQL lives here, NOT in routes
│       ├── employees.py
│       ├── attendance.py
│       ├── leave.py
│       ├── payroll.py          #   salary/b_salary/algo/incentive/incentive_detailed_log/reddot/mistake
│       ├── requests.py
│       ├── auth.py
│       └── feedback.py
│
├── blueprints/                 # NEW · app.py's 143 routes split by role/domain
│   ├── __init__.py
│   ├── auth.py                 #   (from login.py)
│   ├── dashboard.py
│   ├── employees.py
│   ├── attendance.py
│   ├── leave.py
│   ├── incentive.py
│   ├── algo.py
│   ├── salary.py
│   ├── requests.py
│   ├── feedback.py
│   └── superadmin.py
│
├── services/                   # NEW · Flask-free business logic
│   ├── incentive_engine.py     #   the ~1,200-line helper block from app.py:60-1264 (pure math)
│   ├── leave_engine.py         #   accrual/closing/summary sync
│   ├── approval.py             #   shared two-level workflow (leave + requests)
│   ├── mailer.py               #   ONE send-or-log email module (from login.send_email)
│   └── feedback_service.py     #   (moved)
│
├── security/                   # NEW
│   ├── decorators.py           #   @login_required, @roles_required, @scoped_to_team
│   └── roles.py                #   Role enum + normalize/canonical (from login.py)
│
├── templates/                  # RESTRUCTURED (Part 5): base.html + _partials + _macros + shared pages
├── static/                     # CLEANED: modern-ui.css (+ token aliases), page CSS, one global JS
├── scripts/                    # NEW · init_db.py, check_db.py (moved out of root)
├── tests/                      # NEW · pytest against a disposable schema
├── docs/                       # single documentation source
├── requirements.txt + requirements-dev.txt
├── Dockerfile + .dockerignore
└── .env.example (committed) · .env (gitignored)
```

> **Migration discipline:** you do **not** create all of this at once. Phases 1-6 introduce these packages one at a time and move code into them, leaving thin shims in `app.py` (`from database.session import transaction`, etc.) so nothing breaks mid-refactor.

## 3.2 The database layer (heart of the restructure)

Create `database/pool.py`:

```python
# database/pool.py
from mysql.connector import pooling
from config.settings import DB_CONFIG

_POOL = pooling.MySQLConnectionPool(
    pool_name="hrms_pool",
    pool_size=int(__import__("os").getenv("DB_POOL_SIZE", "8")),  # ~= gunicorn threads
    pool_reset_session=True,
    **DB_CONFIG,
)

def get_connection():
    return _POOL.get_connection()  # returns to pool on .close()
```

Create `database/session.py` — the two context managers every route will use:

```python
# database/session.py
from contextlib import contextmanager
from database.pool import get_connection

@contextmanager
def read_cursor(dictionary=True):
    """Read-only access. Always closes cursor + returns connection to pool."""
    conn = get_connection()
    cur = conn.cursor(dictionary=dictionary, buffered=True)
    try:
        yield cur
    finally:
        cur.close()
        conn.close()

@contextmanager
def transaction(dictionary=True):
    """Write access. Commits on success, rolls back on exception, always cleans up."""
    conn = get_connection()
    cur = conn.cursor(dictionary=dictionary, buffered=True)
    try:
        yield cur
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        cur.close()
        conn.close()
```

**This single change (adopted everywhere) eliminates the entire REL-01/02/03 leak class** and gives real transactions for free (fixes REL-04 when combined with single-connection flows).

Route code goes from:

```python
# BEFORE (leaks on any exception; 120+ copies of this)
conn = mysql.connector.connect(**DB_CONFIG)
cursor = conn.cursor(dictionary=True, buffered=True)
cursor.execute("SELECT ...", (x,))
rows = cursor.fetchall()
cursor.close(); conn.close()
```
```python
# AFTER
from database.session import read_cursor
with read_cursor() as cursor:
    cursor.execute("SELECT ...", (x,))
    rows = cursor.fetchall()
```

## 3.3 Auth layer

Create `security/decorators.py`:

```python
from functools import wraps
from flask import session, redirect, url_for, jsonify, request

def login_required(view):
    @wraps(view)
    def wrapped(*a, **kw):
        if 'emp_code' not in session:
            if request.is_json: return jsonify({'message': 'Unauthorized'}), 401
            return redirect(url_for('auth.login_page'))
        return view(*a, **kw)
    return wrapped

def roles_required(*roles):
    def deco(view):
        @wraps(view)
        @login_required
        def wrapped(*a, **kw):
            if session.get('role') not in roles:
                if request.is_json: return jsonify({'message': 'Forbidden'}), 403
                return redirect(url_for('dashboard'))
            return view(*a, **kw)
        return wrapped
    return deco
```

Plus `@scoped_to_team` wrapping the repeated `SELECT manager_code FROM emp_info WHERE emp_code=%s` ownership check (7 copies today). This directly fixes the inconsistent role matrix (SEC-01/02/11) and the three different manager-identity conventions.

---

# PART 4 — PHASE-WISE EXECUTION PLAN

> Each phase: **Goal → Preconditions → Steps (add/modify/merge/delete) → Acceptance criteria → Rollback.** Phases are ordered so earlier ones de-risk later ones. Commit at the end of every phase. Phases 0-2 are near-mechanical and high-value; Phase 6 is the big `app.py` decomposition.

---

## PHASE 0 — Safety net: secrets, hygiene, and a clean baseline
**Goal:** stop the bleeding (committed secrets, junk, drift) **without touching application logic**. Nothing here changes runtime behaviour.
**Fixes:** SEC-04, SEC-08, SEC-09 (partial), SEC-13 (partial), HYG-01, HYG-03, HYG-05, DEAD-10, DEAD-11.

**Steps**
1. **Snapshot** the running production DB and the current working tree (`git stash` is not enough — take a tag: `git tag pre-refactor-2026-07-07`). Resolve HYG-05: review the 12 modified files, commit the legitimate hotfixes, `git checkout -- .env` (never commit `.env`).
2. **Rotate first, then remove.** Rotate: the Gmail app password (SEC-04, at `login.py:100` + `app.py:3023`), the MySQL password (`DATABASE_URL` in `.env` + `docker-compose.yml`), and `FLASK_SECRET_KEY`. *(Rotating the secret key logs everyone out — do it in a maintenance window.)*
3. `git rm --cached .env env` and add a committed **`.env.example`** with empty values. Update `.gitignore`:
   ```
   .env
   env
   .venv/
   __pycache__/
   *.py[cod]
   *.pyc*
   temp/
   uploads/
   static/temp/
   static/uploads/
   ```
4. **Delete junk (DEAD-10/11):** `git rm -r temp/pycache_check temp/*.pyc.*`; `git rm uploads/Megaserve_Employee_Algo_Benefits_Program_2.xlsx` (HYG-03 — it's HR data, also purge from history in step 7); `git rm fix_jinja_error.py fix_unicode.py refine_back_btn.py popup.html`.
5. **Add `.dockerignore` (HYG-01):**
   ```
   .git
   .env
   env
   .venv
   __pycache__/
   *.pyc*
   temp/
   uploads/
   static/temp/
   static/uploads/
   docs/
   tests/
   ```
6. **Neutralize the boot-time password reset (SEC-09, minimal):** in `run.py`, comment out `update_user_passwords()` (full removal in Phase 2). This stops every restart from resetting admin credentials. *Verify an admin can still log in first.*
7. **Purge history:** run `git filter-repo` to remove `.env`, `env`, `uploads/*.xlsx`, and `temp/` binaries from all history. Force-push in coordination with anyone who has a clone.

**Acceptance criteria**
- `git ls-files | grep -E '^\.env$|^env$|uploads/.*xlsx|temp/.*pyc'` returns nothing.
- App still boots and all three roles can log in with rotated credentials.
- A freshly built Docker image does **not** contain `.env` (`docker run --rm <img> ls -la | grep env` → absent).

**Rollback:** `git reset --hard pre-refactor-2026-07-07` (history purge is the only irreversible step — keep a mirror clone before step 7).

---

## PHASE 1 — Central database access layer (kills the leak class)
**Goal:** introduce `database/` with pooling + context managers and route **every** DB access through it. This is the highest-reliability-per-effort change.
**Fixes:** REL-01, REL-02, REL-03, and the connection-leak half of REL-04. **Enables** every later phase.

**Preconditions:** Phase 0 committed.

**Steps**
1. **Add** `config/settings.py` (move `config.py` content; add `raise ValueError` when `FLASK_SECRET_KEY` missing — SEC-13; keep `DB_CONFIG`/`APP_CONFIG` names for compatibility). Leave a shim `config.py` doing `from config.settings import *` so existing imports keep working.
2. **Add** `database/pool.py` and `database/session.py` (Part 3.2).
3. **Modify `app.py`:** replace the existing `get_db_connection()` (`app.py:50-57`) body with a thin wrapper over the pool so its 6 existing callers keep working; export `read_cursor`/`transaction` from `database.session`.
4. **Convert call sites mechanically, in batches by domain** (do NOT do all 125 at once — one blueprint-area per commit). For each route:
   - read-only → `with read_cursor() as cursor:`
   - writes → `with transaction() as cursor:` (delete manual `commit()`/`rollback()`/`close()`).
   - Start with the **confirmed leak paths (REL-02 list)** and `mark_attendance` (REL-03).
   - Special case `view_monthly_attendance` (`app.py:4034`, never closes) and the 3 upload handlers (`app.py:5440/6380/6530`).
5. **Delete** the now-dead per-route `cursor.close(); conn.close()` boilerplate and `if 'conn' in locals()` idioms as you go.

**Acceptance criteria**
- `grep -c "mysql.connector.connect(\*\*DB_CONFIG)" app.py` drops from 125 toward 0 (login.py/feedback modules converted too, or explicitly deferred).
- Load-test: hammer `/dashboard`, `/leave/balance`, and a failing upload 200× each; `SHOW STATUS LIKE 'Threads_connected'` stays flat (no monotonic climb).
- Trigger an exception mid-route (e.g. bad `?year=abc`) and confirm the connection count does **not** increase.

**Rollback:** the shims mean you can revert any single batch commit independently; `config.py`/`get_db_connection` compatibility wrappers keep un-converted code running alongside converted code.

---

## PHASE 2 — Schema & migrations out of the request path
**Goal:** stop running DDL on every request/boot; make schema changes explicit, versioned, and safe. Consolidate the duplicated migration logic.
**Fixes:** REL-05, DAT-01, DAT-02, DAT-03, DAT-06, DAT-07, SEC-09 (full), DEAD-06, and the `db_schema_setup ⇄ app.py _ensure_*` duplication.

**Preconditions:** Phase 1 (so migrations use the pool).

**Steps**
1. **Add** `database/migrations/` with a tiny runner that records applied versions in a `schema_migrations` table and applies numbered `*.sql`/`*.py` files once.
2. **Move** all `TABLE_SCHEMAS` DDL from `db_schema_setup.py` into `database/schema.py` + `migrations/0001_baseline.sql`. **Move** `EMP_INFO_COLUMNS`/`USER_REQUEST_COLUMNS` dicts into `database/schema.py` (they drive dynamic SQL — keep them as the single source, formalize with an `assert_identifier()` helper mirroring `app.py:1599-1602`).
3. **Delete the runtime DDL:** remove `_ensure_core_schema` from `before_request` (`app.py:2098-2100`) and convert every `_ensure_*` function (`_ensure_attendance_schema`, `_ensure_leave_summary_schema`, `_ensure_request_workflow_schema`, `_ensure_red_dot_decimal_schema`, `_ensure_leave_cancel_enum_support`, `_ensure_incentive_red_dot_baseline_table`) into numbered migrations. **Delete** `auto_migrate_emp_info_columns`'s DROP-COLUMN branch entirely (DAT-01).
4. **Write the first real migrations:**
   - `0002` — normalize `emp_code`→`VARCHAR(20)`, `emp_name`→`VARCHAR(150)` across all tables; `UPDATE ... SET emp_code = TRIM(emp_code)` (DAT-03).
   - `0003` — dedup then add `UNIQUE(emp_code, year, month)` + `id` PK to `algo`/`incentive`/`salary` (DAT-02).
   - `0004` — money columns → `DECIMAL(12,2)` (DAT-07).
   - `0005` — add indexes on `leave_application(emp_code, status)`, `salary/algo/incentive(emp_code, year, month)`; add FKs where safe (DAT-03).
5. **After `0002` lands**, convert the ~100 `LOWER(TRIM(emp_code))` joins to plain equality (utf8mb4 collation is already case-insensitive) — do this per-blueprint during Phase 6, not all now.
6. **Split bootstrap from serving (SEC-09):** create `scripts/init_db.py` that runs migrations + seeding **once, explicitly**; delete `update_user_passwords()` and all hardcoded seed credentials (seed admin from env on first run only). Fix `create_database()` to use `DB_CONFIG['database']` (DAT-06). Point Docker `CMD` at `wsgi:app` (added in Phase 3) and run `init_db.py` as a separate deploy step.
7. **Delete** `status_backfill` (DEAD-06) and `migrate_requests.py` (superseded).

**Acceptance criteria**
- `grep -rn "ALTER TABLE\|CREATE TABLE\|DROP COLUMN" app.py` → 0 hits.
- Cold-start a fresh DB via `scripts/init_db.py`; app boots read-only and serves. Restarting the app does **not** modify any schema or password.
- Re-uploading the same incentive/algo/salary sheet does not create duplicate rows.

**Rollback:** migrations are numbered and each has a documented down-step; keep the pre-Phase-2 DB snapshot from Phase 0.

---

## PHASE 3 — Critical hotfixes (live 500s and open endpoints)
**Goal:** stop active production failures and the most exposed endpoints, with surgical low-risk edits (no restructuring). Can be done in parallel with Phase 2 if needed.
**Fixes:** BUG-01, BUG-02, SEC-01, SEC-02, SEC-11.

**Steps**
1. **BUG-01/02 (manager salary 500s):** point `app.py:12578` and `app.py:12617` at the existing Admin templates (`Admin/salary.html`, `Admin/view_full_salary.html`) with manager-scoped context, **or** create thin `Manager/salary.html` that includes the Admin one. Add the missing-param default (current period) to fix the `int(None)` at `app.py:12604`. *(Phase 7 replaces these with one shared template.)*
2. **SEC-01/02/11 (unauth endpoints):** add an inline guard at the top of `fetch_employee` (`app.py:3322`), `upload_incentive_admin` (`app.py:5440`), `upload_salary_admin` (`app.py:6530`), `submit_mistake` (`app.py:8262`), `get_attendance_list` (`app.py:8866`):
   ```python
   if 'emp_code' not in session or session.get('role') not in ('admin',):  # managers where appropriate
       return jsonify({'message': 'Unauthorized'}), 403
   ```
   *(Phase 5 replaces these inline guards with `@roles_required`.)*
3. Add extension/size validation to the incentive/salary uploads (match `upload_algo`'s `.xlsx` check).

**Acceptance criteria**
- Manager can open `/manager/salary` and `/manager/salary/view-full` without a 500.
- Anonymous `curl` to the five endpoints returns 401/403, authenticated admin still works.

**Rollback:** each fix is an isolated few-line edit; revert individually.

---

## PHASE 4 — Auth & web-security hardening
**Goal:** fix the authentication data path and add the web-security baseline the app has never had.
**Fixes:** SEC-03, SEC-05, SEC-06, SEC-07, SEC-10, SEC-12, SEC-13, SEC-14, and adds `wsgi.py`.

**Steps**
1. **Add `wsgi.py`** (`from app import app`) and change Docker `CMD` to `gunicorn wsgi:app`. `run.py` becomes dev-only; make its `app.run(debug=...)` read `APP_CONFIG['DEBUG']` (default False) — SEC-13.
2. **Fix login/reset (SEC-05/06/07)** in `login.py` (→ later `blueprints/auth.py` + `services/mailer.py`):
   - `reset_password`: `generate_password_hash(new_password)` before UPDATE.
   - Move OTP server-side: a `password_reset_otp(email, otp_hash, expires_at, attempts)` table; store only a reference in the session. Add TTL + attempt cap.
   - Remove the plaintext-equality fallback at `login.py:157`; on a successful hash-verify of a legacy plaintext row, re-hash and save.
3. **CSRF (SEC-03):** add `Flask-WTF` `CSRFProtect`, initialise in the app factory, add `{{ csrf_token() }}` to every POST form and an `X-CSRFToken` header to AJAX POSTs. Roll out behind a short audit of the ~40 POST routes.
4. **Session cookies (SEC-14):** `SESSION_COOKIE_SECURE=True`, `SESSION_COOKIE_SAMESITE='Lax'` in app config.
5. **State-changing GETs (SEC-12):** restrict `leave_action`/`manager_leave_action` to POST; convert the email-action link to land on a confirmation page that POSTs; surface the `_apply_leave_decision` result instead of swallowing it.
6. **Cron secret (SEC-10):** remove the hardcoded fallback (fail closed), accept the key via header only, compare with `hmac.compare_digest`.

**Acceptance criteria**
- A reset password is stored hashed (`SELECT password FROM user` shows a `pbkdf2:`/`scrypt:` prefix, never plaintext).
- Forging a session cookie with a chosen `otp_code` no longer works.
- POST without a CSRF token → 400; with token → works.
- Email prefetch of a leave link no longer changes state.

**Rollback:** CSRF can be toggled off via config if a form is missed; keep the old `run.py` path until `wsgi.py` is confirmed under Gunicorn.

---

## PHASE 5 — Dead-code removal & import hygiene (shrink `app.py`)
**Goal:** delete everything unreachable/misleading before decomposition, so you move less code. Pure subtraction.
**Fixes:** DEAD-01..07, BUG-06, BUG-08, BUG-10, BUG-11, SEC-15 (partial), and converts Phase-3 inline guards to decorators.

**Steps**
1. **Add `security/roles.py`** (move `normalize_role`/`canonical_storage_role` from `login.py`, add a `Role` enum) and **`security/decorators.py`** (Part 3.3). Replace the inline guards added in Phase 3 (and the ~34 hand-rolled `if session.get('role') ...` checks) with `@roles_required(...)`/`@scoped_to_team`. This is where the inconsistent role matrix (SEC-01/02/11) is *properly* fixed.
2. **Delete** (verify zero callers with `grep` first): `/superadmin` route (DEAD-01), `_get_existing_leave_components` (DEAD-02), `preserve_existing_components` param + all pass-throughs (DEAD-03), the two manager-incentive stubs (DEAD-04), `_leave_policy_applies` + inline `True` (DEAD-05), `initialize_base_salaries` (BUG-06), the orphaned `try` fragment at `app.py:8641` (BUG-10), the duplicate `return` at `app.py:3529` (BUG-11).
3. **BUG-08:** either wire `admin_users_update`/`_delete` email bodies to `send_email` or delete the dead body-building blocks.
4. **Remove dead 'super_admin' literals** from role comparisons (normalizer never yields that string; gate super-admin via the `is_super_admin` flag) and document the contract in `security/roles.py`.
5. **Clean imports (DEAD-07):** delete unused/duplicate imports; remove in-function re-imports; run `isort` + `flake8`.
6. **SEC-15 (partial):** introduce `app.logger`; replace the worst `return/flash(str(e))` sites with logged generic messages.

**Acceptance criteria**
- `app.py` line count drops materially; `flake8 --select=F401,F811` (unused/redefined) is clean.
- Every route has exactly one decorator-based guard; `grep "if 'emp_code' not in session"` trends to 0.
- Full click-through of all three portals still works.

**Rollback:** deletions are individually revertible; keep a list of deleted symbols in the commit message.

---

## PHASE 6 — Decompose `app.py` into blueprints + services (the core work)
**Goal:** turn the 13k-line monolith into thin route modules over a service/repository layer, **keeping `app.py` as the app factory / composition root**. Merge the duplicated flows in the process.
**Fixes:** the DUP catalog, REL-04 (full), REL-06, REL-07, REL-08, DAT-04, DAT-05, BUG-05, BUG-07, BUG-09, and completes the folder-structure goal.

**Preconditions:** Phases 1-5. Do this **one blueprint at a time**, each a self-contained commit; the app runs with a mix of migrated and not-yet-migrated code throughout.

**Steps (per domain, repeat):**
1. **Extract pure logic into `services/`** first — it has no Flask dependency and is unit-testable:
   - `services/incentive_engine.py` ← the ~1,200-line helper block `app.py:60-1264`.
   - `services/leave_engine.py` ← accrual/closing/`_sync_leave_summary_row` (`app.py:10796-11275`).
   - `services/approval.py` ← unify `_derive_leave_status`/`_apply_leave_decision` (leaves) and the `user_requests` manager/admin workflow into one state machine (fixes REL-04 atomicity + BUG-09).
   - `services/mailer.py` ← one `send_email` with a send-or-log policy and `html.escape` on interpolated fields (REL-08); make it async/queued.
2. **Move SQL into `database/repositories/`** — routes must contain zero SQL.
3. **Create the blueprint** (`blueprints/<domain>.py`), convert the app factory in `app.py` to register it. Suggested split and route counts:

   | Blueprint | Absorbs (app.py ranges) |
   |-----------|-------------------------|
   | `dashboard.py` | `dashboard` (2361-2884), delete `/superadmin` dup |
   | `employees.py` | employee CRUD + profile (3033-3708), `fetch_employee` |
   | `attendance.py` | attendance mark/fetch/view/user (3709-4302), company APIs |
   | `incentive.py` | incentive overview/preview/upload/export/NISM/remarks (4451-6055) + red-dot sync |
   | `algo.py` | algo grid/process/upload/export (6056-6435) |
   | `salary.py` | salary view/preview/upload/export (6436-6660) |
   | `leave.py` | user leave + admin/manager approval (6631-8260) |
   | `requests.py` | user_requests workflow (7040-7260, 12949-13181) |
   | `feedback.py` | feedback dashboards/APIs/cron (9850-10116) |
   | `superadmin.py` | company picker + cross-company views |

4. **Merge duplicates as you migrate** (Appendix B is the checklist):
   - One `upload_pipeline(file, config)` for incentive/algo/salary (config = column map + table + dedup) — removes the twin `safe_float`/`safe_int` and the algo duplicate-insert bug.
   - One `excel_response(df, columns, filename)` for the export skeletons.
   - `get_team_emp_codes(cursor, manager_code)` for the six copy-pasted scoping blocks (drop the `['']` sentinel — short-circuit empty teams).
   - Collapse the dashboard's triple KPI queries into one query + a composable scope helper.
   - Merge Admin/Manager route pairs into role-parameterized handlers.
5. **Fix the remaining behaviour bugs while you're in the file:** BUG-05 (`%%` escaping), BUG-07 (cancel vs rejected), DAT-05 (`is_cancelled IS NULL`), REL-06 (leave-balance sync → POST/job), REL-07 (one `Asia/Kolkata` time helper), DAT-04 (soft-delete).

**Acceptance criteria**
- `app.py` contains the factory + blueprint registration + shared wiring only; no route bodies with inline SQL remain.
- Each blueprint is independently importable; `flask routes` lists the same 130-ish live URLs (minus the deleted dead ones) with unchanged paths.
- Golden-path regression for every role passes (use the smoke test from Phase 8).

**Rollback:** per-blueprint commits; if one domain misbehaves, revert just that commit — the shim imports keep the rest running.

---

## PHASE 7 — UI/UX: layout & style (colours unchanged)
See **Part 5** for the full plan. Executed after Phase 6 so templates can extend a base and blueprints can pass a nav config. **Fixes:** BUG-03, BUG-04, BUG-12, DEAD-08, DEAD-09, DUP (frontend), SEC-15 (flash), plus the layout/spacing/typography/accessibility enhancements.

---

## PHASE 8 — Tests, CI, dependencies, docs
**Goal:** lock in the gains so they don't regress.
**Fixes:** HYG-02, HYG-04, HYG-06.

**Steps**
1. **`tests/`** with pytest against a **disposable schema** (a `TEST_DATABASE_URL` fixture that refuses to run against the prod DB name). Port `_rd_test.py` and `temp/test_uleave.py`; add a **smoke test that renders every route's template** (would have caught BUG-01/02).
2. **Dependencies (HYG-04):** pin pandas; split `requirements.txt` (prod) vs `requirements-dev.txt` (pytest, pygments, …); Dockerfile installs prod only.
3. **CI:** a workflow running `pip install`, `pytest`, `pip check`, `flake8`, and a secret-scanner (e.g. `gitleaks`) to prevent regression of SEC-08.
4. **Docs (HYG-06):** make `docs/` the single source; reduce `GUIDE.md`/`README.md` to pointers; **strip all credentials** from docs; regenerate the architecture/file-layout sections from this document.
5. **Deploy discipline (HYG-05):** build the image in CI from a clean tag; stop editing the live checkout.

**Acceptance criteria:** CI green on a clean checkout; `pytest` covers the incentive/leave engines and a render-smoke for all routes; `gitleaks` finds nothing.

---

# PART 5 — UI / UX ENHANCEMENT PLAN (style & layout only — palette preserved)

**Hard constraint (user requirement):** do **not** change the colour palette. The tokens in `static/modern-ui.css` `:root` (lines 4-20: `--primary #3b82f6`, `--sidebar-bg #1e293b`, `--background #f8fafc`, `--success #10b981`, …) stay exactly as they are. Every change below is layout, spacing, typography, component structure, consistency, and accessibility — using the **current** hex values.

## 5.1 The core problem
65 templates, **18,653 lines, zero template inheritance** — no `{% extends %}`, `{% block %}`, or `{% macro %}` anywhere. 63 files carry a full `<!DOCTYPE>` skeleton; 57 duplicate the entire sidebar (including inline SVG path data, which is *also* duplicated a third time inside `global-ui.js`). ~3,955 lines of inline `<style>` and ~4,227 lines of inline `<script>`, 1,037 `style="..."` attributes, 197 inline `onclick=`, and only 8 `aria-label`s in the whole tree. Admin/ and Manager/ are near-copies (some byte-identical). `global-ui.js`'s `stabilizeSidebar()` rewrites the server sidebar from a hardcoded JS config — so nav is maintained twice and actively breaks (BUG-03).

## 5.2 Introduce a base layout (removes ~6,000 duplicated lines)
Create **`templates/base.html`**:
- `<head>`: meta/viewport, `<title>{% block title %}</title>`, the `modern-ui.css` link, a proper `<link>` for Google Fonts (replace the render-blocking `@import` at `modern-ui.css:2`), `{% block extra_css %}`.
- `<body data-role="{{ session.role }}">`: `sidebar-overlay` div, `{% include '_sidebar.html' %}`, `{% include '_flash.html' %}` (toast), `page_header(...)` macro, `{% block content %}`, one `global-ui.js`, `{% block extra_js %}`.

Every one of the 63 standalone pages becomes `{% extends 'base.html' %}` + a `content` block.

## 5.3 Single-source the sidebar (fixes BUG-03/04)
- A context processor exposes `NAV[role] = [(endpoint, label, icon_id), …]`.
- `templates/_sidebar.html` loops it with `url_for(endpoint)` and marks the active item via `request.endpoint` — no more hardcoded hrefs, no `url_for` bypass.
- **Delete `stabilizeSidebar()`** (`global-ui.js:20-217`, ~200 lines). It exists only to patch the 57 hand-copied sidebars and currently deletes the Feedback nav. Put SVG icons in one Jinja macro or an SVG sprite so they stop living in both HTML and JS.
- SuperAdmin page inherits `base.html` → its mobile toggle works (BUG-04).

## 5.4 Macros for repeated components — `templates/_macros.html`
- `modal(id, title)` — replaces the repeated `.modal-overlay/.modal-content` scaffold; add `role="dialog"`, `aria-modal`, and a focus trap once, centrally.
- `page_header(title, subtitle, actions)` — the mobile-toggle + `<h1>` + subtitle block on every page.
- `data_table(columns, rows, sticky=True)` — unify the 42 `class="employee-table"` usages and the 3 competing table wrappers onto one `.table-drag-wrapper` with sticky headers and horizontal scroll on overflow.
- `form_field(label, name, …)` and `empty_state(message)` (unify the nine "No records…" variants + a skeleton/loading row for fetch-driven modals).

## 5.5 Merge Admin/Manager template pairs
`today_attendance_details.html` is byte-identical; `leave.html` differs 69/538 lines, `attendance.html` 145/463. Merge each pair into one role-parameterized template (`{{ 'Team' if role=='manager' else 'All' }}`). This removes ~15 near-duplicate files (~4,000 lines) **and structurally prevents the missing-Manager-template 500s** (BUG-01/02) because there is only one salary template.

## 5.6 Token & type hygiene (no visual/colour change)
- **Add the missing CSS variables** templates already reference (BUG-12) as aliases to existing tokens: `--shadow: var(--card-shadow)`, `--text-primary: var(--text-main)`, `--card-bg: var(--surface)`, `--shadow-sm`, `--shadow-lg`, `--bg-subtle`, `--bg-muted`. Zero pixels change — it just stops silently-dropped declarations.
- **Promote hardcoded hex to tokens using the current values**: the legend greens/purples/blues (`#8b5cf6`, `#14b8a6`, `#22c55e`, `#0ea5e9` in `Manager/attendance.html:227-231`, `Admin/index.html:95-153`) become named accent tokens with the *same* hex. Removes the 48 `!important` overrides and the 2-3 shades of "the same" colour.
- **Introduce a 4-step type scale** (`--fs-sm .75rem`, `--fs-base .875rem`, `--fs-lg 1.125rem`, `--fs-xl 1.5rem`) matching sizes the CSS already uses, so pages stop picking arbitrary `0.7/0.8/0.82/0.9rem`.

## 5.7 Layout & interaction enhancements (palette-safe)
- **Flash as toasts from `base.html`** using the existing `.toast` styles (`modern-ui.css:593-605`) so all 138 `flash()` calls actually surface (today only 13/65 templates render them).
- **Consistent spacing rhythm:** standardize card padding, grid gaps, and section margins onto a small spacing scale (`--space-1..6`) — many pages currently hand-pick values.
- **Tables:** sticky header row, zebra rows, right-aligned numeric columns, `overflow-x:auto` wrapper on every table (fixes mobile horizontal-scroll inconsistency), a shared empty state, and a loading skeleton for AJAX tables.
- **Forms/modals:** one field layout, inline validation slots, consistent button hierarchy (primary/secondary/ghost using existing `--primary`), and the accessible modal macro (focus trap + ESC, defined once).
- **Responsive:** the base layout owns the sidebar collapse/overlay at ≤768px; page CSS stops re-implementing it. Verify every page at 375 px.
- **Accessibility (currently 8 aria-labels total):** clickable KPI "cards" become real `<a>`/`<button>` (keyboard-focusable), icon-only buttons get `aria-label`, tables get `<caption>`/`scope`, modals get `role="dialog"`/`aria-modal`. Replace the 197 inline `onclick=` with `addEventListener` (also unlocks a stricter CSP later).
- **Unify the two auth themes:** restyle `reset_password.html` (currently `static/style.css`, a different blue/font) with the `login.html` card pattern; then delete `static/style.css` and dead `Manager/login.html`.

## 5.8 Front-end deletions (verified zero references)
`static/Admin/*.css` (10), `static/user/*.css` (5), `static/scripts/employee.js`, `static/temp/`, root `popup.html`, `templates/Manager/login.html`, `templates/User/uleave.html`, `templates/Admin/view_full_incentive.html`, `templates/Manager/view_full_incentive.html` — ~85 KB CSS/JS + ~730 lines of dead templates (DEAD-08/09).

## 5.9 Front-end acceptance criteria
- `grep -rL "{% extends" templates/**/*.html` returns only `base.html` and partials.
- `grep -rc "<aside class=\"sidebar\"" templates` → the sidebar markup exists once (`_sidebar.html`).
- Every page renders identically in colour to before (diff screenshots — palette unchanged) but with one skeleton, one sidebar, working flash toasts, and no console `ReferenceError` on mobile.
- Lighthouse accessibility score rises materially from the clickable-div/aria baseline.

---

# APPENDIX A — Route inventory (143 routes)

`app.py` defines 143 `@app.route` handlers plus the `auth` blueprint (login/reset). The Phase-6 table (Part 4) maps every range to its target blueprint. Regenerate the authoritative list any time with:

```bash
grep -n "@app.route" app.py        # 143 handlers
flask routes                       # live URL map once the factory is in place
```

Notable multi-URL aliases to collapse to one canonical path (Phase 6): `manage_requests` (`/admin/manage_requests`, `/manager/manage_requests`, `/manage_requests`), `doj_page` (`/admin/doj`, `/doj`).

# APPENDIX B — Duplication merge map (the `app.py` size driver)

| Merge into | Current copies |
|------------|----------------|
| `services/upload_pipeline.py` | `upload_incentive_admin` (5440-6042), `upload_algo` (6380-6427), `upload_salary_admin` (6530-6622); twin `safe_float`/`safe_int` (5685, 6575) |
| `services/excel.py::excel_response` | `_send_incentive_detail_export` (4779), `_send_incentive_multi_month_export` (4798), `export_algo_detailed` (6334) |
| `database/repositories/*.py::get_team_emp_codes` | 6 scoping blocks (12560, 12599, 12770, 12815, 12851, 12911) + `['']` sentinel |
| dashboard scope helper | triple KPI queries (2421-2731) + `/superadmin` (2894-2983, delete) |
| `leave.py` shared query builder | 5 near-identical leave SELECTs (7327-7503) + 2 pending queries |
| role-parameterized handlers | Admin/Manager pairs: leave, DOJ, status, salary, incentive, algo, attendance |
| `services/approval.py` | `_derive_leave_status`/`_apply_leave_decision` + `user_requests` workflow |
| `database/session.py` | ~120 copies of connect/cursor/close boilerplate |
| `database/schema.py` | `user_requests` + `leave_summary` migrations duplicated in `db_schema_setup.py` and `app.py` `_ensure_*` |

# APPENDIX C — Dead code / dead assets deletion list (verified zero references)

Routes/functions: `/superadmin` (app.py:2894), `_get_existing_leave_components` (11033), `preserve_existing_components` param (11126), manager-incentive stubs (12733-12747), `_leave_policy_applies` (10920), `initialize_base_salaries` (9234), orphan try (8641), duplicate return (3529), `status_backfill` (12508, after Phase 2).
Imports: `subprocess`, `randint`, `hmac`, `hashlib`, `URLSafeSerializer`, `check_password_hash`, `connect/errorcode`; duplicate `calendar`/`traceback`/`datetime`/`month_name`.
Assets: `static/Admin/*.css`, `static/user/*.css`, `static/scripts/employee.js`, `static/temp/`.
Templates: `Manager/login.html`, `User/uleave.html`, `Admin/view_full_incentive.html`, `Manager/view_full_incentive.html`, root `popup.html`.
Scripts: `fix_jinja_error.py`, `fix_unicode.py`, `refine_back_btn.py`, `migrate_requests.py` (after Phase 2), `_rd_test.py` (→ `tests/`), `temp/test_uleave.py` (→ `tests/`).
Repo junk: `temp/*.pyc.*`, `temp/pycache_check/`, committed `uploads/*.xlsx`, second `env` file.

# APPENDIX D — Phase → Issue coverage matrix

| Phase | Issues resolved |
|-------|-----------------|
| **0 Safety net** | SEC-04, SEC-08, SEC-09(part), HYG-01, HYG-03, HYG-05, DEAD-10, DEAD-11 |
| **1 DB layer** | REL-01, REL-02, REL-03, REL-04(leak part) |
| **2 Migrations** | REL-05, DAT-01/02/03/06/07, SEC-09(full), DEAD-06, migration DUP |
| **3 Hotfixes** | BUG-01, BUG-02, SEC-01, SEC-02, SEC-11 |
| **4 Auth/security** | SEC-03, SEC-05, SEC-06, SEC-07, SEC-10, SEC-12, SEC-13, SEC-14 |
| **5 Dead code** | DEAD-01..07, BUG-06/08/10/11, SEC-15(part) |
| **6 Blueprints** | DUP(all), REL-04/06/07/08, DAT-04/05, BUG-05/07/09 |
| **7 UI/UX** | BUG-03, BUG-04, BUG-12, DEAD-08/09, frontend DUP, SEC-15(flash) |
| **8 Tests/CI** | HYG-02, HYG-04, HYG-06 |

# APPENDIX E — Risk register

| Risk | Mitigation |
|------|-----------|
| Rotating `FLASK_SECRET_KEY` logs everyone out | Do it in a maintenance window (Phase 0). |
| History purge (`git filter-repo`) rewrites SHAs | Coordinate; keep a mirror clone; force-push once. |
| Converting 125 call sites introduces a regression | Batch per domain, one commit each; shims keep old+new coexisting (Phase 1). |
| Schema migrations on a live DB | Snapshot first (Phase 0); numbered migrations with down-steps; test on a copy. |
| Blueprint split changes a URL by accident | `flask routes` diff must match the pre-refactor URL list (Phase 6 acceptance). |
| CSRF rollout misses a form | Ship behind a config flag; audit the ~40 POST routes; monitor 400s. |
| Template inheritance changes rendered output | Screenshot-diff per page; palette tokens unchanged (Phase 7 acceptance). |

---

*End of document. Keep this file updated as phases land — check off acceptance criteria in the commit that completes each phase.*
