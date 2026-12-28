import datetime as dt

import pytest
from django.apps import apps
from django.contrib.auth.models import User
from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile
from django.core.files.storage import FileSystemStorage, default_storage
from django.db import IntegrityError, connection
from django.db.migrations.state import ProjectState
from django.test.utils import CaptureQueriesContext
from django.utils import translation

from lapidarium.links.db.django.models import (
    Entry,
    EntryType,
    ExternalItem,
    FieldDefinition,
    Friend,
    Link,
    MediaAsset,
    MediaFolder,
    Part,
    Profile,
    Showcase,
    ShowcaseItem,
)
from lapidarium.links.db.django.repositories import (
    MEDIA_RELATIONS,
    AccountRepository,
    EntryRepository,
    EntryTypeRepository,
    ExternalItemRepository,
    MediaAssetRepository,
    MediaFolderRepository,
    ProfileRepository,
)
from lapidarium.pacts.catalogue import ExternalItemDTO
from lapidarium.pacts.content import (
    BUILTIN_DEFAULTS,
    FIELD_DEFAULTS,
    TYPE_DEFAULTS,
    DoorPick,
    EntryRefDTO,
    EntryStatus,
    EntryTypeDTO,
    FieldKind,
    NotFoundError,
    Outcome,
    PartKind,
    ShowcaseDTO,
    TypeRole,
    UrlKind,
)
from lapidarium.pacts.media import MediaMoveError, MediaUseKind
from lapidarium.pacts.site import BUTTON_SIZE
from tests.factories import (
    NOW,
    entry_data,
    field_data,
    part_data,
    png,
    profile_data,
    ref_dto,
    showcase_data,
    type_data,
)

pytestmark = [pytest.mark.django_db, pytest.mark.usefixtures("media_root")]


@pytest.mark.usefixtures("demo")
def test_set_relations_refuses_a_missing_end():
    with pytest.raises(NotFoundError, match="session/nope"):
        EntryRepository().set_relations("session", "nope", relations=[])
    with pytest.raises(NotFoundError, match="project/gone"):
        EntryRepository().set_relations(
            "session",
            "bal-w-zamku",
            relations=[
                {"role": "part_of", "target_type": "project", "target_slug": "gone"}
            ],
        )


@pytest.mark.usefixtures("demo")
def test_entries_refuse_an_unknown_cover():
    data = entry_data("bal-w-zamku", cover="assets/missing.png")

    with pytest.raises(NotFoundError, match=r"assets/missing\.png"):
        EntryRepository().save(data)


@pytest.mark.usefixtures("demo")
def test_search_text_holds_what_a_visitor_might_look_for():
    entry = Entry.objects.get(slug="ucieczka-przed-kosmicznym-losiem")

    assert entry.search_text.splitlines() == [
        "Ucieczka przed kosmicznym łosiem",
        "Załoga frachtowca odkrywa, że ładownia nie jest pusta, a łoś nie jest zwykły.",
        "Mothership",
        "one-shot",
        "Ania, Bartek, Celina",
        "one-shot",
        "sci-fi",
        (
            "Zaczęło się od rutynowego kursu na stację Tycho. Zanim ktokolwiek zdążył"
            " sprawdzić"
        ),
        "manifest, w ładowni coś zaryczało.",
        "",
        (
            "Po trzech godzinach i dwóch śluzach załoga uciekła kapsułą, a łoś przejął"
            " statek."
        ),
        "Nagranie całej sesji",
    ]


@pytest.mark.usefixtures("demo")
def test_saving_an_asset_again_updates_its_row_only():
    before = MediaAssetRepository().read("assets/demo/los.svg")

    MediaAssetRepository().save(
        {"path": "assets/demo/los.svg", "alt": "New alt", "content": b"<svg/>"}
    )

    asset = MediaAsset.objects.get(file="assets/demo/los.svg")
    assert asset.alt == "New alt"
    assert MediaAssetRepository().read("assets/demo/los.svg") == before


@pytest.mark.usefixtures("demo")
def test_writing_an_asset_again_replaces_its_file():
    MediaAssetRepository().write("assets/demo/los.svg", content=b"<svg/>")

    assert MediaAssetRepository().read("assets/demo/los.svg") == b"<svg/>"


