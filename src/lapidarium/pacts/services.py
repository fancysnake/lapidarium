"""Service protocols, and the namespace gates reach them through."""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from collections.abc import (
        Callable,
        Collection,
        Hashable,
        Iterable,
        Mapping,
        Sequence,
    )
    from pathlib import Path

    from lapidarium.pacts.catalogue import (
        CardDTO,
        DetailDTO,
        FeedItemDTO,
        HomeDTO,
        ListingDTO,
    )
    from lapidarium.pacts.content import (
        ContentSummaryDTO,
        EntryStatus,
        EntryTypeDTO,
        FirstBootDTO,
        LocalSetupDTO,
        Metadata,
        MetadataFitDTO,
        MetadataInput,
        MetadataValue,
        PartData,
        PartKind,
        RelationEndDTO,
        TypeRole,
        UploadData,
    )
    from lapidarium.pacts.db import DatabaseProbeProtocol
    from lapidarium.pacts.editing import (
        DeskDTO,
        EntryEditData,
        EntryFormDTO,
        EntryListDTO,
    )
    from lapidarium.pacts.maintenance import MaintenanceNoticeDTO
    from lapidarium.pacts.media import MediaFileDTO, MediaFolderDTO, MediaListDTO
    from lapidarium.pacts.messages import Message
    from lapidarium.pacts.outreach import ContactData
    from lapidarium.pacts.purposes import (
        FieldUseDTO,
        MechanicDTO,
        NewTypeData,
        PurposeDTO,
        TypeChangeData,
        TypeChangeDTO,
    )
    from lapidarium.pacts.site import FriendDTO, ProfileTextData, SiteDTO
    from lapidarium.pacts.theme import ProblemDTO, SchemeColoursDTO, SiteThemeDTO


class MetadataServiceProtocol(Protocol):
    def validate_metadata(
        self, entry_type: EntryTypeDTO, values: Mapping[str, MetadataInput]
    ) -> Metadata:
        """Return cleaned metadata, or raise `MetadataValidationError`."""

    def fit_metadata(
        self, entry_type: EntryTypeDTO, stored: Mapping[str, MetadataValue]
    ) -> dict[str, MetadataFitDTO]:
        """Run each stored, non-blank value of a metadata field through its kind."""


class SchemaServiceProtocol(Protocol):
    def check_builtins(
        self, role: TypeRole, values: Mapping[str, object], *, complete: bool = True
    ) -> dict[str, str]:
        """Per-column errors for built-ins the role requires or does not use.

        With `complete` off, as for a draft, a required built-in may be blank.
        """

    def check_part(self, part: PartData, asset_alt: str | None) -> list[str]:
        """Errors for one part; `asset_alt` is `None` when no asset is attached."""

    def check_part_kinds(
        self,
        entry_type: EntryTypeDTO,
        kinds: Sequence[PartKind],
        *,
        complete: bool = True,
    ) -> list[str]:
        """Errors for kinds the type does not allow, or requires and lacks.

        With `complete` off, as for a draft, a required kind may be absent.
        """

    def relation_roles(self, entry_type: EntryTypeDTO) -> dict[str, str]:
        """Roles the type's links can take, each with its label."""

    def check_relation(
        self, role: str, *, source: RelationEndDTO, target: RelationEndDTO
    ) -> list[str]:
        """Errors for one link from `source` to `target`; loops are `check_loop`'s."""

    def check_loop[K: Hashable](
        self,
        role: str,
        *,
        entry: K,
        target: K,
        containers: Callable[[set[K]], Iterable[K]],
    ) -> list[str]:
        """Errors when linking `entry` to `target` as `role` closes a `part_of` loop.

        `containers` maps a set of entries to every entry they are `part_of`.
        """

    def check_relation_roles(
        self, entry_type: EntryTypeDTO, roles: Iterable[str]
    ) -> list[str]:
        """Errors for the type's required relation fields `roles` leaves unlinked."""

    def derive_tint(self, colour: str) -> str:
        """Mix `colour` over the page background."""

    def check_type(self, entry_type: EntryTypeDTO) -> dict[str, list[Message]]:
        """Errors in a type's own settings, under the setting each is about.

        The colour must contrast with all it is drawn on: the page background,
        the tint and the surface.
        """

    def check_route(self, route: str) -> list[Message]:
        """Errors when a fixed page or a served path already owns `route`."""

    def derive_dark_colour(self, colour: str) -> str | None:
        """Lighten `colour` to read in the dark scheme; `None` without one."""


