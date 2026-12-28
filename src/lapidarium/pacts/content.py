"""Content: types, fields, entries, assets and the export bundle."""

from __future__ import annotations

import datetime as dt
from enum import StrEnum
from typing import TYPE_CHECKING, Protocol, TypedDict, cast

from pydantic import BaseModel, ConfigDict

if TYPE_CHECKING:
    from collections.abc import Collection, Iterable, Mapping, Sequence
    from pathlib import Path
    from typing import IO

    from lapidarium.pacts.media import MediaFileDTO
    from lapidarium.pacts.site import FriendData, LinkData, ProfileData


class TypeRole(StrEnum):
    THING = "thing"
    CONTAINER_OUTCOME = "container_outcome"
    CONTAINER_TIMESPAN = "container_timespan"
    CALENDAR = "calendar"
    CONTAINER_SECTION = "container_section"


class Layout(StrEnum):
    ARTICLE = "article"
    MEDIA_FIRST = "media_first"
    GALLERY = "gallery"


class PartKind(StrEnum):
    TEXT = "text"
    VIDEO = "video"
    AUDIO = "audio"
    IMAGE = "image"
    FILE = "file"
    LINK = "link"


class FieldKind(StrEnum):
    TEXT = "text"
    LONG_TEXT = "long_text"
    URL = "url"
    DATE = "date"
    NUMBER = "number"
    BOOL = "bool"
    CHOICE = "choice"
    RELATION = "relation"

    @property
    def can_be_missing(self) -> bool:
        """A switch left off is an answer, not a missing value."""
        return self is not FieldKind.BOOL


# Kinds a field can take with no setting beyond its label.
PLAIN_FIELD_KINDS = tuple(
    kind for kind in FieldKind if kind not in {FieldKind.CHOICE, FieldKind.RELATION}
)


class UrlKind(StrEnum):
    ANY_HOST = "any"
    YOUTUBE = "youtube"
    ITCH = "itch"
    GITHUB = "github"


class DoorPick(StrEnum):
    LATEST_FEATURED = "latest_featured"
    LATEST = "latest"
    UPCOMING = "upcoming"
    RANDOM_FEATURED = "random_featured"


class EntryStatus(StrEnum):
    DRAFT = "draft"
    PUBLISHED = "published"

    @property
    def complete(self) -> bool:
        """Whether an entry of this status must hold all its type requires."""
        return self is not EntryStatus.DRAFT


class Outcome(StrEnum):
    ONGOING = "ongoing"
    FINISHED = "finished"
    ABANDONED = "abandoned"


class RelationRole(StrEnum):
    """Built-in roles; schema-defined roles are the keys of `relation` fields."""

    PART_OF = "part_of"
    RELATED = "related"


def role_label(role: str) -> str:
    """Readable form of a built-in role, or of a role no field defines any more."""
    return role.replace("_", " ")


def enum_choices(members: Iterable[StrEnum]) -> list[tuple[str, str]]:
    """Django choices for `members`, each labelled by its readable value."""
    return [(m.value, m.value.replace("_", " ").capitalize()) for m in members]


class ListFilter(StrEnum):
    """Built-in list filters; the others are keys of the type's fields."""

    YEAR = "year"
    TAG = "tag"


# Which role-dependent built-ins a type's entries carry, and which they must fill.
# Columns outside this map (title, summary, status, cover, tags…) apply to every role.
ROLE_BUILTINS: Mapping[TypeRole, frozenset[str]] = {
    TypeRole.THING: frozenset({"date"}),
    TypeRole.CALENDAR: frozenset({"start_at", "end_at", "location", "is_online"}),
    TypeRole.CONTAINER_TIMESPAN: frozenset({"start_at", "end_at"}),
    TypeRole.CONTAINER_OUTCOME: frozenset({"outcome", "start_at", "end_at"}),
    TypeRole.CONTAINER_SECTION: frozenset(),
}


ROLE_REQUIRED: Mapping[TypeRole, frozenset[str]] = {
    TypeRole.THING: frozenset(),
    TypeRole.CALENDAR: frozenset({"start_at"}),
    TypeRole.CONTAINER_TIMESPAN: frozenset({"start_at"}),
    TypeRole.CONTAINER_OUTCOME: frozenset({"outcome"}),
    TypeRole.CONTAINER_SECTION: frozenset(),
}


CONTAINER_ROLES = frozenset(
    {
        TypeRole.CONTAINER_OUTCOME,
        TypeRole.CONTAINER_TIMESPAN,
        TypeRole.CONTAINER_SECTION,
    }
)

# The about-page timeline shows outcomes and timespans; sections stay off it by role.
TIMELINE_ROLES = frozenset({TypeRole.CONTAINER_OUTCOME, TypeRole.CONTAINER_TIMESPAN})