def test_writing_refuses_a_name_the_storage_changed(media_root, monkeypatch):
    monkeypatch.setattr(
        FileSystemStorage,
        "get_available_name",
        lambda *_args, **_kwargs: "assets/other.svg",
    )

    with pytest.raises(OSError, match=r"assets/other\.svg"):
        MediaAssetRepository().write("assets/new.svg", content=b"<svg/>")

    assert not (media_root / "assets" / "other.svg").exists()


@pytest.mark.usefixtures("demo")
def test_saving_the_profile_again_updates_the_one_row():
    ProfileRepository().save(profile_data(name="Mira K."))

    assert Profile.objects.get().name == "Mira K."
    assert ProfileRepository().get().photo is None


def _texts(**overrides):
    data = profile_data(**overrides)
    return {key: value for key, value in data.items() if key not in {"photo", "button"}}


def test_saving_the_profile_texts_leaves_its_images():
    photo = MediaAsset.objects.create(file=ContentFile(png((4, 4)), name="p.png"))
    button = MediaAsset.objects.create(file=ContentFile(png(BUTTON_SIZE), name="b.png"))
    Profile.objects.create(name="Mira", photo=photo, button=button)

    ProfileRepository().save_texts(_texts(name="Mira K.", bio="Hi"))

    profile = Profile.objects.get()
    assert (profile.name, profile.bio) == ("Mira K.", "Hi")
    assert (profile.photo, profile.button) == (photo, button)


def test_saving_the_profile_texts_starts_a_profile_without_images():
    ProfileRepository().save_texts(_texts(tagline="Games"))

    profile = Profile.objects.get()
    assert (profile.name, profile.tagline) == ("Mira", "Games")
    assert (profile.photo, profile.button) == (None, None)


def test_no_profile_yet():
    assert ProfileRepository().get() is None


def test_models_read_as_their_names():

    assert str(Profile(name="Mira")) == "Mira"
    assert str(Link(label="itch.io")) == "itch.io"
    assert str(Friend(name="Ada")) == "Ada"
    assert str(ExternalItem(title="New video")) == "New video"


@pytest.mark.usefixtures("demo")
def test_an_entry_cannot_end_before_it_starts():

    event = Entry.objects.get(slug="pyrkon-2027")
    event.end_at = event.start_at.replace(year=2026)

    with pytest.raises(IntegrityError):
        event.save()


def _listed(defaults):
    return {k: list(v) if isinstance(v, tuple) else v for k, v in defaults.items()}


def test_new_types_and_fields_take_the_shared_defaults():
    entry_type, field = EntryType(), FieldDefinition()

    assert {k: getattr(entry_type, k) for k in TYPE_DEFAULTS} == _listed(TYPE_DEFAULTS)
    settings = {k: v for k, v in FIELD_DEFAULTS.items() if k != "target_type"}
    assert {k: getattr(field, k) for k in settings} == _listed(settings)
    assert field.target_type is None


def _off_default(data, defaults):
    return all(data[k] != v for k, v in _listed(defaults).items())


def test_entry_types_read_back_every_column_they_save():
    field = field_data(
        "system",
        FieldKind.RELATION,
        label="Game system",
        required=True,
        choices=["Mothership"],
        url_kind=UrlKind.ITCH,
        target_type="project",
        show_on_card=True,
        show_in_metadata_panel=False,
    )
    data = type_data(
        label="Session",
        label_plural="Sessions",
        route="plays",
        colour="#123456",
        tint="#abcdef",
        icon="dice",
        order=3,
        in_menu=False,
        role=TypeRole.CALENDAR,
        allowed_parts=[PartKind.VIDEO, PartKind.LINK],
        required_parts=[PartKind.VIDEO],
        door_enabled=True,
        door_label="Play",
        door_pick=DoorPick.UPCOMING,
        door_min_entries=4,
        list_filters=["system"],
        has_detail_page=False,
        fields=[field],
    )
    assert _off_default(data, TYPE_DEFAULTS)
    assert _off_default(field, FIELD_DEFAULTS)

    EntryTypeRepository().save_all([type_data("project"), data])

    saved = {t.key: t for t in EntryTypeRepository().list_all()}["session"]
    assert saved.model_dump() == EntryTypeDTO(**data).model_dump()


