"""The content panel: staff see the site's types grouped by what they are for."""

import re
from http import HTTPStatus

import pytest
from django.contrib.auth import get_user_model

from lapidarium.links.db.django.models import Entry, EntryType
from lapidarium.specs import DESK_RECENT

pytestmark = [pytest.mark.django_db, pytest.mark.usefixtures("media_root")]


def test_the_panel_is_for_staff(site):
    response = site.get("/panel/structure/")

    assert response.status_code == HTTPStatus.FOUND
    assert response["Location"].startswith("/admin/login/")


def test_the_panel_drops_the_menu_and_the_footer_of_the_site(site):
    site.force_login(
        get_user_model().objects.create_user("helper", password="pw", is_staff=True)
    )

    response = site.get("/panel/structure/")

    assert "site-footer" not in response.text
    assert 'aria-label="Main menu"' not in response.text
    assert '<a href="/">View the site</a>' in response.text


def test_the_desk_is_for_staff(site):
    response = site.get("/panel/")

    assert response.status_code == HTTPStatus.FOUND
    assert response["Location"].startswith("/admin/login/")


def test_the_desk_offers_every_type_and_lists_drafts_and_what_is_coming(site):
    Entry.objects.filter(slug="bal-w-zamku").update(status="draft")
    site.force_login(
        get_user_model().objects.create_user("helper", password="pw", is_staff=True)
    )

    response = site.get("/panel/")

    assert response.status_code == HTTPStatus.OK
    desk = response.context["desk"]
    assert [row.entry.slug for row in desk.drafts] == ["bal-w-zamku"]
    assert desk.total == Entry.objects.count()
    assert len(desk.published) == DESK_RECENT
    assert all(row.entry.status == "published" for row in desk.published)
    assert [card.entry_type.key for card in response.context["upcoming"]] == [
        "event"
    ] * len(response.context["upcoming"])
    assert 'href="/panel/types/song/add/">Piosenka</a>' in response.text
    assert (
        'href="/panel/entries/session/bal-w-zamku/">Bal w zamku Ravenloft</a>'
    ) in response.text
    assert 'aria-current="page">Desk</a>' in response.text
    assert "helper" in response.text


def test_the_desk_of_an_empty_site_points_to_structure(browser):
    browser.force_login(get_user_model().objects.create_superuser("c", password="pw"))

    response = browser.get("/panel/")

    assert response.status_code == HTTPStatus.OK
    assert response.context["desk"].total == 0
    assert '<a href="/panel/structure/">Add a type in Structure</a>' in response.text
    assert "No drafts." in response.text
    assert "Nothing is published yet." in response.text
    assert "No event is planned." in response.text


def test_the_entries_are_for_staff(site):
    response = site.get("/panel/entries/")

    assert response.status_code == HTTPStatus.FOUND
    assert response["Location"].startswith("/admin/login/")


def test_the_entries_list_every_entry_with_its_container(site):
    Entry.objects.filter(slug="bal-w-zamku").update(status="draft")
    site.force_login(
        get_user_model().objects.create_user("helper", password="pw", is_staff=True)
    )

    response = site.get("/panel/entries/")

    assert response.status_code == HTTPStatus.OK
    entries = response.context["entries"]
    total = Entry.objects.count()
    assert (entries.total, entries.drafts, entries.published) == (total, 1, total - 1)
    assert (entries.page, entries.pages, len(entries.rows)) == (1, 1, total)
    assert (entries.entry_type, entries.status, entries.query) == (None, None, "")
    assert {count.entry_type.key: count.entries for count in entries.types}[
        "session"
    ] == 2
    row = next(row for row in entries.rows if row.entry.slug == "bal-w-zamku")
    assert [container.type_key for container in row.containers] == ["project"]
    assert (
        'href="/panel/entries/session/bal-w-zamku/">Bal w zamku Ravenloft</a>'
    ) in response.text
    assert "1 draft is not on the site yet." in response.text
    assert 'aria-current="page">All entries</a>' in response.text


def test_the_entries_filter_by_type_status_and_title(site):
    Entry.objects.filter(slug="bal-w-zamku").update(status="draft")
    site.force_login(
        get_user_model().objects.create_user("helper", password="pw", is_staff=True)
    )

    response = site.get("/panel/entries/?type=session&status=draft&q=BAL")

    entries = response.context["entries"]
    assert [row.entry.slug for row in entries.rows] == ["bal-w-zamku"]
    assert (entries.entry_type.key, entries.status, entries.query) == (
        "session",
        "draft",
        "BAL",
    )
    assert (entries.total, entries.drafts, entries.published) == (1, 1, 0)
    assert '<input type="hidden" name="type" value="session">' in response.text
    assert '<input type="hidden" name="status" value="draft">' in response.text


