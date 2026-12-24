# Fixora — Home Services Platform

Fixora is a full-stack Django web application for booking home services such as cleaning, plumbing, AC repair, carpentry, and painting. It brings customers, service professionals (workers), and administrators together in one system: customers book services, the platform automatically assigns a matching available professional, and admins monitor and manage the whole operation.

> **Project status:** Feature-complete for local use and deployment-ready. A Render deployment configuration is included in this repository, but the application is **not live yet** — public deployment is the next step.

## Overview

Fixora is built around three roles:

- **Customers** register with email OTP verification, browse services with photos and starting prices, book a service, track their bookings, cancel when needed, and leave feedback after a completed job.
- **Workers (professionals)** register with their service, city, profile photo, and ID document. After admin approval, they receive assigned tasks by email and in their dashboard, and can accept, reject, or complete them.
- **Admins** approve workers, manage services and prices, monitor bookings, manually assign or reassign professionals when needed, and review feedback and contact messages.

The interface is responsive: on phones it uses a compact header with a hamburger menu and an app-style bottom navigation bar (Home, Services, Bookings, Profile).

## Features

### Customers

- Registration with a simple form (full name, email, contact number, address, password)
- Email OTP verification with a 10-minute expiry, a 5-attempt limit, and resend with a 60-second cooldown; OTP codes are stored hashed, never in plain text
- Service catalogue with photos, descriptions, and starting prices, plus search
- Booking form with the city pre-selected (Bhiwandi by default)
- "My Bookings" page showing status (Pending / Assigned / Accepted / Completed / Cancelled), the assigned professional, and a cancel option
- Profile and edit-profile pages, including profile photo upload
- Feedback with star ratings for professionals from completed bookings
- Password reset by email

### Workers

- Professional registration with service offered, city, profile photo, and optional Aadhaar document upload
- Accounts stay inactive until an admin approves them; workers receive an activation email once approved
- Dashboard with pending, completed, and total request counts, distinct client count, and recent assigned requests
- Availability toggle — only available workers receive automatic assignments
- Accept / Reject for new tasks, and Mark Completed after accepting
- Email notification for every new assigned task, with customer and job details
- Pages for all requests, pending tasks, completed work, feedback received, colleagues, and profile editing

### Admin

- Django Admin (`/admin/`) for monitoring customers, workers, services, bookings, assignments, feedback, and contact messages, with search and filters
- One-click worker approval from the workers list (including a bulk "Approve selected workers" action), which triggers the activation email
- Custom admin dashboard with totals and management pages for users, workers, services, cities, and requests
- Manual assignment and reassignment of any booking

### Platform

- **Hybrid auto-assignment** (see below) with admin fallback
- Starter service catalogue that can be seeded with one command (9 services, ₹299–₹899)
- Security hardening: role-based access checks on every page, POST-only state-changing actions with CSRF protection, Django password validators enforced, upload validation (real JPG/PNG/WebP images, PDF allowed for Aadhaar, 5 MB limit), and production security headers/cookies when `DEBUG=False`
- Health-check endpoint at `/healthz/` for hosting platforms
- 48 automated tests covering registration/OTP, booking, assignment, worker flows, admin actions, and access control

## How Assignment Works

Fixora uses a hybrid model — automatic first, human fallback:

1. A customer books a service.
2. The system immediately looks for an **approved, available** worker whose service matches the booking and whose city matches the booking city.
3. If several workers match, the one with the **fewest open tasks** gets the job, so work is distributed fairly.
4. The worker receives an email and sees the task in their dashboard with **Accept / Reject** options. The customer sees "Assigned" with the professional's name.
5. If the worker rejects, the booking is automatically offered to the next matching worker (workers who already rejected are excluded).
6. If no worker matches, the booking stays **Pending** and an admin can assign it manually. Waiting bookings are also retried automatically when a worker becomes available, a new worker is approved, or a task is completed or cancelled.

## Starter Services

Running `python manage.py seed_services` creates (or updates) these services. Prices are starting prices and can be edited in the admin:

| Service | Starting price |
| --- | ---: |
| Home Cleaning | ₹699 |
| Plumbing | ₹299 |
| AC Repair | ₹599 |
| Door Repair | ₹349 |
| TV Repair | ₹499 |
| Carpentry | ₹399 |
| Painting | ₹899 |
| Appliance Repair | ₹499 |
| Washing Machine Repair | ₹449 |

Service card photos load from the Pexels CDN by default (see `CREDITS.md`); an image uploaded in the admin takes priority, with an icon fallback if a photo fails to load.

## Tech Stack

| Layer | Technology |
| --- | --- |
| Backend | Python, Django 5.2 (LTS) |
| Frontend | Django templates, HTML, CSS, JavaScript (responsive, mobile-first navigation) |
| Database | Supabase Postgres in production (via `DATABASE_URL`); SQLite fallback for local development |
| Email | Gmail SMTP (OTP, worker activation, and new-task notifications) |
| Static files | WhiteNoise |
| App server | Gunicorn |
| Deployment | Render (Blueprint configuration included; deployment pending) |
| Version control | Git / GitHub |

## Project Structure

```text
fixora/
├── HomeServices_project/     # Django project: settings, root URLs, WSGI
├── HomeServices_app/         # Main application
│   ├── models.py             # Customers, workers, services, bookings, feedback
│   ├── views.py              # Customer, worker, and admin views
│   ├── assignment.py         # Hybrid auto-assignment logic
│   ├── emails.py             # Activation and new-task emails
│   ├── admin.py              # Django Admin configuration
│   ├── tests.py              # Automated test suite (48 tests)
│   ├── management/commands/  # seed_services command
│   ├── migrations/
│   ├── templates/            # Customer, worker, and admin templates
│   └── static/css/fixora/    # Page stylesheets
├── render.yaml               # Render Blueprint (deployment config)
├── build.sh                  # Render build step (install + collectstatic)
├── Procfile                  # Start command (migrate + Gunicorn)
├── requirements.txt
└── .env.example              # Environment variable names (placeholders only)
```

## Screenshots

Screenshots of the current interface will be added here after deployment.

## Getting Started (Local Development)

### Prerequisites

- Python 3.11 or newer
- Git

### Setup

```bash
git clone https://github.com/ameenakharbe30-del/fixora.git
cd fixora

python -m venv venv
# Windows:        venv\Scripts\activate
# macOS / Linux:  source venv/bin/activate

pip install -r requirements.txt
python manage.py migrate
python manage.py seed_services
python manage.py createsuperuser
python manage.py runserver
```

Then open <http://127.0.0.1:8000/> for the app and <http://127.0.0.1:8000/admin/> for the admin panel.

With no environment variables set, Fixora runs locally on SQLite and prints emails — including OTP codes — to the `runserver` console, so registration can be tested without real email credentials.

### Using Supabase and real email locally

Configuration is read from environment variables (see `.env.example` for the full list). The app does not auto-load a `.env` file, so export the variables in the same terminal where you run the server, or set them in your hosting provider's dashboard:

```bash
# Supabase Postgres — use the pooler connection string from
# Supabase → Project Settings → Database → Connection string → URI
DATABASE_URL=postgresql://<user>:<password>@<pooler-host>:6543/postgres

# Gmail SMTP — EMAIL_HOST_PASSWORD must be a Gmail App Password
# (Google Account → Security → App passwords), not the account password
EMAIL_HOST_USER=your-email@gmail.com
EMAIL_HOST_PASSWORD=your-gmail-app-password
DEFAULT_FROM_EMAIL=your-email@gmail.com
```

Then run `python manage.py migrate` and `python manage.py runserver` in that same terminal. Never commit real credentials to Git.

## Environment Variables