def test_roles_in_use_lists_only_types_with_entries():
    EntryTypeRepository().save_all(
        [type_data(), type_data("event", role=TypeRole.CALENDAR)]
    )
    EntryRepository().save(entry_data())

    assert EntryTypeRepository().roles_in_use() == {"session": TypeRole.THING}


def test_entry_counts_include_drafts_and_types_without_entries():
    EntryTypeRepository().save_all([type_data(), type_data("event")])
    EntryRepository().save(entry_data())
    EntryRepository().save(entry_data("draft", status=EntryStatus.DRAFT))

    assert EntryTypeRepository().entry_counts() == {"session": 2, "event": 0}


def test_containment_pairs_types_joined_by_part_of_only():
    saga = type_data("saga", role=TypeRole.CONTAINER_OUTCOME)
    EntryTypeRepository().save_all([type_data(), saga])
    for entry in (entry_data(), entry_data("elk"), entry_data("wars", "saga")):
        EntryRepository().save(entry)
    part_of_wars = {"role": "part_of", "target_type": "saga", "target_slug": "wars"}
    EntryRepository().set_relations("session", "moose", relations=[part_of_wars])
    EntryRepository().set_relations("session", "elk", relations=[part_of_wars])
    EntryRepository().set_relations(
        "saga",
        "wars",
        relations=[
            {"role": "related", "target_type": "session", "target_slug": "moose"}
        ],
    )

    assert EntryTypeRepository().containment() == {("session", "saga")}


def test_entries_read_back_every_column_they_save():
    EntryTypeRepository().save_all([type_data()])
    MediaAssetRepository().save({"path": "assets/los.png", "alt": "", "content": b""})
    data = entry_data(
        title="Moose",
        summary="It escaped.",
        external_url="https://example.com/moose",
        featured=True,
        hide_from_whats_new=True,
        license="CC-BY-4.0",
        cover="assets/los.png",
        metadata={"system": "Mothership"},
        date=dt.date(2026, 5, 1),
        start_at=NOW,
        end_at=NOW + dt.timedelta(hours=4),
        location="Kraków",
        is_online=True,
        outcome=Outcome.FINISHED,
        tags=["sci-fi"],
        parts=[
            part_data(
                PartKind.IMAGE,
                text="Body",
                url="https://example.com/los",
                asset="assets/los.png",
                caption="The moose",
                options={"fit": "cover"},
            )
        ],
        syndication=[{"platform": "itch.io", "url": "https://mira.itch.io/moose"}],
        created_at=NOW - dt.timedelta(days=2),
        updated_at=NOW - dt.timedelta(days=1),
    )
    assert _off_default(data, BUILTIN_DEFAULTS)

    EntryRepository().save(data)

    (entry,) = EntryRepository().list_published()
    saved = entry.model_dump()
    nested = {"cover", "parts", "relations", "syndication", "tags"}
    columns = (data.keys() & saved.keys()) - nested
    assert {k: saved[k] for k in columns} == {k: data[k] for k in columns}
    assert entry.cover.path == data["cover"]
    assert list(entry.tags) == data["tags"]
    parts = [part | {"asset": part["asset"]["path"]} for part in saved["parts"]]
    assert parts == data["parts"]
    assert list(saved["syndication"]) == data["syndication"]


def test_the_profile_reads_back_every_column_it_saves():
    for path in ("assets/mira.png", "assets/mira-88.png"):
        MediaAssetRepository().save({"path": path, "alt": "", "content": b""})
    data = {
        "name": "Mira",
        "handle": "@mira",
        "tagline": "Makes small games.",
        "photo": "assets/mira.png",
        "bio": "Hello.",
        "email": "mira@example.com",
        "button": "assets/mira-88.png",
        "friends_title": "Table friends",
        "friends_intro": "People I play with.",
    }
    links = [
        {"platform": "youtube", "url": "https://youtube.com/@mira", "label": "Videos"},
        {"platform": "itch", "url": "https://mira.itch.io", "label": "Games"},
    ]

    ProfileRepository().save(data)
    ProfileRepository().replace_links(links)

    saved = ProfileRepository().get().model_dump()
    assets = {"photo": saved["photo"]["path"], "button": saved["button"]["path"]}
    assert saved | assets == data
    columns = ("order", *links[0])
    assert list(Link.objects.order_by("order").values(*columns)) == [
        {"order": order} | link for order, link in enumerate(links)
    ]


