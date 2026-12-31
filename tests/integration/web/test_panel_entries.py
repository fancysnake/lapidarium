"""The content panel adds, changes and deletes entries with its own form."""

import re
from http import HTTPStatus

import pytest
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission

from lapidarium.links.db.django.models import (
    Entry,
    EntryType,
    FieldDefinition,
    Relation,
    SyndicationLink,
)
from lapidarium.mills.editing import EntryEditorService
from lapidarium.pacts.content import NotFoundError
from lapidarium.pacts.editing import EntryChangedError

pytestmark = [pytest.mark.django_db, pytest.mark.usefixtures("media_root")]


@pytest.fixture(name="staff")
def staff_fixture(site):
    """Return a client signed in as staff that may add, change and delete entries."""
    helper = get_user_model().objects.create_user(
        "helper", password="pw", is_staff=True
    )
    helper.user_permissions.set(
        Permission.objects.filter(
            codename__in=("add_entry", "change_entry", "delete_entry")
        )
    )
    site.force_login(helper)
    return site


def _shown(response):
    """Return the inputs each section shows outside "More options" and folds."""
    return {
        section.key: [
            row.field.name
            for block in section.blocks
            if not block.fold
            for row in block.rows
        ]
        for section in response.context["sections"]
    }


def _more(response):
    """Return the inputs under "More options" and whether it is open, by section."""
    return {
        section.key: (
            [row.field.name for block in section.more for row in block.rows],
            section.more_open,
        )
        for section in response.context["sections"]
        if section.more
    }


def _todo(response):
    """Return the labels of what is required and recommended, and what is missing."""
    todo = response.context["todo"]
    return (
        [str(step.label) for step in todo.required if not step.done],
        [str(step.label) for step in todo.recommended],
        todo.missing,
    )


def _posted(response, **changes):
    """Return what the form of the page would post as it stands, with `changes`."""
    form = response.context["form"]
    data = {}
    for field in form:
        if (value := field.value()) not in {None, False}:
            data[field.name] = "on" if value is True else value
    return data | changes


def test_the_entry_form_is_for_staff(site):
    for path in ("/panel/types/session/add/", "/panel/entries/session/bal-w-zamku/"):
        response = site.get(path)

        assert response.status_code == HTTPStatus.FOUND
        assert response["Location"].startswith("/admin/login/")


def test_each_entry_page_needs_its_permission(site):
    site.force_login(
        get_user_model().objects.create_user("guest", password="pw", is_staff=True)
    )

    assert [
        site.get("/panel/types/session/add/").status_code,
        site.get("/panel/entries/session/bal-w-zamku/").status_code,
        site.post("/panel/entries/session/bal-w-zamku/delete/").status_code,
    ] == [HTTPStatus.FORBIDDEN] * 3
    assert Entry.objects.filter(slug="bal-w-zamku").exists()


@pytest.mark.parametrize(
    "path",
    (
        "/panel/types/nothing/add/",
        "/panel/entries/session/nothing/",
        "/panel/entries/nothing/bal-w-zamku/",
    ),
)
def test_an_unknown_type_or_entry_is_not_found(staff, path):
    assert staff.get(path).status_code == HTTPStatus.NOT_FOUND


def test_saving_an_entry_deleted_meanwhile_is_not_found(staff, monkeypatch):
    def gone(*_args, **_kwargs):
        msg = "session/bal-w-zamku"
        raise NotFoundError(msg)

    monkeypatch.setattr(EntryEditorService, "save", gone)
    page = staff.get("/panel/entries/session/bal-w-zamku/")

    response = staff.post("/panel/entries/session/bal-w-zamku/", _posted(page))

    assert response.status_code == HTTPStatus.NOT_FOUND


