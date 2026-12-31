import datetime as dt
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from lapidarium.mills.content import (
    ContentExportService,
    ContentImportService,
    PageClearingImportService,
)
from lapidarium.pacts.content import (
    BUILTIN_DEFAULTS,
    BundleValidationError,
    ContentSummaryDTO,
    EntryDTO,
    EntryRefDTO,
    EntryStatus,
    EntryTypeDTO,
    FieldDefinitionDTO,
    FieldKind,
    MediaAssetDTO,
    PartDTO,
    PartKind,
    RelationDTO,
    SyndicationLinkDTO,
    TypeRole,
)
from lapidarium.pacts.site import BUTTON_SIZE, FriendDTO, LinkDTO
from lapidarium.specs import PURPOSES
from tests.factories import (
    FILLED_BUILTINS,
    entry_data,
    entry_dto,
    field_data,
    kept_builtins,
    part_data,
    png,
    profile_data,
    profile_dto,
    ref_dto,
    schema_service,
    showcase_data,
    showcase_dto,
    type_data,
)

NOW = dt.datetime(2026, 10, 2, 12, tzinfo=dt.UTC)
ROOT = Path("/export")
COVER = MediaAssetDTO(path="assets/moose.png", url="/m/moose.png", alt="Moose")
PHOTO = MediaAssetDTO(path="assets/me.png", url="/m/me.png", alt="Me")
BUTTON = MediaAssetDTO(path="assets/me-88.png", url="/m/me-88.png", alt="")
ADA_BUTTON = MediaAssetDTO(path="assets/ada-88.png", url="/m/ada-88.png", alt="")


def _bundle(**overrides):
    return {
        "profile": None,
        "links": [],
        "friends": [],
        "showcases": [],
        "types": [type_data()],
        "entries": [entry_data()],
        "assets": [],
        **overrides,
    }


def _type_dto():
    return EntryTypeDTO(
        **{
            **type_data(tint="#eeeeee"),
            "fields": (
                FieldDefinitionDTO(**field_data("system", FieldKind.TEXT, choices=())),
            ),
        }
    )


def _entry_dto():
    container = EntryRefDTO(
        type_key="project",
        route="projects",
        has_detail_page=True,
        slug="saga",
        title="Saga",
        status="published",
    )
    return EntryDTO(
        type_key="session",
        route="sessions",
        has_detail_page=True,
        slug="moose",
        title="Moose",
        summary="One sentence.",
        date=dt.date(2026, 3, 14),
        start_at=None,
        end_at=None,
        location="",
        is_online=False,
        external_url="",
        status=EntryStatus.PUBLISHED,
        featured=True,
        hide_from_whats_new=False,
        license="",
        outcome="",
        cover=COVER,
        tags=("sci-fi",),
        metadata={"system": "Mothership"},
        parts=(
            PartDTO(
                kind=PartKind.TEXT,
                text="AAR",
                url="",
                asset=None,
                caption="",
                options={},
            ),
            PartDTO(
                kind=PartKind.IMAGE,
                text="",
                url="",
                asset=COVER,
                caption="It",
                options={},
            ),
        ),
        relations=(RelationDTO(role="part_of", target=container),),
        syndication=(SyndicationLinkDTO(platform="youtube", url="https://youtu.be/x"),),
        created_at=NOW,
        updated_at=NOW,
    )


@pytest.fixture(name="repos")
def repos_fixture():
    repos = MagicMock()
    repos.profile.get.return_value = profile_dto(
        handle="@mira",
        tagline="GM",
        photo=PHOTO,
        button=BUTTON,
        friends_title="Table friends",
        friends_intro="People I play with.",
    )
    repos.profile.list_links.return_value = [
        LinkDTO(platform="itch", url="https://mira.itch.io", label="itch")
    ]
    repos.profile.list_friends.return_value = [
        FriendDTO(name="Ada", url="https://ada.example.org", button=ADA_BUTTON),
        FriendDTO(name="Bo", url="https://bo.example.org", button=None),
    ]
    repos.types.list_all.return_value = [_type_dto()]
    repos.types.roles_in_use.return_value = {}
    repos.entries.list_published.return_value = [_entry_dto()]
    repos.entries.list_showcases.return_value = [
        showcase_dto(
            "Start here",
            hidden=True,
            entries=(ref_dto("moose"), ref_dto("draft", status=EntryStatus.DRAFT)),
        )
    ]
    repos.assets.read.side_effect = lambda path: path.encode()
    return repos