def test_the_entries_say_when_nothing_matches(site):
    site.force_login(
        get_user_model().objects.create_user("helper", password="pw", is_staff=True)
    )

    response = site.get("/panel/entries/?q=nothing-is-called-this")

    assert response.status_code == HTTPStatus.OK
    assert response.context["entries"].rows == ()
    assert "No entry matches." in response.text


@pytest.mark.parametrize(
    "query",
    (
        "type=ghost",
        "status=lost",
        "page=two",
        "page=9",
        "page=0",
        "page=%C2%B2",
        pytest.param(f"page={'9' * 5000}", id="page=5000-digits"),
    ),
)
def test_the_entries_have_no_page_for_what_they_cannot_read(site, query):
    site.force_login(
        get_user_model().objects.create_user("helper", password="pw", is_staff=True)
    )

    response = site.get(f"/panel/entries/?{query}")

    assert response.status_code == HTTPStatus.NOT_FOUND


def test_the_panel_groups_the_demo_types_by_purpose(site):
    site.force_login(
        get_user_model().objects.create_superuser("curator", password="pw")
    )

    response = site.get("/panel/structure/")

    assert response.status_code == HTTPStatus.OK
    assert {
        mechanic.name: [
            (
                use.entry_type.key,
                use.entries,
                [t.key for t in use.containers],
                [t.key for t in use.contents],
            )
            for use in mechanic.types
        ]
        for mechanic in response.context["mechanics"]
    } == {
        "Pieces of work": [
            ("session", 2, ["project"], []),
            ("song", 1, [], []),
            ("game", 1, [], []),
            ("meme", 1, [], []),
            ("article", 1, ["wiki_section"], []),
        ],
        "Events": [("event", 3, [], [])],
        "Projects": [("project", 2, ["initiative"], ["session"])],
        "Activities": [("initiative", 1, [], ["project"])],
        "Sections": [("wiki_section", 1, [], ["article"])],
    }
    assert 'href="/panel/entries/?type=session">2 entries</a>' in response.text
    assert 'href="/sesje/">/sesje/</a>' in response.text
    assert 'aria-current="page">Structure</a>' in response.text
    assert "Paid work for an employer" in response.text


def test_the_admin_link_of_a_type_lists_that_type_only(admin):
    for key in ("song", "songbook"):
        EntryType.objects.create(key=key, label=key, route=key)

    response = admin.get("/admin/lapidarium_db/entrytype/?key=song")

    assert response.status_code == HTTPStatus.OK
    assert [t.key for t in response.context["cl"].result_list] == ["song"]


def test_the_entries_link_of_a_type_lists_that_type_only(admin):
    for key in ("song", "songbook"):
        entry_type = EntryType.objects.create(key=key, label=key, route=key)
        Entry.objects.create(type=entry_type, slug=key, title=key)

    response = admin.get("/admin/lapidarium_db/entry/?type=song")

    assert response.status_code == HTTPStatus.OK
    assert [e.slug for e in response.context["cl"].result_list] == ["song"]


def test_the_entries_link_of_a_type_keeps_the_other_filters(admin):
    song = EntryType.objects.create(key="song", label="song", route="song")
    for status in ("draft", "published"):
        Entry.objects.create(type=song, slug=status, title=status, status=status)

    response = admin.get("/admin/lapidarium_db/entry/?type=song&status__exact=draft")

    assert response.status_code == HTTPStatus.OK
    assert [e.slug for e in response.context["cl"].result_list] == ["draft"]


def test_the_entries_link_of_a_type_the_site_lacks_lists_nothing(admin):
    song = EntryType.objects.create(key="song", label="song", route="song")
    Entry.objects.create(type=song, slug="song", title="song")

    response = admin.get("/admin/lapidarium_db/entry/?type=ghost")

    assert response.status_code == HTTPStatus.OK
    assert not response.context["cl"].result_list


def test_the_add_link_of_a_type_opens_the_entry_form_of_that_type(admin):
    for key in ("song", "songbook"):
        EntryType.objects.create(key=key, label=key, route=key)

    response = admin.get("/admin/lapidarium_db/entry/add/?type=song")

    assert response.status_code == HTTPStatus.OK
    assert response.context["adminform"].form.entry_type.key == "song"


