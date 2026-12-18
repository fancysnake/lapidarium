"""Admin for content types: the shared type check, derived colours, the role lock."""

from http import HTTPStatus

import pytest
from django.utils import translation

from lapidarium import inits
from lapidarium.links.db.django.models import EntryType
from tests.factories import admin_errors, admin_inline

TYPES = "/admin/lapidarium_db/entrytype/"

pytestmark = [pytest.mark.django_db, pytest.mark.usefixtures("media_root")]


def _type(**values):
    return {
        "label": "Talk",
        "label_plural": "Talks",
        "key": "talk",
        "route": "talks",
        "order": "0",
        "role": "thing",
        "colour": "#6b3fa0",
        "tint": "",
        "icon": "",
        "allowed_parts": ["text"],
        "door_pick": "latest",
        "door_min_entries": "1",
        **values,
        **admin_inline("fields", values.pop("fields", ())),
    }


def _field(key, kind, **values):
    return {
        "key": key,
        "label": key.title(),
        "kind": kind,
        "choices": "",
        "url_kind": "any",
        "target_type": "",
        "order": "0",
        **values,
    }


def test_type_gets_a_derived_tint_and_its_fields(admin):
    response = admin.post(
        f"{TYPES}add/",
        _type(
            required_parts=["text"],
            fields=[
                _field("event", "text"),
                _field("format", "choice", choices="talk, workshop"),
            ],
        ),
    )

    assert response.status_code == HTTPStatus.FOUND
    talk = EntryType.objects.get(key="talk")
    assert talk.tint == "#ede8f4"
    assert talk.allowed_parts == ["text"]
    assert list(talk.fields.values_list("key", "choices")) == [
        ("event", []),
        ("format", ["talk", "workshop"]),
    ]


def test_type_refuses_low_contrast_and_unallowed_required_parts(admin):
    response = admin.post(
        f"{TYPES}add/",
        _type(
            colour="#999999",
            required_parts=["video"],
            fields=[_field("format", "choice"), _field("inspired_by", "relation")],
        ),
    )

    form_errors, inlines = admin_errors(response)
    assert form_errors == {
        "colour": [
            "Contrast with the page background is 2.85:1, needs 4.5:1.",
            "Contrast with the tint is 2.57:1, needs 4.5:1.",
        ],
        "required_parts": ["Required parts must be allowed."],
    }
    assert inlines["fields"] == (
        [
            {"choices": ["A choice field needs choices."]},
            {"target_type": ["A relation field needs a target type."]},
        ],
        [],
    )


@pytest.mark.parametrize(
    "case",
    (
        (
            {"required_parts": ["video"]},
            {"required_parts": ["Wymagane części muszą być dozwolone."]},
        ),
        (
            {"route": "about"},
            {"route": ["Ścieżka /about/ jest zajęta: strona „O mnie”."]},
        ),
        (
            {"colour": "#999999", "tint": "#999999"},
            {
                "colour": [
                    "Kontrast (tło strony) wynosi 2.85:1, a potrzeba 4.5:1.",
                    "Kontrast (tło) wynosi 1.00:1, a potrzeba 4.5:1.",
                ]
            },
        ),
    ),
)
def test_type_errors_from_the_shared_check_are_translated(admin, case):
    values, errors = case
    response = admin.post(f"{TYPES}add/", _type(**values), HTTP_ACCEPT_LANGUAGE="pl")

    form_errors, _ = admin_errors(response)
    assert form_errors == errors


# Each message of a type error, and each name such a message holds.
_POLISH = {
    "%(name)s %(value)r may hold only letters, digits, - and _.": (
        "%(name)s %(value)r może zawierać tylko litery, cyfry, - i _."
    ),
    "Key": "Klucz",
    "Contrast with the %(label)s is %(ratio).2f:1, needs %(floor)s:1.": (
        "Kontrast (%(label)s) wynosi %(ratio).2f:1, a potrzeba %(floor)s:1."
    ),
    "page background": "tło strony",
    "tint": "tło",
    "surface": "powierzchnia",
    "/%(route)s/ belongs to %(owner)s.": "Ścieżka /%(route)s/ jest zajęta: %(owner)s.",
    "the about page": "strona „O mnie”",
    "the what's new page": "strona „Co nowego”",
    "the search page": "strona wyszukiwania",
    "the newsletter page": "strona newslettera",
    "the contact page": "strona kontaktowa",
    "the health probe": "sonda stanu",
    "the content panel": "panel treści",
    "the admin": "panel administracyjny",
    "uploads": "przesłane pliki",
    "static files": "pliki statyczne",
    "List filter %(key)r is neither year, tag nor one of the fields.": (
        "Filtr listy %(key)r to ani rok, ani tag, ani żadne z pól."
    ),
    "Required parts must be allowed.": "Wymagane części muszą być dozwolone.",
    "A type with the key %(key)r already exists.": (
        "Rodzaj o kluczu %(key)r już istnieje."
    ),
    "/%(route)s/ already lists %(label)s.": (
        "Pod adresem /%(route)s/ jest już lista: %(label)s."
    ),
    "No key can be made from %(label)r; %(remedy)s.": (
        "Z nazwy %(label)r nie da się utworzyć klucza; %(remedy)s."
    ),
    "set one under Advanced": "ustaw go w sekcji „Zaawansowane”",
    "pick another name": "wybierz inną nazwę",
    "A %(kind)s field needs settings only the admin has.": (
        "Pole rodzaju %(kind)s wymaga ustawień, które ma tylko panel administracyjny."
    ),
    "A field with the key %(key)r already exists.": (
        "Pole o kluczu %(key)r już istnieje."
    ),
}


