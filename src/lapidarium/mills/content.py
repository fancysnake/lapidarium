"""Content as export format v3: export, import, local setup, first boot."""

from __future__ import annotations

import io
from collections import Counter
from functools import partial
from typing import TYPE_CHECKING, override

from PIL import Image

from lapidarium.mills.metadata import validate_metadata
from lapidarium.mills.schema import slug_errors, type_errors, url_errors
from lapidarium.pacts.content import (
    BundleValidationError,
    ContentBundle,
    ContentSummaryDTO,
    EntryData,
    EntryDTO,
    EntryStatus,
    EntryTypeData,
    EntryTypeDTO,
    FirstBootDTO,
    LocalSetupDTO,
    MetadataValidationError,
    RelationEndDTO,
    RelationRole,
    ShowcaseData,
    ShowcaseDTO,
    TypeRole,
    clear_unused_builtins,
)
from lapidarium.pacts.messages import Message
from lapidarium.pacts.services import (
    ContentExportServiceProtocol,
    ContentImportServiceProtocol,
    FirstBootServiceProtocol,
    LocalSetupServiceProtocol,
    SchemaServiceProtocol,
)
from lapidarium.pacts.site import BUTTON_SIZE
from lapidarium.specs import gettext_noop

if TYPE_CHECKING:
    from collections.abc import Collection, Iterator, Mapping
    from pathlib import Path

    from lapidarium.pacts.content import (
        AccountRepositoryProtocol,
        AssetData,
        ContentStoreProtocol,
        EntryRepositoryProtocol,
        EntryTypeRepositoryProtocol,
        FieldDefinitionData,
        FieldDefinitionDTO,
        MediaAssetDTO,
        MediaAssetRepositoryProtocol,
        Metadata,
        PageCacheProtocol,
    )
    from lapidarium.pacts.db import TransactionProtocol
    from lapidarium.pacts.site import ProfileData, ProfileDTO, ProfileRepositoryProtocol

type _EntryKey = tuple[str, str]


def entry_to_data(entry: EntryDTO, role: TypeRole) -> EntryData:
    """Entry as export data, built-ins the role does not use left empty."""
    data: EntryData = {
        "type": entry.type_key,
        "slug": entry.slug,
        "title": entry.title,
        "summary": entry.summary,
        "date": entry.date,
        "start_at": entry.start_at,
        "end_at": entry.end_at,
        "location": entry.location,
        "is_online": entry.is_online,
        "external_url": entry.external_url,
        "status": entry.status,
        "featured": entry.featured,
        "hide_from_whats_new": entry.hide_from_whats_new,
        "license": entry.license,
        "outcome": entry.outcome,
        "cover": entry.cover.path if entry.cover else "",
        "tags": list(entry.tags),
        "metadata": dict(entry.metadata),
        "parts": [
            {
                "kind": part.kind,
                "text": part.text,
                "url": part.url,
                "asset": part.asset.path if part.asset else "",
                "caption": part.caption,
                "options": dict(part.options),
            }
            for part in entry.parts
        ],
        "relations": [
            {
                "role": relation.role,
                "target_type": relation.target.type_key,
                "target_slug": relation.target.slug,
            }
            for relation in entry.relations
        ],
        "syndication": [
            {"platform": link.platform, "url": link.url} for link in entry.syndication
        ],
        "created_at": entry.created_at,
        "updated_at": entry.updated_at,
    }
    clear_unused_builtins(data, role)
    return data


def field_to_data(field: FieldDefinitionDTO) -> FieldDefinitionData:
    return {
        "key": field.key,
        "label": field.label,
        "kind": field.kind,
        "required": field.required,
        "choices": list(field.choices),
        "url_kind": field.url_kind,
        "target_type": field.target_type,
        "show_on_card": field.show_on_card,
        "show_in_metadata_panel": field.show_in_metadata_panel,
    }


