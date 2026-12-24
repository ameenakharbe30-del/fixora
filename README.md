# Fixora: Home Services Booking Web App

A full-stack home-services web app for booking cleaning, plumbing, AC repair, carpentry, painting, and other household services. Finding reliable help for household work often means making several
calls and asking around. Fixora brings these services together on one
platform, so users can explore what they need and book it online.

**Live demo:** [fixora-e0aj.onrender.com](https://fixora-e0aj.onrender.com/)

## Screenshots

## Homepage
![Homepage](home.png.png)

## Services
![Services](services.png.png)

## My Bookings
![My bookings](bookings.png.png)

## Worker Dashboard
![Worker dashboard](worker-dashboard.png.png)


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
- **Email:** Gmail SMTP
- **Deployment:** Render, Gunicorn, WhiteNoise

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
