from unittest.mock import MagicMock

import pytest

from lapidarium.mills.editing import EntryEditorService
from lapidarium.pacts.content import (
    BUILTIN_DEFAULTS,
    EntryStatus,
    FieldKind,
    MediaAssetDTO,
    NotFoundError,
    PartDTO,
    PartKind,
    TypeRole,
)
from lapidarium.pacts.editing import EntryChangedError, EntryValidationError
from tests.factories import (
    FILLED_BUILTINS,
    NOW,
    entry_data,
    entry_dto,
    field_dto,
    kept_builtins,
    part_data,
    relation_dto,
    schema_service,
    type_dto,
)

SESSION = type_dto(
    "session",
    label="Session",
    allowed_parts=[PartKind.TEXT, PartKind.IMAGE],
    required_parts=[PartKind.TEXT],
    fields=[
        field_dto("system", required=True),
        field_dto("song", FieldKind.RELATION, target_type="song"),
    ],
)
SONG = type_dto("song", label="Song")
PROJECT = type_dto("project", label="Project", role=TypeRole.CONTAINER_OUTCOME)


def _service(entries=(), assets=(), *, types=(SESSION, SONG, PROJECT)):
    type_repo = MagicMock()
    type_repo.list_all.return_value = list(types)
    entry_repo = MagicMock()
    entry_repo.list_all.return_value = list(entries)
    asset_repo = MagicMock()
    asset_repo.list_all.return_value = [
        MediaAssetDTO(path=path, url=f"/media/{path}", alt=alt) for path, alt in assets
    ]
    service = EntryEditorService(
        schema=schema_service(),
        transaction=MagicMock(),
        types=type_repo,
        entries=entry_repo,
        assets=asset_repo,
    )
    return service, entry_repo


def _data(**overrides):
    defaults = {
        "title": "Moose in space",
        "status": EntryStatus.DRAFT,
        "metadata": {"system": "Fate"},
        "parts": [part_data(text="Words.")],
    }
    merged = defaults | overrides
    return entry_data(slug=merged.pop("slug", ""), **merged)


def _opened(service, slug, *, type_key="session"):
    """Return the version the form of the stored entry carries when it opens."""
    return service.form(type_key, slug).version


def _link(role, slug, *, type_key="session"):
    return {"role": role, "target_type": type_key, "target_slug": slug}


def _errors(service, stored="", **overrides):
    """Return what saving over the entry at `stored` refuses; blank makes a new one."""
    with pytest.raises(EntryValidationError) as caught:
        service.save(
            "session",
            stored,
            data=_data(**overrides),
            version=_opened(service, stored) if stored else "",
        )
    return {key: [str(m) for m in msgs] for key, msgs in caught.value.errors.items()}


def test_form_offers_the_entries_each_role_can_link_to():
    entries = [
        entry_dto("moose"),
        entry_dto("elk"),
        entry_dto("ballad", "song"),
        entry_dto("campaign", "project"),
    ]
    service, _ = _service(entries, assets=[("a.png", "A")])

    form = service.form("session", "moose")

    assert form.entry == entries[0]
    assert form.entry_type == SESSION
    assert [asset.path for asset in form.assets] == ["a.png"]
    assert form.roles == {"part_of": "part of", "related": "related", "song": "Song"}
    assert {
        role: [ref.slug for ref in refs] for role, refs in form.targets.items()
    } == {
        "part_of": ["campaign"],
        "related": ["ballad", "campaign", "elk"],
        "song": ["ballad"],
    }


def test_form_fits_stored_metadata():
    service, _ = _service([entry_dto("moose", metadata={"system": "Fate"})])

    assert service.form("session", "moose").fits["system"].value == "Fate"