def type_to_data(entry_type: EntryTypeDTO) -> EntryTypeData:
    return {
        "key": entry_type.key,
        "label": entry_type.label,
        "label_plural": entry_type.label_plural,
        "route": entry_type.route,
        "colour": entry_type.colour,
        "tint": entry_type.tint,
        "icon": entry_type.icon,
        "order": entry_type.order,
        "in_menu": entry_type.in_menu,
        "role": entry_type.role,
        "allowed_parts": list(entry_type.allowed_parts),
        "required_parts": list(entry_type.required_parts),
        "door_enabled": entry_type.door_enabled,
        "door_label": entry_type.door_label,
        "door_pick": entry_type.door_pick,
        "door_min_entries": entry_type.door_min_entries,
        "list_filters": list(entry_type.list_filters),
        "has_detail_page": entry_type.has_detail_page,
        "fields": [field_to_data(field) for field in entry_type.fields],
    }


class ContentExportService(ContentExportServiceProtocol):
    """Published content, its types and the assets it uses, as export format v3."""

    def __init__(
        self,
        *,
        types: EntryTypeRepositoryProtocol,
        entries: EntryRepositoryProtocol,
        assets: MediaAssetRepositoryProtocol,
        profile: ProfileRepositoryProtocol,
        store: ContentStoreProtocol,
    ) -> None:
        self._types = types
        self._entries = entries
        self._assets = assets
        self._profile = profile
        self._store = store

    @override
    def export(self, root: Path) -> ContentSummaryDTO:
        profile = self._profile.get()
        published = self._entries.list_published()
        types = self._types.list_all()
        roles = {t.key: t.role for t in types}
        if drafts := {
            f"content/{entry.type_key}/{entry.slug}.md": messages
            for entry in published
            if (messages := _draft_links(entry))
        }:
            raise BundleValidationError(drafts)
        links = self._profile.list_links()
        friends = self._profile.list_friends()
        used: list[MediaAssetDTO | None] = [
            *((profile.photo, profile.button) if profile else ()),
            *(friend.button for friend in friends),
            *(entry.cover for entry in published),
            *(part.asset for entry in published for part in entry.parts),
        ]
        alts = {asset.path: asset.alt for asset in used if asset}
        bundle: ContentBundle = {
            "profile": _profile_to_data(profile) if profile else None,
            "links": [
                {"platform": link.platform, "url": link.url, "label": link.label}
                for link in links
            ],
            "friends": [
                {
                    "name": friend.name,
                    "url": friend.url,
                    "button": friend.button.path if friend.button else "",
                }
                for friend in friends
            ],
            "showcases": [
                _showcase_to_data(showcase)
                for showcase in self._entries.list_showcases()
            ],
            "types": [type_to_data(t) for t in types],
            "entries": [
                entry_to_data(entry, roles[entry.type_key]) for entry in published
            ],
            "assets": [
                {"path": path, "alt": alt, "content": self._assets.read(path)}
                for path, alt in sorted(alts.items())
            ],
        }
        self._store.write(root, bundle)
        return _summary(bundle)


def _role_errors(entry_type: EntryTypeDTO, locked: Mapping[str, TypeRole]) -> list[str]:
    locked_role = locked.get(entry_type.key)
    if locked_role is None or locked_role == entry_type.role:
        return []
    return [
        (
            f"Role cannot change from {locked_role} to {entry_type.role}: "
            "the type has entries."
        )
    ]


def _draft_links(entry: EntryDTO) -> list[str]:
    """Links the relation rules forbid; only data written around them has any."""
    return [
        f"Links to the draft {r.target.type_key}/{r.target.slug}."
        for r in entry.relations
        if r.target.status != EntryStatus.PUBLISHED
    ]


def _is_button(content: bytes) -> bool:
    """Whether the bytes are an image of exactly `BUTTON_SIZE`."""
    try:
        image = Image.open(io.BytesIO(content))
    except OSError, ValueError, Image.DecompressionBombError:
        return False
    with image:
        return image.size == BUTTON_SIZE


def _profile_buttons(bundle: ContentBundle) -> Iterator[tuple[str, str]]:
    """Each button path profile.yaml refers to, labelled; blank when unset."""
    if profile := bundle["profile"]:
        yield "Button", profile["button"]
    for friend in bundle["friends"]:
        yield f"Button of {friend['name']!r}", friend["button"]


def _profile_assets(bundle: ContentBundle) -> Iterator[tuple[str, str]]:
    """Each asset path profile.yaml refers to, labelled; blank when unset."""
    if profile := bundle["profile"]:
        yield "Photo", profile["photo"]
    yield from _profile_buttons(bundle)


