"""The entries as the content panel lists and edits them, drafts among them."""

from collections import defaultdict
from typing import TYPE_CHECKING, override

from lapidarium.mills.catalogue import page_of
from lapidarium.mills.metadata import fit_metadata, validate_metadata
from lapidarium.mills.schema import label_key, slug_errors
from lapidarium.pacts.content import (
    CONTAINER_ROLES,
    LONG_LENGTH,
    ROLE_BUILTINS,
    ROLE_REQUIRED,
    EntryRefDTO,
    EntryStatus,
    FieldKind,
    MetadataValidationError,
    NotFoundError,
    PartKind,
    RelationEndDTO,
    RelationRole,
)
from lapidarium.pacts.editing import (
    LINK_NAMES,
    METADATA_ERRORS,
    PART_NAMES,
    DeskDTO,
    EntryEditData,
    EntryFormDTO,
    EntryListDTO,
    EntryRowDTO,
    EntryValidationError,
    TypeCountDTO,
)
from lapidarium.pacts.messages import Message
from lapidarium.pacts.services import (
    EditingServiceProtocol,
    EntryEditorServiceProtocol,
    SchemaServiceProtocol,
)
from lapidarium.specs import (
    DESK_RECENT,
    PANEL_PAGE_SIZE,
    ROLE_RECOMMENDED,
    TAG_FILTER,
    gettext_noop,
)

if TYPE_CHECKING:
    from collections.abc import Mapping

    from lapidarium.pacts.content import (
        BuiltinValues,
        EntryDTO,
        EntryRepositoryProtocol,
        EntryTypeDTO,
        EntryTypeRepositoryProtocol,
        MediaAssetRepositoryProtocol,
        Metadata,
        RelationData,
        TypeRole,
    )
    from lapidarium.pacts.db import TransactionProtocol

type _EntryKey = tuple[str, str]
type _Errors = defaultdict[str, list[Message | str]]


class EditingService(EditingServiceProtocol):
    def __init__(
        self, *, types: EntryTypeRepositoryProtocol, entries: EntryRepositoryProtocol
    ) -> None:
        self._types = types
        self._entries = entries

    def _rows(self, types: list[EntryTypeDTO]) -> list[EntryRowDTO]:
        by_key = {entry_type.key: entry_type for entry_type in types}
        return [
            EntryRowDTO(
                entry=entry,
                entry_type=by_key[entry.type_key],
                containers=tuple(
                    relation.target
                    for relation in entry.relations
                    if relation.role == RelationRole.PART_OF
                ),
            )
            for entry in self._entries.list_all()
        ]

    @override
    def desk(self) -> DeskDTO:
        rows = self._rows(self._types.list_all())
        published = [r for r in rows if r.entry.status == EntryStatus.PUBLISHED]
        return DeskDTO(
            drafts=tuple(r for r in rows if r.entry.status == EntryStatus.DRAFT),
            published=tuple(published[:DESK_RECENT]),
            total=len(rows),
        )

    def _matching(
        self, types: list[EntryTypeDTO], *, type_key: str, query: str
    ) -> tuple[EntryTypeDTO | None, list[EntryRowDTO]]:
        """Return the chosen type and its rows with `query` in the title."""
        entry_type = next((t for t in types if t.key == type_key), None)
        if type_key and entry_type is None:
            raise NotFoundError(type_key)
        rows = self._rows(types)
        if entry_type is not None:
            rows = [r for r in rows if r.entry_type.key == type_key]
        if needle := query.strip().casefold():
            rows = [r for r in rows if needle in r.entry.title.casefold()]
        return entry_type, rows

    @override
    def entries(
        self, *, type_key: str, status: EntryStatus | None, query: str, page: int
    ) -> EntryListDTO:
        types = self._types.list_all()
        entry_type, rows = self._matching(types, type_key=type_key, query=query)
        # The status buttons count every status, so the counts come first.
        published = sum(r.entry.status == EntryStatus.PUBLISHED for r in rows)
        total = len(rows)
        if status is not None:
            rows = [r for r in rows if r.entry.status == status]
        shown, pages = page_of(rows, page=page, size=PANEL_PAGE_SIZE, label="entries")
        counts = self._types.entry_counts()
        return EntryListDTO(
            rows=tuple(shown),
            types=tuple(
                TypeCountDTO(entry_type=t, entries=counts[t.key]) for t in types
            ),
            entry_type=entry_type,
            status=status,
            query=query.strip(),
            page=page,
            pages=pages,
            total=total,
            published=published,
            drafts=total - published,
        )