def test_a_refused_save_of_an_entry_deleted_meanwhile_is_not_found(staff, monkeypatch):
    def changed_then_deleted(*_args, **_kwargs):
        Entry.objects.filter(slug="bal-w-zamku").delete()
        msg = "session/bal-w-zamku"
        raise EntryChangedError(msg)

    monkeypatch.setattr(EntryEditorService, "save", changed_then_deleted)
    page = staff.get("/panel/entries/session/bal-w-zamku/")

    response = staff.post("/panel/entries/session/bal-w-zamku/", _posted(page))

    assert response.status_code == HTTPStatus.NOT_FOUND


def test_the_saved_notice_shows_on_a_page_but_not_on_a_failed_post(staff):
    shown = staff.get("/panel/entries/session/bal-w-zamku/?saved=1")
    failed = staff.post(
        "/panel/types/session/add/?saved=1",
        {"title": "Pusta", "summary": "Nic.", "status": "published"},
    )

    assert shown.context["saved"] is True
    assert failed.context["saved"] is False
    assert "The entry is saved." not in failed.text


def test_a_new_entry_shows_what_its_type_requires_and_recommends(staff):
    session = staff.get("/panel/types/session/add/")

    assert session.status_code == HTTPStatus.OK
    assert session.context["entry"] is None
    assert session.context["entry_type"].key == "session"
    assert session.context["saved"] is False
    assert _shown(session) == {
        "basics": ["title", "summary"],
        "content": ["new_text_text"],
        "details": ["date", "meta_system", "meta_format"],
        "lists": ["cover", "tags"],
        "connections": ["link_part_of"],
        "publishing": [],
    }
    assert _more(session) == {
        "details": (["meta_players"], False),
        "connections": (["link_related"], False),
        "publishing": (
            [
                "slug",
                "featured",
                "hide_from_whats_new",
                "external_url",
                "license",
                "syn_platform",
                "syn_url",
            ],
            False,
        ),
    }
    assert _todo(session) == (
        ["Title", "Summary", "Text"],
        ["Date", "System", "Format", "Cover", "Tags", "Part of"],
        3,
    )
    assert "3 things left before you can publish" in session.text
    assert '<span class="tier tier--required">required</span>' in session.text
    assert '<details class="more" >' in session.text
    assert "<span>gracze</span>" in session.text
    assert '<details class="form-fold" >' in session.text
    assert "<summary>Add: Video</summary>" in session.text
    assert 'name="status" value="published">Publish</button>' in session.text
    assert "Delete this entry" not in session.text
    assert 'aria-current="true">All entries</a>' in session.text


def test_a_few_choices_show_as_buttons_and_a_calendar_entry_opens_on_its_date(staff):
    event = staff.get("/panel/types/event/add/")

    assert _shown(event)["when"] == ["start_at", "end_at", "location", "is_online"]
    assert _shown(event)["details"] == ["meta_role"]
    assert list(_shown(event))[:3] == ["basics", "when", "content"]
    assert 'type="radio" name="meta_role" value="gm"' in event.text
    assert _todo(event)[0] == ["Title", "Summary", "Starts", "Rola"]


def test_a_type_without_a_detail_page_opens_on_its_content(staff):
    meme = staff.get("/panel/types/meme/add/")

    assert list(_shown(meme))[:2] == ["content", "basics"]
    assert "cover" in _more(meme)["lists"][0]


def test_a_published_entry_saves_or_returns_to_a_draft(staff):
    page = staff.get("/panel/entries/session/bal-w-zamku/")

    assert 'name="status" value="published">Save</button>' in page.text
    assert "Unpublish: back to a draft" in page.text
    assert _todo(page)[2] == 0
    assert "Ready to publish" in page.text


def test_a_draft_is_saved_with_only_a_title(staff):
    response = staff.post(
        "/panel/types/event/add/", {"title": "Kiedyś", "status": "draft"}
    )

    assert response["Location"] == "/panel/entries/event/kiedys/?saved=1"
    entry = Entry.objects.get(type__key="event", slug="kiedys")
    assert (entry.status, entry.summary, entry.start_at) == ("draft", "", None)
    saved = staff.get(response["Location"])
    assert _todo(saved)[0] == ["Summary", "Starts", "Rola"]
    assert "3 required things are missing." in saved.text


