from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import path

from lapidarium.gates.web.django.about import about
from lapidarium.gates.web.django.contact import contact
from lapidarium.gates.web.django.details import detail
from lapidarium.gates.web.django.feeds import ical_feed, rss
from lapidarium.gates.web.django.health import healthz
from lapidarium.gates.web.django.home import home
from lapidarium.gates.web.django.lists import listing
from lapidarium.gates.web.django.newsletter import newsletter
from lapidarium.gates.web.django.panel import (
    panel,
    panel_change,
    panel_entries,
    panel_entry,
    panel_entry_delete,
    panel_entry_new,
    panel_field,
    panel_media,
    panel_media_alt,
    panel_media_delete,
    panel_media_file,
    panel_media_folder_delete,
    panel_media_folder_new,
    panel_media_move,
    panel_media_unused,
    panel_new,
    panel_site,
    panel_structure,
)
from lapidarium.gates.web.django.search import search
from lapidarium.gates.web.django.theme_preview import theme_preview
from lapidarium.gates.web.django.whats_new import whats_new

# Fixed pages first: every other first segment is a content type's route.
urlpatterns = [
    path(f"{settings.ADMIN_URL}theme-preview/", theme_preview, name="theme_preview"),
    path("panel/", panel, name="panel"),
    path("panel/entries/", panel_entries, name="panel_entries"),
    path("panel/structure/", panel_structure, name="panel_structure"),
    path("panel/media/", panel_media, name="panel_media"),
    path("panel/media/alt/", panel_media_alt, name="panel_media_alt"),
    path("panel/media/delete/", panel_media_delete, name="panel_media_delete"),
    path("panel/media/move/", panel_media_move, name="panel_media_move"),
    path(
        "panel/media/folder/new/", panel_media_folder_new, name="panel_media_folder_new"
    ),
    path(
        "panel/media/folder/delete/",
        panel_media_folder_delete,
        name="panel_media_folder_delete",
    ),
    path("panel/media/unused/", panel_media_unused, name="panel_media_unused"),
    path("panel/media/file/<path:path>", panel_media_file, name="panel_media_file"),
    path("panel/site/", panel_site, name="panel_site"),
    path("panel/new/<slug:purpose>/", panel_new, name="panel_new"),
    path("panel/entries/<slug:type_key>/<slug:slug>/", panel_entry, name="panel_entry"),
    path(
        "panel/entries/<slug:type_key>/<slug:slug>/delete/",
        panel_entry_delete,
        name="panel_entry_delete",
    ),
    path("panel/types/<slug:key>/", panel_change, name="panel_change"),
    path("panel/types/<slug:key>/add/", panel_entry_new, name="panel_entry_new"),
    path(
        "panel/types/<slug:key>/fields/<slug:field>/", panel_field, name="panel_field"
    ),
    path(settings.ADMIN_URL, admin.site.urls),
    path("healthz/", healthz, name="healthz"),
    path("", home, name="home"),
    path("about/", about, name="about"),
    path("new/", whats_new, name="whats_new"),
    path("search/", search, name="search"),
    path("newsletter/", newsletter, name="newsletter"),
    path("contact/", contact, name="contact"),
    path("rss.xml", rss, name="rss"),
    path("calendar.ics", ical_feed, name="ical"),
    path("<slug:route>/", listing, name="listing"),
    path("<slug:route>/<slug:slug>/", detail, name="detail"),
    # Uploads in development; empty when DEBUG is off.
    *static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT),
]
