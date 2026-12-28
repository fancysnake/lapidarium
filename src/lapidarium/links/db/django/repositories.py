"""Repositories: the adapter's public surface, speaking DTOs and write dicts."""

from __future__ import annotations

from collections import defaultdict
from typing import TYPE_CHECKING, override

from django.contrib.auth import get_user_model
from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from django.db import IntegrityError
from django.db.models import Count, F, Prefetch, QuerySet

from lapidarium.links.db.django.models import (
    Entry,
    EntryType,
    ExternalItem,
    FieldDefinition,
    Friend,
    Link,
    Maintenance,
    MediaAsset,
    MediaFolder,
    Part,
    Profile,
    Relation,
    Showcase,
    ShowcaseItem,
    SyndicationLink,
    Tag,
)
from lapidarium.pacts.catalogue import ExternalItemDTO, ExternalItemRepositoryProtocol
from lapidarium.pacts.content import (
    PATH_LENGTH,
    AccountRepositoryProtocol,
    AssetData,
    DoorPick,
    EntryDTO,
    EntryRefDTO,
    EntryRepositoryProtocol,
    EntryStatus,
    EntryTypeDTO,
    EntryTypeRepositoryProtocol,
    FieldDefinitionDTO,
    FieldKind,
    MediaAssetDTO,
    MediaAssetRepositoryProtocol,
    NotFoundError,
    PartDTO,
    PartKind,
    RelationDTO,
    RelationRole,
    ShowcaseDTO,
    SyndicationLinkDTO,
    TypeRole,
    UrlKind,
)
from lapidarium.pacts.maintenance import MaintenanceDTO, MaintenanceRepositoryProtocol
from lapidarium.pacts.media import (
    MediaFileDTO,
    MediaFolderRepositoryProtocol,
    MediaMoveError,
    MediaUseDTO,
    MediaUseKind,
    inside,
    lineage,
    parent_folder,
)
from lapidarium.pacts.site import (
    FriendDTO,
    LinkDTO,
    ProfileDTO,
    ProfileRepositoryProtocol,
)

if TYPE_CHECKING:
    from collections.abc import Collection, Sequence

    from lapidarium.pacts.content import (
        EntryData,
        EntryTypeData,
        FieldDefinitionData,
        MetadataValue,
        RelationData,
        ShowcaseData,
        UploadData,
    )
    from lapidarium.pacts.site import FriendData, LinkData, ProfileData, ProfileTextData


def field_dto(field: FieldDefinition) -> FieldDefinitionDTO:
    return FieldDefinitionDTO(
        key=field.key,
        label=field.label,
        kind=FieldKind(field.kind),
        required=field.required,
        choices=tuple(field.choices),
        url_kind=UrlKind(field.url_kind),
        target_type=field.target_type.key if field.target_type else "",
        show_on_card=field.show_on_card,
        show_in_metadata_panel=field.show_in_metadata_panel,
    )


def _field_definition(
    field: FieldDefinitionData, *, entry_type: EntryType, order: int
) -> FieldDefinition:
    return FieldDefinition(
        entry_type=entry_type,
        order=order,
        key=field["key"],
        label=field["label"],
        kind=field["kind"],
        required=field["required"],
        choices=field["choices"],
        url_kind=field["url_kind"],
        show_on_card=field["show_on_card"],
        show_in_metadata_panel=field["show_in_metadata_panel"],
        target_type=(
            EntryType.objects.get(key=field["target_type"])
            if field["target_type"]
            else None
        ),
    )


def entry_type_dto(entry_type: EntryType) -> EntryTypeDTO:
    """Build from a type whose `fields` (with `target_type`) are loaded or loadable."""
    return EntryTypeDTO(
        key=entry_type.key,
        label=entry_type.label,
        label_plural=entry_type.label_plural,
        route=entry_type.route,
        colour=entry_type.colour,
        tint=entry_type.tint,
        icon=entry_type.icon,
        order=entry_type.order,
        in_menu=entry_type.in_menu,
        role=TypeRole(entry_type.role),
        allowed_parts=tuple(entry_type.allowed_parts),
        required_parts=tuple(entry_type.required_parts),
        door_enabled=entry_type.door_enabled,
        door_label=entry_type.door_label,
        door_pick=DoorPick(entry_type.door_pick),
        door_min_entries=entry_type.door_min_entries,
        list_filters=tuple(entry_type.list_filters),
        has_detail_page=entry_type.has_detail_page,
        fields=tuple(field_dto(f) for f in entry_type.fields.all()),
    )