def test_the_panel_of_an_empty_site_names_every_purpose(browser):
    browser.force_login(get_user_model().objects.create_superuser("c", password="pw"))

    response = browser.get("/panel/structure/")

    assert response.status_code == HTTPStatus.OK
    assert [(m.name, m.types) for m in response.context["mechanics"]] == [
        ("Pieces of work", ()),
        ("Events", ()),
        ("Projects", ()),
        ("Activities", ()),
        ("Sections", ()),
    ]
    assert response.text.count("No types yet.") == 5


def test_the_panel_says_nothing_of_a_created_type_it_does_not_have(browser):
    browser.force_login(get_user_model().objects.create_superuser("c", password="pw"))

    response = browser.get("/panel/structure/?created=ghost")

    assert response.context["created"] is None
    assert "The type is created." not in response.text


def test_the_panel_names_purposes_in_polish(browser):
    browser.force_login(get_user_model().objects.create_superuser("c", password="pw"))

    response = browser.get("/panel/structure/", HTTP_ACCEPT_LANGUAGE="pl")

    assert '<h2 class="mechanic__name" id="mechanic-thing">Prace</h2>' in response.text
    assert (
        '<a class="btn" href="/panel/new/volunteering/">Nowy: Wolontariat</a>'
        in response.text
    )
    assert "Nieodpłatna praca" in response.text
    assert "Nie ma jeszcze rodzajów." in response.text


_VOLUNTEERING = {
    "label": "Volunteering",
    "label_plural": "Volunteering",
    "route": "volunteering",
    "colour": "#6b3fa0",
    "field_organisation": "Organisation",
    "field_position": "",
    "key": "",
    "allowed_parts": ["text", "image"],
    "in_menu": "on",
    "has_detail_page": "on",
}


# How the menu marks Structure on each page: the page itself, or a page in it.
_STRUCTURE_MARK = {
    "/panel/structure/": "page",
    "/panel/new/volunteering/": "true",
    "/panel/types/session/": "true",
    "/panel/types/session/fields/system/": "true",
    "/panel/site/": None,
}


@pytest.mark.parametrize("path", _STRUCTURE_MARK)
def test_the_menu_marks_structure_on_the_type_pages(site, path):
    site.force_login(get_user_model().objects.create_superuser("c", password="pw"))

    response = site.get(path)

    item = re.search(
        r'href="/panel/structure/"\s*(?:aria-current="(\w+)")?>Structure</a>',
        response.text,
    )
    assert item
    assert item.group(1) == _STRUCTURE_MARK[path]


def test_the_new_type_form_is_for_staff(browser):
    response = browser.get("/panel/new/volunteering/")

    assert response.status_code == HTTPStatus.FOUND
    assert response["Location"].startswith("/admin/login/")


def test_any_staff_member_creates_a_type(browser):
    browser.force_login(
        get_user_model().objects.create_user("helper", password="pw", is_staff=True)
    )

    response = browser.post(
        "/panel/new/volunteering/", {**_VOLUNTEERING, "create": "1"}
    )

    assert response.status_code == HTTPStatus.FOUND
    assert EntryType.objects.filter(key="volunteering").exists()


def test_the_new_type_form_opens_on_what_the_purpose_suggests(browser):
    browser.force_login(get_user_model().objects.create_superuser("c", password="pw"))

    response = browser.get("/panel/new/volunteering/")

    assert response.status_code == HTTPStatus.OK
    assert response.context["purpose"].key == "volunteering"
    assert response.context["preview"] is None
    form = response.context["form"]
    assert {name: form[name].value() for name in form.fields} == {
        "label": "Volunteering",
        "label_plural": "Volunteering",
        "route": "volunteering",
        "colour": "#000000",
        "key": None,
        "allowed_parts": ["text", "video", "audio", "image", "file", "link"],
        "required_parts": None,
        "in_menu": True,
        "has_detail_page": True,
        "door_enabled": False,
        "field_organisation": "Organisation",
        "field_position": "Position",
    }
    assert [field.name for field in form.field_labels] == [
        "field_organisation",
        "field_position",
    ]


def test_an_unknown_purpose_has_no_form(browser):
    browser.force_login(get_user_model().objects.create_superuser("c", password="pw"))

    response = browser.get("/panel/new/hobby/")

    assert response.status_code == HTTPStatus.NOT_FOUND