def test_friends_read_back_in_the_order_saved():
    MediaAssetRepository().save({"path": "assets/ada.png", "alt": "", "content": b""})
    friends = [
        {"name": "Ada", "url": "https://ada.example.org", "button": "assets/ada.png"},
        {"name": "Bo", "url": "https://bo.example.org", "button": ""},
    ]
    ProfileRepository().replace_friends([{**friends[1], "name": "Gone"}])

    ProfileRepository().replace_friends(friends)

    saved = [f.model_dump() for f in ProfileRepository().list_friends()]
    assert [
        f | {"button": f["button"]["path"] if f["button"] else ""} for f in saved
    ] == (friends)
    assert list(Friend.objects.values_list("order", flat=True)) == [0, 1]


@pytest.mark.usefixtures("demo")
def test_showcases_read_back_in_the_order_saved():
    repository = EntryRepository()
    repository.replace_showcases(
        [showcase_data("Gone", entries=[("event", "pyrkon-2027")])]
    )
    showcases = [
        showcase_data(
            "Start here",
            intro="The best.",
            entries=[("song", "ballada-o-losiu"), ("session", "bal-w-zamku")],
        ),
        showcase_data("Later", hidden=True),
    ]

    repository.replace_showcases(showcases)

    assert repository.list_showcases() == [
        ShowcaseDTO(
            title="Start here",
            intro="The best.",
            hidden=False,
            entries=(
                EntryRefDTO(
                    type_key="song",
                    route="piosenki",
                    has_detail_page=True,
                    slug="ballada-o-losiu",
                    title="Ballada o łosiu",
                    status=EntryStatus.PUBLISHED,
                ),
                EntryRefDTO(
                    type_key="session",
                    route="sesje",
                    has_detail_page=True,
                    slug="bal-w-zamku",
                    title="Bal w zamku Ravenloft",
                    status=EntryStatus.PUBLISHED,
                ),
            ),
        ),
        ShowcaseDTO(title="Later", intro="", hidden=True, entries=()),
    ]


@pytest.mark.usefixtures("demo")
def test_showcases_refuse_a_missing_entry():
    with pytest.raises(NotFoundError, match="session/nope"):
        EntryRepository().replace_showcases(
            [showcase_data(entries=[("session", "nope")])]
        )


@pytest.mark.usefixtures("demo")
def test_a_showcase_holds_an_entry_once():
    showcase = Showcase.objects.create(title="Start")
    entry = Entry.objects.first()
    ShowcaseItem.objects.create(showcase=showcase, entry=entry)

    with pytest.raises(IntegrityError):
        ShowcaseItem.objects.create(showcase=showcase, entry=entry)


def test_a_button_of_88_by_31_is_valid():
    asset = MediaAsset.objects.create(file=ContentFile(png(BUTTON_SIZE), name="b.png"))

    Friend(name="Ada", url="https://ada.example.org", button=asset).full_clean()


@pytest.mark.parametrize(
    ("content", "missing"),
    (
        (png((88, 32)), False),
        (b"<svg/>", False),
        (b"P6\n88 31\n0\n", False),
        (png(BUTTON_SIZE), True),
    ),
)
def test_a_button_must_be_an_88_by_31_image(content, *, missing):
    asset = MediaAsset.objects.create(file=ContentFile(content, name="b.png"))
    if missing:
        asset.file.storage.delete(asset.file.name)
    friend = Friend(name="Ada", url="https://ada.example.org", button=asset)

    with translation.override("en"):
        with pytest.raises(ValidationError) as caught:
            friend.full_clean()

        assert caught.value.message_dict == {"button": ["A button is an 88x31 image."]}


def test_ensure_superuser_creates_then_resets_the_login():
    repository = AccountRepository()

    assert repository.ensure_superuser("admin", password="first") is True
    User.objects.filter(username="admin").update(is_active=False, is_staff=False)
    assert repository.ensure_superuser("admin", password="second") is False

    user = User.objects.get(username="admin")
    assert (user.is_active, user.is_staff, user.is_superuser) == (True, True, True)
    assert user.check_password("second")


