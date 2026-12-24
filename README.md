# Home_Service_Django_Project


# Home Services Application

## Overview

# Fixora - Home Service Web App

Fixora is a home service platform where users can book repair and maintenance services like TV and fridge repair. The app has separate interfaces for users, workers, and admins.

## Features

### Users
- Browse and book services  
- View provider profiles  
- Manage appointments  

### Workers
- Manage services and tasks  
- Update booking status  

### Admin
- Manage users and providers  
- Approve services  
- Monitor reports

## Tech Stack
- Frontend: HTML, CSS, JS  
- Backend: Django  
- Database & Auth: Supabase  
- Version Control: GitHub

## Installation
1. Clone repo:
```bash
git clone https://github.com/your-username/fixora.git
cd fixora







### Prerequisites
- [Python](https://www.python.org/) (version 3.6 or higher)
- [Django](https://www.djangoproject.com/) (version 3.2 or higher)
- [PostgreSQL](https://www.postgresql.org/) or any other supported database

### Getting Started

1. **Clone the Repository**
    ```bash
    git clone https://github.com/Mahaning/Home_Service_Django_Project.git
    cd Home_Service_Django_Project
    ```

2. **Create a Virtual Environment**
    ```bash
    python -m venv venv
    ```

3. **Activate the Virtual Environment**
    - On Windows:
      ```bash
      venv\Scripts\activate
      ```
    - On macOS/Linux:
      ```bash
      source venv/bin/activate
      ```

4. **Install Dependencies**
    ```bash
    pip install -r requirements.txt
    ```

5. **Apply Migrations**
    ```bash
    python manage.py migrate
    ```

6. **Create a Superuser (for Admin Access)**
    ```bash
    python manage.py createsuperuser
    ```

7. **Run the Application**
    ```bash
    python manage.py runserver
    ```
   The application will be available at `http://localhost:8000`.


## Configuration: database and OTP email

Fixora reads all secrets from environment variables. Never put real
credentials in `settings.py` or commit them to GitHub. See `.env.example`
for the full list of variable names (placeholders only).

### Local development (SQLite + console email)

With no environment variables set, the app uses local SQLite and prints
emails — including OTP codes — to the `runserver` console, so you can test
registration without real email credentials:

```bash
python -m venv venv
# Windows: venv\Scripts\activate   |   macOS/Linux: source venv/bin/activate
pip install -r requirements.txt
python manage.py migrate
python manage.py runserver
```

### Real OTP email (Gmail)

1. Turn on 2-Step Verification for the Gmail account.
2. Create a Gmail **App Password** (Google Account → Security → App passwords).
   Use that app password, never the normal Gmail password.
3. Set these environment variables where the app runs:

```bash
EMAIL_HOST_USER=your-email@gmail.com
EMAIL_HOST_PASSWORD=your-16-character-app-password
DEFAULT_FROM_EMAIL=your-email@gmail.com
```

OTPs expire after 10 minutes, allow 5 incorrect attempts, and can be resent
from the verification page.

### Supabase Postgres database

1. In Supabase, open Project Settings → Database → Connection string → URI
   and copy the **pooler** connection string.
2. Set it as one environment variable (replace the placeholders with your
   own project values; do not commit the real value):

```bash
DATABASE_URL=postgresql://postgres.<project-ref>:<db-password>@<pooler-host>:6543/postgres?sslmode=require
SECRET_KEY=replace-with-a-long-random-secret-key
DEBUG=False
ALLOWED_HOSTS=your-domain.example
```

3. Create the tables in Supabase, then start the app:

```bash
python manage.py migrate
python manage.py runserver
```

When `DATABASE_URL` is set, Django uses that Postgres database; when it is
not set, Django falls back to local SQLite for development only.
