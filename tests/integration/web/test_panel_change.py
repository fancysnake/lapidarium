"""The panel's type change form: settings, preview, consent, field removal."""

from http import HTTPStatus

import pytest
from django.contrib.auth import get_user_model

from lapidarium import inits
from lapidarium.links.db.django.models import Entry, EntryType

pytestmark = [pytest.mark.django_db, pytest.mark.usefixtures("media_root")]


_SESSION = {
    "label": "Sesja",
    "label_plural": "Sesje",
    "route": "sesje",
    "colour": "#6b3fa0",
    "field_system": "System",
    "field_format": "Format",
    "field_players": "Gracze",
    "kind_system": "text",
    "kind_format": "choice",
    "kind_players": "text",
    "new_field_label": "",
    "new_field_kind": "text",
    "allowed_parts": ["text", "video", "image", "audio"],
    "required_parts": ["text"],
    "in_menu": "on",
    "has_detail_page": "on",
    "door_enabled": "on",
}


def test_the_change_form_is_for_staff(site):
    response = site.get("/panel/types/session/")

    assert response.status_code == HTTPStatus.FOUND
    assert response["Location"].startswith("/admin/login/")


def test_any_staff_member_changes_a_type(site):
    site.force_login(
        get_user_model().objects.create_user("helper", password="pw", is_staff=True)
    )

    response = site.post(
        "/panel/types/session/", {**_SESSION, "label": "Gra", "save": "1"}
    )

    assert response.status_code == HTTPStatus.FOUND
    assert EntryType.objects.get(key="session").label == "Gra"


def test_an_unknown_type_has_no_change_form(site):
    site.force_login(get_user_model().objects.create_superuser("c", password="pw"))

    response = site.get("/panel/types/saga/")

    assert response.status_code == HTTPStatus.NOT_FOUND


def test_the_change_form_opens_on_the_settings_of_the_type(site):
    site.force_login(get_user_model().objects.create_superuser("c", password="pw"))

    response = site.get("/panel/types/session/")

    assert response.status_code == HTTPStatus.OK
    assert response.context["entry_type"].key == "session"
    assert response.context["change"] is None
    assert response.context["dark_colour"] is None
    assert "The theme has no dark scheme." in response.text
    form = response.context["form"]
    assert {name: form[name].value() for name in form.fields} == {
        "label": "Sesja",
        "label_plural": "Sesje",
        "route": "sesje",
        "colour": "#6b3fa0",
        "allowed_parts": ["text", "video", "image", "audio"],
        "required_parts": ["text"],
        "in_menu": True,
        "has_detail_page": True,
        "door_enabled": True,
        "new_field_label": None,
        "new_field_kind": "text",
        "field_system": "System",
        "field_format": "Format",
        "field_players": "Gracze",
        "kind_system": "text",
        "remove_system": None,
        "kind_format": "choice",
        "remove_format": None,
        "kind_players": "text",
        "remove_players": None,
    }
    assert [field.name for field in form.field_labels] == [
        "field_system",
        "field_format",
        "field_players",
    ]
    assert "I agree to these effects" not in response.text


def test_the_change_form_shows_the_dark_colour_of_the_saved_colour(
    *, site, settings, monkeypatch, layered_theme
):
    settings.THEME_STATIC_DIRS = (
        ("themes/base", settings.ENGINE_THEMES / "base"),
        ("themes/dusk", layered_theme),
    )
    monkeypatch.setattr(inits, "PROCESS", inits.Process())
    site.force_login(get_user_model().objects.create_superuser("c", password="pw"))

    response = site.post(
        "/panel/types/session/", {**_SESSION, "colour": "#0b6b33", "preview": "1"}
    )

    assert response.status_code == HTTPStatus.OK
    assert response.context["dark_colour"] == "#997bbd"
    assert 'style="--swatch: #997bbd"' in response.text
    assert "The theme has no dark scheme." not in response.text


def test_the_panel_links_each_type_to_its_change_form(site):
    site.force_login(get_user_model().objects.create_superuser("c", password="pw"))

    response = site.get("/panel/structure/")

    assert 'href="/panel/types/session/"' in response.text
    assert response.context["changed"] is False