def _entry_type_columns(data: EntryTypeData) -> dict[str, object]:
    return {
        "label": data["label"],
        "label_plural": data["label_plural"],
        "route": data["route"],
        "colour": data["colour"],
        "tint": data["tint"],
        "icon": data["icon"],
        "order": data["order"],
        "in_menu": data["in_menu"],
        "role": data["role"],
        "allowed_parts": data["allowed_parts"],
        "required_parts": data["required_parts"],
        "door_enabled": data["door_enabled"],
        "door_label": data["door_label"],
        "door_pick": data["door_pick"],
        "door_min_entries": data["door_min_entries"],
        "list_filters": data["list_filters"],
        "has_detail_page": data["has_detail_page"],
    }


def asset_dto(asset: MediaAsset) -> MediaAssetDTO:
    return MediaAssetDTO(path=asset.file.name or "", url=asset.file.url, alt=asset.alt)


def _entry_ref(entry: Entry) -> EntryRefDTO:
    return EntryRefDTO(
        type_key=entry.type.key,
        route=entry.type.route,
        has_detail_page=entry.type.has_detail_page,
        slug=entry.slug,
        title=entry.title,
        status=EntryStatus(entry.status),
    )


def _entry_dto(entry: Entry) -> EntryDTO:
    return EntryDTO(
        type_key=entry.type.key,
        route=entry.type.route,
        has_detail_page=entry.type.has_detail_page,
        slug=entry.slug,
        title=entry.title,
        summary=entry.summary,
        date=entry.date,
        start_at=entry.start_at,
        end_at=entry.end_at,
        location=entry.location,
        is_online=entry.is_online,
        external_url=entry.external_url,
        status=EntryStatus(entry.status),
        featured=entry.featured,
        hide_from_whats_new=entry.hide_from_whats_new,
        license=entry.license,
        outcome=entry.outcome,
        cover=asset_dto(entry.cover) if entry.cover else None,
        tags=tuple(tag.name for tag in entry.tags.all()),
        metadata=entry.metadata,
        parts=tuple(
            PartDTO(
                kind=PartKind(part.kind),
                text=part.text,
                url=part.url,
                asset=asset_dto(part.asset) if part.asset else None,
                caption=part.caption,
                options=part.options,
            )
            for part in entry.parts.all()
        ),
        relations=tuple(
            RelationDTO(role=relation.role, target=_entry_ref(relation.to_entry))
            for relation in entry.relations.all()
        ),
        syndication=tuple(
            SyndicationLinkDTO.model_validate(link) for link in entry.syndication.all()
        ),
        created_at=entry.created_at,
        updated_at=entry.updated_at,
    )


def _asset_by_path(path: str) -> MediaAsset | None:
    if not path:
        return None
    try:
        return MediaAsset.objects.get(file=path)
    except MediaAsset.DoesNotExist:
        raise NotFoundError(path) from None


def _entry_by_key(type_key: str, slug: str) -> Entry:
    try:
        return Entry.objects.get(type__key=type_key, slug=slug)
    except Entry.DoesNotExist:
        msg = f"{type_key}/{slug}"
        raise NotFoundError(msg) from None