def test_publishing_reports_everything_the_type_requires(staff):
    response = staff.post(
        "/panel/types/event/add/", {"title": "Kiedyś", "status": "published"}
    )

    assert response.context["form"].errors == {
        "summary": ["A published entry needs a summary."],
        "start_at": ["This field is required."],
        "meta_role": ["This field is required."],
    }
    assert not Entry.objects.filter(title="Kiedyś").exists()


def test_a_new_entry_is_saved_as_a_draft_under_a_slug_from_its_title(staff):
    response = staff.post(
        "/panel/types/session/add/",
        {
            "title": "Łoś w kosmosie",
            "summary": "Jedno zdanie.",
            "new_text_text": "Treść sesji.",
        },
    )

    assert response.status_code == HTTPStatus.FOUND
    assert response["Location"] == "/panel/entries/session/los-w-kosmosie/?saved=1"
    entry = Entry.objects.get(type__key="session", slug="los-w-kosmosie")
    assert entry.title == "Łoś w kosmosie"
    assert entry.status == "draft"
    assert [(part.kind, part.text) for part in entry.parts.all()] == [
        ("text", "Treść sesji.")
    ]
    assert "Treść sesji." in entry.search_text
    saved = staff.get(response["Location"])
    assert saved.context["saved"] is True
    assert "It is a draft: visitors do not see it yet." in saved.text


def test_a_second_entry_with_the_same_title_gets_a_numbered_slug(staff):
    data = {"title": "Bal w zamku", "summary": "Raz.", "new_text_text": "Zdanie."}

    response = staff.post("/panel/types/session/add/", data)

    assert response["Location"] == "/panel/entries/session/bal-w-zamku-2/?saved=1"


def test_staff_who_may_only_add_return_to_the_entries_of_the_type(site):
    adder = get_user_model().objects.create_user("adder", password="pw", is_staff=True)
    adder.user_permissions.set(Permission.objects.filter(codename="add_entry"))
    site.force_login(adder)
    data = {"title": "Nowa", "summary": "Raz.", "new_text_text": "Zdanie."}

    response = site.post("/panel/types/session/add/", data)

    assert response["Location"] == "/panel/entries/?type=session"
    assert Entry.objects.filter(type__key="session", slug="nowa").exists()


def test_a_tag_longer_than_a_tag_name_may_be_is_refused(staff):
    count = Entry.objects.count()

    response = staff.post(
        "/panel/types/session/add/",
        {
            "title": "Bal",
            "summary": "Raz.",
            "new_text_text": "Zdanie.",
            "tags": "krótki, " + "x" * 101,
        },
    )

    assert response.context["form"].errors == {
        "tags": ["A tag may have at most 100 characters."]
    }
    assert Entry.objects.count() == count


@pytest.mark.parametrize(
    ("field", "companion"),
    (("external_url", {}), ("syn_url", {"syn_platform": "YouTube"})),
)
def test_a_page_address_longer_than_the_database_keeps_is_refused(
    *, staff, field, companion
):
    count = Entry.objects.count()

    response = staff.post(
        "/panel/types/session/add/",
        {
            "title": "Bal",
            "summary": "Raz.",
            "new_text_text": "Zdanie.",
            field: "https://example.com/" + "a" * 190,
            **companion,
        },
    )

    assert list(response.context["form"].errors) == [field]
    assert Entry.objects.count() == count


def test_missing_required_values_are_reported_and_nothing_is_saved(staff):
    count = Entry.objects.count()

    response = staff.post(
        "/panel/types/session/add/",
        {"title": "Pusta", "summary": "Nic.", "status": "published"},
    )

    assert response.status_code == HTTPStatus.OK
    assert response.context["form"].non_field_errors() == [
        "Sesja needs at least one text part."
    ]
    assert '<div class="notice" role="alert">' in response.text
    assert Entry.objects.count() == count


