# Fixora — Home Services Platform

Fixora is a full-stack Django web app for booking home services like cleaning, plumbing, AC repair, carpentry, and painting. Customers book a service, a matching available professional is assigned automatically, and admins manage the platform.

> **Status:** Deployment-ready with Render configuration included. Public deployment is pending.

## Features

- **Customers:** Email OTP registration, service catalogue with photos and starting prices, booking, booking tracking and cancellation, profile, and feedback.
- **Workers:** Professional registration with admin approval, activation and new-task emails, dashboard, availability toggle, and accept/reject/complete tasks.
- **Admin:** Django Admin and custom dashboard to approve workers, manage services and bookings, and manually assign professionals.
- **Hybrid assignment:** Bookings auto-assign to an approved, available worker matching the service and city, choosing the worker with the fewest open tasks. On rejection, the next matching worker is tried; if none match, the booking stays pending for admin assignment.
- Responsive interface with mobile bottom navigation.
- Starter services include home cleaning, plumbing, AC repair, door repair, TV repair, carpentry, painting, appliance repair, and washing machine repair.
- Role-based access, CSRF-protected actions, password validation, and upload validation.

## Tech Stack

- **Backend:** Python, Django 5.2
- **Frontend:** Django templates, HTML, CSS, JavaScript
- **Database:** Supabase Postgres (SQLite for local development)
- **Email:** Gmail SMTP
- **Server:** Gunicorn, WhiteNoise
- **Deployment:** Render (configuration prepared)

## Local Setup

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

Open <http://127.0.0.1:8000/> for the app and <http://127.0.0.1:8000/admin/> for the admin panel.

Without environment variables, Fixora uses SQLite locally and prints emails, including OTP codes, to the terminal.

## Environment Variables

Set these in your terminal or hosting provider. Never commit real credentials.

```bash
DEBUG=True
SECRET_KEY=replace-with-a-long-random-secret-key
ALLOWED_HOSTS=127.0.0.1,localhost
DATABASE_URL=postgresql://<user>:<password>@<pooler-host>:6543/postgres
EMAIL_HOST_USER=your-email@gmail.com
EMAIL_HOST_PASSWORD=your-gmail-app-password
DEFAULT_FROM_EMAIL=your-email@gmail.com
```

For production, also set `DEBUG=False`, `CSRF_TRUSTED_ORIGINS`, and `TRUST_PROXY_HEADERS=True` behind a trusted HTTPS proxy. See `.env.example` for all options.

## Tests

```bash
python manage.py test HomeServices_app
```

The test suite covers OTP registration, booking, hybrid assignment, worker approval, and access control.

## Deployment

Render deployment is prepared through `render.yaml` and `build.sh`, but the app is not live yet. To deploy, create a Render Blueprint from this repository and add the database and email environment variables in Render.

## Author

**Ameena Kharbe** — [github.com/ameenakharbe30-del](https://github.com/ameenakharbe30-del)