def test_form_names_what_the_type_requires_and_what_is_worth_giving():
    session = type_dto(
        "session",
        allowed_parts=[PartKind.TEXT, PartKind.IMAGE],
        required_parts=[PartKind.TEXT],
        list_filters=["tag", "format"],
        fields=[
            field_dto("system", required=True),
            field_dto("online", FieldKind.BOOL, required=True),
            field_dto("format"),
            field_dto("players", show_on_card=True),
            field_dto("notes"),
            field_dto("song", FieldKind.RELATION, target_type="song", required=True),
            field_dto("sequel", FieldKind.RELATION, target_type="session"),
        ],
    )
    service, _ = _service([entry_dto("saga", "project")], types=[session, PROJECT])

    form = service.form("session")

    assert form.required == {
        "title",
        "summary",
        "parts.text",
        "metadata.system",
        "relations.song",
    }
    assert form.recommended == {
        "date",
        "cover",
        "tags",
        "metadata.format",
        "metadata.players",
        "relations.sequel",
        "relations.part_of",
    }


def test_form_recommends_by_role_and_leaves_out_what_the_type_cannot_use():
    meme = type_dto(
        "meme", allowed_parts=[PartKind.IMAGE], required_parts=[PartKind.IMAGE]
    )
    event = type_dto("event", role=TypeRole.CALENDAR)
    service, _ = _service(types=[meme, event, PROJECT])

    assert service.form("meme").recommended == {"date"}
    assert service.form("event").required == {"title", "summary", "start_at"}
    assert service.form("event").recommended == {"end_at", "location", "cover"}
    assert service.form("project").required == {"title", "summary", "outcome"}
    assert service.form("project").recommended == {"start_at", "cover"}


def test_form_of_a_new_entry_has_no_entry():
    service, _ = _service([entry_dto("moose")])

    assert service.form("session").entry is None


def test_an_unknown_type_or_entry_is_not_found():
    service, _ = _service([entry_dto("moose")])

    with pytest.raises(NotFoundError, match=r"^album"):
        service.form("album")
    with pytest.raises(NotFoundError, match=r"^session/elk$"):
        service.form("session", "elk")
    with pytest.raises(NotFoundError, match=r"^session/elk$"):
        service.save("session", "elk", data=_data(), version="")


def test_a_new_entry_takes_a_free_slug_made_from_its_title():
    taken = [entry_dto("moose-in-space"), entry_dto("moose-in-space-2")]
    service, entries = _service(taken)

    slug = service.save("session", "", data=_data(), version="")

    assert slug == "moose-in-space-3"
    saved = entries.save.call_args.args[0]
    assert (saved["type"], saved["slug"]) == ("session", "moose-in-space-3")
    assert saved["metadata"] == {"system": "Fate"}
    assert (saved["created_at"], saved["updated_at"]) == (None, None)
    entries.rename.assert_not_called()
    entries.set_relations.assert_called_once_with(
        "session", "moose-in-space-3", relations=[]
    )


def test_a_free_slug_made_from_a_long_title_fits_the_address_limit():
    title = "a" * 255
    service, _ = _service([entry_dto(title)])

    slug = service.save("session", "", data=_data(title=title), version="")

    assert slug == "a" * 253 + "-2"


def test_a_title_that_grows_in_latin_letters_still_fits_the_address_limit():
    service, entries = _service()

    slug = service.save("session", "", data=_data(title="ﬁ" * 255), version="")

    assert slug == "fi" * 127 + "f"
    assert entries.save.call_args.args[0]["slug"] == slug


def test_a_title_without_latin_letters_needs_a_typed_address():
    service, _ = _service()

    assert _errors(service, title="…") == {
        "slug": ["No address can be made from this title. Type an address."]
    }


def test_an_asked_slug_must_be_a_free_slug():
    service, _ = _service([entry_dto("moose")])

    assert _errors(service, slug="moose") == {
        "slug": ["Another entry of this type uses this address."]
    }
    assert _errors(service, slug="no way") == {
        "slug": ["Address 'no way' may hold only letters, digits, - and _."]
    }