@pytest.mark.usefixtures("demo")
def test_list_all_holds_drafts_and_puts_the_newest_change_first():
    Entry.objects.filter(slug="bal-w-zamku").update(status="draft")
    Entry.objects.filter(slug="krotkie-nogi").update(
        updated_at=dt.datetime(2099, 1, 1, tzinfo=dt.UTC)
    )

    found = EntryRepository().list_all()

    assert found[0].slug == "krotkie-nogi"
    assert len(found) == Entry.objects.count()
    assert "draft" in {entry.status for entry in found}
    assert [entry.updated_at for entry in found] == sorted(
        (entry.updated_at for entry in found), reverse=True
    )


@pytest.mark.usefixtures("demo")
def test_search_finds_published_entries_holding_every_term():
    found = EntryRepository().search(["Tycho", "rutynowego"], limit=10)

    assert [e.slug for e in found] == ["ucieczka-przed-kosmicznym-losiem"]
    assert EntryRepository().search(["Tycho", "nope"], limit=10) == []
    assert len(EntryRepository().search(["a"], limit=2)) == 2


def test_recent_external_items_leave_out_those_an_entry_speaks_for():
    when = dt.datetime(2026, 10, 1, tzinfo=dt.UTC)
    for index in range(3):
        ExternalItem.objects.create(
            source="YouTube",
            external_id=str(index),
            title=f"Video {index}",
            url=f"https://youtu.be/{index}",
            published_at=when + dt.timedelta(days=index),
        )
    linked = ExternalItem.objects.get(external_id="2")
    linked.entry = Entry.objects.create(
        type=EntryType.objects.create(key="talk", route="talks"),
        slug="talk",
        title="Talk",
        summary="One.",
    )
    linked.save()

    items = ExternalItemRepository().list_recent(1)

    assert items == [
        ExternalItemDTO(
            source="YouTube",
            title="Video 1",
            url="https://youtu.be/1",
            published_at=when + dt.timedelta(days=1),
        )
    ]


def test_part_holders_count_entries_of_one_type_per_kind_once():
    EntryTypeRepository().save_all([type_data(), type_data("event")])
    text, link = part_data(), part_data(PartKind.LINK)
    EntryRepository().save(entry_data(parts=[text, text, link]))
    EntryRepository().save(entry_data("elk", parts=[text]))
    EntryRepository().save(entry_data("fair", "event", parts=[text, link]))

    assert EntryTypeRepository().part_holders("session") == {
        PartKind.TEXT: 2,
        PartKind.LINK: 1,
    }
    assert EntryTypeRepository().part_holders("saga") == {}


def test_field_values_pair_entries_of_one_type_with_what_they_store_under_a_key():
    fields = [field_data("system"), field_data("live", FieldKind.BOOL)]
    EntryTypeRepository().save_all(
        [type_data(fields=fields), type_data("event", fields=fields)]
    )
    EntryRepository().save(entry_data(metadata={"system": "Mothership"}))
    EntryRepository().save(entry_data("elk", metadata={"live": False}))
    EntryRepository().save(entry_data("fair", "event", metadata={"system": "Dread"}))

    assert EntryTypeRepository().field_values("session", "system") == [
        (ref_dto("moose"), "Mothership")
    ]
    assert EntryTypeRepository().field_values("session", "live") == [
        (ref_dto("elk"), False)
    ]
    assert EntryTypeRepository().field_values("session", "players") == []


def test_linking_entries_are_those_of_one_type_with_a_link_of_the_role_once():
    EntryTypeRepository().save_all([type_data(), type_data("event")])
    for entry in (entry_data(), entry_data("elk"), entry_data("fair", "event")):
        EntryRepository().save(entry)
    to_elk = {"target_type": "session", "target_slug": "elk"}
    to_fair = {"target_type": "event", "target_slug": "fair"}
    EntryRepository().set_relations(
        "session",
        "moose",
        relations=[{"role": "related", **to_elk}, {"role": "related", **to_fair}],
    )
    EntryRepository().set_relations(
        "event", "fair", relations=[{"role": "related", **to_elk}]
    )

    assert EntryTypeRepository().linking_entries("session", "related") == [
        ref_dto("moose")
    ]
    assert EntryTypeRepository().linking_entries("session", "part_of") == []


