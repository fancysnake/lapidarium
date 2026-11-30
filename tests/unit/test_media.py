from unittest.mock import MagicMock
from unittest.mock import call as call_to

import pytest

from lapidarium.mills.media import MediaService
from lapidarium.pacts.content import MediaAssetDTO, NotFoundError
from lapidarium.pacts.media import (
    MediaFileDTO,
    MediaInUseError,
    MediaUseDTO,
    MediaUseKind,
)
from lapidarium.specs import PANEL_PAGE_SIZE


def _asset(path, alt=""):
    return MediaAssetDTO(path=path, url=f"/media/{path}", alt=alt)


def _file(path, *, used=False):
    uses = (MediaUseDTO(kind=MediaUseKind.PHOTO),) if used else ()
    return MediaFileDTO(asset=_asset(path), uses=uses)


def _service(assets=(), *, pages=None, transaction=None):
    repo = MagicMock()
    repo.list_all.return_value = list(assets)
    service = MediaService(
        transaction=transaction or MagicMock(), assets=repo, pages=pages or MagicMock()
    )
    return service, repo


def test_files_come_a_page_at_a_time():
    assets = [_asset(f"assets/{index}.png") for index in range(PANEL_PAGE_SIZE + 1)]

    files = _service(assets)[0].files(page=2)

    assert files.rows == tuple(assets[PANEL_PAGE_SIZE:])
    assert (files.page, files.pages, files.total) == (2, 2, len(assets))


def test_files_have_no_page_past_the_last():
    with pytest.raises(NotFoundError):
        _service()[0].files(page=2)


def test_unused_files_come_a_page_at_a_time():
    assets = [_asset(f"assets/{index}.png") for index in range(PANEL_PAGE_SIZE + 1)]
    service, repo = _service()
    repo.list_unused.return_value = assets

    files = service.unused(page=2)

    assert files.rows == tuple(assets[PANEL_PAGE_SIZE:])
    assert (files.page, files.pages, files.total) == (2, 2, len(assets))


def test_upload_stores_the_file():
    service, repo = _service()
    data = {"name": "cover.png", "content": MagicMock(), "alt": "A moose"}

    service.upload(data)

    repo.add.assert_called_once_with(data)


def test_describe_changes_the_alt_text_and_clears_the_cached_pages():
    pages = MagicMock()
    service, repo = _service(pages=pages)

    service.describe("assets/cover.png", "A moose")

    repo.set_alt.assert_called_once_with("assets/cover.png", "A moose")
    pages.clear.assert_called_once_with()


def test_describe_keeps_the_cached_pages_when_no_file_has_the_path():
    pages = MagicMock()
    service, repo = _service(pages=pages)
    repo.set_alt.side_effect = NotFoundError("assets/gone.png")

    with pytest.raises(NotFoundError):
        service.describe("assets/gone.png", "A moose")

    pages.clear.assert_not_called()


def test_file_returns_the_file_with_its_uses():
    service, repo = _service()
    repo.files.return_value = [_file("assets/cover.png", used=True)]

    assert service.file("assets/cover.png") == _file("assets/cover.png", used=True)
    repo.files.assert_called_once_with(["assets/cover.png"])


def test_delete_removes_files_nothing_uses():
    transaction = MagicMock()
    service, repo = _service(transaction=transaction)
    repo.files.return_value = [_file("assets/a.png"), _file("assets/b.png")]
    repo.delete.return_value = ["assets/a.png", "assets/b.png"]

    service.delete(["assets/a.png", "assets/b.png"])

    transaction.atomic.assert_called_once_with()
    repo.delete.assert_called_once_with(["assets/a.png", "assets/b.png"])
    repo.remove.assert_not_called()
    for call in transaction.on_commit.call_args_list:
        assert call.kwargs == {"robust": True}
        call.args[0]()
    assert repo.remove.call_args_list == [
        call_to("assets/a.png"),
        call_to("assets/b.png"),
    ]


def test_delete_locks_the_files_before_it_reads_their_uses():
    transaction = MagicMock()
    service, repo = _service(transaction=transaction)
    repo.files.return_value = [_file("assets/a.png")]
    calls = MagicMock()
    calls.attach_mock(transaction.atomic.return_value.__enter__, "begin")
    calls.attach_mock(repo.lock, "lock")
    calls.attach_mock(repo.files, "files")

    service.delete(["assets/a.png"])

    assert calls.mock_calls[:3] == [
        call_to.begin(),
        call_to.lock(["assets/a.png"]),
        call_to.files(["assets/a.png"]),
    ]


def test_delete_removes_nothing_when_one_file_is_used():
    service, repo = _service()
    used = _file("assets/b.png", used=True)
    repo.files.return_value = [_file("assets/a.png"), used]

    with pytest.raises(MediaInUseError) as refusal:
        service.delete(["assets/a.png", "assets/b.png"])

    assert refusal.value.files == (used,)
    repo.delete.assert_not_called()