class ContentExportServiceProtocol(Protocol):
    def export(self, root: Path) -> ContentSummaryDTO: ...


class ContentImportServiceProtocol(Protocol):
    def import_from(self, root: Path) -> ContentSummaryDTO: ...

    def demo_names(self) -> tuple[str, ...]: ...

    def load_demo(self, name: str) -> ContentSummaryDTO: ...

    def seed_demo(self, name: str) -> ContentSummaryDTO:
        """`load_demo` that writes files in the transaction: failure keeps no rows."""


class LocalSetupServiceProtocol(Protocol):
    def set_up(self, demo: str, *, username: str, password: str) -> LocalSetupDTO: ...


class FirstBootServiceProtocol(Protocol):
    def run(self, demo: str, *, username: str, password: str) -> FirstBootDTO: ...


class EditingServiceProtocol(Protocol):
    def desk(self) -> DeskDTO: ...

    def entries(
        self, *, type_key: str, status: EntryStatus | None, query: str, page: int
    ) -> EntryListDTO:
        """Return a page of the entries whose title holds `query`, ignoring case.

        A blank `type_key` takes every type and `status=None` both statuses.
        Raises `NotFoundError` for an unknown type or a page out of range.
        """


class EntryEditorServiceProtocol(Protocol):
    def form(self, type_key: str, slug: str = "") -> EntryFormDTO:
        """Return what the form of an entry offers; a blank `slug` is a new entry.

        Raises `NotFoundError` for an unknown type or entry.
        """

    def save(
        self, type_key: str, slug: str, *, data: EntryEditData, version: str
    ) -> str:
        """Create the entry, or change the one at `slug`, and return its slug.

        A blank `slug` creates. `version` is the one `form` gave for the entry.
        Raises `NotFoundError` for an unknown type or entry, `EntryChangedError`
        when the entry has another version now, `EntryValidationError` when
        `data` breaks the content rules.
        """

    def delete(self, type_key: str, slug: str) -> None:
        """Delete the entry and every link to it; `NotFoundError` without one."""


class ContentServicesProtocol(Protocol):
    """Moving content in and out, seeding a fresh site, listing and editing entries."""

    @property
    def editing(self) -> EditingServiceProtocol: ...

    @property
    def editor(self) -> EntryEditorServiceProtocol: ...

    @property
    def media(self) -> MediaServiceProtocol: ...

    @property
    def exporter(self) -> ContentExportServiceProtocol: ...

    @property
    def importer(self) -> ContentImportServiceProtocol: ...

    @property
    def local_setup(self) -> LocalSetupServiceProtocol: ...

    @property
    def first_boot(self) -> FirstBootServiceProtocol: ...


class SiteServiceProtocol(Protocol):
    def chrome(self) -> SiteDTO: ...

    def friends(self) -> tuple[FriendDTO, ...]: ...

    def change_profile(self, data: ProfileTextData) -> None:
        """Save the profile's texts, keep its photo and button, clear the pages."""


class MediaServiceProtocol(Protocol):
    def folder(self, path: str, *, page: int) -> MediaFolderDTO:
        """Return a folder with one page of its files.

        Raises `NotFoundError` for a folder or a page there is not.
        """

    def folders(self) -> tuple[str, ...]:
        """Return the path of every folder, sorted."""

    def create_folder(self, parent: str, name: str) -> str:
        """Create `name` inside `parent` and return its path.

        A folder that exists is kept. Raises `FolderPathTakenError` when a file
        has the path, `NotFoundError` when there is no folder at `parent`.
        """

    def delete_folder(self, path: str) -> None:
        """Delete an empty folder.

        Raises `FolderNotEmptyError` when it holds a file or a folder,
        `NotFoundError` when there is no folder at `path`.
        """

    def move(self, paths: Collection[str], folder: str) -> None:
        """Move files into `folder`, all or none; each keeps its name and uses.

        Raises `MediaMoveError` for paths that are taken or too long,
        `NotFoundError` when no file has one of `paths` or there is no `folder`.
        """

    def unused(self, *, page: int) -> MediaListDTO:
        """Return one page of the files nothing uses; pages as in `folder`."""

    def upload(self, data: UploadData) -> None: ...

    def describe(self, path: str, alt: str) -> None:
        """Change a file's alt text; `NotFoundError` when no file has `path`."""

    def file(self, path: str) -> MediaFileDTO:
        """Return a file and its uses; `NotFoundError` when no file has `path`."""

    def delete(self, paths: Collection[str]) -> None:
        """Delete files nothing uses, all or none.

        Raises `MediaInUseError` with the used files, `NotFoundError` when no
        file has one of `paths`.
        """


