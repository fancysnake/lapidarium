"""What the content panel shows of the entries, drafts among them."""

from typing import TYPE_CHECKING

from pydantic import BaseModel, ConfigDict

from lapidarium.pacts.content import (
    EntryContentData,
    EntryDTO,
    EntryRefDTO,
    EntryStatus,
    EntryTypeDTO,
    MediaAssetDTO,
    MetadataFitDTO,
    MetadataInput,
)

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

    from lapidarium.pacts.messages import Message

# Prefixes of what an entry can hold, in the keys of its errors and in the names
# of what its type requires or recommends: `metadata.<field key>` is a metadata
# field, `parts.<kind>` a part of the kind, `relations.<role>` a link in the role.
METADATA_NAMES = "metadata."
PART_NAMES = "parts."
LINK_NAMES = "relations."


class EntryEditData(EntryContentData):
    """An entry as the panel's form sends it.

    A blank `slug` keeps the slug the entry has, or makes one from the title
    for a new entry. `metadata` holds raw values, one per field of the type.
    A draft may lack what its type requires; a published entry may not.
    """

    metadata: dict[str, MetadataInput]


class EntryValidationError(Exception):
    """An entry that breaks the content rules.

    Messages are grouped by the key of `EntryEditData` they are about;
    a metadata field has the key `metadata.<field key>`. A `Message` is for
    the gate to translate; a `str` is shown as it is.
    """

    def __init__(self, errors: Mapping[str, Sequence[Message | str]]) -> None:
        super().__init__(
            "; ".join(f"{key}: {msg}" for key, msgs in errors.items() for msg in msgs)
        )
        self.errors = {key: list(msgs) for key, msgs in errors.items()}


class EntryChangedError(Exception):
    """A save from a form that opened before the entry last changed."""


class EntryFormDTO(BaseModel):
    """What the form of one entry offers.

    `entry` is `None` for a new entry. `fits` holds how its stored metadata
    fits the type's fields now. `roles` labels each role a link of the type can
    take and `targets` lists the entries each role can link to.

    `required` names what a published entry of the type must hold, and
    `recommended` what a list, a card or another page uses when it is there.
    A name is a key of `EntryEditData`, `metadata.<field key>`,
    `parts.<kind>` or `relations.<role>`.

    `version` changes when what the form stands on changes: the entry's own
    fields, parts, links and syndication links. A new entry has a blank one.
    """

    model_config = ConfigDict(frozen=True)

    entry_type: EntryTypeDTO
    entry: EntryDTO | None
    assets: tuple[MediaAssetDTO, ...]
    fits: dict[str, MetadataFitDTO]
    roles: dict[str, str]
    required: frozenset[str]
    recommended: frozenset[str]
    targets: dict[str, tuple[EntryRefDTO, ...]]
    version: str


class EntryRowDTO(BaseModel):
    """An entry with its type and the containers it is part of."""

    model_config = ConfigDict(frozen=True)

    entry: EntryDTO
    entry_type: EntryTypeDTO
    containers: tuple[EntryRefDTO, ...]


class TypeCountDTO(BaseModel):
    model_config = ConfigDict(frozen=True)

    entry_type: EntryTypeDTO
    entries: int


class DeskDTO(BaseModel):
    """Drafts and the latest published entries, both newest change first."""

    model_config = ConfigDict(frozen=True)

    drafts: tuple[EntryRowDTO, ...]
    published: tuple[EntryRowDTO, ...]
    total: int


class EntryListDTO(BaseModel):
    """One page of entries, newest change first.

    `entry_type`, `status` and `query` are the filters in force. `total`,
    `published` and `drafts` count the entries of the type that match the
    query, whatever the status filter.
    """

    model_config = ConfigDict(frozen=True)

    rows: tuple[EntryRowDTO, ...]
    types: tuple[TypeCountDTO, ...]
    entry_type: EntryTypeDTO | None
    status: EntryStatus | None
    query: str
    page: int
    pages: int
    total: int
    published: int
    drafts: int