def test_preview_shows_the_type_without_saving_it(browser):
    browser.force_login(get_user_model().objects.create_superuser("c", password="pw"))

    response = browser.post(
        "/panel/new/volunteering/", {**_VOLUNTEERING, "preview": "1"}
    )

    assert response.status_code == HTTPStatus.OK
    preview = response.context["preview"]
    assert (preview.key, preview.role, preview.route) == (
        "volunteering",
        "container_timespan",
        "volunteering",
    )
    assert [f.label for f in preview.fields] == ["Organisation"]
    assert "A list of Volunteering at /volunteering/" in response.text
    assert response.context["form"].errors == {}
    assert not EntryType.objects.exists()


def test_create_saves_the_type_and_returns_to_the_panel(browser):
    browser.force_login(get_user_model().objects.create_superuser("c", password="pw"))

    response = browser.post(
        "/panel/new/volunteering/", {**_VOLUNTEERING, "create": "1"}
    )

    assert response.status_code == HTTPStatus.FOUND
    assert response["Location"] == "/panel/structure/?created=volunteering"
    created = EntryType.objects.get()
    assert (
        created.key,
        created.label,
        created.route,
        created.role,
        created.colour,
        created.allowed_parts,
        created.required_parts,
        created.in_menu,
        created.has_detail_page,
        created.door_enabled,
    ) == (
        "volunteering",
        "Volunteering",
        "volunteering",
        "container_timespan",
        "#6b3fa0",
        ["text", "image"],
        [],
        True,
        True,
        False,
    )
    assert list(created.fields.values_list("key", "label", "kind")) == [
        ("organisation", "Organisation", "text")
    ]
    panel = browser.get(response["Location"])
    assert panel.context["created"] == "volunteering"
    assert "The type is created." in panel.text
    assert (
        '<a href="/panel/types/volunteering/add/">Add its first entry</a>'
    ) in panel.text
    assert [
        [use.entry_type.key for use in mechanic.types]
        for mechanic in panel.context["mechanics"]
        if mechanic.name == "Activities"
    ] == [["volunteering"]]


def test_create_refuses_what_the_rules_forbid_and_keeps_the_form(site):
    site.force_login(get_user_model().objects.create_superuser("c", password="pw"))

    response = site.post(
        "/panel/new/volunteering/",
        {**_VOLUNTEERING, "key": "song", "route": "about", "create": "1"},
    )

    assert response.status_code == HTTPStatus.OK
    assert response.context["preview"] is None
    assert response.context["form"].errors == {
        "__all__": [
            "/about/ belongs to the about page.",
            "A type with the key 'song' already exists.",
        ]
    }
    # The key that needs fixing sits in Advanced.
    assert "<details open>" in response.text
    assert not EntryType.objects.filter(route="about").exists()


def test_create_says_in_polish_what_the_rules_forbid(site):
    site.force_login(get_user_model().objects.create_superuser("c", password="pw"))

    response = site.post(
        "/panel/new/volunteering/",
        {**_VOLUNTEERING, "key": "song", "route": "about", "create": "1"},
        HTTP_ACCEPT_LANGUAGE="pl",
    )

    assert response.context["form"].errors == {
        "__all__": [
            "Ścieżka /about/ jest zajęta: strona „O mnie”.",
            "Rodzaj o kluczu 'song' już istnieje.",
        ]
    }


def test_create_says_in_polish_that_a_name_makes_no_key(browser):
    browser.force_login(get_user_model().objects.create_superuser("c", password="pw"))

    response = browser.post(
        "/panel/new/volunteering/",
        {**_VOLUNTEERING, "label": "作品", "create": "1"},
        HTTP_ACCEPT_LANGUAGE="pl",
    )

    assert response.context["form"].errors == {
        "__all__": [
            (
                "Z nazwy '作品' nie da się utworzyć klucza;"
                " ustaw go w sekcji „Zaawansowane”."
            )
        ]
    }


def test_create_asks_again_for_what_the_form_cannot_read(browser):
    browser.force_login(get_user_model().objects.create_superuser("c", password="pw"))

    response = browser.post(
        "/panel/new/volunteering/",
        {**_VOLUNTEERING, "route": "two words", "colour": "purple", "create": "1"},
    )

    assert response.status_code == HTTPStatus.OK
    assert set(response.context["form"].errors) == {"route", "colour"}
    assert not EntryType.objects.exists()
