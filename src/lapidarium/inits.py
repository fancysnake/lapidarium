"""Composition root: builds the object graph and hands it to the request."""

from __future__ import annotations

from functools import cached_property
from importlib.metadata import version
from random import SystemRandom
from typing import TYPE_CHECKING

from django.conf import settings
from django.core.cache import caches
from django.core.exceptions import ImproperlyConfigured
from django.utils import timezone

from lapidarium.links.content_files.markdown import ContentFilesStore
from lapidarium.links.db.django.probe import DjangoDatabaseProbe
from lapidarium.links.db.django.repositories import (
    AccountRepository,
    EntryRepository,
    EntryTypeRepository,
    ExternalItemRepository,
    MaintenanceRepository,
    MediaAssetRepository,
    MediaFolderRepository,
    ProfileRepository,
)
from lapidarium.links.db.django.transaction import DjangoTransaction
from lapidarium.links.mail.django import DjangoMailer
from lapidarium.links.newsletter.log import LogNewsletter
from lapidarium.links.newsletter.mailchimp import MailchimpNewsletter
from lapidarium.links.themes.files import ThemeFiles
from lapidarium.links.throttle.django import CacheThrottle
from lapidarium.mills.catalogue import CatalogueService
from lapidarium.mills.content import (
    ContentExportService,
    ContentImportService,
    FirstBootService,
    LocalSetupService,
    PageClearingImportService,
)
from lapidarium.mills.editing import EditingService, EntryEditorService
from lapidarium.mills.maintenance import MaintenanceService
from lapidarium.mills.media import MediaService
from lapidarium.mills.metadata import MetadataService
from lapidarium.mills.outreach import OutreachService
from lapidarium.mills.purposes import PurposeService
from lapidarium.mills.schema import SchemaService
from lapidarium.mills.site import SiteService
from lapidarium.mills.theme import ThemeService
from lapidarium.mills.type_changes import TypeChangeService
from lapidarium.pacts.content import PAGE_CACHE
from lapidarium.pacts.outreach import NewsletterBackend
from lapidarium.pacts.services import ContentServicesProtocol, ServicesProtocol

if TYPE_CHECKING:
    from collections.abc import Callable

    from lapidarium.pacts.outreach import NewsletterProtocol
    from lapidarium.pacts.services import RootRequestProtocol


def newsletter_backend() -> NewsletterBackend:
    """Return `NEWSLETTER_BACKEND`; `ImproperlyConfigured` if it cannot work."""
    try:
        backend = NewsletterBackend(settings.NEWSLETTER_BACKEND)
    except ValueError as exc:
        msg = f"NEWSLETTER_BACKEND must be one of: {', '.join(NewsletterBackend)}."
        raise ImproperlyConfigured(msg) from exc
    if backend == NewsletterBackend.MAILCHIMP and not (
        settings.MAILCHIMP_API_KEY and settings.MAILCHIMP_LIST_ID
    ):
        msg = "The Mailchimp newsletter needs MAILCHIMP_API_KEY and MAILCHIMP_LIST_ID."
        raise ImproperlyConfigured(msg)
    return backend


def build_newsletter() -> NewsletterProtocol:
    """Return the provider `NEWSLETTER_BACKEND` names."""
    match newsletter_backend():
        case NewsletterBackend.MAILCHIMP:
            return MailchimpNewsletter(
                api_key=settings.MAILCHIMP_API_KEY, list_id=settings.MAILCHIMP_LIST_ID
            )
        case NewsletterBackend.LOG:
            return LogNewsletter()


class Process:
    """What lives as long as the process: built once, on first use."""

    @cached_property
    def themes(self) -> ThemeFiles:
        return ThemeFiles(
            layers=settings.THEME_STATIC_DIRS,
            engine_templates=settings.ENGINE_TEMPLATES,
        )

    @cached_property
    def theme(self) -> ThemeService:
        return ThemeService(store=self.themes, engine_version=version("lapidarium"))

    @cached_property
    def newsletter(self) -> NewsletterProtocol:
        """One provider, so its HTTP client is kept across requests."""
        return build_newsletter()


PROCESS = Process()


class Repositories:
    """Flat repository registry; mills receive single protocols from it."""

    @cached_property
    def entry_types(self) -> EntryTypeRepository:
        return EntryTypeRepository()

    @cached_property
    def entries(self) -> EntryRepository:
        return EntryRepository()

    @cached_property
    def media_assets(self) -> MediaAssetRepository:
        return MediaAssetRepository()

    @cached_property
    def media_folders(self) -> MediaFolderRepository:
        return MediaFolderRepository()

    @cached_property
    def profile(self) -> ProfileRepository:
        return ProfileRepository()

    @cached_property
    def maintenance(self) -> MaintenanceRepository:
        return MaintenanceRepository()

    @cached_property
    def content_files(self) -> ContentFilesStore:
        return ContentFilesStore()

    @cached_property
    def accounts(self) -> AccountRepository:
        return AccountRepository()

    @cached_property
    def external_items(self) -> ExternalItemRepository:
        return ExternalItemRepository()