def _profile_urls(bundle: ContentBundle) -> Iterator[tuple[str, str]]:
    """Each address profile.yaml links out to, labelled."""
    for link in bundle["links"]:
        yield f"Link {link['label']!r}", link["url"]
    for friend in bundle["friends"]:
        yield f"Friend {friend['name']!r}", friend["url"]


def _profile_errors(
    bundle: ContentBundle, *, assets: Mapping[str, AssetData]
) -> list[str]:
    width, height = BUTTON_SIZE
    return [
        *(
            f"{label} is not among the assets."
            for label, path in _profile_assets(bundle)
            if path and path not in assets
        ),
        *(
            f"{label} is not an {width}x{height} image."
            for label, path in _profile_buttons(bundle)
            if path in assets and not _is_button(assets[path]["content"])
        ),
        *(
            f"{label}: {message}"
            for label, url in _profile_urls(bundle)
            for message in url_errors(url)
        ),
    ]


def _showcase_to_data(showcase: ShowcaseDTO) -> ShowcaseData:
    """Keep only the showcase entries the export carries."""
    return {
        "title": showcase.title,
        "intro": showcase.intro,
        "hidden": showcase.hidden,
        "entries": [
            {"type": ref.type_key, "slug": ref.slug}
            for ref in showcase.entries
            if ref.status == EntryStatus.PUBLISHED
        ],
    }


def _showcase_errors(
    bundle: ContentBundle, *, entries: Collection[_EntryKey]
) -> list[str]:
    messages: list[str] = []
    for showcase in bundle["showcases"]:
        where = f"Showcase {showcase['title']!r}"
        counts = Counter((item["type"], item["slug"]) for item in showcase["entries"])
        for (type_key, slug), count in counts.items():
            if (type_key, slug) not in entries:
                messages.append(f"{where}: {type_key}/{slug} is not among the entries.")
            if count > 1:
                messages.append(f"{where}: {type_key}/{slug} is listed twice.")
    return messages


def _profile_to_data(profile: ProfileDTO) -> ProfileData:
    return {
        "name": profile.name,
        "handle": profile.handle,
        "tagline": profile.tagline,
        "photo": profile.photo.path if profile.photo else "",
        "bio": profile.bio,
        "email": profile.email,
        "button": profile.button.path if profile.button else "",
        "friends_title": profile.friends_title,
        "friends_intro": profile.friends_intro,
    }


def _summary(bundle: ContentBundle) -> ContentSummaryDTO:
    return ContentSummaryDTO(
        types=len(bundle["types"]),
        entries=len(bundle["entries"]),
        assets=len(bundle["assets"]),
    )


