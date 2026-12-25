"""HomeServices_project URL Configuration

The `urlpatterns` list routes URLs to views. For more information please see:
    https://docs.djangoproject.com/en/3.0/topics/http/urls/
Examples:
Function views
    1. Add an import:  from my_app import views
    2. Add a URL to urlpatterns:  path('', views.home, name='home')
Class-based views
    1. Add an import:  from other_app.views import Home
    2. Add a URL to urlpatterns:  path('', Home.as_view(), name='home')
Including another URLconf
    1. Import the include() function: from django.urls import include, path
    2. Add a URL to urlpatterns:  path('blog/', include('blog.urls'))
"""
from django.conf.urls.static import static
from django.contrib import admin
from django.http import HttpResponse, JsonResponse
from django.urls import path, include

from HomeServices_project import settings


def healthz(request):
    """Lightweight health check for the hosting provider (no DB hit)."""
    return JsonResponse({"status": "ok"})


def pwa_manifest(request):
    return JsonResponse({
        "name": "Fixora - Home Services",
        "short_name": "Fixora",
        "start_url": "/",
        "scope": "/",
        "display": "standalone",
        "background_color": "#ffffff",
        "theme_color": "#0f766e",
        "icons": [
            {"src": "/icon-192.png", "sizes": "192x192",
             "type": "image/png", "purpose": "any"},
            {"src": "/icon-512.png", "sizes": "512x512",
             "type": "image/png", "purpose": "any maskable"},
            {"src": "/static/fixora-icon.svg", "sizes": "any",
             "type": "image/svg+xml", "purpose": "any"},
        ],
    }, content_type="application/manifest+json")


def pwa_icon(request, size):
    """Serve the Fixora app icon as PNG at 192 or 512 px.

    The chosen artwork is embedded as base64 JPEG in icon_data.py and
    resized here, so no binary file needs to live in the repo.
    """
    import base64
    import io

    from PIL import Image

    from HomeServices_project.icon_data import ICON_JPEG_BASE64

    size = 512 if size >= 512 else 192
    image = Image.open(io.BytesIO(base64.b64decode(ICON_JPEG_BASE64)))
    if image.size != (size, size):
        image = image.resize((size, size), Image.LANCZOS)
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    response = HttpResponse(buffer.getvalue(), content_type="image/png")
    response["Cache-Control"] = "public, max-age=86400"
    return response


def service_worker(request):
    js = """
self.addEventListener('install', event => self.skipWaiting());
self.addEventListener('activate', event => event.waitUntil(clients.claim()));
self.addEventListener('fetch', event => {
  if (event.request.method !== 'GET') return;
  event.respondWith(fetch(event.request).catch(() => caches.match(event.request)));
});
"""
    response = HttpResponse(js, content_type="application/javascript")
    response["Service-Worker-Allowed"] = "/"
    return response


urlpatterns = [
    path('healthz/', healthz, name='healthz'),
    path('manifest.webmanifest', pwa_manifest, name='pwa_manifest'),
    path('sw.js', service_worker, name='service_worker'),
    path('icon-<int:size>.png', pwa_icon, name='pwa_icon'),
    path('admin/', admin.site.urls),
    path('', include('HomeServices_app.urls')),
]
# urlpatterns += static(settings.STATIC_URL, document_root=settings.STATIC_URL)

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)