# What a type or field setting is when left out, in the admin and in export files.
type SettingDefault = str | int | bool | tuple[str, ...]


DEFAULT_PARTS = (PartKind.TEXT,)


TYPE_DEFAULTS: Mapping[str, SettingDefault] = {
    "colour": "#000000",
    "tint": "",
    "icon": "",
    "order": 0,
    "in_menu": True,
    "role": TypeRole.THING,
    "allowed_parts": DEFAULT_PARTS,
    "required_parts": (),
    "door_enabled": False,
    "door_label": "",
    "door_pick": DoorPick.LATEST_FEATURED,
    "door_min_entries": 1,
    "list_filters": (),
    "has_detail_page": True,
}


FIELD_DEFAULTS: Mapping[str, SettingDefault] = {
    "required": False,
    "choices": (),
    "url_kind": UrlKind.ANY_HOST,
    "target_type": "",
    "show_on_card": False,
    "show_in_metadata_panel": True,
}


# The longest name and the longest line the store keeps.
SHORT_LENGTH = 100
LONG_LENGTH = 255
ALT_LENGTH = LONG_LENGTH * 2
# The longest path of a media file or folder, folders and file name together.
PATH_LENGTH = LONG_LENGTH
SUMMARY_MAX_LENGTH = 200


EXPORT_FORMAT_VERSION = 3
# Version 1 has a `layout` type setting, which reading drops. Versions 1 and 2
# keep each file at its own path, which starts with `assets/`.
READABLE_FORMAT_VERSIONS = frozenset({1, 2, EXPORT_FORMAT_VERSION})
# The first version that keeps every file under `assets/`.
NESTED_ASSETS_VERSION = 3


# Cache alias for rendered public pages; every content commit clears it.
PAGE_CACHE = "pages"


type MetadataValue = str | int | float | bool


type Metadata = dict[str, MetadataValue]


type MetadataInput = str | int | float | bool | dt.date | None


class NotFoundError(Exception):
    pass


class MetadataValidationError(Exception):
    """Metadata that does not fit its type's schema, one message per field key."""

    def __init__(self, errors: Mapping[str, str]) -> None:
        super().__init__("; ".join(f"{key}: {msg}" for key, msg in errors.items()))
        self.errors = dict(errors)


class BundleValidationError(Exception):
    """An export bundle that breaks the content rules, messages grouped by file."""

    def __init__(self, errors: Mapping[str, Sequence[str]]) -> None:
        super().__init__(
            "\n".join(
                f"{where}: {msg}" for where, msgs in errors.items() for msg in msgs
            )
        )
        self.errors = {where: list(msgs) for where, msgs in errors.items()}


class FieldDefinitionData(TypedDict):
    key: str
    label: str
    kind: FieldKind
    required: bool
    choices: list[str]
    url_kind: UrlKind
    target_type: str
    show_on_card: bool
    show_in_metadata_panel: bool


class EntryTypeData(TypedDict):
    key: str
    label: str
    label_plural: str
    route: str
    colour: str
    tint: str
    icon: str
    order: int
    in_menu: bool
    role: TypeRole
    allowed_parts: list[PartKind]
    required_parts: list[PartKind]
    door_enabled: bool
    door_label: str
    door_pick: DoorPick
    door_min_entries: int
    list_filters: list[str]
    has_detail_page: bool
    fields: list[FieldDefinitionData]


class PartData(TypedDict):
    kind: PartKind
    text: str
    url: str
    asset: str
    caption: str
    options: dict[str, str]


class RelationData(TypedDict):
    role: str
    target_type: str
    target_slug: str


class SyndicationData(TypedDict):
    platform: str
    url: str


class BuiltinValues(TypedDict):
    date: dt.date | None
    start_at: dt.datetime | None
    end_at: dt.datetime | None
    location: str
    is_online: bool
    outcome: str


# Role-dependent built-ins left empty, in form order.
BUILTIN_DEFAULTS: Mapping[str, str | bool | None] = {
    "date": None,
    "start_at": None,
    "end_at": None,
    "location": "",
    "is_online": False,
    "outcome": "",
}


def unused_builtins(role: TypeRole) -> Mapping[str, str | bool | None]:
    """Empty value of each role-dependent built-in the role does not use."""
    used = ROLE_BUILTINS[role]
    return {key: empty for key, empty in BUILTIN_DEFAULTS.items() if key not in used}


class EntryContentData(BuiltinValues):
    """What an entry holds, whoever writes it; its metadata is left to the writer."""

    slug: str
    title: str
    summary: str
    external_url: str
    status: EntryStatus
    featured: bool
    hide_from_whats_new: bool
    license: str
    cover: str
    tags: list[str]
    parts: list[PartData]
    relations: list[RelationData]
    syndication: list[SyndicationData]