class ContentServices(ContentServicesProtocol):
    """The content bucket of `Services`, sharing its repositories and schema."""

    def __init__(self, *, repositories: Repositories, schema: SchemaService) -> None:
        self._repositories = repositories
        self._schema = schema

    @cached_property
    def exporter(self) -> ContentExportService:
        repos = self._repositories
        return ContentExportService(
            types=repos.entry_types,
            entries=repos.entries,
            assets=repos.media_assets,
            profile=repos.profile,
            store=repos.content_files,
        )

    @cached_property
    def importer(self) -> PageClearingImportService:
        repos = self._repositories
        return PageClearingImportService(
            content_import=ContentImportService(
                schema=self._schema,
                transaction=DjangoTransaction(),
                types=repos.entry_types,
                entries=repos.entries,
                assets=repos.media_assets,
                profile=repos.profile,
                store=repos.content_files,
            ),
            transaction=DjangoTransaction(),
            pages=caches[PAGE_CACHE],
        )

    @cached_property
    def editing(self) -> EditingService:
        repos = self._repositories
        return EditingService(types=repos.entry_types, entries=repos.entries)

    @cached_property
    def editor(self) -> EntryEditorService:
        repos = self._repositories
        return EntryEditorService(
            schema=self._schema,
            transaction=DjangoTransaction(),
            types=repos.entry_types,
            entries=repos.entries,
            assets=repos.media_assets,
        )

    @cached_property
    def media(self) -> MediaService:
        return MediaService(
            transaction=DjangoTransaction(),
            assets=self._repositories.media_assets,
            folders=self._repositories.media_folders,
            pages=caches[PAGE_CACHE],
        )

    @cached_property
    def local_setup(self) -> LocalSetupService:
        return LocalSetupService(
            content_import=self.importer,
            transaction=DjangoTransaction(),
            accounts=self._repositories.accounts,
        )

    @cached_property
    def first_boot(self) -> FirstBootService:
        repos = self._repositories
        return FirstBootService(
            content_import=self.importer,
            transaction=DjangoTransaction(),
            accounts=repos.accounts,
            types=repos.entry_types,
        )


class Services(ServicesProtocol):
    """Top-level services plus the `content` group, built per request.

    One `cached_property` per service.
    """

    def __init__(self) -> None:
        self._repositories = Repositories()

    @cached_property
    def database(self) -> DjangoDatabaseProbe:
        return DjangoDatabaseProbe()

    @cached_property
    def metadata(self) -> MetadataService:
        return MetadataService()

    @cached_property
    def schema(self) -> SchemaService:
        return SchemaService(
            colours=self.theme.colours(),
            dark_colours=self.theme.dark_colours(),
            admin_url=settings.ADMIN_URL,
            media_url=settings.MEDIA_URL,
            static_url=settings.STATIC_URL,
        )

    @cached_property
    def content(self) -> ContentServices:
        return ContentServices(repositories=self._repositories, schema=self.schema)

    @cached_property
    def site(self) -> SiteService:
        repos = self._repositories
        return SiteService(
            types=repos.entry_types,
            profile=repos.profile,
            schema=self.schema,
            pages=caches[PAGE_CACHE],
            site_name=settings.SITE_NAME,
        )

    @cached_property
    def maintenance(self) -> MaintenanceService:
        return MaintenanceService(
            maintenance=self._repositories.maintenance,
            clock=timezone.now,
            rng=SystemRandom(),
        )

    @cached_property
    def catalogue(self) -> CatalogueService:
        repos = self._repositories
        return CatalogueService(
            types=repos.entry_types,
            entries=repos.entries,
            external=repos.external_items,
            clock=timezone.now,
            rng=SystemRandom(),
        )

    @cached_property
    def theme(self) -> ThemeService:
        return PROCESS.theme

    @cached_property
    def purposes(self) -> PurposeService:
        return PurposeService(types=self._repositories.entry_types, schema=self.schema)

    @cached_property
    def type_changes(self) -> TypeChangeService:
        return TypeChangeService(
            types=self._repositories.entry_types, schema=self.schema
        )

    @cached_property
    def outreach(self) -> OutreachService:
        return OutreachService(
            newsletter=PROCESS.newsletter,
            mailer=DjangoMailer(),
            throttle=CacheThrottle(),
            profile=self._repositories.profile,
        )


class ServiceInjectionMiddleware[Response]:
    """Attach `request.services` so views reach mills through protocols only."""

    def __init__(self, get_response: Callable[[RootRequestProtocol], Response]) -> None:
        # Middleware loads once, with the app: a theme or a newsletter that cannot
        # work stops the start.
        _ = PROCESS.theme
        _ = PROCESS.newsletter
        self.get_response = get_response

    def __call__(self, request: RootRequestProtocol) -> Response:
        request.services = Services()
        return self.get_response(request)