def test_an_error_under_more_options_opens_them(staff):
    response = staff.post(
        "/panel/types/session/add/",
        {
            "title": "Bal",
            "summary": "Raz.",
            "new_text_text": "Zdanie.",
            "slug": "bal-w-zamku",
        },
    )

    assert response.context["form"].errors == {
        "slug": ["Another entry of this type uses this address."]
    }
    assert _more(response)["publishing"][1] is True
    assert _more(response)["details"][1] is False
    assert '<details class="more" open>' in response.text


def test_the_editor_reports_its_errors_in_the_language_of_the_panel(staff):
    response = staff.post(
        "/panel/types/session/add/",
        {
            "title": "Bal",
            "summary": "Raz.",
            "new_text_text": "Zdanie.",
            "slug": "bal-w-zamku",
        },
        HTTP_ACCEPT_LANGUAGE="pl",
    )

    assert response.context["form"].errors == {
        "slug": ["Inny wpis tego rodzaju używa już tego adresu."]
    }


def test_an_entry_opens_on_what_it_holds(staff):
    response = staff.get("/panel/entries/session/bal-w-zamku/")

    assert response.status_code == HTTPStatus.OK
    entry = response.context["entry"]
    assert entry.slug == "bal-w-zamku"
    form = response.context["form"]
    assert form["title"].value() == entry.title
    assert form["slug"].value() == "bal-w-zamku"
    assert form["status"].value() == "published"
    assert form["meta_system"].value() == entry.metadata["system"]
    assert form["part_0_text"].value() == entry.parts[0].text
    assert "Delete this entry" in response.text
    assert f"{entry.title} · " in response.text


def test_saving_an_entry_unchanged_keeps_everything(staff):
    before = Entry.objects.get(slug="bal-w-zamku")
    parts = list(before.parts.values("kind", "text", "url", "asset", "caption"))
    links = list(before.relations.values("role", "to_entry"))
    page = staff.get("/panel/entries/session/bal-w-zamku/")

    response = staff.post("/panel/entries/session/bal-w-zamku/", _posted(page))

    assert response["Location"] == "/panel/entries/session/bal-w-zamku/?saved=1"
    after = Entry.objects.get(slug="bal-w-zamku")
    assert after.pk == before.pk
    assert after.metadata == before.metadata
    assert after.cover == before.cover
    assert set(after.tags.all()) == set(before.tags.all())
    assert list(after.parts.values("kind", "text", "url", "asset", "caption")) == parts
    assert list(after.relations.values("role", "to_entry")) == links
    saved = staff.get(response["Location"])
    assert '<a href="/sesje/bal-w-zamku/">See it on the site</a>' in saved.text


def test_changing_an_entry_saves_values_parts_tags_and_a_new_address(staff):
    page = staff.get("/panel/entries/session/bal-w-zamku/")

    response = staff.post(
        "/panel/entries/session/bal-w-zamku/",
        _posted(
            page,
            title="Bal u Strahda",
            slug="bal-u-strahda",
            tags="horror, gotyk, horror",
            meta_system="D&D 5e",
            part_0_text="Inne zdanie.",
            new_video_url="https://youtu.be/dQw4w9WgXcQ",
            syn_platform="YouTube",
            syn_url="https://youtu.be/dQw4w9WgXcQ",
        ),
    )

    assert response["Location"] == "/panel/entries/session/bal-u-strahda/?saved=1"
    assert not Entry.objects.filter(slug="bal-w-zamku").exists()
    entry = Entry.objects.get(slug="bal-u-strahda")
    assert entry.title == "Bal u Strahda"
    assert entry.metadata["system"] == "D&D 5e"
    assert sorted(tag.name for tag in entry.tags.all()) == ["gotyk", "horror"]
    kinds = [part.kind for part in entry.parts.all()]
    assert kinds[-1] == "video"
    assert entry.parts.first().text == "Inne zdanie."
    assert ("YouTube", "https://youtu.be/dQw4w9WgXcQ") in entry.syndication.values_list(
        "platform", "url"
    )


