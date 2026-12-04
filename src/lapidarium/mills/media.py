"""The media files as the content panel lists and changes them."""

from collections import Counter
from functools import partial
from typing import TYPE_CHECKING, override

from lapidarium.mills.catalogue import page_of
from lapidarium.pacts.content import PATH_LENGTH, NotFoundError
from lapidarium.pacts.media import (
    FolderNotEmptyError,
    MediaFileDTO,
    MediaFolderDTO,
    MediaInUseError,
    MediaListDTO,
    MediaMoveError,
)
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
    from lapidarium.pacts.media import MediaFolderRepositoryProtocol


def _parent(path: str) -> str:
    return path.rpartition("/")[0]


def _inside(folder: str, name: str) -> str:
    return f"{folder}/{name}" if folder else name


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
        folders: MediaFolderRepositoryProtocol,
        pages: PageCacheProtocol,
    ) -> None:
        self._transaction = transaction
        self._assets = assets
        self._folders = folders
        self._pages = pages

    def _known_folders(self, path: str) -> list[str]:
        """Return every folder; `NotFoundError` unless `path` is one or the top."""
        folders = self._folders.list_all()
        if path and path not in folders:
            raise NotFoundError(path)
        return folders

    def _holds(self, path: str) -> list[MediaAssetDTO]:
        return [a for a in self._assets.list_all() if _parent(a.path) == path]

    @override
    def folder(self, path: str, *, page: int) -> MediaFolderDTO:
        folders = self._known_folders(path)
        return MediaFolderDTO(
            path=path,
            folders=tuple(folder for folder in folders if _parent(folder) == path),
            files=_page(self._holds(path), page),
        )

    @override
    def folders(self) -> tuple[str, ...]:
        return tuple(self._folders.list_all())

    @override
    def create_folder(self, parent: str, name: str) -> str:
        self._known_folders(parent)
        path = _inside(parent, name)
        self._folders.add(path)
        return path

    @override
    def delete_folder(self, path: str) -> None:
        with self._transaction.atomic():
            folders = self._known_folders(path)
            if not path:
                raise NotFoundError(path)
            if self._holds(path) or any(_parent(inner) == path for inner in folders):
                raise FolderNotEmptyError(path)
            self._folders.delete(path)

    @override
    def move(self, paths: Collection[str], folder: str) -> None:
        with self._transaction.atomic():
            # A delete of a moved file waits for this lock, then finds no path.
            self._assets.lock(paths)
            self._known_folders(folder)
            moves = {
                file.asset.path: _inside(folder, file.asset.path.rpartition("/")[2])
                for file in self._assets.files(paths)
                if _parent(file.asset.path) != folder
            }
            stored = {asset.path for asset in self._assets.list_all()}
            shared = Counter(moves.values())
            taken = sorted(to for to in shared if to in stored or shared[to] > 1)
            too_long = sorted(to for to in shared if len(to) > PATH_LENGTH)
            if taken or too_long:
                raise MediaMoveError(taken=taken, too_long=too_long)
            for path, to in moves.items():
                # The folder a file leaves stays, empty or not, until deleted.
                self._folders.add(_parent(path))
                # shortcut: a whole file passes through memory, copy in the
                # storage when files grow past what a request can hold.
                self._assets.write(to, content=self._assets.read(path))
                self._assets.rename(path, to)
                # Storage is not transactional: a rollback keeps the old files,
                # and the copies it leaves are replaced by the next move.
                remove = partial(self._assets.remove, path)
                self._transaction.on_commit(remove, robust=True)
        if moves:
            # Public pages hold the files' addresses, and they are cached.
            self._pages.clear()

    @override
    def unused(self, *, page: int) -> MediaListDTO:
        return _page(self._assets.list_unused(), page)

    @override
    def upload(self, data: UploadData) -> None:
        self._known_folders(data["folder"])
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
                # The folder stays once its last file is gone, until deleted.
                self._folders.add(_parent(name))
                # Storage is not transactional: a rollback keeps rows and files.
                remove = partial(self._assets.remove, name)
                self._transaction.on_commit(remove, robust=True)