def _export_service(repos):
    return ContentExportService(
        types=repos.types,
        entries=repos.entries,
        assets=repos.assets,
        profile=repos.profile,
        store=repos.store,
    )


def _import_service(repos):
    return ContentImportService(
        schema=schema_service(),
        transaction=repos.transaction,
        types=repos.types,
        entries=repos.entries,
        assets=repos.assets,
        profile=repos.profile,
        store=repos.store,
    )


def test_export_writes_published_content_and_the_assets_it_uses(repos):
    summary = _export_service(repos).export(ROOT)

    assert summary == ContentSummaryDTO(types=1, entries=1, assets=4)
    repos.store.write.assert_called_once_with(
        ROOT,
        {
            "profile": {
                "name": "Mira",
                "handle": "@mira",
                "tagline": "GM",
                "photo": "assets/me.png",
                "bio": "",
                "email": "mira@example.com",
                "button": "assets/me-88.png",
                "friends_title": "Table friends",
                "friends_intro": "People I play with.",
            },
            "links": [
                {"platform": "itch", "url": "https://mira.itch.io", "label": "itch"}
            ],
            "friends": [
                {
                    "name": "Ada",
                    "url": "https://ada.example.org",
                    "button": "assets/ada-88.png",
                },
                {"name": "Bo", "url": "https://bo.example.org", "button": ""},
            ],
            "showcases": [
                showcase_data("Start here", hidden=True, entries=[("session", "moose")])
            ],
            "types": [
                {
                    **type_data(tint="#eeeeee"),
                    "fields": [field_data("system", FieldKind.TEXT)],
                }
            ],
            "entries": [
                entry_data(
                    date=dt.date(2026, 3, 14),
                    featured=True,
                    cover="assets/moose.png",
                    tags=["sci-fi"],
                    metadata={"system": "Mothership"},
                    parts=[
                        {
                            "kind": PartKind.TEXT,
                            "text": "AAR",
                            "url": "",
                            "asset": "",
                            "caption": "",
                            "options": {},
                        },
                        {
                            "kind": PartKind.IMAGE,
                            "text": "",
                            "url": "",
                            "asset": "assets/moose.png",
                            "caption": "It",
                            "options": {},
                        },
                    ],
                    relations=[
                        {
                            "role": "part_of",
                            "target_type": "project",
                            "target_slug": "saga",
                        }
                    ],
                    syndication=[{"platform": "youtube", "url": "https://youtu.be/x"}],
                    created_at=NOW,
                    updated_at=NOW,
                )
            ],
            "assets": [
                {
                    "path": "assets/ada-88.png",
                    "alt": "",
                    "content": b"assets/ada-88.png",
                },
                {"path": "assets/me-88.png", "alt": "", "content": b"assets/me-88.png"},
                {"path": "assets/me.png", "alt": "Me", "content": b"assets/me.png"},
                {
                    "path": "assets/moose.png",
                    "alt": "Moose",
                    "content": b"assets/moose.png",
                },
            ],
        },
    )


def test_export_without_a_profile(repos):
    repos.profile.get.return_value = None
    repos.profile.list_friends.return_value = []
    repos.entries.list_published.return_value = []

    summary = _export_service(repos).export(ROOT)

    assert summary == ContentSummaryDTO(types=1, entries=0, assets=0)
    bundle = repos.store.write.call_args.args[1]
    assert bundle["profile"] is None
    assert bundle["assets"] == []


