# Warehouse Handheld Check-In / Check-Out System

## Goal

Build a lightweight, modular web application for managing shared warehouse handheld devices across multiple Distribution Center locations.

The application should be designed for extremely fast **keyboard-only / barcode-scanner-driven operation**, with no mouse required for normal check-in or check-out workflows.

The project should be suitable for release as a free, open-source GitHub project, so avoid hard-coding company-specific names, locations, credentials, or infrastructure.

---

## Core Requirements

### 1. Multi-Site Support

The system must support multiple warehouse / Distribution Center locations.

Each location should have its own route/page, for example:

```text
/site/atlanta
/site/dallas
/site/chicago
```

Sites should be configuration-driven rather than hard-coded.

Each site should support:

- Site ID
- Site display name
- Site password/PIN
- Device inventory
- Check-in/check-out history
- Optional site-specific settings

A user visiting a site page must authenticate using that site's password before accessing the kiosk.

The site password only needs to unlock the kiosk/session. Individual warehouse users should not need personal passwords.

Do not store site passwords in plaintext.

---

## 2. Kiosk Workflow

Normal operation must require **no mouse interaction**.

The interface should automatically keep focus on the appropriate field.

### Check-Out Flow

1. User scans the barcode attached to the handheld device.
2. Application recognizes the scan and advances automatically.
3. User scans or types their employee number.
4. User presses Enter if required.
5. Device is marked as checked out to that employee.
6. Show a large success message.
7. Automatically reset the kiosk for the next transaction.

Example:

```text
SCAN DEVICE
> TC52-001923

EMPLOYEE NUMBER
> 1234567

✓ TC52-001923 checked out to employee 1234567
```

The entire flow should be optimized for barcode scanners that behave like keyboards and commonly send an Enter key after scanning.

---

## 3. Check-In Flow

Prefer a workflow where the system can infer check-in versus check-out.

Example:

- If scanned device is currently AVAILABLE -> begin Check-Out.
- If scanned device is currently CHECKED OUT -> check the device back in.

For check-in:

1. Scan device barcode.
2. System detects that it is checked out.
3. Display current employee assignment.
4. Check device in immediately, or require Enter to confirm.
5. Show success message.
6. Reset to scan state.

Employee number should generally not be required when returning a device unless enabled in configuration.

---

## 4. Keyboard-First UX

The application should behave like a purpose-built warehouse kiosk.

Requirements:

- No mouse required for standard workflows.
- Automatically focus the scanner/input field.
- Enter submits.
- Escape cancels/resets the current transaction.
- Inputs should regain focus if the user clicks away or an operation completes.
- Large text readable from several feet away.
- Clear success/error states.
- Minimize page navigation during transactions.
- Avoid modal dialogs that require mouse interaction.
- Transaction reset should happen automatically after a short configurable delay.

Consider supporting keyboard shortcuts such as:

```text
ESC       Reset
F1        Help
F5        Refresh
```

Do not override browser shortcuts unnecessarily.

---

## 5. Device Model

A device should contain fields similar to:

```text
id
barcode
asset_tag
serial_number
device_type
site_id
status
current_employee_number
checked_out_at
created_at
updated_at
notes
```

Required statuses:

```text
AVAILABLE
CHECKED_OUT
OUT_OF_SERVICE
MISSING
```

The barcode should be treated as the primary kiosk lookup value.

---

## 6. Transaction History

Do not simply overwrite the current assignment.

Maintain an immutable transaction/event history.

Example:

```text
id
device_id
site_id
employee_number
action
timestamp
```

Actions should include:

```text
CHECK_OUT
CHECK_IN
MARK_OUT_OF_SERVICE
RETURN_TO_SERVICE
```

This should make it possible to answer:

- Who currently has a device?
- Who last had a device?
- When was it checked out?
- How long was it checked out?
- How frequently is a device used?
- Which devices have not been returned?

---

## 7. Site Dashboard

Each site should have a basic dashboard showing:

- Total devices
- Available
- Checked out
- Out of service
- Missing / overdue
- Recent activity

The kiosk workflow should remain the primary interface.

Administrative features can exist on separate routes.

Example:

```text
/site/atlanta
/site/atlanta/admin
```

---

## 8. Device Management

Provide administrative functionality for:

- Add device
- Edit device
- Remove/archive device
- Change status
- Move device between sites
- Search by barcode
- Search by serial number
- Search by asset tag
- View device history

Support CSV import/export so deployments can easily load existing device inventories.

---

## 9. Architecture

Keep the application modular.

Suggested logical separation:

```text
frontend/
backend/
database/
config/
docs/
```

Or an equivalent structure appropriate to the selected framework.

Separate:

- UI components
- Site configuration
- Authentication
- Device services
- Transaction services
- Database access
- API routes

Avoid building the entire application as one giant component/page.

---

## 10. Technology

Choose a simple, maintainable stack suitable for self-hosting.

Priorities:

1. Easy deployment
2. Minimal dependencies
3. Easy local development
4. Cross-platform support
5. SQLite support for small installations
6. Ability to migrate to PostgreSQL for larger installations

Docker support is strongly preferred.

Provide:

```text
Dockerfile
docker-compose.yml
.env.example
README.md
```

Do not commit secrets.

---

## 11. Configuration

Environment/configuration should support options such as:

```text
DATABASE_URL
SESSION_SECRET
DEFAULT_SESSION_TIMEOUT
KIOSK_RESET_DELAY
```

Site-specific configuration should live in the database or a clean configuration layer rather than source-code constants.

---

## 12. Security

This is primarily an internal warehouse application, but basic security still matters.

Implement:

- Hashed site passwords
- Secure sessions
- CSRF protection where applicable
- Input validation
- Parameterized database queries / ORM
- Rate limiting on site-password attempts
- No plaintext credentials in source control
- No sensitive information logged unnecessarily

Employee numbers should be treated as identifiers, not authentication credentials.

---

## 13. Open-Source Design

This project will eventually be published on GitHub.

Therefore:

- Use generic branding.
- Do not reference any specific employer.
- Do not include real Distribution Center numbers.
- Do not include real employee information.
- Do not include internal URLs/IP addresses.
- Provide example/demo seed data.
- Make branding customizable.
- Add an appropriate open-source license placeholder.
- Provide clear setup documentation.

The software should be usable by another warehouse with minimal modification.

---

## 14. Initial MVP

Build the first version around this workflow:

```text
Open site URL
      ↓
Enter site password
      ↓
Kiosk unlocked
      ↓
SCAN DEVICE
      ↓
┌─────────────────────────────┐
│ Device available?           │
├──────────────┬──────────────┤
│ YES          │ NO           │
│              │              │
│ Ask for      │ Check device │
│ employee ID  │ back in      │
│              │              │
│ Check out    │              │
└──────────────┴──────────────┘
      ↓
Show result
      ↓
Reset kiosk
```

Start with:

- Multi-site support
- Site password screen
- Device CRUD
- Keyboard/scanner kiosk
- Automatic check-in/check-out detection
- Employee number capture
- Transaction history
- Basic site dashboard
- SQLite database
- Docker deployment
- README

Do not overbuild the first version.

---

## 15. Development Approach

Before writing significant code:

1. Propose the technology stack.
2. Show the proposed directory structure.
3. Define the database schema.
4. Define the primary API routes.
5. Explain the kiosk state machine.
6. Then begin implementing the MVP.

When making implementation decisions, prioritize reliability and simplicity over flashy UI.

The kiosk should feel like an appliance used hundreds of times per day, not a conventional consumer website.