def test_a_change_that_affects_no_entry_is_saved_at_once(site):
    site.force_login(get_user_model().objects.create_superuser("c", password="pw"))

    response = site.post(
        "/panel/types/session/",
        {
            **_SESSION,
            "label": "Gra",
            "field_players": "Players",
            "new_field_label": "Length in hours",
            "new_field_kind": "number",
            "save": "1",
        },
    )

    assert response.status_code == HTTPStatus.FOUND
    assert response["Location"] == "/panel/structure/?changed=1"
    changed = EntryType.objects.get(key="session")
    assert (changed.label, changed.route, changed.list_filters) == (
        "Gra",
        "sesje",
        ["year", "tag", "system", "format"],
    )
    assert list(changed.fields.values_list("key", "label", "kind")) == [
        ("system", "System", "text"),
        ("format", "Format", "choice"),
        ("players", "Players", "text"),
        ("length_in_hours", "Length in hours", "number"),
    ]
    panel = site.get(response["Location"])
    assert panel.context["changed"] is True
    assert "The type is changed." in panel.text


def test_preview_lists_what_a_change_does_to_entries_without_saving(site):
    site.force_login(get_user_model().objects.create_superuser("c", password="pw"))

    response = site.post(
        "/panel/types/session/",
        {
            **_SESSION,
            "route": "sessions",
            "allowed_parts": ["text", "image", "audio"],
            "required_parts": ["text", "image"],
            "preview": "1",
        },
    )

    assert response.status_code == HTTPStatus.OK
    change = response.context["change"]
    assert [(e.kind, e.entries, e.part) for e in change.effects] == [
        ("moved", 2, None),
        ("part_refused", 1, "video"),
        ("part_missing", 2, "image"),
    ]
    assert response.context["form"].errors == {}
    assert "2 entries move to a new address" in response.text
    assert (
        "1 entry holds a video part and cannot be saved until the part is removed"
        in response.text
    )
    assert (
        "2 entries have no image part and cannot be saved until they get one"
        in response.text
    )
    assert f'name="agree" value="{change.consent}"' in response.text
    assert EntryType.objects.get(key="session").route == "sesje"


def test_save_waits_for_consent_to_the_effects_shown(site):
    site.force_login(get_user_model().objects.create_superuser("c", password="pw"))
    moved = {**_SESSION, "route": "sessions", "save": "1"}

    asked = site.post("/panel/types/session/", moved)

    assert asked.status_code == HTTPStatus.OK
    assert asked.context["change"].consent == "moved::2"
    assert "2 entries move to a new address" in asked.text
    assert EntryType.objects.get(key="session").route == "sesje"

    stale = site.post("/panel/types/session/", {**moved, "agree": "moved::1"})

    assert stale.status_code == HTTPStatus.OK
    assert EntryType.objects.get(key="session").route == "sesje"

    agreed = site.post("/panel/types/session/", {**moved, "agree": "moved::2"})

    assert agreed.status_code == HTTPStatus.FOUND
    assert agreed["Location"] == "/panel/structure/?changed=1"
    assert EntryType.objects.get(key="session").route == "sessions"


def test_pages_lost_are_counted(site):
    site.force_login(get_user_model().objects.create_superuser("c", password="pw"))
    data = {k: v for k, v in _SESSION.items() if k != "has_detail_page"}

    lost = site.post("/panel/types/session/", {**data, "preview": "1"})

    assert [(e.kind, e.entries) for e in lost.context["change"].effects] == [
        ("page_lost", 2)
    ]
    assert "2 entries lose their own pages" in lost.text


def test_pages_gained_are_counted(site):
    site.force_login(get_user_model().objects.create_superuser("c", password="pw"))
    EntryType.objects.filter(key="session").update(has_detail_page=False)

    gained = site.post("/panel/types/session/", {**_SESSION, "preview": "1"})

    assert [(e.kind, e.entries) for e in gained.context["change"].effects] == [
        ("page_gained", 2)
    ]
    assert "2 entries get their own pages" in gained.text


def test_preview_says_when_a_type_leaves_the_menu(site):
    site.force_login(get_user_model().objects.create_superuser("c", password="pw"))
    data = {k: v for k, v in _SESSION.items() if k != "in_menu"}

    response = site.post("/panel/types/session/", {**data, "preview": "1"})

    assert response.context["change"].effects == ()
    assert "outside the menu" in response.text