def test_removing_the_only_required_part_is_refused(staff):
    page = staff.get("/panel/entries/session/bal-w-zamku/")
    removals = {
        field.name: "on"
        for field in page.context["form"]
        if re.fullmatch(r"part_\d+_remove", field.name)
    }

    response = staff.post(
        "/panel/entries/session/bal-w-zamku/", _posted(page, **removals)
    )

    assert response.status_code == HTTPStatus.OK
    assert "Sesja needs at least one text part." in (
        response.context["form"].non_field_errors()
    )
    assert Entry.objects.get(slug="bal-w-zamku").parts.exists()


def test_links_are_added_and_removed(staff):
    target = Entry.objects.exclude(slug="bal-w-zamku").filter(status="published")[0]
    Relation.objects.filter(from_entry__slug="bal-w-zamku").delete()
    page = staff.get("/panel/entries/session/bal-w-zamku/")

    staff.post(
        "/panel/entries/session/bal-w-zamku/",
        _posted(page, link_related=f"{target.type.key}/{target.slug}"),
    )

    links = Relation.objects.filter(from_entry__slug="bal-w-zamku")
    assert [(link.role, link.to_entry) for link in links] == [("related", target)]
    page = staff.get("/panel/entries/session/bal-w-zamku/")
    assert "Remove the link “Related to: " in page.text

    response = staff.post(
        "/panel/entries/session/bal-w-zamku/", _posted(page, unlink_0="on")
    )

    assert response.status_code == HTTPStatus.FOUND
    assert not links.all().exists()


def test_a_form_opened_before_another_save_is_refused(staff):
    entry = Entry.objects.get(slug="bal-w-zamku")
    for name in "ABC":
        SyndicationLink.objects.create(
            entry=entry, platform=name, url=f"https://x.example/{name}"
        )
    first = staff.get("/panel/entries/session/bal-w-zamku/")
    second = staff.get("/panel/entries/session/bal-w-zamku/")
    staff.post(
        "/panel/entries/session/bal-w-zamku/",
        _posted(first, syn_0_remove="on", title="Bal"),
    )

    response = staff.post(
        "/panel/entries/session/bal-w-zamku/?saved=1",
        _posted(second, syn_1_remove="on"),
    )

    assert response.status_code == HTTPStatus.OK
    assert "The entry is saved." not in response.text
    assert response.context["form"].non_field_errors() == [
        (
            "This entry changed after this form opened, so nothing was saved."
            " Open the entry again and repeat your changes."
        )
    ]
    entry.refresh_from_db()
    assert entry.title == "Bal"
    assert [link.platform for link in entry.syndication.all()] == ["B", "C"]
    assert not response.context["form"].is_bound
    assert response.context["form"]["title"].value() == "Bal"


def test_a_form_opened_before_a_linked_entry_was_deleted_is_refused(staff):
    entry = Entry.objects.get(slug="bal-w-zamku")
    targets = list(Entry.objects.exclude(pk=entry.pk)[:3])
    Relation.objects.filter(from_entry=entry).delete()
    for target in targets:
        Relation.objects.create(from_entry=entry, to_entry=target, role="related")
    stale = staff.get("/panel/entries/session/bal-w-zamku/")
    targets[0].delete()

    response = staff.post(
        "/panel/entries/session/bal-w-zamku/", _posted(stale, unlink_1="on")
    )

    assert response.status_code == HTTPStatus.OK
    assert entry.relations.count() == len(targets) - 1