@pytest.mark.usefixtures("demo")
def test_a_file_lists_every_place_that_uses_it():
    los = MediaAsset.objects.get(file="assets/demo/los.svg")
    meme = Entry.objects.get(slug="los-w-kosmosie")
    Part.objects.create(entry=meme, kind=PartKind.IMAGE, asset=los, order=99)
    Profile.objects.update(photo=los, button=los)
    Friend.objects.create(name="Ada", url="https://ada.example.org", button=los)

    (file,) = MediaAssetRepository().files(["assets/demo/los.svg"])

    assert file.asset.path == "assets/demo/los.svg"
    assert [
        (use.kind, use.entry and use.entry.slug, use.friend) for use in file.uses
    ] == [
        (MediaUseKind.COVER, "los-w-kosmosie", ""),
        (MediaUseKind.COVER, "jak-prowadzic-one-shoty", ""),
        (MediaUseKind.PART, "los-w-kosmosie", ""),
        (MediaUseKind.PHOTO, None, ""),
        (MediaUseKind.BUTTON, None, ""),
        (MediaUseKind.FRIEND, None, "Ada"),
    ]


def test_a_file_nothing_uses_has_no_uses():
    MediaAsset.objects.create(file="assets/free.png")

    (file,) = MediaAssetRepository().files(["assets/free.png"])

    assert file.uses == ()


@pytest.mark.usefixtures("demo")
def test_the_unused_list_holds_only_files_nothing_uses():
    cover, part, photo, button, friend, old, new = (
        MediaAsset.objects.create(file=f"assets/{name}.png")
        for name in ("cover", "part", "photo", "button", "friend", "old", "new")
    )
    entry = Entry.objects.get(slug="los-w-kosmosie")
    Entry.objects.filter(pk=entry.pk).update(cover=cover)
    Part.objects.create(entry=entry, kind=PartKind.IMAGE, asset=part, order=99)
    Profile.objects.update(photo=photo, button=button)
    Friend.objects.create(name="Ada", url="https://ada.example.org", button=friend)
    Friend.objects.create(name="Bob", url="https://bob.example.org")

    unused = [asset.path for asset in MediaAssetRepository().list_unused()]

    assert unused[:2] == [new.file.name, old.file.name]
    assert not {
        "assets/demo/los.svg",
        *(
            f"assets/{name}.png"
            for name in ("cover", "part", "photo", "button", "friend")
        ),
    } & set(unused)


def test_the_media_relations_are_every_relation_to_a_file():
    to_media = ProjectState.from_apps(apps).relations["lapidarium_db", "mediaasset"]

    assert set(MEDIA_RELATIONS) == {
        (apps.get_model(*model), field)
        for model, fields in to_media.items()
        for field in fields
    }


@pytest.mark.usefixtures("demo")
@pytest.mark.parametrize(("model", "field"), MEDIA_RELATIONS)
def test_every_media_relation_is_a_use_of_the_file(model, field):
    Friend.objects.create(name="Ada", url="https://ada.example.org")
    asset = MediaAsset.objects.create(file="assets/free.png")
    model.objects.filter(pk=model.objects.first().pk).update(**{field: asset})

    (file,) = MediaAssetRepository().files([asset.file.name])

    assert len(file.uses) == 1


def test_files_refuse_a_path_no_file_has():
    MediaAsset.objects.create(file="assets/free.png")

    with pytest.raises(NotFoundError):
        MediaAssetRepository().files(["assets/free.png", "assets/gone.png"])


def test_locking_files_selects_their_rows_for_update():
    MediaAsset.objects.create(file="assets/free.png")

    with CaptureQueriesContext(connection) as queries:
        MediaAssetRepository().lock(["assets/free.png"])

    (query,) = queries.captured_queries
    # SQLite has no row locks, and Django leaves the clause out there.
    locked = "FOR UPDATE" in query["sql"]
    assert locked == connection.features.has_select_for_update


def test_deleting_files_removes_the_rows_and_returns_the_stored_names(media_root):
    for name in ("a.png", "b.png"):
        MediaAsset.objects.create(file=ContentFile(b"x", name=name))
    kept, gone = sorted(asset.file.name for asset in MediaAsset.objects.all())

    names = MediaAssetRepository().delete([gone])

    assert names == [gone]
    assert [asset.file.name for asset in MediaAsset.objects.all()] == [kept]
    assert (media_root / gone).exists()