def test_change_refuses_what_the_rules_forbid_and_keeps_the_form(site):
    site.force_login(get_user_model().objects.create_superuser("c", password="pw"))

    response = site.post(
        "/panel/types/session/",
        {**_SESSION, "route": "about", "new_field_label": "System", "save": "1"},
    )

    assert response.status_code == HTTPStatus.OK
    assert response.context["change"] is None
    assert response.context["form"].errors == {
        "__all__": [
            "/about/ belongs to the about page.",
            "A field with the key 'system' already exists.",
        ]
    }
    assert EntryType.objects.get(key="session").route == "sesje"


def test_change_says_in_polish_what_the_rules_forbid(site):
    site.force_login(get_user_model().objects.create_superuser("c", password="pw"))

    response = site.post(
        "/panel/types/session/",
        {**_SESSION, "route": "about", "new_field_label": "System", "save": "1"},
        HTTP_ACCEPT_LANGUAGE="pl",
    )

    assert response.context["form"].errors == {
        "__all__": [
            "Ścieżka /about/ jest zajęta: strona „O mnie”.",
            "Pole o kluczu 'system' już istnieje.",
        ]
    }


def test_preview_refuses_what_the_rules_forbid_and_shows_no_change(site):
    site.force_login(get_user_model().objects.create_superuser("c", password="pw"))

    response = site.post(
        "/panel/types/session/", {**_SESSION, "route": "about", "preview": "1"}
    )

    assert response.status_code == HTTPStatus.OK
    assert response.context["change"] is None
    assert response.context["form"].errors == {
        "__all__": ["/about/ belongs to the about page."]
    }
    assert EntryType.objects.get(key="session").route == "sesje"


def test_change_asks_again_for_what_the_form_cannot_read(site):
    site.force_login(get_user_model().objects.create_superuser("c", password="pw"))

    response = site.post(
        "/panel/types/session/",
        {**_SESSION, "field_system": "", "new_field_kind": "relation", "save": "1"},
    )

    assert response.status_code == HTTPStatus.OK
    assert set(response.context["form"].errors) == {"field_system", "new_field_kind"}
    assert EntryType.objects.get(key="session").label == "Sesja"


def test_the_change_form_offers_a_choice_field_its_own_kind_and_the_plain_ones(site):
    site.force_login(get_user_model().objects.create_superuser("c", password="pw"))

    response = site.get("/panel/types/session/")
    form = response.context["form"]
    rows = form.field_rows

    assert [[bound.name for bound in row[1:]] for row in rows] == [
        ["field_system", "kind_system", "remove_system"],
        ["field_format", "kind_format", "remove_format"],
        ["field_players", "kind_players", "remove_players"],
    ]
    plain = ["text", "long_text", "url", "date", "number", "bool"]
    assert [kind for kind, _ in form.fields["kind_system"].choices] == plain
    assert [kind for kind, _ in form.fields["kind_format"].choices] == [
        "choice",
        *plain,
    ]


def test_the_change_form_lists_a_field_labelled_values(site):
    site.force_login(get_user_model().objects.create_superuser("c", password="pw"))
    EntryType.objects.get(key="session").fields.filter(key="players").update(
        key="values", label="Values"
    )

    response = site.get("/panel/types/session/")

    assert response.status_code == HTTPStatus.OK
    assert 'name="field_values"' in response.text
    assert 'name="remove_values"' in response.text


def test_a_field_entries_hold_values_for_is_not_removed_or_given_a_new_kind(site):
    site.force_login(get_user_model().objects.create_superuser("c", password="pw"))

    for action in ("save", "preview"):
        response = site.post(
            "/panel/types/session/",
            {
                **_SESSION,
                "label": "Gra",
                "remove_system": "on",
                "kind_players": "long_text",
                action: "1",
            },
        )

        assert response.status_code == HTTPStatus.OK
        assert response.context["change"] is None
        assert response.context["form"].errors == {}
        assert [
            (use.field.key, [entry.slug for entry in use.entries])
            for use in response.context["in_use"]
        ] == [
            ("system", ["bal-w-zamku", "ucieczka-przed-kosmicznym-losiem"]),
            ("players", ["bal-w-zamku", "ucieczka-przed-kosmicznym-losiem"]),
        ]
        assert "2 entries hold a value for the field “System”." in response.text
        assert 'href="/panel/types/session/fields/system/"' in response.text
    unchanged = EntryType.objects.get(key="session")
    assert unchanged.label == "Sesja"
    assert list(unchanged.fields.values_list("key", "kind")) == [
        ("system", "text"),
        ("format", "choice"),
        ("players", "text"),
    ]