class EntryTypeRepository(EntryTypeRepositoryProtocol):
    @override
    def list_all(self) -> list[EntryTypeDTO]:
        types = EntryType.objects.prefetch_related(
            Prefetch(
                "fields", queryset=FieldDefinition.objects.select_related("target_type")
            )
        )
        return [entry_type_dto(t) for t in types]

    @override
    def roles_in_use(self) -> dict[str, TypeRole]:
        types = EntryType.objects.filter(entries__isnull=False).distinct()
        return {key: TypeRole(role) for key, role in types.values_list("key", "role")}

    @override
    def entry_counts(self) -> dict[str, int]:
        counted = EntryType.objects.annotate(entry_count=Count("entries"))
        return dict(counted.values_list("key", "entry_count"))

    @override
    def containment(self) -> set[tuple[str, str]]:
        links = Relation.objects.filter(role=RelationRole.PART_OF)
        return set(links.values_list("from_entry__type__key", "to_entry__type__key"))

    @override
    def part_holders(self, type_key: str) -> dict[PartKind, int]:
        held = (
            Part.objects.filter(entry__type__key=type_key)
            .values("kind")
            .annotate(holders=Count("entry", distinct=True))
        )
        return {PartKind(row["kind"]): row["holders"] for row in held}

    @override
    def field_values(
        self, type_key: str, field_key: str
    ) -> list[tuple[EntryRefDTO, MetadataValue | None]]:
        entries = Entry.objects.filter(
            type__key=type_key, metadata__has_key=field_key
        ).select_related("type")
        return [(_entry_ref(entry), entry.metadata[field_key]) for entry in entries]

    @override
    def linking_entries(self, type_key: str, role: str) -> list[EntryRefDTO]:
        entries = Entry.objects.filter(type__key=type_key, relations__role=role)
        return [_entry_ref(e) for e in entries.distinct().select_related("type")]

    @override
    def save_all(self, types: Sequence[EntryTypeData]) -> None:
        # Every type exists before any field points at one as its target.
        saved = {
            data["key"]: EntryType.objects.update_or_create(
                key=data["key"], defaults=_entry_type_columns(data)
            )[0]
            for data in types
        }
        for data in types:
            entry_type = saved[data["key"]]
            entry_type.fields.all().delete()
            FieldDefinition.objects.bulk_create(
                _field_definition(field, entry_type=entry_type, order=order)
                for order, field in enumerate(data["fields"])
            )


def _entries() -> QuerySet[Entry]:
    return Entry.objects.select_related("type", "cover").prefetch_related(
        "tags",
        "syndication",
        Prefetch("parts", queryset=Part.objects.select_related("asset")),
        Prefetch(
            "relations", queryset=Relation.objects.select_related("to_entry__type")
        ),
    )


def _published() -> QuerySet[Entry]:
    return _entries().filter(status=EntryStatus.PUBLISHED)


