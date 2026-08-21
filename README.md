# Warehouse Device Desk

Warehouse Device Desk is a small, self-hosted check-in/check-out system for shared handheld equipment. Each location has its own password-protected kiosk URL. A scanner that types a barcode followed by Enter can complete normal transactions without a mouse.

Live demo: [asset-demo.bushhy.dev/site/main](https://asset-demo.bushhy.dev/site/main)

## What the MVP includes

- Multiple database-configured sites at `/site/<slug>`, each with separate hashed kiosk and admin passwords
- Automatic action selection: available devices request an employee number; checked-out devices return immediately
- Scanner/keyboard operation with automatic focus, Enter submission, Escape reset, and F1 help
- Live associate-facing speedometer gauges for available, checked-out, and overdue device counts
- Immutable transaction events alongside fast current-state fields
- Secondary admin unlock protecting site status, inventory management, and history
- Named operator attribution for administrative inventory actions
- In-app kiosk/admin password rotation and site-wide session revocation
- Configurable return capture and overdue thresholds per site
- Per-site design editor for palettes, custom accessible colors, typography, spacing, corners, panels, and kiosk layout
- A focused exception queue for overdue, missing, and out-of-service devices
- Admin-only runtime, database, backup, and disk diagnostics
- Site-level availability graphs for available, checked-out, and 24-hour overdue devices
- Site status, inventory search, device editing, archival, movement, and history
- Dedicated atomic CSV import with downloadable template, plus CSV export
- SQLite by default and PostgreSQL support through SQLAlchemy
- CSRF protection, signed secure-by-default sessions, validation, and password attempt throttling
- Docker deployment, versioned Alembic migrations, demo data, and automated browser/workflow tests

## Technology stack

- Python 3.12 and Flask for a compact, conventional application server
- SQLAlchemy ORM with SQLite or PostgreSQL
- Server-rendered Jinja templates and dependency-free browser JavaScript
- Flask-WTF CSRF protection and Werkzeug password hashing
- pytest and Playwright for service, HTTP, and real-browser workflow coverage
- Gunicorn in the production container

This keeps deployment to one service and one database while preserving clear module boundaries. There is no Node toolchain or client-side framework to maintain.

## Project layout

```text
app/
  __init__.py          application factory and configuration
  cli.py               migrations and site-management commands
  extensions.py        SQLAlchemy and CSRF setup
  models.py            sites, devices, and transaction records
  routes/
    auth.py            site unlock/lock
    kiosk.py           kiosk page and JSON scan operations
    admin.py           dashboard, device CRUD, history, CSV
    main.py            site selection and health endpoint
  services/
    auth.py            session access and attempt throttling
    devices.py         transactional kiosk state transitions
    diagnostics.py     database, backup, runtime, and disk health
  static/
    css/app.css        shared kiosk/admin presentation
    js/kiosk.js        scanner state machine and focus handling
  templates/           server-rendered pages
scripts/seed_demo.py   generic sample sites and devices
tests/                 HTTP workflow and persistence tests
migrations/            versioned Alembic database schema changes
```

## Data model

`sites` stores a stable slug, display name, adaptive kiosk password hash, active flag, and JSON settings. `site_admin_credentials` stores a separate adaptive admin password hash in a one-to-one record, allowing existing databases to add admin protection without altering the sites table. Site settings include return capture, overdue thresholds, and validated appearance preferences for colors, typography, spacing, corners, panels, and kiosk layout. The design editor stores only allowlisted options and six-digit color values with contrast checks; it does not accept raw CSS, selectors, or external URLs. `devices` stores the current operational snapshot: identifiers, owning site, status, current employee, checkout time, notes, and archive time. A database check constraint requires assignment fields exactly when status is `CHECKED_OUT`.

`transactions` is append-only application data. Every checkout, check-in, status change, and site move inserts a new row. Kiosk state updates and transaction inserts commit atomically. Conditional status updates ensure duplicate scanner requests cannot both succeed. Device archival never deletes its history.

Supported device statuses are `AVAILABLE`, `CHECKED_OUT`, `OUT_OF_SERVICE`, and `MISSING`. Recorded actions are `CHECK_OUT`, `CHECK_IN`, `MARK_OUT_OF_SERVICE`, `RETURN_TO_SERVICE`, `MARK_MISSING`, and `MOVE_SITE`.

For small installations, SQLite uses foreign-key enforcement and serialized writes. The same conditional transitions work on PostgreSQL. `DATABASE_URL` is the only persistence configuration change required.

## Kiosk state machine

```text
LOCKED --valid site password--> SCAN_DEVICE
SCAN_DEVICE --AVAILABLE-------> ENTER_EMPLOYEE --valid employee--> RESULT(success)
SCAN_DEVICE --CHECKED_OUT-----> RESULT(successful immediate check-in)
SCAN_DEVICE --other/unknown---> RESULT(error)
RESULT --------timer----------> SCAN_DEVICE
any active step --Escape------> SCAN_DEVICE
```

The active field regains focus after page visibility changes, incidental clicks, and resets. F1 opens keyboard help; F5 is left to the browser. Scanner devices should be configured to append Enter.

## HTTP routes

| Method | Route | Purpose |
| --- | --- | --- |
| GET | `/` | Choose an active site |
| GET/POST | `/site/<slug>/unlock` | Unlock one site in the session |
| POST | `/site/<slug>/lock` | Remove that site's session access |
| GET/POST | `/site/<slug>/admin/unlock` | Unlock administration with its secondary password |
| POST | `/site/<slug>/admin/lock` | Lock administration without locking the kiosk |
| GET | `/site/<slug>` | Keyboard-first kiosk |
| POST | `/api/sites/<slug>/scan` | Inspect device and perform inferred check-in |
| POST | `/api/sites/<slug>/checkout` | Complete checkout with employee number |
| POST | `/api/sites/<slug>/checkin` | Complete a return when the site requires returning employee capture |
| GET | `/site/<slug>/admin` | Site status and recent activity |
| GET | `/site/<slug>/admin/exceptions` | Overdue, missing, and out-of-service queue |
| GET/POST | `/site/<slug>/admin/settings` | Site settings, password rotation, and session controls |
| GET | `/site/<slug>/admin/system` | Runtime, database, backup, and disk diagnostics |
| GET | `/site/<slug>/admin/devices` | Search/filter inventory |
| GET/POST | `/site/<slug>/admin/devices/new` | Add device |
| GET/POST | `/site/<slug>/admin/devices/<id>` | Edit status, metadata, or site |
| POST | `/site/<slug>/admin/devices/<id>/archive` | Archive a device |
| GET | `/site/<slug>/admin/devices/<id>/history` | View immutable history |
| GET/POST | `/site/<slug>/admin/import` | CSV import screen and atomic inventory import |
| GET | `/site/<slug>/admin/import-template.csv` | Download a ready-to-edit CSV template |
| GET | `/site/<slug>/admin/export.csv` | Export current inventory |
| GET | `/health` | Container health check |

## Local setup

Python 3.12 or newer is recommended.

Clone the repository and enter the project directory:

```sh
git clone <repository-url>
cd <repository-directory>
```

On macOS or Linux:

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-dev.txt
cp .env.example .env
# Replace SESSION_SECRET with: python -c "import secrets; print(secrets.token_urlsafe(48))"
# For local HTTP only, set SESSION_COOKIE_SECURE=0 in .env
python -m flask --app run.py migrate-db
python -m flask --app run.py create-site
python -m flask --app run.py run --port 8000
```

On Windows PowerShell:

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -r requirements-dev.txt
Copy-Item .env.example .env
# Replace SESSION_SECRET with: python -c "import secrets; print(secrets.token_urlsafe(48))"
# For local HTTP only, set SESSION_COOKIE_SECURE=0 in .env
python -m flask --app run.py migrate-db
python -m flask --app run.py create-site
python -m flask --app run.py run --port 8000
```

Open `http://localhost:8000`. The `create-site` command prompts for a slug, display name, kiosk password, and a different admin password; only password hashes are stored.

For a site created by an earlier version, initialize or rotate its admin password with:

```powershell
python -m flask --app run.py migrate-db
python -m flask --app run.py set-admin-password
```

To use generic demo data instead of creating a site:

```powershell
python -m scripts.seed_demo
```

The demo creates:

- North Hub: `/site/north-hub`, password `demo1234`
- South Hub: `/site/south-hub`, password `demo5678`
- Admin password for both demo sites: `admin1234`
- Available, checked-out, and out-of-service sample devices

Demo passwords are documented examples only. Never use them in a real deployment.

Run the test suite with:

```powershell
pytest -q
```

Browser regression tests require Chromium and are opt-in locally:

```powershell
python -m playwright install chromium
$env:RUN_E2E = "1"
pytest -q tests/e2e
```

On macOS or Linux, use `RUN_E2E=1 pytest -q tests/e2e` for the last command.

Pull requests and pushes to `main` run the unit/integration suite on supported Python versions and the Playwright browser suite on Chromium through GitHub Actions.

## Docker deployment

Copy `.env.example` to `.env` and replace `SESSION_SECRET` with a unique random value of at least 32 characters. The application refuses to start with a missing, short, or documented placeholder secret. One way to generate a suitable value is:

```sh
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

Then run:

```sh
docker compose up --build -d
docker compose exec app flask --app run.py create-site
```

The Compose file stores SQLite data in the named `kiosk_data` volume. It does not load demo data. Back up that volume or the database file regularly.

For a disposable demo deployment, set `RESET_DEMO_DATA_ON_RELEASE=1` and `DEMO_SITE_SLUG` in `.env`. On the first container start for each new `APP_VERSION`, every active device at that site is returned to `AVAILABLE`, checkout assignments are cleared, and the site's activity records are deleted. Restarting the same release does not reset the data again. Use a unique `APP_VERSION` for every deployed commit.

The published application port binds to `127.0.0.1` by default. Place an HTTPS reverse proxy such as Nginx or Caddy on the same host rather than exposing Gunicorn directly to the internet.

For PostgreSQL, provide a URL such as `postgresql://user:password@database/warehouse` as `DATABASE_URL` and make the database reachable from the app container. Schema changes are versioned in `migrations/` and applied automatically when the container starts. Run `flask --app run.py migrate-db` before starting a non-container deployment. The command creates fresh databases and safely adopts schema-compatible installations from before Alembic was introduced. <!-- pragma: allowlist secret -->

When models change, generate a revision with `flask --app run.py db migrate -m "describe the change"`, review the generated operations, test both upgrade and downgrade behavior, and commit the revision with the model change. Never use `db.create_all()` as a production migration mechanism.

## Configuration

| Variable | Default | Description |
| --- | --- | --- |
| `DATABASE_URL` | `sqlite:///warehouse_kiosk.sqlite3` | SQLAlchemy database URL |
| `SESSION_SECRET` | no usable default | Signs session and CSRF tokens; must be a unique random value of at least 32 characters |
| `DEFAULT_SESSION_TIMEOUT` | `28800` | Unlocked session lifetime in seconds |
| `KIOSK_RESET_DELAY` | `2500` | Success reset delay in milliseconds |
| `MAX_CONTENT_LENGTH` | `2097152` | Maximum request or CSV upload size in bytes |
| `TRUSTED_PROXY_HOPS` | `0` | Number of trusted reverse proxies supplying forwarding headers |
| `BRAND_NAME` | `Warehouse Device Desk` | Generic interface name |
| `APP_VERSION` | `development` | Release identifier shown on the admin system-status page |
| `RESET_DEMO_DATA_ON_RELEASE` | `0` | Set to `1` only for disposable demos that should reset once per release |
| `DEMO_SITE_SLUG` | `main` | Site reset when demo release cleanup is enabled |
| `SESSION_COOKIE_SECURE` | `1` | Restricts session cookies to HTTPS; set to `0` only for local HTTP development |
| `PORT` | `8000` | Container listening/published port |

Serve production deployments through HTTPS so session cookies and scanned identifiers are encrypted in transit. Login throttling is stored in the application database so all workers share the same limit. When a trusted reverse proxy is used, set `TRUSTED_PROXY_HOPS` to the exact number of proxies so throttling uses the correct client address; never enable proxy trust for direct untrusted traffic. Kiosk and admin unlocks use separate session grants and separately rate-limited passwords.

Dynamic responses include no-store cache controls and browser security headers. CSV exports neutralize spreadsheet-formula prefixes, request bodies are size-limited, and device history is scoped to the currently administered site.

Admin unlock also requires a name or operator ID. Administrative device creation, edits, status changes, moves, imports, and archival record that value in transaction metadata. Password changes and the session controls on the settings page increment per-site authorization versions, invalidating previously issued signed-cookie grants without requiring server-side session storage.

The system-status page reads backup timestamps from the configured backup directory. Docker deployments use `/data/backups`; keep database backups in that directory so the latest backup is visible to administrators.

## CSV format

The header must include `barcode`. Optional columns are `asset_tag`, `serial_number`, `device_type`, `status`, and `notes`. Status defaults to `AVAILABLE`. `CHECKED_OUT` rows are rejected because checkout must capture an employee and create a transaction. If any row fails validation, the entire import rolls back.

## License

MIT. See [LICENSE](LICENSE).