def test_a_field_no_entry_holds_a_value_for_is_removed_or_given_a_new_kind(site):
    site.force_login(get_user_model().objects.create_superuser("c", password="pw"))
    for entry in Entry.objects.filter(type__key="session"):
        entry.metadata = {"players": entry.metadata["players"], "system": ""}
        entry.save()

    response = site.post(
        "/panel/types/session/",
        {**_SESSION, "remove_system": "on", "kind_format": "text", "save": "1"},
    )

    assert response.status_code == HTTPStatus.FOUND
    changed = EntryType.objects.get(key="session")
    assert changed.list_filters == ["year", "tag", "format"]
    assert list(changed.fields.values_list("key", "kind", "choices")) == [
        ("format", "text", []),
        ("players", "text", []),
    ]


def test_a_relation_field_entries_link_through_is_not_removed(site):
    site.force_login(get_user_model().objects.create_superuser("c", password="pw"))
    form = site.get("/panel/types/song/").context["form"]
    shown = {name: form[name].value() for name in form.fields}

    response = site.post(
        "/panel/types/song/",
        {
            **{name: value for name, value in shown.items() if value},
            "remove_inspired_by": "on",
            "save": "1",
        },
    )

    assert response.status_code == HTTPStatus.OK
    assert [
        (use.field.key, [entry.slug for entry in use.entries])
        for use in response.context["in_use"]
    ] == [("inspired_by", ["ballada-o-losiu"])]
    assert "1 entry links through the field “Zainspirowana przez”." in response.text
    assert EntryType.objects.get(key="song").fields.filter(key="inspired_by").exists()
    page = site.get("/panel/types/song/fields/inspired_by/")
    assert "Remove these links in each entry first." in page.text


def test_the_entries_of_a_field_are_for_staff(site):
    response = site.get("/panel/types/session/fields/system/")

    assert response.status_code == HTTPStatus.FOUND
    assert response["Location"].startswith("/admin/login/")


def test_any_staff_member_sees_the_entries_of_a_field(site):
    site.force_login(
        get_user_model().objects.create_user("helper", password="pw", is_staff=True)
    )

    response = site.get("/panel/types/session/fields/system/")

    assert response.status_code == HTTPStatus.OK


def test_the_entries_of_a_field_link_to_the_admin(site):
    site.force_login(get_user_model().objects.create_superuser("c", password="pw"))
    Entry.objects.filter(slug="bal-w-zamku").update(status="draft")

    response = site.get("/panel/types/session/fields/system/")

    assert response.status_code == HTTPStatus.OK
    assert response.context["type_key"] == "session"
    use = response.context["use"]
    assert (use.field.key, [(e.slug, e.status) for e in use.entries]) == (
        "system",
        [("bal-w-zamku", "draft"), ("ucieczka-przed-kosmicznym-losiem", "published")],
    )
    assert 'href="/panel/entries/session/bal-w-zamku/"' in response.text
    assert "(draft)" in response.text
    assert 'href="/panel/types/session/"' in response.text


def test_a_field_no_entry_uses_says_so(site):
    site.force_login(get_user_model().objects.create_superuser("c", password="pw"))
    Entry.objects.filter(type__key="session").update(metadata={})

    response = site.get("/panel/types/session/fields/system/")

    assert response.context["use"].entries == ()
    assert "No entry uses this field." in response.text


@pytest.mark.parametrize("path", ("saga/fields/system", "session/fields/mood"))
def test_an_unknown_field_has_no_entries_page(site, path):
    site.force_login(get_user_model().objects.create_superuser("c", password="pw"))

    response = site.get(f"/panel/types/{path}/")

    assert response.status_code == HTTPStatus.NOT_FOUND