@pytest.mark.parametrize("role", TypeRole)
def test_export_keeps_exactly_the_builtins_the_role_uses(repos, role):
    repos.types.list_all.return_value = [_type_dto().model_copy(update={"role": role})]
    repos.entries.list_published.return_value = [
        _entry_dto().model_copy(update=FILLED_BUILTINS)
    ]

    _export_service(repos).export(ROOT)

    (entry,) = repos.store.write.call_args.args[1]["entries"]
    assert {key: entry[key] for key in BUILTIN_DEFAULTS} == kept_builtins(role)
    assert not schema_service().check_builtins(role, entry)


def test_export_refuses_a_published_link_to_a_draft(repos):
    draft = EntryRefDTO(
        type_key="session",
        route="sessions",
        has_detail_page=True,
        slug="draft",
        title="D",
        status="draft",
    )
    entry = _entry_dto()
    repos.entries.list_published.return_value = [
        entry.model_copy(
            update={
                "relations": (
                    *entry.relations,
                    RelationDTO(role="related", target=draft),
                )
            }
        )
    ]

    with pytest.raises(BundleValidationError) as caught:
        _export_service(repos).export(ROOT)

    assert caught.value.errors == {
        "content/session/moose.md": ["Links to the draft session/draft."]
    }
    repos.store.write.assert_not_called()


def test_import_saves_everything_in_one_transaction(repos):
    profile = profile_data(photo="assets/me.png")
    friends = [{"name": "Ada", "url": "https://ada.example.org", "button": ""}]
    asset = {"path": "assets/me.png", "alt": "Me", "content": b"png"}
    project = type_data("project", role=TypeRole.CONTAINER_OUTCOME, tint="#f0f0f0")
    session = type_data(
        fields=[
            field_data("players", FieldKind.NUMBER),
            field_data("inspired_by", FieldKind.RELATION, target_type="session"),
        ]
    )
    moose = entry_data(
        metadata={"players": 4.0},
        relations=[
            {"role": "part_of", "target_type": "project", "target_slug": "saga"}
        ],
    )
    saga = entry_data("saga", "project", outcome="ongoing")
    showcases = [showcase_data(entries=[("project", "saga"), ("session", "moose")])]
    repos.store.read.return_value = _bundle(
        profile=profile,
        links=[{"platform": "itch", "url": "https://x.itch.io", "label": "itch"}],
        friends=friends,
        showcases=showcases,
        types=[session, project],
        entries=[moose, saga],
        assets=[asset],
    )

    summary = _import_service(repos).import_from(ROOT)

    assert summary == ContentSummaryDTO(types=2, entries=2, assets=1)
    repos.store.read.assert_called_once_with(ROOT)
    repos.transaction.atomic.assert_called_once_with()
    repos.assets.save.assert_called_once_with(asset)
    repos.assets.write.assert_not_called()
    for call in repos.transaction.on_commit.call_args_list:
        call.args[0]()
    repos.assets.write.assert_called_once_with("assets/me.png", content=b"png")
    repos.types.save_all.assert_called_once_with(
        [{**session, "tint": "#ede8f4"}, project]
    )
    assert [c.args[0] for c in repos.entries.save.call_args_list] == [
        {**moose, "metadata": {"players": 4}},
        saga,
    ]
    assert [(c.args, c.kwargs) for c in repos.entries.set_relations.call_args_list] == [
        (("session", "moose"), {"relations": moose["relations"]}),
        (("project", "saga"), {"relations": []}),
    ]
    repos.profile.save.assert_called_once_with(profile)
    repos.profile.replace_links.assert_called_once_with(
        [{"platform": "itch", "url": "https://x.itch.io", "label": "itch"}]
    )
    repos.profile.replace_friends.assert_called_once_with(friends)
    repos.entries.replace_showcases.assert_called_once_with(showcases)


