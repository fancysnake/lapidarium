"""Write shapes and DTOs with every key filled, for tests to override what matters."""

import datetime as dt
import io

from PIL import Image

from lapidarium.mills.schema import SchemaService
from lapidarium.pacts.content import (
    BUILTIN_DEFAULTS,
    ROLE_BUILTINS,
    EntryDTO,
    EntryRefDTO,
    EntryStatus,
    EntryTypeDTO,
    FieldDefinitionDTO,
    FieldKind,
    PartKind,
    RelationDTO,
    ShowcaseDTO,
    TypeRole,
    UrlKind,
)
from lapidarium.pacts.site import ProfileDTO
from lapidarium.pacts.theme import SchemeColoursDTO


def schema_service(**overrides):
    """Return the schema rules of a white site served from the usual paths."""
    return SchemaService(
        **{
            "colours": SchemeColoursDTO(background="#ffffff", surface="#ffffff"),
            "dark_colours": None,
            "admin_url": "admin/",
            "media_url": "/media/",
            "static_url": "/static/",
            **overrides,
        }
    )


def type_data(key="session", **overrides):
    return {
        "allowed_parts": [PartKind.TEXT, PartKind.IMAGE],
        "colour": "#6b3fa0",
        "door_enabled": False,
        "door_label": "",
        "door_min_entries": 1,
        "door_pick": "latest",
        "fields": [],
        "has_detail_page": True,
        "icon": "",
        "in_menu": True,
        "key": key,
        "label": key.title(),
        "label_plural": f"{key.title()}s",
        "list_filters": [],
        "order": 0,
        "required_parts": [],
        "role": TypeRole.THING,
        "route": f"{key}s",
        "tint": "",
        **overrides,
    }


def field_data(key, kind=FieldKind.TEXT, **overrides):
    return {
        "choices": [],
        "key": key,
        "kind": kind,
        "label": key.title(),
        "required": False,
        "show_in_metadata_panel": True,
        "show_on_card": False,
        "target_type": "",
        "url_kind": UrlKind.ANY_HOST,
        **overrides,
    }


def part_data(kind=PartKind.TEXT, **overrides):
    return {
        "asset": "",
        "caption": "",
        "kind": kind,
        "options": {},
        "text": "",
        "url": "",
        **overrides,
    }


def builtins(**overrides):
    return {**BUILTIN_DEFAULTS, **overrides}


def entry_data(slug="moose", entry_type="session", **overrides):
    defaults = {
        "cover": "",
        "created_at": None,
        "external_url": "",
        "featured": False,
        "hide_from_whats_new": False,
        "license": "",
        "metadata": {},
        "parts": [],
        "relations": [],
        "slug": slug,
        "status": EntryStatus.PUBLISHED,
        "summary": "One sentence.",
        "syndication": [],
        "tags": [],
        "title": slug.title(),
        "type": entry_type,
        "updated_at": None,
    }
    return builtins(**(defaults | overrides))


NOW = dt.datetime(2026, 10, 14, 12, tzinfo=dt.UTC)

# Every role-dependent built-in with a value, to show which of them a role keeps.
FILLED_BUILTINS = {
    "date": dt.date(2026, 3, 14),
    "start_at": NOW,
    "end_at": NOW,
    "location": "Kraków",
    "is_online": True,
    "outcome": "Shipped",
}


def kept_builtins(role):
    """Return `FILLED_BUILTINS` as the role keeps it: the rest is empty.

    Built from every role-dependent built-in, so a new one without a filled
    value raises `KeyError` here.
    """
    used = ROLE_BUILTINS[role]
    return {
        key: FILLED_BUILTINS[key] if key in used else empty
        for key, empty in BUILTIN_DEFAULTS.items()
    }


def field_dto(key, kind=FieldKind.TEXT, **overrides):
    return FieldDefinitionDTO(**field_data(key, kind, **overrides))


def type_dto(key="session", *, fields=(), **overrides):
    return EntryTypeDTO(
        **type_data(key, fields=fields, **{"tint": "#eeeeee", **overrides})
    )


def ref_dto(
    slug, type_key="session", *, status=EntryStatus.PUBLISHED, has_detail_page=True
):
    return EntryRefDTO(
        type_key=type_key,
        route=f"{type_key}s",
        has_detail_page=has_detail_page,
        slug=slug,
        title=slug.title(),
        status=status,
    )


def relation_dto(role, slug, *, type_key="session"):
    return RelationDTO(role=role, target=ref_dto(slug, type_key))


def entry_dto(slug="moose", type_key="session", **overrides):
    return EntryDTO(
        **{
            **BUILTIN_DEFAULTS,
            "type_key": type_key,
            "route": f"{type_key}s",
            "has_detail_page": True,
            "slug": slug,
            "title": slug.title(),
            "summary": "One sentence.",
            "external_url": "",
            "status": EntryStatus.PUBLISHED,
            "featured": False,
            "hide_from_whats_new": False,
            "license": "",
            "cover": None,
            "tags": (),
            "metadata": {},
            "parts": (),
            "relations": (),
            "syndication": (),
            "created_at": NOW - dt.timedelta(days=30),
            "updated_at": NOW - dt.timedelta(days=30),
            **overrides,
        }
    )


def profile_dto(**overrides):
    return ProfileDTO(
        **{
            "name": "Mira",
            "handle": "",
            "tagline": "",
            "photo": None,
            "bio": "",
            "email": "mira@example.com",
            "button": None,
            "friends_title": "",
            "friends_intro": "",
            **overrides,
        }
    )


def png(size):
    image = io.BytesIO()
    Image.new("RGB", size).save(image, format="PNG")
    return image.getvalue()


def profile_data(**overrides):
    blank = ("handle", "tagline", "photo", "bio", "email", "button")
    return {
        "name": "Mira",
        **dict.fromkeys((*blank, "friends_title", "friends_intro"), ""),
        **overrides,
    }


def showcase_dto(title="Start here", *, entries=(), **overrides):
    return ShowcaseDTO(
        **{
            "title": title,
            "intro": "",
            "hidden": False,
            "entries": entries,
            **overrides,
        }
    )


def showcase_data(title="Start here", *, entries=(), **overrides):
    return {
        "title": title,
        "intro": "",
        "hidden": False,
        "entries": [{"type": type_key, "slug": slug} for type_key, slug in entries],
        **overrides,
    }


def admin_inline(prefix, rows=()):
    data = {
        f"{prefix}-TOTAL_FORMS": str(len(rows)),
        f"{prefix}-INITIAL_FORMS": "0",
        f"{prefix}-MIN_NUM_FORMS": "0",
        f"{prefix}-MAX_NUM_FORMS": "1000",
    }
    for index, row in enumerate(rows):
        data.update({f"{prefix}-{index}-{key}": value for key, value in row.items()})
    return data


def marked(text):
    """Stand in for gettext: show what a message passes through it."""
    return f"<{text}>"


def english(messages):
    """Render each message as English text."""
    return [str(message) for message in messages]


def admin_errors(response):
    form = response.context["adminform"].form
    inlines = {
        inline.formset.prefix: (
            [dict(f.errors) for f in inline.formset.forms if f.errors],
            list(inline.formset.non_form_errors()),
        )
        for inline in response.context["inline_admin_formsets"]
    }
    return dict(form.errors), inlines