def test_a_published_entry_cannot_link_to_a_draft(staff):
    Entry.objects.filter(slug="ucieczka-przed-kosmicznym-losiem").update(status="draft")
    Relation.objects.filter(to_entry__slug="ucieczka-przed-kosmicznym-losiem").delete()
    page = staff.get("/panel/entries/session/bal-w-zamku/")

    response = staff.post(
        "/panel/entries/session/bal-w-zamku/",
        _posted(page, link_related="session/ucieczka-przed-kosmicznym-losiem"),
    )

    assert response.status_code == HTTPStatus.OK
    assert any(
        "A published entry cannot link to a draft." in error
        for error in response.context["form"].non_field_errors()
    )


def test_a_calendar_entry_takes_its_start_and_its_required_field(staff):
    response = staff.post(
        "/panel/types/event/add/",
        {
            "title": "Konwent",
            "summary": "Gramy.",
            "start_at": "2027-03-01T10:00",
            "meta_role": "gm",
            "status": "published",
        },
    )

    assert response["Location"] == "/panel/entries/event/konwent/?saved=1"
    entry = Entry.objects.get(type__key="event", slug="konwent")
    assert entry.status == "published"
    assert entry.start_at is not None
    assert entry.metadata == {"role": "gm"}


def test_a_syndication_link_needs_both_its_platform_and_its_address(staff):
    response = staff.post(
        "/panel/types/session/add/",
        {
            "title": "Bal",
            "summary": "Raz.",
            "new_text_text": "Zdanie.",
            "syn_platform": "YouTube",
        },
    )

    assert response.context["form"].errors == {
        "syn_url": ["Give both the platform and the address, or neither."]
    }
    assert not Entry.objects.filter(title="Bal").exists()


def test_deleting_an_entry_removes_it_and_returns_to_its_type(staff):
    response = staff.post("/panel/entries/session/bal-w-zamku/delete/")

    assert response.status_code == HTTPStatus.FOUND
    assert response["Location"] == "/panel/entries/?type=session"
    assert not Entry.objects.filter(slug="bal-w-zamku").exists()
    assert EntryType.objects.filter(key="session").exists()


def test_deleting_needs_a_post_and_an_entry(staff):
    path = "/panel/entries/session/{}/delete/"

    assert (
        staff.get(path.format("bal-w-zamku")).status_code
        == HTTPStatus.METHOD_NOT_ALLOWED
    )
    assert staff.post(path.format("nothing")).status_code == HTTPStatus.NOT_FOUND
    assert Entry.objects.filter(slug="bal-w-zamku").exists()


@pytest.fixture(name="gigs")
def gigs_fixture(browser):
    """Return a signed-in client on a site whose type has every kind of field."""
    browser.force_login(get_user_model().objects.create_superuser("c", password="pw"))
    band = EntryType.objects.create(
        key="band", label="Band", label_plural="Bands", route="bands"
    )
    gig = EntryType.objects.create(
        key="gig", label="Gig", label_plural="Gigs", route="gigs", role="calendar"
    )
    for order, (key, kind, settings) in enumerate(
        (
            ("fee", "number", {}),
            ("clip", "url", {"url_kind": "youtube"}),
            ("day", "date", {}),
            ("loud", "bool", {}),
            ("band", "relation", {"target_type": band, "required": True}),
            ("support", "relation", {"target_type": band}),
        )
    ):
        FieldDefinition.objects.create(
            entry_type=gig,
            key=key,
            label=key.title(),
            kind=kind,
            order=order,
            **settings,
        )
    return browser


def test_a_site_without_entries_offers_no_links_but_the_required_one(gigs):
    response = gigs.get("/panel/types/gig/add/")

    assert _shown(response)["connections"] == ["link_band"]
    assert _todo(response)[0] == ["Title", "Summary", "Starts", "Band"]
    names = [field.name for field in response.context["form"]]
    assert "link_support" not in names
    assert "link_related" not in names
    assert {"meta_fee", "meta_clip", "meta_day", "meta_loud"} <= set(names)

    alone = gigs.get("/panel/types/band/add/")

    assert "connections" not in _shown(alone)