def test_import_refuses_a_role_change_on_a_type_with_entries(repos):
    repos.types.roles_in_use.return_value = {"session": TypeRole.CALENDAR}
    repos.store.read.return_value = _bundle()

    with pytest.raises(BundleValidationError) as caught:
        _import_service(repos).import_from(ROOT)

    assert caught.value.errors == {
        "types/session.yaml": [
            "Role cannot change from calendar to thing: the type has entries."
        ]
    }
    repos.transaction.atomic.assert_not_called()


def test_import_keeps_the_role_of_a_type_with_entries(repos):
    repos.types.roles_in_use.return_value = {"session": TypeRole.THING}
    repos.store.read.return_value = _bundle()

    _import_service(repos).import_from(ROOT)

    repos.types.save_all.assert_called_once()


def test_import_refuses_showcase_entries_missing_from_the_bundle(repos):
    showcases = [showcase_data("Start", entries=[("session", "moose"), ("song", "x")])]
    repos.store.read.return_value = _bundle(showcases=showcases)

    with pytest.raises(BundleValidationError) as caught:
        _import_service(repos).import_from(ROOT)

    assert caught.value.errors == {
        "showcases.yaml": ["Showcase 'Start': song/x is not among the entries."]
    }
    repos.transaction.atomic.assert_not_called()


def test_import_refuses_an_entry_listed_twice_in_one_showcase(repos):
    showcases = [
        showcase_data("Start", entries=[("session", "moose"), ("session", "moose")]),
        showcase_data("Again", entries=[("session", "moose")]),
    ]
    repos.store.read.return_value = _bundle(showcases=showcases)

    with pytest.raises(BundleValidationError) as caught:
        _import_service(repos).import_from(ROOT)

    assert caught.value.errors == {
        "showcases.yaml": ["Showcase 'Start': session/moose is listed twice."]
    }
    repos.transaction.atomic.assert_not_called()


def test_import_refuses_buttons_missing_from_the_assets(repos):
    profile = profile_data(photo="assets/me.png", button="assets/me-88.png")
    friends = [
        {"name": "Ada", "url": "https://ada.example.org", "button": "assets/a.png"},
        {"name": "Bo", "url": "https://bo.example.org", "button": ""},
    ]
    repos.store.read.return_value = _bundle(profile=profile, friends=friends)

    with pytest.raises(BundleValidationError) as caught:
        _import_service(repos).import_from(ROOT)

    assert caught.value.errors == {
        "profile.yaml": [
            "Photo is not among the assets.",
            "Button is not among the assets.",
            "Button of 'Ada' is not among the assets.",
        ]
    }
    repos.transaction.atomic.assert_not_called()


def test_import_refuses_buttons_that_are_not_88_by_31(repos):
    friends = [
        {"name": "Ada", "url": "https://ada.example.org", "button": "assets/a.svg"},
        {"name": "Bo", "url": "https://bo.example.org", "button": "assets/bo.png"},
        {"name": "Cy", "url": "https://cy.example.org", "button": "assets/cy.ppm"},
    ]
    assets = [
        {"path": "assets/me.png", "alt": "", "content": png((100, 40))},
        {"path": "assets/a.svg", "alt": "", "content": b"<svg/>"},
        {"path": "assets/bo.png", "alt": "", "content": png(BUTTON_SIZE)},
        {"path": "assets/cy.ppm", "alt": "", "content": b"P6\n88 31\n0\n"},
    ]
    repos.store.read.return_value = _bundle(
        profile=profile_data(button="assets/me.png"), friends=friends, assets=assets
    )

    with pytest.raises(BundleValidationError) as caught:
        _import_service(repos).import_from(ROOT)

    assert caught.value.errors == {
        "profile.yaml": [
            "Button is not an 88x31 image.",
            "Button of 'Ada' is not an 88x31 image.",
            "Button of 'Cy' is not an 88x31 image.",
        ]
    }
    repos.transaction.atomic.assert_not_called()