class ContentImportService(ContentImportServiceProtocol):
    """Check a bundle against its types and stored role locks, then upsert it whole."""

    def __init__(
        self,
        *,
        schema: SchemaServiceProtocol,
        transaction: TransactionProtocol,
        types: EntryTypeRepositoryProtocol,
        entries: EntryRepositoryProtocol,
        assets: MediaAssetRepositoryProtocol,
        profile: ProfileRepositoryProtocol,
        store: ContentStoreProtocol,
    ) -> None:
        self._schema = schema
        self._transaction = transaction
        self._types = types
        self._entries = entries
        self._assets = assets
        self._profile = profile
        self._store = store

    @override
    def import_from(self, root: Path) -> ContentSummaryDTO:
        return self._load(self._store.read(root))

    @override
    def demo_names(self) -> tuple[str, ...]:
        return self._store.demo_names()

    @override
    def load_demo(self, name: str) -> ContentSummaryDTO:
        return self._load(self._store.read_demo(name))

    @override
    def seed_demo(self, name: str) -> ContentSummaryDTO:
        return self._load(self._store.read_demo(name), defer_files=False)

    def _load(
        self, bundle: ContentBundle, *, defer_files: bool = True
    ) -> ContentSummaryDTO:
        types = [self._with_tint(t) for t in bundle["types"]]
        schemas = {t["key"]: EntryTypeDTO.model_validate(t) for t in types}
        metadata = self._check(schemas, bundle, locked=self._types.roles_in_use())
        with self._transaction.atomic():
            for asset in bundle["assets"]:
                self._assets.save(asset)
                write = partial(
                    self._assets.write, asset["path"], content=asset["content"]
                )
                if defer_files:
                    # Storage is not transactional: files change only once rows commit.
                    self._transaction.on_commit(write)
                else:
                    write()
            self._types.save_all(types)
            for entry in bundle["entries"]:
                key = (entry["type"], entry["slug"])
                self._entries.save({**entry, "metadata": metadata[key]})
            for entry in bundle["entries"]:
                self._entries.set_relations(
                    entry["type"], entry["slug"], relations=entry["relations"]
                )
            if bundle["profile"]:
                self._profile.save(bundle["profile"])
            self._profile.replace_links(bundle["links"])
            self._profile.replace_friends(bundle["friends"])
            self._entries.replace_showcases(bundle["showcases"])
        return _summary(bundle)

    def _with_tint(self, entry_type: EntryTypeData) -> EntryTypeData:
        if entry_type["tint"]:
            return entry_type
        return {**entry_type, "tint": self._schema.derive_tint(entry_type["colour"])}

    def _check(
        self,
        schemas: Mapping[str, EntryTypeDTO],
        bundle: ContentBundle,
        *,
        locked: Mapping[str, TypeRole],
    ) -> dict[_EntryKey, Metadata]:
        """Each entry's cleaned metadata; `BundleValidationError` on any problem."""
        errors = {
            f"types/{type_key}.yaml": messages
            for type_key, schema in schemas.items()
            if (
                messages := [
                    *(str(error) for error in type_errors(self._schema, schema)),
                    *_role_errors(schema, locked),
                ]
            )
        }
        assets = {a["path"]: a for a in bundle["assets"]}
        entries = {
            (e["type"], e["slug"]): e for e in bundle["entries"] if e["type"] in schemas
        }
        metadata: dict[_EntryKey, Metadata] = {}
        for entry in bundle["entries"]:
            key = (entry["type"], entry["slug"])
            where = f"content/{entry['type']}/{entry['slug']}.md"
            if (entry_type := schemas.get(entry["type"])) is None:
                errors[where] = [f"Unknown type {entry['type']!r}."]
                continue
            messages = []
            try:
                metadata[key] = validate_metadata(
                    entry_type, entry["metadata"], complete=entry["status"].complete
                )
            except MetadataValidationError as exc:
                messages.extend(f"metadata.{k}: {m}" for k, m in exc.errors.items())
            messages.extend(self._entry_errors(entry, entry_type, assets=assets))
            messages.extend(
                self._relation_errors(key, schemas=schemas, entries=entries)
            )
            if messages:
                errors[where] = messages
        if messages := _profile_errors(bundle, assets=assets):
            errors["profile.yaml"] = messages
        if messages := _showcase_errors(bundle, entries=entries.keys()):
            errors["showcases.yaml"] = messages
        if errors:
            raise BundleValidationError(errors)
        return metadata

    def _relation_errors(
        self,
        key: _EntryKey,
        *,
        schemas: Mapping[str, EntryTypeDTO],
        entries: Mapping[_EntryKey, EntryData],
    ) -> list[str]:
        def containers(keys: set[_EntryKey]) -> list[_EntryKey]:
            return [
                (r["target_type"], r["target_slug"])
                for k in keys
                if k in entries
                for r in entries[k]["relations"]
                if r["role"] == RelationRole.PART_OF
            ]

        entry = entries[key]
        source = RelationEndDTO(entry_type=schemas[key[0]], status=entry["status"])
        links = [
            (r["role"], (r["target_type"], r["target_slug"]))
            for r in entry["relations"]
        ]
        messages: list[str] = []
        for role, target in links:
            if target == key:
                messages.append("Relation to itself.")
            elif (linked := entries.get(target)) is None:
                messages.append(f"Relation to missing {'/'.join(target)}.")
            else:
                end = RelationEndDTO(
                    entry_type=schemas[target[0]], status=linked["status"]
                )
                found = [
                    *self._schema.check_relation(role, source=source, target=end),
                    *self._schema.check_loop(
                        role, entry=key, target=target, containers=containers
                    ),
                ]
                messages.extend(f"Relation to {'/'.join(target)}: {m}" for m in found)
        if entry["status"].complete:
            roles = [role for role, _ in links]
            messages.extend(self._schema.check_relation_roles(source.entry_type, roles))
        return messages

    def _entry_errors(
        self,
        entry: EntryData,
        entry_type: EntryTypeDTO,
        *,
        assets: Mapping[str, AssetData],
    ) -> list[str]:
        slug = Message(gettext_noop("Slug"))
        messages = [str(error) for error in slug_errors(slug, entry["slug"])]
        complete = entry["status"].complete
        builtins = self._schema.check_builtins(
            entry_type.role, entry, complete=complete
        )
        messages.extend(f"{k}: {m}" for k, m in builtins.items())
        messages.extend(
            f"Tag {tag!r} contains a comma." for tag in entry["tags"] if "," in tag
        )
        if entry["cover"] and entry["cover"] not in assets:
            messages.append(f"Cover {entry['cover']!r} is not among the assets.")
        for part in entry["parts"]:
            if part["asset"] and part["asset"] not in assets:
                messages.append(f"Asset {part['asset']!r} is not among the assets.")
                continue
            alt = assets[part["asset"]]["alt"] if part["asset"] else None
            messages.extend(self._schema.check_part(part, alt))
        kinds = [part["kind"] for part in entry["parts"]]
        messages.extend(
            self._schema.check_part_kinds(entry_type, kinds, complete=complete)
        )
        return messages