def test_an_entry_keeps_its_slug_or_is_renamed_before_it_is_saved():
    service, entries = _service([entry_dto("moose")])

    opened = _opened(service, "moose")

    assert service.save("session", "moose", data=_data(), version=opened) == "moose"
    entries.rename.assert_not_called()

    assert (
        service.save("session", "moose", data=_data(slug="elk"), version=opened)
        == "elk"
    )
    entries.rename.assert_called_once_with("session", "moose", to="elk")
    assert entries.save.call_args.args[0]["slug"] == "elk"


@pytest.mark.parametrize("role", TypeRole)
def test_save_keeps_exactly_the_builtins_the_role_uses(role):
    service, entries = _service(types=[type_dto("thing", role=role)])

    service.save(
        "thing", "", data=_data(metadata={}, parts=[], **FILLED_BUILTINS), version=""
    )

    saved = entries.save.call_args.args[0]
    assert {key: saved[key] for key in BUILTIN_DEFAULTS} == kept_builtins(role)


def test_metadata_parts_and_files_are_checked():
    service, entries = _service(assets=[("a.png", "")])

    errors = _errors(
        service,
        status=EntryStatus.PUBLISHED,
        summary=" ",
        metadata={},
        cover="gone.png",
        parts=[
            part_data(PartKind.IMAGE, asset="a.png"),
            part_data(PartKind.IMAGE, asset="gone.png"),
        ],
    )

    assert errors == {
        "summary": ["A published entry needs a summary."],
        "metadata.system": ["This field is required."],
        "cover": ["This file is not among the media."],
        "parts": [
            "An image part needs alt text on its asset.",
            "The file 'gone.png' is not among the media.",
            "Session needs at least one text part.",
        ],
    }
    entries.save.assert_not_called()


def test_a_missing_file_does_not_stop_the_check_of_the_parts_after_it():
    service, _ = _service(assets=[("a.png", "")])

    errors = _errors(
        service,
        status=EntryStatus.PUBLISHED,
        parts=[
            part_data(PartKind.IMAGE, asset="gone.png"),
            part_data(PartKind.IMAGE, asset="a.png"),
        ],
    )

    assert errors["parts"] == [
        "The file 'gone.png' is not among the media.",
        "An image part needs alt text on its asset.",
        "Session needs at least one text part.",
    ]


def test_links_are_checked_and_repeated_ones_are_saved_once():
    stored = [
        entry_dto("moose"),
        entry_dto("draft", status=EntryStatus.DRAFT),
        entry_dto("ballad", "song"),
    ]
    service, entries = _service(stored)

    errors = _errors(
        service,
        "moose",
        status=EntryStatus.PUBLISHED,
        relations=[
            _link("related", "moose"),
            _link("related", "gone"),
            _link("related", "draft"),
            _link("part_of", "ballad", type_key="song"),
        ],
    )

    assert errors == {
        "relations": [
            "An entry cannot link to itself.",
            "There is no entry session/gone.",
            "Draft: A published entry cannot link to a draft.",
            "Ballad: Only containers can hold entries.",
        ]
    }

    twice = [_link("song", "ballad", type_key="song")] * 2
    service.save(
        "session",
        "moose",
        data=_data(relations=twice),
        version=_opened(service, "moose"),
    )

    entries.set_relations.assert_called_once_with(
        "session", "moose", relations=twice[:1]
    )


def test_a_container_cannot_become_part_of_what_it_holds():
    stored = [
        entry_dto("outer", "project"),
        entry_dto(
            "inner",
            "project",
            relations=(relation_dto("part_of", "outer", type_key="project"),),
        ),
    ]
    service, _ = _service(stored)
    data = _data(
        metadata={},
        parts=[],
        relations=[_link("part_of", "inner", type_key="project")],
        outcome="ongoing",
        status=EntryStatus.PUBLISHED,
    )

    with pytest.raises(EntryValidationError) as caught:
        service.save(
            "project",
            "outer",
            data=data,
            version=_opened(service, "outer", type_key="project"),
        )

    assert caught.value.errors == {
        "relations": ["Inner: That makes a loop of containers."]
    }