def test_import_refuses_link_and_friend_urls_that_are_not_http(repos):
    links = [{"platform": "x", "url": "javascript:alert(1)", "label": "X"}]
    friends = [{"name": "Ada", "url": "ada.example.org", "button": ""}]
    repos.store.read.return_value = _bundle(links=links, friends=friends)

    with pytest.raises(BundleValidationError) as caught:
        _import_service(repos).import_from(ROOT)

    assert caught.value.errors == {
        "profile.yaml": [
            "Link 'X': Enter a full http(s) address.",
            "Friend 'Ada': Enter a full http(s) address.",
        ]
    }
    repos.transaction.atomic.assert_not_called()


def test_import_rejects_entries_of_unknown_types(repos):
    repos.store.read.return_value = _bundle(entries=[entry_data(entry_type="song")])

    with pytest.raises(BundleValidationError) as caught:
        _import_service(repos).import_from(ROOT)

    assert caught.value.errors == {"content/song/moose.md": ["Unknown type 'song'."]}
    repos.transaction.atomic.assert_not_called()


def test_import_refuses_commas_in_individual_tag_names(repos):
    repos.store.read.return_value = _bundle(
        entries=[entry_data(tags=["jazz", "rock, roll", "soul, funk"])]
    )

    with pytest.raises(BundleValidationError) as caught:
        _import_service(repos).import_from(ROOT)

    assert caught.value.errors == {
        "content/session/moose.md": [
            "Tag 'rock, roll' contains a comma.",
            "Tag 'soul, funk' contains a comma.",
        ]
    }
    repos.transaction.atomic.assert_not_called()


def test_import_reports_every_problem_by_file(repos):
    session = type_data(
        colour="#999999",
        route="contact",
        required_parts=[PartKind.TEXT],
        fields=[field_data("players", FieldKind.NUMBER, required=True)],
    )
    entry = entry_data(
        location="Poznań",
        cover="assets/gone.png",
        metadata={"players": "four"},
        parts=[
            {
                "kind": PartKind.IMAGE,
                "text": "",
                "url": "",
                "asset": "assets/gone.png",
                "caption": "",
                "options": {},
            },
            {
                "kind": PartKind.IMAGE,
                "text": "",
                "url": "",
                "asset": "assets/blank.png",
                "caption": "",
                "options": {},
            },
        ],
        relations=[
            {"role": "related", "target_type": "session", "target_slug": "nope"},
            {"role": "part_of", "target_type": "session", "target_slug": "other"},
        ],
    )
    repos.store.read.return_value = _bundle(
        profile=profile_data(photo="assets/missing.png"),
        types=[session],
        entries=[entry, entry_data("other", parts=[])],
        assets=[{"path": "assets/blank.png", "alt": "", "content": b""}],
    )

    with pytest.raises(BundleValidationError) as caught:
        _import_service(repos).import_from(ROOT)

    assert caught.value.errors == {
        "types/session.yaml": [
            "Contrast with the page background is 2.85:1, needs 4.5:1.",
            "Contrast with the tint is 2.57:1, needs 4.5:1.",
            "/contact/ belongs to the contact page.",
        ],
        "content/session/moose.md": [
            "metadata.players: Expected a number.",
            "location: Not used by the thing role.",
            "Cover 'assets/gone.png' is not among the assets.",
            "Asset 'assets/gone.png' is not among the assets.",
            "An image part needs alt text on its asset.",
            "Session needs at least one text part.",
            "Relation to missing session/nope.",
            "Relation to session/other: Only containers can hold entries.",
        ],
        "content/session/other.md": [
            "metadata.players: This field is required.",
            "Session needs at least one text part.",
        ],
        "profile.yaml": ["Photo is not among the assets."],
    }
    assert "profile.yaml: Photo is not among the assets." in str(caught.value)


def _relation(role, target_slug, *, target_type="session"):
    return {"role": role, "target_type": target_type, "target_slug": target_slug}


