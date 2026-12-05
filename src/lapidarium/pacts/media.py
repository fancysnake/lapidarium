"""What the content panel shows of the media files."""

from enum import StrEnum
from typing import TYPE_CHECKING, Protocol

from pydantic import BaseModel, ConfigDict

from lapidarium.pacts.content import EntryRefDTO, MediaAssetDTO

if TYPE_CHECKING:
    from collections.abc import Sequence


def parent_folder(path: str) -> str:
    """Return the folder that holds `path`; the top level is the empty path."""
    return path.rpartition("/")[0]


def base_name(path: str) -> str:
    """Return the last step of `path`: the name of the file or folder."""
    return path.rpartition("/")[2]


def inside(folder: str, name: str) -> str:
    """Return the path of `name` in `folder`."""
    return f"{folder}/{name}" if folder else name


def lineage(path: str) -> list[str]:
    """Return every folder above the one at `path`, top first, then `path`."""
    parts = path.split("/") if path else []
    return ["/".join(parts[:depth]) for depth in range(1, len(parts) + 1)]


class MediaListDTO(BaseModel):
    """One page of files, newest first; `total` counts every file."""

    model_config = ConfigDict(frozen=True)

    rows: tuple[MediaAssetDTO, ...]
    page: int
    pages: int
    total: int


class MediaFolderDTO(BaseModel):
    """What one folder holds; the folder with the empty path holds the top level.

    `folders` are the folders directly inside it.
    """

    model_config = ConfigDict(frozen=True)

    path: str
    folders: tuple[str, ...]
    files: MediaListDTO


class MediaUseKind(StrEnum):
    COVER = "cover"
    PART = "part"
    PHOTO = "photo"
    BUTTON = "button"
    FRIEND = "friend"


class MediaUseDTO(BaseModel):
    """One place that shows a file.

    `entry` is set for a cover and a part; `friend` names the friend whose
    button it is.
    """

    model_config = ConfigDict(frozen=True)

    kind: MediaUseKind
    entry: EntryRefDTO | None = None
    friend: str = ""


class MediaFileDTO(BaseModel):
    """A file and every place that uses it."""

    model_config = ConfigDict(frozen=True)

    asset: MediaAssetDTO
    uses: tuple[MediaUseDTO, ...]


class MediaInUseError(Exception):
    """A delete of files that something still uses; `files` are those files."""

    def __init__(self, files: Sequence[MediaFileDTO]) -> None:
        super().__init__(", ".join(file.asset.path for file in files))
        self.files = tuple(files)


class MediaMoveError(Exception):
    """A move that would lose a file or give one a path that does not fit.

    `taken` are the paths a file or folder already has, or that two of the moved
    files would share; `too_long` are the paths past the length limit.
    """

    def __init__(self, *, taken: Sequence[str], too_long: Sequence[str]) -> None:
        super().__init__(", ".join((*taken, *too_long)))
        self.taken = tuple(taken)
        self.too_long = tuple(too_long)


class FolderPathTakenError(Exception):
    """A new folder at a path that a file has."""


class FolderNotEmptyError(Exception):
    """A delete of a folder that still holds a file or a folder."""


class MediaFolderRepositoryProtocol(Protocol):
    def list_all(self) -> list[str]:
        """Return the path of every folder, sorted.

        A folder exists when it was added or when a file sits in it or below it.
        """

    def add(self, path: str) -> None:
        """Keep the folder and every folder above it, with or without files."""

    def delete(self, path: str) -> None:
        """Stop keeping the one folder; `NotFoundError` when it was not added."""