def _ref(entry: EntryDTO) -> EntryRefDTO:
    return EntryRefDTO(
        type_key=entry.type_key, slug=entry.slug, title=entry.title, status=entry.status
    )


def _linked_from_published(
    key: _EntryKey, entries: Mapping[_EntryKey, EntryDTO]
) -> bool:
    """Whether a published entry links to the entry at `key`."""
    return any(
        (relation.target.type_key, relation.target.slug) == key
        for entry in entries.values()
        if entry.status == EntryStatus.PUBLISHED
        for relation in entry.relations
    )


def _tiers(
    entry_type: EntryTypeDTO, *, has_containers: bool
) -> tuple[frozenset[str], frozenset[str]]:
    """Return what a published entry of the type must hold, and what is worth giving.

    Worth giving: what a card shows, a list filters or sorts by, and what
    files the entry on another page.
    """
    role = entry_type.role
    required = {"title", "summary", *ROLE_REQUIRED[role]}
    required |= {PART_NAMES + kind for kind in entry_type.required_parts}
    recommended = set(ROLE_RECOMMENDED[role])
    for field in entry_type.fields:
        if field.kind == FieldKind.RELATION:
            name = LINK_NAMES + field.key
            (required if field.required else recommended).add(name)
        elif field.required and field.kind.can_be_missing:
            required.add(METADATA_ERRORS + field.key)
        elif field.show_on_card or field.key in entry_type.list_filters:
            recommended.add(METADATA_ERRORS + field.key)
    # A type that requires an image shows that image where others show a cover.
    if PartKind.IMAGE not in entry_type.required_parts:
        recommended.add("cover")
    if TAG_FILTER in entry_type.list_filters:
        recommended.add("tags")
    if role not in CONTAINER_ROLES and has_containers:
        recommended.add(LINK_NAMES + RelationRole.PART_OF)
    return frozenset(required), frozenset(recommended)


def _clean_metadata(
    entry_type: EntryTypeDTO, data: EntryEditData, *, errors: _Errors
) -> Metadata:
    """Return the metadata cleaned; blank, with its errors noted, when it is wrong."""
    try:
        return validate_metadata(
            entry_type,
            data["metadata"],
            complete=data["status"] == EntryStatus.PUBLISHED,
        )
    except MetadataValidationError as exc:
        for key, message in exc.errors.items():
            errors[METADATA_ERRORS + key].append(message)
    return {}


def _used_builtins(data: EntryEditData, role: TypeRole) -> BuiltinValues:
    """Return the role-dependent built-ins, those the role does not use left empty."""
    used = ROLE_BUILTINS[role]
    return {
        "date": data["date"] if "date" in used else None,
        "start_at": data["start_at"] if "start_at" in used else None,
        "end_at": data["end_at"] if "end_at" in used else None,
        "location": data["location"] if "location" in used else "",
        "is_online": data["is_online"] if "is_online" in used else False,
        "outcome": data["outcome"] if "outcome" in used else "",
    }


def _title(entry: EntryDTO) -> str:
    return entry.title


def _free_slug(title: str, taken: set[str]) -> str:
    """Return a slug made from `title` that is not in `taken`; blank if none can be."""
    if not (base := label_key(title).replace("_", "-")):
        return ""
    base = base[:LONG_LENGTH]
    slug, number = base, 1
    while slug in taken:
        number += 1
        suffix = f"-{number}"
        slug = base[: LONG_LENGTH - len(suffix)] + suffix
    return slug


