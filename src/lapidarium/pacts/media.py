"""What the content panel shows of the media files."""

from enum import StrEnum
from typing import TYPE_CHECKING

from pydantic import BaseModel, ConfigDict

from lapidarium.pacts.content import EntryRefDTO, MediaAssetDTO

if TYPE_CHECKING:
    from collections.abc import Sequence


class MediaListDTO(BaseModel):
    """One page of files, newest first; `total` counts every file."""

    model_config = ConfigDict(frozen=True)

    rows: tuple[MediaAssetDTO, ...]
    page: int
    pages: int
    total: int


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