| Variable | Purpose | Required |
| --- | --- | --- |
| `DEBUG` | `True` for local development, `False` in production | Production |
| `SECRET_KEY` | Django secret key (long random value) | Production |
| `ALLOWED_HOSTS` | Comma-separated allowed hostnames | Production |
| `CSRF_TRUSTED_ORIGINS` | Comma-separated trusted origins, e.g. `https://your-app.onrender.com` | Production |
| `DATABASE_URL` | Postgres connection string (Supabase pooler). Omit locally to use SQLite | Production |
| `EMAIL_HOST` | SMTP host (default `smtp.gmail.com`) | No |
| `EMAIL_PORT` | SMTP port (default `587`) | No |
| `EMAIL_USE_TLS` | Use TLS for SMTP (default `True`) | No |
| `EMAIL_HOST_USER` | Sending email address | For real email |
| `EMAIL_HOST_PASSWORD` | Gmail App Password for the sending account | For real email |
| `DEFAULT_FROM_EMAIL` | From address for OTP and notification emails | For real email |
| `SUPPORT_EMAIL` | Support address shown to users | No |
| `SITE_URL` | Public site URL used for links in emails | No |
| `TRUST_PROXY_HEADERS` | Set `True` only behind a trusted HTTPS proxy (e.g. Render) | Production on Render |
| `OTP_EXPIRY_MINUTES` | OTP validity in minutes (default `10`) | No |
| `OTP_MAX_ATTEMPTS` | Maximum OTP attempts (default `5`) | No |
| `OTP_RESEND_COOLDOWN_SECONDS` | Delay before OTP resend (default `60`) | No |

## Running Tests

```bash
python manage.py test HomeServices_app
```

The suite (48 tests) covers OTP registration and verification, duplicate-email handling, booking and My Bookings, hybrid auto-assignment (matching, least-loaded selection, accept/reject/reassign, admin fallback), worker approval emails, upload validation, and role-based access control.

## Deployment (Render)

> **Status: not deployed yet.** The configuration below is prepared and verified locally (production `collectstatic` and `/healthz/` checked); creating the Render service is the remaining step.

`render.yaml` and `build.sh` describe the whole service: the build installs dependencies and runs `collectstatic`; the start command runs migrations, then Gunicorn on `$PORT`; `/healthz/` is the health check.

1. Create a Render account and connect GitHub.
2. Choose **New → Blueprint** and select this repository. Render reads `render.yaml`.
3. Fill in the environment variables Render asks for:
   - `DATABASE_URL` — Supabase pooler connection string (entered only in Render).
   - `EMAIL_HOST_USER` / `DEFAULT_FROM_EMAIL` — the sending Gmail address.
   - `EMAIL_HOST_PASSWORD` — a fresh Gmail App Password, without spaces (entered only in Render).
   - `SECRET_KEY` is generated by Render; `DEBUG=False`, `ALLOWED_HOSTS`, `CSRF_TRUSTED_ORIGINS`, and `TRUST_PROXY_HEADERS` are preset in `render.yaml`.
4. Deploy. Migrations run automatically on first start.
5. One-time setup in the Render Shell (or locally with the same `DATABASE_URL`): run `python manage.py seed_services` if services are missing, and `python manage.py createsuperuser` if no admin exists in that database.
6. Verify `https://<your-app>.onrender.com/healthz/` returns `{"status": "ok"}`, then test register → OTP → login, a booking, and `/admin/`.

## Security Notes

- All secrets come from environment variables; none are stored in the codebase.
- Customer, worker, and admin pages enforce role checks server-side; workers can only see and act on their own assignments.
- State-changing actions (delete, verify, cancel, logout, accept/reject, availability) require POST with CSRF protection.
- Uploads are validated by content type and size; Aadhaar documents additionally accept PDF.
- Before a real public launch, uploaded files (profile photos, Aadhaar) should move from local disk to private object storage with signed, admin-only access, and rate limiting/CAPTCHA should be added to login, OTP resend, registration, and the contact form.

## Roadmap

- [ ] Deploy the live demo on Render and add screenshots
- [ ] Private object storage for profile and Aadhaar uploads
- [ ] Rate limiting / CAPTCHA on authentication and OTP endpoints
- [ ] Online payments
- [ ] Push/SMS notifications in addition to email
- [ ] Ratings-based worker matching and scheduled time slots

## Author

**Ameena Kharbe** — [github.com/ameenakharbe30-del](https://github.com/ameenakharbe30-del)