def test_import_holds_relations_to_the_relation_rules(repos):
    project = type_data("project", role=TypeRole.CONTAINER_OUTCOME, tint="#f0f0f0")
    session = type_data(
        fields=[
            field_data(
                "inspired_by", FieldKind.RELATION, target_type="session", required=True
            )
        ]
    )
    repos.store.read.return_value = _bundle(
        types=[session, project],
        entries=[
            entry_data(
                relations=[
                    _relation("related", "draft"),
                    _relation("inspired_by", "saga", target_type="project"),
                    _relation("sequel_of", "other"),
                    _relation("related", "moose"),
                ]
            ),
            entry_data("draft", status=EntryStatus.DRAFT),
            entry_data("other", relations=[_relation("inspired_by", "draft")]),
            entry_data(
                "saga",
                "project",
                outcome="ongoing",
                relations=[_relation("part_of", "arc", target_type="project")],
            ),
            entry_data(
                "arc",
                "project",
                outcome="ongoing",
                relations=[_relation("part_of", "saga", target_type="project")],
            ),
        ],
    )

    with pytest.raises(BundleValidationError) as caught:
        _import_service(repos).import_from(ROOT)

    assert caught.value.errors == {
        "content/session/moose.md": [
            "Relation to session/draft: A published entry cannot link to a draft.",
            "Relation to project/saga: Inspired_By cannot link to a Project.",
            "Relation to session/other: Unknown relation role 'sequel_of'.",
            "Relation to itself.",
        ],
        "content/session/other.md": [
            "Relation to session/draft: A published entry cannot link to a draft."
        ],
        "content/project/saga.md": [
            "Relation to project/arc: That makes a loop of containers."
        ],
        "content/project/arc.md": [
            "Relation to project/saga: That makes a loop of containers."
        ],
    }
    repos.transaction.atomic.assert_not_called()


def test_import_refuses_keys_and_slugs_that_are_not_file_names(repos):
    repos.store.read.return_value = _bundle(
        types=[type_data("../x"), type_data()], entries=[entry_data("../../evil")]
    )

    with pytest.raises(BundleValidationError) as caught:
        _import_service(repos).import_from(ROOT)

    assert caught.value.errors == {
        "types/../x.yaml": ["Key '../x' may hold only letters, digits, - and _."],
        "content/session/../../evil.md": [
            "Slug '../../evil' may hold only letters, digits, - and _."
        ],
    }
    repos.transaction.atomic.assert_not_called()


def test_import_refuses_list_filters_the_type_cannot_offer(repos):
    repos.store.read.return_value = _bundle(
        types=[type_data(list_filters=["year", "system", "gone"])], entries=[]
    )

    with pytest.raises(BundleValidationError) as caught:
        _import_service(repos).import_from(ROOT)

    assert caught.value.errors == {
        "types/session.yaml": [
            "List filter 'system' is neither year, tag nor one of the fields.",
            "List filter 'gone' is neither year, tag nor one of the fields.",
        ]
    }
    repos.transaction.atomic.assert_not_called()


def test_import_accepts_the_types_the_purposes_suggest(repos):
    suggested = [
        type_data(
            purpose.key,
            label=purpose.label,
            label_plural=purpose.label_plural,
            route=purpose.route,
            role=purpose.role,
            fields=[field_data(f.key, f.kind, label=f.label) for f in purpose.fields],
        )
        for purpose in PURPOSES
    ]
    repos.store.read.return_value = _bundle(types=suggested, entries=[])

    _import_service(repos).import_from(ROOT)

    saved = repos.types.save_all.call_args.args[0]
    assert [(t["key"], t["role"]) for t in saved] == [
        (purpose.key, purpose.role) for purpose in PURPOSES
    ]
    assert len({t["route"] for t in saved}) == len(PURPOSES)


def test_demos_come_from_the_store(repos):
    repos.store.demo_names.return_value = ("dev", "ttrpg")
    repos.store.read_demo.return_value = _bundle(types=[], entries=[])
    service = _import_service(repos)

    assert service.demo_names() == ("dev", "ttrpg")
    assert service.load_demo("dev") == ContentSummaryDTO(types=0, entries=0, assets=0)
    repos.store.read_demo.assert_called_once_with("dev")
    repos.profile.save.assert_not_called()