class EntryEditorService(EntryEditorServiceProtocol):
    """One entry at a time: what its form offers, and saving what the form sends."""

    def __init__(
        self,
        *,
        types: EntryTypeRepositoryProtocol,
        entries: EntryRepositoryProtocol,
        assets: MediaAssetRepositoryProtocol,
        schema: SchemaServiceProtocol,
        transaction: TransactionProtocol,
    ) -> None:
        self._types = types
        self._entries = entries
        self._assets = assets
        self._schema = schema
        self._transaction = transaction

    def _load(
        self, type_key: str, slug: str
    ) -> tuple[dict[str, EntryTypeDTO], dict[_EntryKey, EntryDTO]]:
        """Return every type and every entry by key; the named ones must exist."""
        types = {t.key: t for t in self._types.list_all()}
        entries = {(e.type_key, e.slug): e for e in self._entries.list_all()}
        if type_key not in types or (slug and (type_key, slug) not in entries):
            msg = f"{type_key}/{slug}"
            raise NotFoundError(msg)
        return types, entries

    @override
    def form(self, type_key: str, slug: str = "") -> EntryFormDTO:
        types, entries = self._load(type_key, slug)
        entry_type = types[type_key]
        others = [e for key, e in entries.items() if key != (type_key, slug)]
        fields = {
            f.key: f.target_type
            for f in entry_type.fields
            if f.kind == FieldKind.RELATION
        }
        targets = {
            RelationRole.PART_OF.value: [
                e for e in others if types[e.type_key].role in CONTAINER_ROLES
            ],
            RelationRole.RELATED.value: others,
        } | {
            key: [e for e in others if e.type_key == target]
            for key, target in fields.items()
        }
        required, recommended = _tiers(
            entry_type, has_containers=bool(targets[RelationRole.PART_OF])
        )
        entry = entries[type_key, slug] if slug else None
        return EntryFormDTO(
            entry_type=entry_type,
            entry=entry,
            assets=tuple(self._assets.list_all()),
            fits=fit_metadata(entry_type, entry.metadata if entry else {}),
            roles=self._schema.relation_roles(entry_type),
            required=required,
            recommended=recommended,
            targets={
                role: tuple(_ref(e) for e in sorted(found, key=_title))
                for role, found in targets.items()
            },
        )

    @override
    def save(self, type_key: str, slug: str, *, data: EntryEditData) -> str:
        types, entries = self._load(type_key, slug)
        entry_type = types[type_key]
        errors: _Errors = defaultdict(list)
        new_slug = self._slug(
            data,
            slug,
            taken={s for t, s in entries if t == type_key and s != slug},
            errors=errors,
        )
        builtins = self._check_values(data, entry_type.role, errors=errors)
        metadata = _clean_metadata(entry_type, data, errors=errors)
        if any(not link["platform"] or not link["url"] for link in data["syndication"]):
            errors["syndication"].append(
                Message(
                    gettext_noop("Give both the platform and the address, or neither.")
                )
            )
        self._check_files(data, entry_type, errors=errors)
        relations = list(
            {
                (r["role"], r["target_type"], r["target_slug"]): r
                for r in data["relations"]
            }.values()
        )
        errors["relations"] = self._link_errors(
            (type_key, slug),
            relations,
            source=RelationEndDTO(entry_type=entry_type, status=data["status"]),
            types=types,
            entries=entries,
        )
        if (
            slug
            and data["status"] == EntryStatus.DRAFT
            and _linked_from_published((type_key, slug), entries)
        ):
            errors["status"].append(
                Message(
                    gettext_noop(
                        "Published entries link here. Unlink them first, or keep"
                        " this entry published."
                    )
                )
            )
        if found := {key: messages for key, messages in errors.items() if messages}:
            raise EntryValidationError(found)
        with self._transaction.atomic():
            if slug and slug != new_slug:
                self._entries.rename(type_key, slug, to=new_slug)
            self._entries.save(
                {
                    **data,
                    **builtins,
                    "type": type_key,
                    "slug": new_slug,
                    "metadata": metadata,
                    "relations": relations,
                    "created_at": None,
                    "updated_at": None,
                }
            )
            self._entries.set_relations(type_key, new_slug, relations=relations)
        return new_slug

    def _check_values(
        self, data: EntryEditData, role: TypeRole, *, errors: _Errors
    ) -> BuiltinValues:
        """Check the summary and the built-ins of the role; return the built-ins."""
        complete = data["status"] == EntryStatus.PUBLISHED
        if complete and not data["summary"].strip():
            errors["summary"].append(
                Message(gettext_noop("A published entry needs a summary."))
            )
        builtins = _used_builtins(data, role)
        for key, message in self._schema.check_builtins(
            role, builtins, complete=complete
        ).items():
            errors[key].append(message)
        return builtins

    @staticmethod
    def _slug(
        data: EntryEditData, slug: str, *, taken: set[str], errors: _Errors
    ) -> str:
        """Return the slug to save under: the asked one, the kept one, or a new one."""
        if asked := data["slug"]:
            name = Message(gettext_noop("Address"))
            errors["slug"].extend(slug_errors(name, asked))
            if asked in taken:
                errors["slug"].append(
                    Message(
                        gettext_noop("Another entry of this type uses this address.")
                    )
                )
            return asked
        if slug:
            return slug
        if not (made := _free_slug(data["title"], taken)):
            errors["slug"].append(
                Message(
                    gettext_noop(
                        "No address can be made from this title. Type an address."
                    )
                )
            )
        return made

    def _check_files(
        self, data: EntryEditData, entry_type: EntryTypeDTO, *, errors: _Errors
    ) -> None:
        """Check the cover and the parts against the stored files and the type."""
        alts = {asset.path: asset.alt for asset in self._assets.list_all()}
        if data["cover"] and data["cover"] not in alts:
            errors["cover"].append(
                Message(gettext_noop("This file is not among the media."))
            )
        for part in data["parts"]:
            if part["asset"] and part["asset"] not in alts:
                template = gettext_noop("The file %(path)r is not among the media.")
                errors["parts"].append(Message(template, path=part["asset"]))
                continue
            alt = alts[part["asset"]] if part["asset"] else None
            errors["parts"].extend(self._schema.check_part(part, alt))
        kinds = [part["kind"] for part in data["parts"]]
        errors["parts"].extend(
            self._schema.check_part_kinds(
                entry_type, kinds, complete=data["status"] == EntryStatus.PUBLISHED
            )
        )

    def _link_errors(
        self,
        key: _EntryKey,
        relations: list[RelationData],
        *,
        source: RelationEndDTO,
        types: Mapping[str, EntryTypeDTO],
        entries: Mapping[_EntryKey, EntryDTO],
    ) -> list[Message | str]:
        """Return what is wrong with the links out of the entry at `key`."""

        def containers(keys: set[_EntryKey]) -> list[_EntryKey]:
            return [
                (r.target.type_key, r.target.slug)
                for k in keys
                if k in entries
                for r in entries[k].relations
                if r.role == RelationRole.PART_OF
            ]

        found: list[Message | str] = []
        for relation in relations:
            if (target := (relation["target_type"], relation["target_slug"])) == key:
                found.append(Message(gettext_noop("An entry cannot link to itself.")))
            elif (linked := entries.get(target)) is None:
                template = gettext_noop("There is no entry %(entry)s.")
                found.append(Message(template, entry="/".join(target)))
            else:
                end = RelationEndDTO(
                    entry_type=types[linked.type_key], status=linked.status
                )
                role = relation["role"]
                found.extend(
                    f"{linked.title}: {message}"
                    for message in (
                        *self._schema.check_relation(role, source=source, target=end),
                        *self._schema.check_loop(
                            role, entry=key, target=target, containers=containers
                        ),
                    )
                )
        if source.status == EntryStatus.DRAFT:
            return found
        roles = [relation["role"] for relation in relations]
        return found + self._schema.check_relation_roles(source.entry_type, roles)

    @override
    def delete(self, type_key: str, slug: str) -> None:
        self._entries.delete(type_key, slug)