class EntryRepository(EntryRepositoryProtocol):
    @override
    def list_published(self) -> list[EntryDTO]:
        entries = _published().order_by("type__order", "type__key", "slug")
        return [_entry_dto(entry) for entry in entries]

    @override
    def list_all(self) -> list[EntryDTO]:
        entries = _entries().order_by("-updated_at", "type__key", "slug")
        return [_entry_dto(entry) for entry in entries]

    @override
    def search(self, terms: Sequence[str], *, limit: int) -> list[EntryDTO]:
        entries = _published().order_by("type__order", "type__key", "slug")
        for term in terms:
            entries = entries.filter(search_text__icontains=term)
        return [_entry_dto(entry) for entry in entries[:limit]]

    @override
    def save(self, data: EntryData) -> None:
        entry, _ = Entry.objects.update_or_create(
            type=EntryType.objects.get(key=data["type"]),
            slug=data["slug"],
            defaults={
                "title": data["title"],
                "summary": data["summary"],
                "external_url": data["external_url"],
                "status": data["status"],
                "featured": data["featured"],
                "hide_from_whats_new": data["hide_from_whats_new"],
                "license": data["license"],
                "cover": _asset_by_path(data["cover"]),
                "metadata": data["metadata"],
                "date": data["date"],
                "start_at": data["start_at"],
                "end_at": data["end_at"],
                "location": data["location"],
                "is_online": data["is_online"],
                "outcome": data["outcome"],
            },
        )
        entry.tags.set(Tag.objects.get_or_create(name=name)[0] for name in data["tags"])
        entry.parts.all().delete()
        Part.objects.bulk_create(
            Part(
                entry=entry,
                order=order,
                kind=part["kind"],
                text=part["text"],
                url=part["url"],
                asset=_asset_by_path(part["asset"]),
                caption=part["caption"],
                options=part["options"],
            )
            for order, part in enumerate(data["parts"])
        )
        entry.syndication.all().delete()
        SyndicationLink.objects.bulk_create(
            SyndicationLink(entry=entry, platform=link["platform"], url=link["url"])
            for link in data["syndication"]
        )
        entry.refresh_search_text()
        stamps = {key: data[key] for key in ("created_at", "updated_at") if data[key]}
        if stamps:
            Entry.objects.filter(pk=entry.pk).update(**stamps)

    @override
    def set_relations(
        self, type_key: str, slug: str, *, relations: Sequence[RelationData]
    ) -> None:
        source = _entry_by_key(type_key, slug)
        source.relations.all().delete()
        Relation.objects.bulk_create(
            Relation(
                from_entry=source,
                to_entry=_entry_by_key(
                    relation["target_type"], relation["target_slug"]
                ),
                role=relation["role"],
                order=order,
            )
            for order, relation in enumerate(relations)
        )

    @override
    def rename(self, type_key: str, slug: str, *, to: str) -> None:
        entry = _entry_by_key(type_key, slug)
        entry.slug = to
        entry.save(update_fields=["slug"])

    @override
    def delete(self, type_key: str, slug: str) -> None:
        _entry_by_key(type_key, slug).delete()

    @override
    def list_showcases(self) -> list[ShowcaseDTO]:
        items = ShowcaseItem.objects.select_related("entry__type")
        showcases = Showcase.objects.prefetch_related(Prefetch("items", queryset=items))
        return [
            ShowcaseDTO(
                title=showcase.title,
                intro=showcase.intro,
                hidden=showcase.hidden,
                entries=tuple(_entry_ref(item.entry) for item in showcase.items.all()),
            )
            for showcase in showcases
        ]

    @override
    def replace_showcases(self, showcases: Sequence[ShowcaseData]) -> None:
        Showcase.objects.all().delete()
        for order, data in enumerate(showcases):
            showcase = Showcase.objects.create(
                title=data["title"],
                intro=data["intro"],
                hidden=data["hidden"],
                order=order,
            )
            ShowcaseItem.objects.bulk_create(
                ShowcaseItem(
                    showcase=showcase,
                    entry=_entry_by_key(item["type"], item["slug"]),
                    order=position,
                )
                for position, item in enumerate(data["entries"])
            )


# Every relation to a file. `MediaAssetRepository.files` reports a use for each.
MEDIA_RELATIONS = (
    (Entry, "cover"),
    (Part, "asset"),
    (Profile, "photo"),
    (Profile, "button"),
    (Friend, "button"),
)


