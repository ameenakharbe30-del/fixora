#!/usr/bin/env bash
# Render build step: install dependencies and collect static files.
# Database migrations run in the start command (render.yaml / Procfile),
# not here, so a build never changes the live database.
set -o errexit

pip install -r requirements.txt
python manage.py collectstatic --noinput