def test_seeding_a_demo_writes_files_inside_the_transaction(repos):
    asset = {"path": "assets/me.png", "alt": "Me", "content": b"png"}
    repos.store.read_demo.return_value = _bundle(types=[], entries=[], assets=[asset])

    summary = _import_service(repos).seed_demo("dev")

    assert summary == ContentSummaryDTO(types=0, entries=0, assets=1)
    repos.store.read_demo.assert_called_once_with("dev")
    repos.assets.write.assert_called_once_with("assets/me.png", content=b"png")
    repos.transaction.on_commit.assert_not_called()


@pytest.mark.parametrize(
    ("method", "source"),
    (("import_from", ROOT), ("load_demo", "dev"), ("seed_demo", "dev")),
)
def test_every_import_clears_the_pages_on_commit(method, source):
    content_import, transaction, pages = MagicMock(), MagicMock(), MagicMock()
    service = PageClearingImportService(
        content_import=content_import, transaction=transaction, pages=pages
    )

    summary = getattr(service, method)(source)

    assert summary == getattr(content_import, method).return_value
    getattr(content_import, method).assert_called_once_with(source)
    transaction.on_commit.assert_called_once_with(pages.clear)


def test_demo_names_come_from_the_wrapped_import():
    content_import, transaction = MagicMock(), MagicMock()
    service = PageClearingImportService(
        content_import=content_import, transaction=transaction, pages=MagicMock()
    )

    assert service.demo_names() == content_import.demo_names.return_value
    transaction.on_commit.assert_not_called()


def test_export_leaves_a_missing_cover_photo_and_button_blank(repos):
    repos.profile.get.return_value = profile_dto()
    repos.entries.list_published.return_value = [entry_dto()]

    _export_service(repos).export(ROOT)

    bundle = repos.store.write.call_args.args[1]
    cover = bundle["entries"][0]["cover"]
    assert (cover, bundle["profile"]["photo"], bundle["profile"]["button"]) == (
        "",
        "",
        "",
    )


def test_import_checks_the_entries_after_one_of_an_unknown_type(repos):
    repos.store.read.return_value = _bundle(
        entries=[
            entry_data(entry_type="song"),
            entry_data("other", cover="assets/gone.png"),
        ]
    )

    with pytest.raises(BundleValidationError) as caught:
        _import_service(repos).import_from(ROOT)

    assert caught.value.errors == {
        "content/song/moose.md": ["Unknown type 'song'."],
        "content/session/other.md": [
            "Cover 'assets/gone.png' is not among the assets."
        ],
    }


def test_import_accepts_a_part_without_an_asset(repos):
    entry = entry_data(parts=[part_data(text="AAR")])
    repos.store.read.return_value = _bundle(entries=[entry])

    _import_service(repos).import_from(ROOT)

    [saved] = [c.args[0] for c in repos.entries.save.call_args_list]
    assert saved["parts"] == entry["parts"]


def test_import_lets_a_draft_lack_what_its_type_requires(repos):
    session = type_data(
        required_parts=[PartKind.TEXT],
        fields=[
            field_data("system", required=True),
            field_data(
                "inspired_by", FieldKind.RELATION, target_type="session", required=True
            ),
        ],
    )
    event = type_data("event", role=TypeRole.CALENDAR, tint="#f0f0f0")
    repos.store.read.return_value = _bundle(
        types=[session, event],
        entries=[
            entry_data("draft", status=EntryStatus.DRAFT, summary=""),
            entry_data("later", "event", status=EntryStatus.DRAFT),
            entry_data("now", "event"),
            entry_data("moose"),
        ],
    )

    with pytest.raises(BundleValidationError) as caught:
        _import_service(repos).import_from(ROOT)

    assert caught.value.errors == {
        "content/session/moose.md": [
            "metadata.system: This field is required.",
            "Session needs at least one text part.",
            "Link at least one entry as: Inspired_By.",
        ],
        "content/event/now.md": ["start_at: This field is required."],
    }