def test_removing_a_stored_file_deletes_it(media_root):
    name = default_storage.save("a.png", ContentFile(b"x"))

    MediaAssetRepository().remove(name)

    assert not (media_root / name).exists()


def test_removing_keeps_a_stored_file_whose_path_a_row_holds(media_root):
    name = MediaAsset.objects.create(file=ContentFile(b"x", name="a.png")).file.name

    MediaAssetRepository().remove(name)

    assert (media_root / name).exists()


def test_adding_a_file_stores_it_in_its_folder_under_a_free_name(media_root):
    for _ in range(2):
        MediaAssetRepository().add(
            {
                "folder": "music/covers",
                "name": "my cover.png",
                "content": ContentFile(b"x"),
                "alt": "A moose",
            }
        )

    first, second = sorted(asset.file.name for asset in MediaAsset.objects.all())
    assert first == "music/covers/my_cover.png"
    assert second.startswith("music/covers/my_cover_")
    assert (media_root / first).read_bytes() == b"x"
    assert MediaAsset.objects.filter(alt="A moose").count() == len((first, second))


def test_adding_a_file_at_the_top_level_gives_it_no_folder(media_root):
    MediaAssetRepository().add(
        {"folder": "", "name": "a.png", "content": ContentFile(b"x"), "alt": ""}
    )

    assert MediaAsset.objects.get().file.name == "a.png"
    assert (media_root / "a.png").exists()
    assert not MediaFolder.objects.exists()


def test_renaming_a_file_points_its_row_at_the_new_path():
    asset = MediaAsset.objects.create(file="a.png", alt="A moose")

    MediaAssetRepository().rename("a.png", "music/a.png")

    asset.refresh_from_db()
    assert (asset.file.name, asset.alt) == ("music/a.png", "A moose")


def test_renaming_refuses_a_path_another_file_has():
    MediaAsset.objects.create(file="a.png")
    MediaAsset.objects.create(file="music/a.png")

    with pytest.raises(MediaMoveError) as refusal:
        MediaAssetRepository().rename("a.png", "music/a.png")

    assert (refusal.value.taken, refusal.value.too_long) == (("music/a.png",), ())


def test_an_upload_named_as_an_empty_folder_gets_a_name_of_its_own(media_root):
    MediaFolderRepository().add("music")

    MediaAssetRepository().add(
        {"folder": "", "name": "music", "content": ContentFile(b"x"), "alt": ""}
    )

    name = MediaAsset.objects.get().file.name
    assert name.startswith("music_")
    assert (media_root / name).read_bytes() == b"x"
    assert not (media_root / "music").exists()


def test_listing_by_path_returns_only_the_files_at_those_paths():
    MediaAsset.objects.create(file="a.png")
    MediaAsset.objects.create(file="b.png")

    listed = MediaAssetRepository().list_all(paths=["a.png", "gone.png"])

    assert [asset.path for asset in listed] == ["a.png"]
    assert not MediaAssetRepository().list_all(paths=[])


def test_renaming_refuses_a_path_no_file_has():
    with pytest.raises(NotFoundError, match=r"gone\.png"):
        MediaAssetRepository().rename("gone.png", "music/gone.png")


def test_the_folders_are_those_added_and_those_a_file_sits_in():
    MediaAsset.objects.create(file="assets/2026/10/a.png")
    MediaAsset.objects.create(file="assets/2026/11/b.png")
    MediaAsset.objects.create(file="top.png")
    MediaFolderRepository().add("assets/2026")
    MediaFolderRepository().add("music")

    assert MediaFolderRepository().list_all() == [
        "assets",
        "assets/2026",
        "assets/2026/10",
        "assets/2026/11",
        "music",
    ]


def test_adding_a_folder_adds_the_missing_folders_above_it():
    folders = MediaFolderRepository()

    folders.add("music/covers")
    folders.add("music/live")
    folders.add("music")

    assert folders.list_all() == ["music", "music/covers", "music/live"]
    assert str(MediaFolder.objects.get(path="music/live")) == "music/live"


def test_deleting_a_folder_removes_that_folder_only():
    folders = MediaFolderRepository()
    folders.add("music/covers")

    folders.delete("music/covers")

    assert folders.list_all() == ["music"]
    with pytest.raises(NotFoundError, match="music/covers"):
        folders.delete("music/covers")