class MaintenanceServiceProtocol(Protocol):
    def notice(self) -> MaintenanceNoticeDTO | None:
        """Return what visitors see instead of the site; `None` while it is live."""


class CatalogueServiceProtocol(Protocol):
    def home(self) -> HomeDTO: ...

    def listing(
        self, route: str, *, filters: Mapping[str, str], page: int
    ) -> ListingDTO:
        """`NotFoundError` for an unknown route or a page past the last."""

    def detail(self, route: str, slug: str) -> DetailDTO:
        """`NotFoundError` unless published, on a type with detail pages."""

    def whats_new(self) -> tuple[FeedItemDTO, ...]: ...

    def search(self, query: str) -> tuple[CardDTO, ...]: ...

    def timeline(self) -> tuple[CardDTO, ...]:
        """Container entries, newest first."""

    def upcoming(self) -> tuple[CardDTO, ...]:
        """Calendar entries not yet over, soonest first."""


class OutreachServiceProtocol(Protocol):
    def can_contact(self) -> bool:
        """Whether the profile has an address for the contact form to reach."""

    def subscribe(self, email: str, *, sender: str) -> None:
        """`RateLimitedError` or `DeliveryError`."""

    def contact(self, message: ContactData, *, sender: str) -> None:
        """Mail the profile; `NotFoundError` without an address to mail to."""


class ThemeServiceProtocol(Protocol):
    def active(self) -> SiteThemeDTO: ...

    def check(self) -> list[ProblemDTO]:
        """Return what is wrong with the active theme, errors first."""

    def colours(self) -> SchemeColoursDTO:
        """Return the backgrounds type colours must stand out against."""

    def dark_colours(self) -> SchemeColoursDTO | None:
        """Return the dark-scheme backgrounds; `None` without dark tokens."""


class PurposeServiceProtocol(Protocol):
    def overview(self) -> tuple[MechanicDTO, ...]:
        """Every type role, each with the site's types of that role."""

    def purpose(self, key: str) -> PurposeDTO:
        """Return the purpose, or raise `NotFoundError`."""

    def plan(self, purpose_key: str, data: NewTypeData) -> EntryTypeDTO:
        """Return the type `create` would save, or raise `TypeValidationError`."""

    def create(self, purpose_key: str, data: NewTypeData) -> EntryTypeDTO:
        """Save a new type on the purpose's role, or raise `TypeValidationError`."""


class TypeChangeServiceProtocol(Protocol):
    def entry_type(self, key: str) -> EntryTypeDTO:
        """Return the type, or raise `NotFoundError`."""

    def field_use(self, key: str, field_key: str) -> FieldUseDTO:
        """Return the type's field with the entries that use it.

        An entry uses a relation field when it links through it, and any other
        field when it holds a value there; a blank and a switch left off are
        no value. Raises `NotFoundError`.
        """

    def plan_change(self, key: str, data: TypeChangeData) -> TypeChangeDTO:
        """Return what `change` would save and do to entries, saving nothing.

        Raises `NotFoundError`, `TypeValidationError`, or `FieldsInUseError` when
        a field to remove or to change the kind of is still in use.
        """

    def change(self, key: str, data: TypeChangeData, *, consent: str) -> None:
        """Save the change if `consent` is the `consent` of its effects.

        A change with no effects has a blank one.

        Raises `NotFoundError`, `TypeValidationError`, `FieldsInUseError` or
        `ConsentNeededError`.
        """


class ServicesProtocol(Protocol):
    """Top-level services plus the `content` group, as `request.services`."""

    @property
    def database(self) -> DatabaseProbeProtocol: ...

    @property
    def metadata(self) -> MetadataServiceProtocol: ...

    @property
    def schema(self) -> SchemaServiceProtocol: ...

    @property
    def content(self) -> ContentServicesProtocol: ...

    @property
    def site(self) -> SiteServiceProtocol: ...

    @property
    def maintenance(self) -> MaintenanceServiceProtocol: ...

    @property
    def catalogue(self) -> CatalogueServiceProtocol: ...

    @property
    def outreach(self) -> OutreachServiceProtocol: ...

    @property
    def theme(self) -> ThemeServiceProtocol: ...

    @property
    def purposes(self) -> PurposeServiceProtocol: ...

    @property
    def type_changes(self) -> TypeChangeServiceProtocol: ...


class RootRequestProtocol(Protocol):
    """The slice of the framework request the middleware touches."""

    services: ServicesProtocol