class EntryData(EntryContentData):
    type: str
    metadata: Metadata
    created_at: dt.datetime | None
    updated_at: dt.datetime | None


def clear_unused_builtins(data: EntryData, role: TypeRole) -> None:
    """Reset the role-dependent built-ins the role does not use to empty."""
    data.update(cast("EntryData", unused_builtins(role)))


class AssetData(TypedDict):
    path: str
    alt: str
    content: bytes


class UploadData(TypedDict):
    """A file as it arrives from a browser; the storage picks its name in `folder`."""

    folder: str
    name: str
    content: IO[bytes]
    alt: str


class ShowcaseItemData(TypedDict):
    type: str
    slug: str


class ShowcaseData(TypedDict):
    title: str
    intro: str
    hidden: bool
    entries: list[ShowcaseItemData]


class ContentBundle(TypedDict):
    """Everything export format v3 holds, as one value."""

    profile: ProfileData | None
    links: list[LinkData]
    friends: list[FriendData]
    showcases: list[ShowcaseData]
    types: list[EntryTypeData]
    entries: list[EntryData]
    assets: list[AssetData]


class FieldDefinitionDTO(BaseModel):
    model_config = ConfigDict(frozen=True)

    key: str
    label: str
    kind: FieldKind
    required: bool
    choices: tuple[str, ...]
    url_kind: UrlKind
    target_type: str
    show_on_card: bool
    show_in_metadata_panel: bool


class EntryTypeDTO(BaseModel):
    model_config = ConfigDict(frozen=True)

    key: str
    label: str
    label_plural: str
    route: str
    colour: str
    tint: str
    icon: str
    order: int
    in_menu: bool
    role: TypeRole
    allowed_parts: tuple[PartKind, ...]
    required_parts: tuple[PartKind, ...]
    door_enabled: bool
    door_label: str
    door_pick: DoorPick
    door_min_entries: int
    list_filters: tuple[str, ...]
    has_detail_page: bool
    fields: tuple[FieldDefinitionDTO, ...]


class MetadataFitDTO(BaseModel):
    """A stored value run through its field's kind: the fitted value, or why not."""

    model_config = ConfigDict(frozen=True)

    value: MetadataValue | None = None
    misfit: str = ""
    # The stored value that did not fit; blank when it did.
    stored: MetadataValue = ""


class MediaAssetDTO(BaseModel):
    model_config = ConfigDict(frozen=True)

    path: str
    url: str
    alt: str


class PartDTO(BaseModel):
    model_config = ConfigDict(frozen=True)

    kind: PartKind
    text: str
    url: str
    asset: MediaAssetDTO | None
    caption: str
    options: dict[str, str]


class EntryRefDTO(BaseModel):
    model_config = ConfigDict(frozen=True)

    type_key: str
    route: str
    has_detail_page: bool
    slug: str
    title: str
    status: EntryStatus


class RelationDTO(BaseModel):
    model_config = ConfigDict(frozen=True)

    role: str
    target: EntryRefDTO


class SyndicationLinkDTO(BaseModel):
    model_config = ConfigDict(frozen=True, from_attributes=True)

    platform: str
    url: str


class EntryDTO(BaseModel):
    model_config = ConfigDict(frozen=True)

    type_key: str
    route: str
    has_detail_page: bool
    slug: str
    title: str
    summary: str
    date: dt.date | None
    start_at: dt.datetime | None
    end_at: dt.datetime | None
    location: str
    is_online: bool
    external_url: str
    status: EntryStatus
    featured: bool
    hide_from_whats_new: bool
    license: str
    outcome: str
    cover: MediaAssetDTO | None
    tags: tuple[str, ...]
    metadata: Metadata
    parts: tuple[PartDTO, ...]
    relations: tuple[RelationDTO, ...]
    syndication: tuple[SyndicationLinkDTO, ...]
    created_at: dt.datetime
    updated_at: dt.datetime

    @property
    def ref(self) -> EntryRefDTO:
        return EntryRefDTO(
            type_key=self.type_key,
            route=self.route,
            has_detail_page=self.has_detail_page,
            slug=self.slug,
            title=self.title,
            status=self.status,
        )


class ShowcaseDTO(BaseModel):
    """Entries the owner picked by hand, in order, drafts among them."""

    model_config = ConfigDict(frozen=True)

    title: str
    intro: str
    hidden: bool
    entries: tuple[EntryRefDTO, ...]


class RelationEndDTO(BaseModel):
    """One end of a link between entries, as the relation rules see it."""

    model_config = ConfigDict(frozen=True)

    entry_type: EntryTypeDTO
    status: EntryStatus


class ContentSummaryDTO(BaseModel):
    model_config = ConfigDict(frozen=True)

    types: int
    entries: int
    assets: int


class LocalSetupDTO(BaseModel):
    model_config = ConfigDict(frozen=True)

    content: ContentSummaryDTO
    superuser_created: bool


