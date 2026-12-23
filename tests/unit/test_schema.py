import datetime as dt

import pytest

from lapidarium.mills.schema import lighten, url_host
from lapidarium.pacts.content import (
    FIELD_DEFAULTS,
    EntryTypeDTO,
    FieldDefinitionDTO,
    FieldKind,
    PartKind,
    RelationEndDTO,
    TypeRole,
)
from lapidarium.pacts.theme import SchemeColoursDTO
from lapidarium.specs import CONTRAST_FLOOR
from tests.factories import builtins, english, marked, part_data, schema_service

WHITE = "#ffffff"
BLACK = "#000000"


def _field(key, kind, **overrides):
    defaults = {"label": key.title(), **FIELD_DEFAULTS}
    return FieldDefinitionDTO(key=key, kind=kind, **(defaults | overrides))


def _type(*fields, allowed=(PartKind.TEXT,), required=()):
    return EntryTypeDTO(
        key="session",
        label="Session",
        label_plural="Sessions",
        route="sessions",
        colour=BLACK,
        tint="",
        icon="",
        order=0,
        in_menu=True,
        role=TypeRole.THING,
        allowed_parts=allowed,
        required_parts=required,
        door_enabled=False,
        door_label="",
        door_pick="latest",
        door_min_entries=1,
        list_filters=(),
        has_detail_page=True,
        fields=fields,
    )


URLS = {
    "admin_url": "back-office/staff/",
    "media_url": "/media/",
    "static_url": "https://cdn.example.com/cdn/",
}


@pytest.fixture(name="schema")
def schema_fixture():
    return schema_service(**URLS)


@pytest.mark.parametrize(
    "case",
    (
        (TypeRole.THING, builtins(date=dt.date(2026, 1, 1)), {}),
        (
            TypeRole.THING,
            builtins(location="Poznań", is_online=True),
            {
                "location": "Not used by the thing role.",
                "is_online": "Not used by the thing role.",
            },
        ),
        (
            TypeRole.CALENDAR,
            builtins(location="Poznań"),
            {"start_at": "This field is required."},
        ),
        (
            TypeRole.CALENDAR,
            builtins(
                start_at=dt.datetime(2026, 6, 2, tzinfo=dt.UTC),
                end_at=dt.datetime(2026, 6, 1, tzinfo=dt.UTC),
            ),
            {"end_at": "Ends before it starts."},
        ),
        (
            TypeRole.CONTAINER_OUTCOME,
            builtins(date=dt.date(2026, 1, 1)),
            {
                "date": "Not used by the container_outcome role.",
                "outcome": "This field is required.",
            },
        ),
        (
            TypeRole.CONTAINER_TIMESPAN,
            builtins(start_at=dt.datetime(2021, 1, 1, tzinfo=dt.UTC)),
            {},
        ),
        (TypeRole.CONTAINER_SECTION, builtins(), {}),
        (
            TypeRole.CONTAINER_SECTION,
            builtins(
                outcome="ongoing", start_at=dt.datetime(2021, 1, 1, tzinfo=dt.UTC)
            ),
            {
                "outcome": "Not used by the container_section role.",
                "start_at": "Not used by the container_section role.",
            },
        ),
    ),
)
def test_check_builtins(schema, case):
    role, values, errors = case

    assert schema.check_builtins(role, values) == errors


@pytest.mark.parametrize(
    "case",
    (
        (part_data(PartKind.TEXT, text="AAR"), None, []),
        (part_data(PartKind.TEXT, text="  "), None, ["A text part needs text."]),
        (part_data(PartKind.VIDEO), None, ["A video part needs a URL."]),
        (part_data(PartKind.LINK, url="https://a.example"), None, []),
        (part_data(PartKind.AUDIO), None, ["An audio part needs a URL or a file."]),
        (part_data(PartKind.AUDIO, asset="assets/a.ogg"), "", []),
        (part_data(PartKind.FILE), None, ["The file part needs an uploaded file."]),
        (
            part_data(PartKind.IMAGE, asset="assets/a.png"),
            "",
            ["An image part needs alt text on its asset."],
        ),
        (part_data(PartKind.IMAGE, asset="assets/a.png"), "A moose", []),
        (
            part_data(PartKind.LINK, url="itch.io"),
            None,
            ["Enter a full http(s) address."],
        ),
    ),
)
def test_check_part(schema, case):
    part, alt, errors = case

    assert schema.check_part(part, alt) == errors


