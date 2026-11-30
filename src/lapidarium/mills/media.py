"""The media files as the content panel lists and changes them."""

from functools import partial
from typing import TYPE_CHECKING, override

from lapidarium.mills.catalogue import page_of
from lapidarium.pacts.media import MediaFileDTO, MediaInUseError, MediaListDTO
from lapidarium.pacts.services import MediaServiceProtocol
from lapidarium.specs import PANEL_PAGE_SIZE

if TYPE_CHECKING:
    from collections.abc import Collection

    from lapidarium.pacts.content import (
        MediaAssetDTO,
        MediaAssetRepositoryProtocol,
        PageCacheProtocol,
        UploadData,
    )
    from lapidarium.pacts.db import TransactionProtocol


def _page(assets: list[MediaAssetDTO], page: int) -> MediaListDTO:
    # shortcut: the caller loads every file to show one page; count and slice
    # in the database when the library grows.
    shown, pages = page_of(assets, page=page, size=PANEL_PAGE_SIZE, label="media")
    return MediaListDTO(rows=tuple(shown), page=page, pages=pages, total=len(assets))


class MediaService(MediaServiceProtocol):
    def __init__(
        self,
        *,
        transaction: TransactionProtocol,
        assets: MediaAssetRepositoryProtocol,
        pages: PageCacheProtocol,
    ) -> None:
        self._transaction = transaction
        self._assets = assets
        self._pages = pages

    @override
    def files(self, *, page: int) -> MediaListDTO:
        return _page(self._assets.list_all(), page)

    @override
    def unused(self, *, page: int) -> MediaListDTO:
        return _page(self._assets.list_unused(), page)

    @override
    def upload(self, data: UploadData) -> None:
        self._assets.add(data)

    @override
    def describe(self, path: str, alt: str) -> None:
        self._assets.set_alt(path, alt)
        # Public pages show the alt text, and they are cached.
        self._pages.clear()

    @override
    def file(self, path: str) -> MediaFileDTO:
        return self._assets.files([path])[0]

    @override
    def delete(self, paths: Collection[str]) -> None:
        with self._transaction.atomic():
            # A use added after the check waits for this lock, then fails.
            self._assets.lock(paths)
            if used := [file for file in self._assets.files(paths) if file.uses]:
                raise MediaInUseError(used)
            for name in self._assets.delete(paths):
                # Storage is not transactional: a rollback keeps rows and files.
                remove = partial(self._assets.remove, name)
                self._transaction.on_commit(remove, robust=True)