class MediaAssetRepository(MediaAssetRepositoryProtocol):
    @override
    def read(self, path: str) -> bytes:
        with default_storage.open(path) as file:
            content: bytes = file.read()
        return content

    @override
    def save(self, data: AssetData) -> MediaAssetDTO:
        asset, _ = MediaAsset.objects.update_or_create(
            file=data["path"], defaults={"alt": data["alt"]}
        )
        return asset_dto(asset)

    @override
    def write(self, path: str, *, content: bytes) -> None:
        # The path is the asset's identity in an export, so it is kept exactly.
        if default_storage.exists(path):
            default_storage.delete(path)
        if (name := default_storage.save(path, ContentFile(content))) != path:
            default_storage.delete(name)
            msg = f"Storage saved {path!r} as {name!r}."
            raise OSError(msg)

    @override
    def remove(self, path: str) -> None:
        # shortcut: a move onto `path` that commits after this check loses its
        # file; lock the path when concurrent moves must be safe.
        if not MediaAsset.objects.filter(file=path).exists():
            default_storage.delete(path)

    @override
    def list_all(self, *, paths: Collection[str] | None = None) -> list[MediaAssetDTO]:
        assets = MediaAsset.objects.all()
        if paths is not None:
            assets = assets.filter(file__in=paths)
        return [asset_dto(asset) for asset in assets]

    @override
    def list_unused(self) -> list[MediaAssetDTO]:
        assets = MediaAsset.objects.all()
        for users, field in MEDIA_RELATIONS:
            # A null in the subquery would make NOT IN match no row.
            used = users.objects.exclude(**{field: None}).values(field)
            assets = assets.exclude(pk__in=used)
        return [asset_dto(asset) for asset in assets]

    @override
    def add(self, data: UploadData) -> None:
        # The storage cleans the name and picks a free one in the folder.
        name = default_storage.generate_filename(inside(data["folder"], data["name"]))
        # An empty folder is not in the storage, so the storage would give it away.
        if MediaFolder.objects.filter(path=name).exists():
            name = default_storage.get_alternative_name(name, "")
        stored = default_storage.save(name, data["content"], max_length=PATH_LENGTH)
        MediaAsset.objects.create(file=stored, alt=data["alt"])

    @override
    def rename(self, path: str, to: str) -> None:
        try:
            renamed = MediaAsset.objects.filter(file=path).update(file=to)
        except IntegrityError as exc:
            raise MediaMoveError(taken=[to], too_long=[]) from exc
        if not renamed:
            raise NotFoundError(path)

    @override
    def set_alt(self, path: str, alt: str) -> None:
        if not MediaAsset.objects.filter(file=path).update(alt=alt):
            raise NotFoundError(path)

    @override
    def lock(self, paths: Collection[str]) -> None:
        rows = MediaAsset.objects.select_for_update().filter(file__in=paths)
        # One lock order, so two overlapping deletes cannot deadlock.
        list(rows.order_by("pk").values_list("pk", flat=True))

    @override
    def files(self, paths: Collection[str]) -> list[MediaFileDTO]:
        assets = list(MediaAsset.objects.filter(file__in=paths))
        if missing := set(paths) - {asset.file.name for asset in assets}:
            raise NotFoundError(min(missing))
        uses: defaultdict[int | None, list[MediaUseDTO]] = defaultdict(list)
        covered = Entry.objects.filter(cover__in=assets).select_related("type")
        for entry in covered:
            uses[entry.cover_id].append(
                MediaUseDTO(kind=MediaUseKind.COVER, entry=_entry_ref(entry))
            )
        parted = (
            Entry.objects.filter(parts__asset__in=assets)
            .annotate(file_id=F("parts__asset"))
            .select_related("type")
            .distinct()
        )
        for entry in parted:
            uses[entry.file_id].append(
                MediaUseDTO(kind=MediaUseKind.PART, entry=_entry_ref(entry))
            )
        for profile in Profile.objects.filter(photo__in=assets):
            uses[profile.photo_id].append(MediaUseDTO(kind=MediaUseKind.PHOTO))
        for profile in Profile.objects.filter(button__in=assets):
            uses[profile.button_id].append(MediaUseDTO(kind=MediaUseKind.BUTTON))
        for friend in Friend.objects.filter(button__in=assets):
            uses[friend.button_id].append(
                MediaUseDTO(kind=MediaUseKind.FRIEND, friend=friend.name)
            )
        return [
            MediaFileDTO(asset=asset_dto(asset), uses=tuple(uses[asset.pk]))
            for asset in assets
        ]

    @override
    def delete(self, paths: Collection[str]) -> list[str]:
        assets = MediaAsset.objects.filter(file__in=paths)
        names = [name for asset in assets if (name := asset.file.name)]
        assets.delete()
        return names