def test_check_part_kinds(schema):
    entry_type = _type(
        allowed=(PartKind.TEXT, PartKind.VIDEO), required=(PartKind.TEXT,)
    )

    assert schema.check_part_kinds(entry_type, [PartKind.TEXT]) == []
    assert schema.check_part_kinds(entry_type, [PartKind.IMAGE], complete=False) == [
        "Session does not allow image parts."
    ]
    assert schema.check_part_kinds(
        entry_type, [PartKind.IMAGE, PartKind.IMAGE, PartKind.VIDEO]
    ) == [
        "Session does not allow image parts.",
        "Session needs at least one text part.",
    ]


SESSION = _type(_field("inspired_by", FieldKind.RELATION, target_type="session"))
PROJECT = _type().model_copy(
    update={"key": "project", "label": "Project", "role": TypeRole.CONTAINER_OUTCOME}
)
WIKI = _type().model_copy(
    update={"key": "wiki", "label": "Wiki", "role": TypeRole.CONTAINER_SECTION}
)


def _end(entry_type, status="published"):
    return RelationEndDTO(entry_type=entry_type, status=status)


@pytest.mark.parametrize(
    "case",
    (
        ("part_of", _end(PROJECT), []),
        ("part_of", _end(WIKI), []),
        ("part_of", _end(SESSION), ["Only containers can hold entries."]),
        ("related", _end(SESSION), []),
        ("inspired_by", _end(SESSION), []),
        ("inspired_by", _end(PROJECT), ["Inspired_By cannot link to a Project."]),
        ("sequel_of", _end(SESSION), ["Unknown relation role 'sequel_of'."]),
        ("sequel_of", _end(SESSION, "draft"), ["Unknown relation role 'sequel_of'."]),
        (
            "related",
            _end(SESSION, "draft"),
            ["A published entry cannot link to a draft."],
        ),
    ),
)
def test_check_relation(schema, case):
    role, target, errors = case

    assert schema.check_relation(role, source=_end(SESSION), target=target) == errors


def test_relation_roles_are_the_built_ins_then_the_relation_fields(schema):
    entry_type = _type(
        _field("inspired_by", FieldKind.RELATION, target_type="session"),
        _field("system", FieldKind.TEXT),
    )

    assert list(schema.relation_roles(entry_type).items()) == [
        ("part_of", "part of"),
        ("related", "related"),
        ("inspired_by", "Inspired_By"),
    ]


def test_check_relation_lets_drafts_link_anywhere(schema):
    source, target = _end(SESSION, "draft"), _end(SESSION, "draft")

    assert schema.check_relation("related", source=source, target=target) == []


def test_check_loop_walks_the_part_of_chain(schema):
    part_of = {"arc": ["saga"], "saga": ["campaign"]}

    def containers(keys):
        return [c for key in keys for c in part_of.get(key, ())]

    loop = ["That makes a loop of containers."]
    assert (
        schema.check_loop(
            "part_of", entry="campaign", target="arc", containers=containers
        )
        == loop
    )
    assert (
        schema.check_loop("part_of", entry="arc", target="arc", containers=containers)
        == loop
    )
    assert (
        schema.check_loop(
            "part_of", entry="arc", target="campaign", containers=containers
        )
        == []
    )
    assert (
        schema.check_loop(
            "related", entry="campaign", target="arc", containers=containers
        )
        == []
    )


def test_check_relation_roles_wants_required_fields_linked(schema):
    entry_type = _type(
        _field("inspired_by", FieldKind.RELATION, required=True),
        _field("sequel_of", FieldKind.RELATION, required=True),
        _field("system", FieldKind.TEXT, required=True),
    )

    assert schema.check_relation_roles(entry_type, ["part_of"]) == [
        "Link at least one entry as: Inspired_By, Sequel_Of."
    ]
    assert schema.check_relation_roles(entry_type, ["inspired_by", "sequel_of"]) == []


