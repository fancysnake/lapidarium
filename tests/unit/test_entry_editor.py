from unittest.mock import MagicMock

import pytest

from lapidarium.mills.editing import EntryEditorService
from lapidarium.pacts.content import (
    EntryStatus,
    FieldKind,
    MediaAssetDTO,
    NotFoundError,
    PartKind,
    TypeRole,
)
from lapidarium.pacts.editing import EntryValidationError
from tests.factories import (
    entry_data,
    entry_dto,
    field_dto,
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


def _link(role, slug, *, type_key="session"):
    return {"role": role, "target_type": type_key, "target_slug": slug}


def _errors(service, stored="", **overrides):
    """Return what saving over the entry at `stored` refuses; blank makes a new one."""
    with pytest.raises(EntryValidationError) as caught:
        service.save("session", stored, data=_data(**overrides))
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


def test_form_names_the_roles_still_needing_a_link_and_fits_stored_metadata():
    needs_song = type_dto(
        "session",
        fields=[
            field_dto("system"),
            field_dto("song", FieldKind.RELATION, target_type="song", required=True),
        ],
    )
    entries = [
        entry_dto("moose", metadata={"system": "Fate"}),
        entry_dto("elk", relations=(relation_dto("song", "ballad", type_key="song"),)),
        entry_dto("ballad", "song"),
    ]
    service, _ = _service(entries, types=[needs_song, SONG])

    assert service.form("session", "moose").required_roles == {"song"}
    assert service.form("session", "moose").fits["system"].value == "Fate"
    assert service.form("session", "elk").required_roles == frozenset()
    assert service.form("session").required_roles == {"song"}


def test_form_of_a_new_entry_has_no_entry():
    service, _ = _service([entry_dto("moose")])

    assert service.form("session").entry is None


def test_an_unknown_type_or_entry_is_not_found():
    service, _ = _service([entry_dto("moose")])

    with pytest.raises(NotFoundError):
        service.form("album")
    with pytest.raises(NotFoundError):
        service.form("session", "elk")
    with pytest.raises(NotFoundError):
        service.save("session", "elk", data=_data())


def test_a_new_entry_takes_a_free_slug_made_from_its_title():
    taken = [entry_dto("moose-in-space"), entry_dto("moose-in-space-2")]
    service, entries = _service(taken)

    slug = service.save("session", "", data=_data())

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

    slug = service.save("session", "", data=_data(title=title))

    assert slug == "a" * 253 + "-2"


def test_a_title_that_grows_in_latin_letters_still_fits_the_address_limit():
    service, entries = _service()

    slug = service.save("session", "", data=_data(title="ﬁ" * 255))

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

    assert service.save("session", "moose", data=_data()) == "moose"
    entries.rename.assert_not_called()

    assert service.save("session", "moose", data=_data(slug="elk")) == "elk"
    entries.rename.assert_called_once_with("session", "moose", to="elk")
    assert entries.save.call_args.args[0]["slug"] == "elk"


def test_built_ins_the_role_does_not_use_are_emptied():
    service, entries = _service()

    service.save("session", "", data=_data(location="Kraków", is_online=True))

    saved = entries.save.call_args.args[0]
    assert (saved["location"], saved["is_online"]) == ("", False)


def test_metadata_parts_and_files_are_checked():
    service, entries = _service(assets=[("a.png", "")])

    errors = _errors(
        service,
        metadata={},
        cover="gone.png",
        parts=[
            part_data(PartKind.IMAGE, asset="a.png"),
            part_data(PartKind.IMAGE, asset="gone.png"),
        ],
    )

    assert errors == {
        "metadata.system": ["This field is required."],
        "cover": ["This file is not among the media."],
        "parts": [
            "An image part needs alt text on its asset.",
            "The file 'gone.png' is not among the media.",
            "Session needs at least one text part.",
        ],
    }
    entries.save.assert_not_called()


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
    service.save("session", "moose", data=_data(relations=twice))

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
        service.save("project", "outer", data=data)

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
    assert service.save("session", "elk", data=_data()) == "elk"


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