@pytest.mark.parametrize("english", _POLISH)
def test_the_polish_catalog_translates_each_message_of_a_type_error(english):
    with translation.override("pl"):
        assert translation.gettext(english) == _POLISH[english]


@pytest.mark.parametrize(
    "case",
    (
        ("en", "List filter 'format' is neither year, tag nor one of the fields."),
        ("pl", "Filtr listy 'format' to ani rok, ani tag, ani żadne z pól."),
    ),
)
@pytest.mark.usefixtures("demo")
def test_type_refuses_a_list_filter_on_a_field_removed_in_the_same_save(admin, case):
    language, error = case
    session = EntryType.objects.get(key="session")
    rows = [
        {
            **_field(field.key, field.kind, choices=", ".join(field.choices)),
            "label": field.label,
            "id": field.pk,
            "entry_type": session.pk,
            **({"DELETE": "on"} if field.key == "format" else {}),
        }
        for field in session.fields.all()
    ]
    data = _type(
        key="session", route=session.route, list_filters=["year", "format"], fields=rows
    )
    data["fields-INITIAL_FORMS"] = str(len(rows))

    response = admin.post(
        f"{TYPES}{session.pk}/change/", data, HTTP_ACCEPT_LANGUAGE=language
    )

    form_errors, inlines = admin_errors(response)
    assert not form_errors
    assert inlines["fields"] == ([], [error])
    assert session.fields.filter(key="format").exists()


@pytest.mark.usefixtures("demo")
def test_type_change_offers_its_own_fields_as_list_filters(admin):
    session = EntryType.objects.get(key="session")

    response = admin.get(f"{TYPES}{session.pk}/change/")

    form = response.context["adminform"].form
    assert form.fields["list_filters"].choices == [
        ("year", "Year"),
        ("tag", "Tag"),
        ("system", "System"),
        ("format", "Format"),
        ("players", "Gracze"),
    ]
    assert form.initial["list_filters"] == ["year", "tag", "system", "format"]


def _talk():
    return EntryType.objects.create(
        key="talk", label="Talk", label_plural="Talks", route="t", colour="#6b3fa0"
    )


def test_type_change_has_no_dark_colour_without_a_dark_scheme(admin):
    response = admin.get(f"{TYPES}{_talk().pk}/change/")

    field = _readonly(response, "dark_colour")
    assert field.contents() == "—"


def test_type_change_shows_the_derived_dark_colour(
    *, admin, settings, monkeypatch, layered_theme
):
    settings.THEME_STATIC_DIRS = (
        ("themes/base", settings.ENGINE_THEMES / "base"),
        ("themes/dusk", layered_theme),
    )
    monkeypatch.setattr(inits, "PROCESS", inits.Process())

    response = admin.get(f"{TYPES}{_talk().pk}/change/")

    field = _readonly(response, "dark_colour")
    assert "#997bbd" in field.contents()


def _readonly(response, name):
    return next(
        field
        for fieldset in response.context["adminform"]
        for line in fieldset
        for field in line
        if field.is_readonly and field.field["name"] == name
    )


@pytest.mark.usefixtures("demo")
def test_type_with_entries_keeps_its_role(admin):
    event = EntryType.objects.get(key="event")
    url = f"{TYPES}{event.pk}/change/"

    page = admin.get(url)
    response = admin.post(
        url, _type(label="Event", key="event", route=event.route, role="thing")
    )

    assert "role" not in page.context["adminform"].form.fields
    assert "role is fixed once it has entries." in page.content.decode()
    assert response.status_code == HTTPStatus.FOUND
    event.refresh_from_db()
    assert (event.label, event.role) == ("Event", "calendar")


def test_type_without_entries_changes_its_role(admin):
    admin.post(f"{TYPES}add/", _type())
    talk = EntryType.objects.get(key="talk")

    response = admin.post(f"{TYPES}{talk.pk}/change/", _type(role="calendar"))

    assert response.status_code == HTTPStatus.FOUND
    talk.refresh_from_db()
    assert talk.role == "calendar"


@pytest.mark.parametrize(
    "case",
    (
        ("about", "/about/ belongs to the about page."),
        ("admin", "/admin/ belongs to the admin."),
        ("static", "/static/ belongs to static files."),
    ),
)
def test_type_refuses_a_route_already_taken(admin, case):
    route, error = case
    response = admin.post(f"{TYPES}add/", _type(route=route))

    form_errors, _ = admin_errors(response)
    assert form_errors == {"route": [error]}
    assert not EntryType.objects.filter(key="talk").exists()


@pytest.mark.parametrize(
    "case",
    (
        ("en", "/search/ belongs to the search page."),
        ("pl", "Ścieżka /search/ jest zajęta: strona wyszukiwania."),
    ),
)
def test_type_list_flags_types_on_a_taken_route(admin, case):
    language, error = case
    EntryType.objects.create(
        key="find", label="Find", label_plural="Finds", route="search"
    )
    EntryType.objects.create(
        key="talk", label="Talk", label_plural="Talks", route="talks"
    )

    content = admin.get(TYPES, HTTP_ACCEPT_LANGUAGE=language).content.decode()

    assert content.count("<strong>⚠") == 1
    assert f"search <strong>⚠ {error}</strong>" in content


def test_type_refuses_a_malformed_colour(admin):
    response = admin.post(f"{TYPES}add/", _type(colour="red"))

    form_errors, _ = admin_errors(response)
    assert form_errors == {"colour": ["Use #rrggbb."]}