class FirstBootDTO(BaseModel):
    model_config = ConfigDict(frozen=True)

    content: ContentSummaryDTO | None
    superuser_created: bool


class EntryTypeRepositoryProtocol(Protocol):
    def list_all(self) -> list[EntryTypeDTO]: ...

    def roles_in_use(self) -> dict[str, TypeRole]:
        """Role of each type that has entries, by key."""

    def entry_counts(self) -> dict[str, int]:
        """Entries of each type, drafts included, by key."""

    def containment(self) -> set[tuple[str, str]]:
        """Key pairs (type, container type) of types whose entries a part-of joins."""

    def part_holders(self, type_key: str) -> dict[PartKind, int]:
        """Entries of the type holding a part of each kind; unheld kinds are absent."""

    def field_values(
        self, type_key: str, field_key: str
    ) -> list[tuple[EntryRefDTO, MetadataValue | None]]:
        """Entries of the type with the metadata key, each with what it stores there.

        Newest first.
        """

    def linking_entries(self, type_key: str, role: str) -> list[EntryRefDTO]:
        """Entries of the type with an outgoing link of the role, newest first."""

    def save_all(self, types: Sequence[EntryTypeData]) -> None:
        """Create or update each by key; field lists are replaced."""


class EntryRepositoryProtocol(Protocol):
    def list_published(self) -> list[EntryDTO]: ...

    def list_all(self) -> list[EntryDTO]:
        """Return every entry, drafts among them, newest change first."""

    def search(self, terms: Sequence[str], *, limit: int) -> list[EntryDTO]:
        """Return up to `limit` published entries holding every term, ignoring case."""

    def save(self, data: EntryData) -> None:
        """Create or update by type and slug; relations are left alone."""

    def set_relations(
        self, type_key: str, slug: str, *, relations: Sequence[RelationData]
    ) -> None:
        """Replace an entry's outgoing relations; `NotFoundError` on a missing end."""

    def rename(self, type_key: str, slug: str, *, to: str) -> None:
        """Give the entry the slug `to`; `NotFoundError` when there is no entry."""

    def delete(self, type_key: str, slug: str) -> None:
        """Delete the entry with its parts and every link to or from it.

        Raises `NotFoundError` when there is no entry.
        """

    def list_showcases(self) -> list[ShowcaseDTO]: ...

    def replace_showcases(self, showcases: Sequence[ShowcaseData]) -> None:
        """Replace every showcase; `NotFoundError` on an entry that does not exist."""


class MediaAssetRepositoryProtocol(Protocol):
    def read(self, path: str) -> bytes: ...

    def save(self, data: AssetData) -> MediaAssetDTO:
        """Create or update the row by path; the file is left to `write`."""

    def write(self, path: str, *, content: bytes) -> None:
        """Store `content` under exactly `path`, replacing any file there."""

    def remove(self, path: str) -> None:
        """Delete the file stored under `path`, unless a row holds the path."""

    def list_all(self, *, paths: Collection[str] | None = None) -> list[MediaAssetDTO]:
        """Return every asset, or only those at `paths`, newest first."""

    def list_unused(self) -> list[MediaAssetDTO]:
        """Return every asset nothing uses, newest first."""

    def add(self, data: UploadData) -> None:
        """Store the file under a new path in its folder and create its row."""

    def rename(self, path: str, to: str) -> None:
        """Point the row at `to`; the stored file is left to `write` and `remove`.

        Raises `NotFoundError` when no asset has `path`, `MediaMoveError` when
        one already has `to`.
        """

    def set_alt(self, path: str, alt: str) -> None:
        """Change the alt text; `NotFoundError` when no asset has `path`."""

    def lock(self, paths: Collection[str]) -> None:
        """Lock the rows until the transaction ends; call inside one."""

    def files(self, paths: Collection[str]) -> list[MediaFileDTO]:
        """Return each asset with its uses; `NotFoundError` on a missing path."""

    def delete(self, paths: Collection[str]) -> list[str]:
        """Delete the rows and return their file names; files stay."""


class AccountRepositoryProtocol(Protocol):
    def any_exist(self) -> bool: ...

    def ensure_superuser(self, username: str, *, password: str) -> bool:
        """Create the superuser or reset it to `password`; True when created."""


class ContentStoreProtocol(Protocol):
    """Export format v3 on disk: `types/`, `content/`, `assets/`."""

    def read(self, root: Path) -> ContentBundle: ...

    def write(self, root: Path, bundle: ContentBundle) -> None: ...

    def demo_names(self) -> tuple[str, ...]: ...

    def read_demo(self, name: str) -> ContentBundle:
        """Bundled fixture set; `NotFoundError` for an unknown name."""


class PageCacheProtocol(Protocol):
    def clear(self) -> None:
        """Drop every rendered public page."""