def test_derive_tint_is_a_light_mix_with_the_background(schema):
    assert schema.derive_tint(BLACK) == "#e0e0e0"


def _english(checked):
    return {setting: english(errors) for setting, errors in checked.items()}


def test_check_type_files_each_error_under_its_setting(schema):
    entry_type = _type(required=(PartKind.VIDEO,)).model_copy(
        update={
            "key": "no good",
            "tint": "#ffffff",
            "route": "about",
            "list_filters": ("year", "mood"),
        }
    )

    assert _english(schema.check_type(entry_type)) == {
        "key": ["Key 'no good' may hold only letters, digits, - and _."],
        "route": ["/about/ belongs to the about page."],
        "list_filters": [
            "List filter 'mood' is neither year, tag nor one of the fields."
        ],
        "required_parts": ["Required parts must be allowed."],
    }


def test_a_type_error_translates_its_template_and_the_values_it_names(schema):
    entry_type = _type(required=(PartKind.VIDEO,)).model_copy(
        update={
            "key": "no good",
            "colour": "#999999",
            "tint": "#999999",
            "route": "about",
            "list_filters": ("mood",),
        }
    )

    errors = schema.check_type(entry_type)

    assert {
        setting: [message.translated(marked) for message in messages]
        for setting, messages in errors.items()
    } == {
        "key": ["<<Key> 'no good' may hold only letters, digits, - and _.>"],
        "colour": [
            "<Contrast with the <page background> is 2.85:1, needs 4.5:1.>",
            "<Contrast with the <tint> is 1.00:1, needs 4.5:1.>",
        ],
        "route": ["</about/ belongs to <the about page>.>"],
        "list_filters": [
            "<List filter 'mood' is neither year, tag nor one of the fields.>"
        ],
        "required_parts": ["<Required parts must be allowed.>"],
    }


def _coloured(schema, colour, *, tint=None):
    colours = {"colour": colour, "tint": tint or schema.derive_tint(colour)}
    return _type().model_copy(update=colours)


def test_check_type_colour_contrast(schema):
    assert schema.check_type(_coloured(schema, "#6b3fa0")) == {}
    contrast = schema.check_type(_coloured(schema, "#999999", tint="#999999"))
    assert _english(contrast) == {
        "colour": [
            "Contrast with the page background is 2.85:1, needs 4.5:1.",
            "Contrast with the tint is 1.00:1, needs 4.5:1.",
        ]
    }


def test_check_type_covers_a_surface_that_differs_from_the_background():
    schema = schema_service(
        colours=SchemeColoursDTO(background=WHITE, surface="#c0c0c0"), **URLS
    )

    errors = schema.check_type(_coloured(schema, "#6b3fa0"))

    assert _english(errors) == {
        "colour": ["Contrast with the surface is 4.06:1, needs 4.5:1."]
    }
    assert [message.translated(marked) for message in errors["colour"]] == [
        "<Contrast with the <surface> is 4.06:1, needs 4.5:1.>"
    ]


@pytest.mark.parametrize(
    "case",
    (
        ("talks", []),
        ("about", ["/about/ belongs to the about page."]),
        ("new", ["/new/ belongs to the what's new page."]),
        ("healthz", ["/healthz/ belongs to the health probe."]),
        ("panel", ["/panel/ belongs to the content panel."]),
        ("back-office", ["/back-office/ belongs to the admin."]),
        ("media", ["/media/ belongs to uploads."]),
        ("cdn", []),
    ),
)
def test_check_route(schema, case):
    route, errors = case
    assert english(schema.check_route(route)) == errors


def test_check_route_keeps_the_case_of_a_served_prefix():
    schema = schema_service(static_url="/static/", admin_url="/Xtras/")

    assert english(schema.check_route("static")) == [
        "/static/ belongs to static files."
    ]
    assert english(schema.check_route("Xtras")) == ["/Xtras/ belongs to the admin."]


def test_without_a_dark_scheme_there_is_no_dark_colour(schema):
    assert schema.derive_dark_colour("#6b3fa0") is None