class MediaFolderRepository(MediaFolderRepositoryProtocol):
    @override
    def list_all(self) -> list[str]:
        folders = set(MediaFolder.objects.values_list("path", flat=True))
        for name in MediaAsset.objects.values_list("file", flat=True):
            folders.update(lineage(parent_folder(name)))
        return sorted(folders)

    @override
    def add(self, path: str) -> None:
        MediaFolder.objects.bulk_create(
            (MediaFolder(path=folder) for folder in lineage(path)),
            ignore_conflicts=True,
        )

    @override
    def delete(self, path: str) -> None:
        if not MediaFolder.objects.filter(path=path).delete()[0]:
            raise NotFoundError(path)


class ProfileRepository(ProfileRepositoryProtocol):
    @override
    def get(self) -> ProfileDTO | None:
        profiles = Profile.objects.select_related("photo", "button")
        if (profile := profiles.first()) is None:
            return None
        return ProfileDTO(
            name=profile.name,
            handle=profile.handle,
            tagline=profile.tagline,
            photo=asset_dto(profile.photo) if profile.photo else None,
            bio=profile.bio,
            email=profile.email,
            button=asset_dto(profile.button) if profile.button else None,
            friends_title=profile.friends_title,
            friends_intro=profile.friends_intro,
        )

    @override
    def list_links(self) -> list[LinkDTO]:
        return [LinkDTO.model_validate(link) for link in Link.objects.all()]

    @override
    def list_friends(self) -> list[FriendDTO]:
        return [
            FriendDTO(
                name=friend.name,
                url=friend.url,
                button=asset_dto(friend.button) if friend.button else None,
            )
            for friend in Friend.objects.select_related("button")
        ]

    @override
    def save(self, data: ProfileData) -> None:
        values = {
            "name": data["name"],
            "handle": data["handle"],
            "tagline": data["tagline"],
            "photo": _asset_by_path(data["photo"]),
            "bio": data["bio"],
            "email": data["email"],
            "button": _asset_by_path(data["button"]),
            "friends_title": data["friends_title"],
            "friends_intro": data["friends_intro"],
        }
        if profile := Profile.objects.first():
            Profile.objects.filter(pk=profile.pk).update(**values)
        else:
            Profile.objects.create(**values)

    @override
    def save_texts(self, data: ProfileTextData) -> None:
        if profile := Profile.objects.first():
            Profile.objects.filter(pk=profile.pk).update(**data)
        else:
            Profile.objects.create(**data)

    @override
    def replace_links(self, links: Sequence[LinkData]) -> None:
        Link.objects.all().delete()
        Link.objects.bulk_create(
            Link(
                order=order,
                platform=link["platform"],
                url=link["url"],
                label=link["label"],
            )
            for order, link in enumerate(links)
        )

    @override
    def replace_friends(self, friends: Sequence[FriendData]) -> None:
        Friend.objects.all().delete()
        Friend.objects.bulk_create(
            Friend(
                order=order,
                name=friend["name"],
                url=friend["url"],
                button=_asset_by_path(friend["button"]),
            )
            for order, friend in enumerate(friends)
        )


class MaintenanceRepository(MaintenanceRepositoryProtocol):
    @override
    def get(self) -> MaintenanceDTO | None:
        if (maintenance := Maintenance.objects.first()) is None:
            return None
        return MaintenanceDTO(
            starts_at=maintenance.starts_at,
            ends_at=maintenance.ends_at,
            title=maintenance.title,
            reasons=tuple(
                reason
                for line in maintenance.reasons.splitlines()
                if (reason := line.strip())
            ),
        )


class AccountRepository(AccountRepositoryProtocol):
    @override
    def any_exist(self) -> bool:
        return get_user_model().objects.exists()

    @override
    def ensure_superuser(self, username: str, *, password: str) -> bool:
        user, created = get_user_model().objects.update_or_create(
            username=username,
            defaults={"is_active": True, "is_staff": True, "is_superuser": True},
        )
        user.set_password(password)
        user.save(update_fields=["password"])
        return created


class ExternalItemRepository(ExternalItemRepositoryProtocol):
    @override
    def list_recent(self, limit: int) -> list[ExternalItemDTO]:
        items = ExternalItem.objects.filter(entry__isnull=True)[:limit]
        return [ExternalItemDTO.model_validate(item) for item in items]