def test_an_entry_published_ones_link_to_stays_published():
    stored = [
        entry_dto("moose"),
        entry_dto("elk", relations=(relation_dto("related", "moose"),)),
    ]
    service, _ = _service(stored)

    assert _errors(service, "moose") == {
        "status": [
            (
                "Published entries link here. Unlink them first, or keep this"
                " entry published."
            )
        ]
    }
    opened = _opened(service, "elk")

    assert service.save("session", "elk", data=_data(), version=opened) == "elk"


def test_delete_removes_the_entry():
    service, entries = _service()

    service.delete("session", "moose")

    entries.delete.assert_called_once_with("session", "moose")


def test_a_syndication_link_needs_its_platform_and_its_address():
    service, entries = _service()

    errors = _errors(service, syndication=[{"platform": "Tube", "url": ""}])

    assert errors == {
        "syndication": ["Give both the platform and the address, or neither."]
    }
    entries.save.assert_not_called()


def test_a_draft_may_lack_what_its_type_requires():
    needs_song = type_dto(
        "session",
        required_parts=[PartKind.TEXT],
        fields=[
            field_dto("system", required=True),
            field_dto("song", FieldKind.RELATION, target_type="song", required=True),
        ],
    )
    service, entries = _service(types=[needs_song, SONG])

    slug = service.save(
        "session", "", data=_data(summary="", metadata={}, parts=[]), version=""
    )

    assert slug == "moose-in-space"
    saved = entries.save.call_args.args[0]
    assert (saved["summary"], saved["metadata"], saved["parts"]) == ("", {}, [])


def test_a_draft_is_still_held_to_what_it_does_give():
    service, entries = _service(assets=[("a.png", "")])

    errors = _errors(
        service,
        metadata={"system": "", "rules": "Fate"},
        parts=[part_data(PartKind.VIDEO, url="not a link")],
    )

    assert errors == {
        "metadata.rules": ["Not a field of this type."],
        "parts": [
            "Enter a full http(s) address.",
            "Session does not allow video parts.",
        ],
    }
    entries.save.assert_not_called()


def test_a_draft_of_a_calendar_type_may_lack_its_start():
    event = type_dto("event", role=TypeRole.CALENDAR)
    service, entries = _service(types=[event])

    service.save("event", "", data=_data(metadata={}, parts=[]), version="")

    assert entries.save.call_args.args[0]["start_at"] is None
    with pytest.raises(EntryValidationError) as caught:
        service.save(
            "event",
            "",
            data=_data(status=EntryStatus.PUBLISHED, metadata={}, parts=[]),
            version="",
        )
    assert caught.value.errors == {"start_at": ["This field is required."]}


def test_a_save_from_a_form_older_than_the_entry_is_refused():
    service, entries = _service([entry_dto("moose")])

    for version in ("", "stale"):
        with pytest.raises(EntryChangedError):
            service.save("session", "moose", data=_data(), version=version)

    entries.save.assert_not_called()


def test_the_version_of_a_form_follows_what_the_form_stands_on():
    def version(**overrides):
        service, _ = _service([entry_dto("moose", **overrides)])
        return _opened(service, "moose")

    opened = version()
    link = relation_dto("related", "elk")
    renamed_target = link.model_copy(
        update={"target": link.target.model_copy(update={"title": "Renamed"})}
    )

    assert opened == version()
    assert opened != version(title="Other")
    assert opened != version(
        parts=(
            PartDTO(
                kind=PartKind.TEXT,
                text="Words.",
                url="",
                asset=None,
                caption="",
                options={},
            ),
        )
    )
    assert opened != version(relations=(link,))
    assert version(relations=(link,)) != version(
        relations=(relation_dto("related", "deer"),)
    )
    assert version(relations=(link,)) == version(relations=(renamed_target,))
    assert opened == version(updated_at=NOW)


def test_the_form_of_a_new_entry_has_a_blank_version():
    service, _ = _service()

    assert not _opened(service, "")