@pytest.mark.parametrize(
    ("colour", "dark"),
    (("#6b3fa0", "#9779bc"), ("#c9a0ff", "#c9a0ff"), ("#000000", "#878787")),
)
def test_derive_dark_colourlightens_until_it_reads(colour, dark):
    schema = schema_service(
        dark_colours=SchemeColoursDTO(background="#121212", surface="#121212"), **URLS
    )

    assert schema.derive_dark_colour(colour) == dark


def test_derive_dark_colourlightens_until_it_reads_on_the_surface_too():
    schema = schema_service(
        dark_colours=SchemeColoursDTO(background="#121212", surface="#3a3a3a"), **URLS
    )

    assert schema.derive_dark_colour("#6b3fa0") == "#b29bce"


def test_derive_dark_colour_is_white_when_nothing_reads():
    # White on #777777 is 4.48:1, under the floor.
    schema = schema_service(
        dark_colours=SchemeColoursDTO(background="#777777", surface="#777777"), **URLS
    )

    assert schema.derive_dark_colour("#6b3fa0") == WHITE


def test_a_dark_colour_exactly_at_the_contrast_floor_is_kept(monkeypatch):
    monkeypatch.setattr(
        "lapidarium.mills.schema.lowest_contrast", lambda *_: CONTRAST_FLOOR
    )
    schema = schema_service(
        dark_colours=SchemeColoursDTO(background="#121212", surface="#121212"), **URLS
    )

    assert schema.derive_dark_colour("#6b3fa0") == "#6b3fa0"


def test_a_dark_colour_is_derived_once_per_colour():
    schema = schema_service(
        dark_colours=SchemeColoursDTO(background="#121212", surface="#121212"), **URLS
    )

    assert schema.derive_dark_colour("#000000") == "#878787"
    assert schema.derive_dark_colour("#000000") == "#878787"
    assert lighten.cache_info().hits == 1


def test_a_dark_colour_is_derived_again_for_another_dark_scheme():
    dark = schema_service(
        dark_colours=SchemeColoursDTO(background="#121212", surface="#121212"), **URLS
    )
    darker = schema_service(
        dark_colours=SchemeColoursDTO(background="#000000", surface="#000000"), **URLS
    )

    assert dark.derive_dark_colour("#000000") == "#878787"
    assert darker.derive_dark_colour("#000000") != "#878787"


def test_a_type_colour_exactly_at_the_contrast_floor_passes(schema, monkeypatch):
    monkeypatch.setattr(
        "lapidarium.mills.schema.contrast_ratio", lambda *_: CONTRAST_FLOOR
    )

    assert schema.check_type(_coloured(schema, "#999999")) == {}


def test_a_colour_drawn_on_twice_is_checked_once_and_the_rest_still_are():
    schema = schema_service(
        colours=SchemeColoursDTO(background=WHITE, surface="#c0c0c0"), **URLS
    )

    errors = schema.check_type(_coloured(schema, "#6b3fa0", tint=WHITE))

    assert _english(errors) == {
        "colour": ["Contrast with the surface is 4.06:1, needs 4.5:1."]
    }


def test_every_allowed_part_may_be_required(schema):
    entry_type = _type(allowed=(PartKind.TEXT,), required=(PartKind.TEXT,))

    assert "required_parts" not in schema.check_type(
        entry_type.model_copy(update={"tint": WHITE})
    )


@pytest.mark.parametrize(
    ("url", "host"),
    (
        ("http://example.com/a", "example.com"),
        ("https://example.com/a", "example.com"),
        ("ftp://example.com/a", None),
        ("https:///a", None),
        ("http://[", None),
    ),
)
def test_url_host_is_the_host_of_a_full_http_address(url, host):
    assert url_host(url) == host


def test_an_incomplete_entry_may_lack_a_required_built_in_but_not_misuse_one(schema):
    values = {"start_at": None, "date": dt.date(2026, 1, 1)}

    assert schema.check_builtins(TypeRole.CALENDAR, values, complete=False) == {
        "date": "Not used by the calendar role."
    }