class PageClearingImportService(ContentImportServiceProtocol):
    """Import, then drop the rendered pages once the import commits.

    The import's bulk writes send no save signal, so they clear no page.
    """

    def __init__(
        self,
        *,
        content_import: ContentImportServiceProtocol,
        transaction: TransactionProtocol,
        pages: PageCacheProtocol,
    ) -> None:
        self._content_import = content_import
        self._transaction = transaction
        self._pages = pages

    @override
    def import_from(self, root: Path) -> ContentSummaryDTO:
        return self._then_clear(self._content_import.import_from(root))

    @override
    def demo_names(self) -> tuple[str, ...]:
        return self._content_import.demo_names()

    @override
    def load_demo(self, name: str) -> ContentSummaryDTO:
        return self._then_clear(self._content_import.load_demo(name))

    @override
    def seed_demo(self, name: str) -> ContentSummaryDTO:
        return self._then_clear(self._content_import.seed_demo(name))

    def _then_clear(self, summary: ContentSummaryDTO) -> ContentSummaryDTO:
        self._transaction.on_commit(self._pages.clear)
        return summary


class LocalSetupService(LocalSetupServiceProtocol):
    """Demo content plus an admin login: a local instance ready to click through."""

    def __init__(
        self,
        *,
        content_import: ContentImportServiceProtocol,
        transaction: TransactionProtocol,
        accounts: AccountRepositoryProtocol,
    ) -> None:
        self._content_import = content_import
        self._transaction = transaction
        self._accounts = accounts

    @override
    def set_up(self, demo: str, *, username: str, password: str) -> LocalSetupDTO:
        with self._transaction.atomic():
            content = self._content_import.load_demo(demo)
            created = self._accounts.ensure_superuser(username, password=password)
        return LocalSetupDTO(content=content, superuser_created=created)


class FirstBootService(FirstBootServiceProtocol):
    """Set up a database nobody has used; leave a used one alone.

    Any account marks the database as used, so a restart never touches a login
    and a demo the owner deleted stays deleted. Existing types block the demo
    too: an instance with no admin password never gets an account, and would
    reload the demo on every restart.
    """

    def __init__(
        self,
        *,
        content_import: ContentImportServiceProtocol,
        transaction: TransactionProtocol,
        accounts: AccountRepositoryProtocol,
        types: EntryTypeRepositoryProtocol,
    ) -> None:
        self._content_import = content_import
        self._transaction = transaction
        self._accounts = accounts
        self._types = types

    @override
    def run(self, demo: str, *, username: str, password: str) -> FirstBootDTO:
        with self._transaction.atomic():
            if self._accounts.any_exist():
                return FirstBootDTO(content=None, superuser_created=False)
            content = (
                self._content_import.seed_demo(demo)
                if demo and not self._types.list_all()
                else None
            )
            if password:
                self._accounts.ensure_superuser(username, password=password)
        return FirstBootDTO(content=content, superuser_created=bool(password))