def test_the_rules_of_the_content_land_on_the_input_they_are_about(gigs):
    band = EntryType.objects.get(key="band")
    Entry.objects.create(type=band, slug="moose", title="Moose", summary="A band.")

    response = gigs.post(
        "/panel/types/gig/add/",
        {
            "title": "Night",
            "summary": "A gig.",
            "start_at": "2027-03-02T20:00",
            "end_at": "2027-03-01T20:00",
            "meta_clip": "https://example.com/clip",
            "link_band": "band/moose",
            "status": "published",
        },
    )

    errors = response.context["form"].errors
    assert errors["end_at"] == ["Ends before it starts."]
    assert len(errors["meta_clip"]) == 1
    assert errors["__all__"] == ["Moose: A published entry cannot link to a draft."]
    assert _more(response)["details"][1] is True


def test_an_entry_opens_on_stored_dates_and_drops_a_syndication_link(gigs):
    band = EntryType.objects.get(key="band")
    moose = Entry.objects.create(
        type=band, slug="moose", title="Moose", summary="A band.", status="published"
    )
    night = Entry.objects.create(
        type=EntryType.objects.get(key="gig"),
        slug="night",
        title="Night",
        summary="A gig.",
        status="published",
        start_at="2027-03-02T20:00:00Z",
        metadata={"day": "2027-03-02", "fee": "a lot"},
    )
    Relation.objects.create(from_entry=night, to_entry=moose, role="band")
    SyndicationLink.objects.create(
        entry=night, platform="Tube", url="https://t.example/1"
    )
    page = gigs.get("/panel/entries/gig/night/")

    form = page.context["form"]
    assert str(form["meta_day"].value()) == "2027-03-02"
    assert "The stored value “a lot” no longer fits:" in page.text
    assert "Remove “Tube: https://t.example/1”" in page.text

    response = gigs.post("/panel/entries/gig/night/", _posted(page, syn_0_remove="on"))

    assert response.status_code == HTTPStatus.FOUND
    assert not SyndicationLink.objects.exists()
    assert Entry.objects.get(slug="night").metadata == {
        "day": "2027-03-02",
        "loud": False,
    }


def test_a_stored_value_that_no_longer_fits_is_shown_and_opens_more_options(gigs):
    Entry.objects.create(
        type=EntryType.objects.get(key="gig"),
        slug="night",
        title="Night",
        summary="A gig.",
        status="published",
        metadata={"fee": "a lot"},
    )

    page = gigs.get("/panel/entries/gig/night/")

    assert "The stored value “a lot” no longer fits:" in page.text
    assert _more(page)["details"][1] is True


def test_an_entry_published_ones_link_to_cannot_become_a_draft(gigs):
    band = EntryType.objects.get(key="band")
    moose = Entry.objects.create(
        type=band, slug="moose", title="Moose", summary="A band.", status="published"
    )
    elk = Entry.objects.create(
        type=band, slug="elk", title="Elk", summary="A band.", status="published"
    )
    Relation.objects.create(from_entry=elk, to_entry=moose, role="related")
    page = gigs.get("/panel/entries/band/moose/")
    response = gigs.post("/panel/entries/band/moose/", _posted(page, status="draft"))

    assert response.context["form"].errors == {
        "__all__": [
            (
                "Published entries link here. Unlink them first, or keep this"
                " entry published."
            )
        ]
    }
    assert Entry.objects.get(slug="moose").status == "published"


def test_a_choice_of_many_folds_into_a_list(gigs):
    FieldDefinition.objects.create(
        entry_type=EntryType.objects.get(key="band"),
        key="genre",
        label="Genre",
        kind="choice",
        choices=["folk", "punk", "jazz", "metal", "pop", "ska"],
        show_on_card=True,
    )

    page = gigs.get("/panel/types/band/add/")

    assert '<select name="meta_genre"' in page.text
    assert '<option value="ska">ska</option>' in page.text
    assert 'type="radio" name="meta_genre"' not in page.text
