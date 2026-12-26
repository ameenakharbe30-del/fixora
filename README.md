# Fixora

A full-stack home-services web app for booking cleaning, plumbing, AC repair, carpentry, painting, and other household services.

**Live demo:** [fixora-e0aj.onrender.com](https://fixora-e0aj.onrender.com/)

## Screenshots

| Homepage | Services |
| --- | --- |
| ![Homepage](home.png.png) | ![Services](services.png.png) |
| **My bookings** | **Worker dashboard** |
| ![My bookings](bookings.png.png) | ![Worker dashboard](worker-dashboard.png.png) |

## Features

- Public service catalogue with photos and starting prices
- Customer registration with email OTP verification
- Booking, tracking, cancellation, profile, and feedback
- Worker registration with admin approval and a task dashboard
- Automatic assignment to a matching available worker, with admin fallback
- Email notifications for OTP, worker activation, and new tasks
- Responsive, installable interface for desktop and mobile
- Role-based access, form validation, rate limiting, and upload validation

## Tech Stack

- **Backend:** Python, Django
- **Frontend:** HTML, CSS, JavaScript, Django templates
- **Database:** Supabase Postgres
- **Email:** Brevo transactional email API
- **Deployment:** Render, Gunicorn, WhiteNoise

## Technical Challenges and Solutions

- **OTP emails failing in production:** Render's free tier blocks outbound SMTP ports, so registration hung and returned 502. Switched email delivery to Brevo's HTTPS API with a custom Django email backend.
- **Assigning bookings fairly:** Built hybrid auto-assignment — a booking goes to the least-loaded available worker matching the service and city, the worker can accept or reject, rejection passes it to the next worker, and unmatched bookings stay pending for manual admin assignment.
- **Securing accounts and forms:** OTPs are hashed with expiry, attempt and resend limits; passwords use Django's salted hashing; login, registration, booking and password-reset endpoints are rate limited; uploads are validated by type and size.
- **Keeping the free-tier app responsive:** Added a health-check endpoint with an external keep-alive ping so the Render service does not sleep between visits, and trimmed unused frontend assets to speed up page loads.

## Local Setup

```bash
git clone https://github.com/ameenakharbe30-del/fixora.git
cd fixora
python -m venv venv
pip install -r requirements.txt
python manage.py migrate
python manage.py seed_services
python manage.py createsuperuser
python manage.py runserver
```

Open [127.0.0.1:8000](http://127.0.0.1:8000/). Without environment variables, Fixora uses SQLite locally and prints OTP emails to the terminal.

For production, configure `DATABASE_URL`, `SECRET_KEY`, `ALLOWED_HOSTS`, `CSRF_TRUSTED_ORIGINS`, and the email variables listed in `.env.example`. Never commit real credentials.

## Tests

```bash
python manage.py test HomeServices_app
```

## Author

**Ameena Kharbe** — [GitHub](https://github.com/ameenakharbe30-del)
