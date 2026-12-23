from unittest.mock import MagicMock
from unittest.mock import call as call_to

import pytest

from lapidarium.mills.media import MediaService
from lapidarium.pacts.content import PATH_LENGTH, MediaAssetDTO, NotFoundError
from lapidarium.pacts.media import (
    FolderNotEmptyError,
    FolderPathTakenError,
    MediaFileDTO,
    MediaInUseError,
    MediaMoveError,
    MediaUseDTO,
    MediaUseKind,
)
from lapidarium.specs import PANEL_PAGE_SIZE


def _asset(path, alt=""):
    return MediaAssetDTO(path=path, url=f"/media/{path}", alt=alt)


def _file(path, *, used=False):
    uses = (MediaUseDTO(kind=MediaUseKind.PHOTO),) if used else ()
    return MediaFileDTO(asset=_asset(path), uses=uses)


def _folders(*paths):
    return MagicMock(**{"list_all.return_value": list(paths)})


def _service(assets=(), *, folders=None, pages=None, transaction=None):
    repo = MagicMock()
    repo.list_all.side_effect = lambda paths=None: [
        asset for asset in assets if paths is None or asset.path in paths
    ]
    service = MediaService(
        transaction=transaction or MagicMock(),
        assets=repo,
        folders=folders or _folders(),
        pages=pages or MagicMock(),
    )
    return service, repo


def _mover(assets=(), **kwargs):
    """Build a service whose repository finds a file at every path asked for."""
    service, repo = _service(assets, **kwargs)
    repo.files.side_effect = lambda paths: [_file(path) for path in paths]
    return service, repo


def test_files_come_a_page_at_a_time():
    assets = [_asset(f"{index}.png") for index in range(PANEL_PAGE_SIZE + 1)]

    files = _service(assets)[0].folder("", page=2).files

    assert files.rows == tuple(assets[PANEL_PAGE_SIZE:])
    assert (files.page, files.pages, files.total) == (2, 2, len(assets))


def test_files_have_no_page_past_the_last():
    with pytest.raises(NotFoundError, match="media page 2"):
        _service()[0].folder("", page=2)


def test_a_folder_holds_only_what_sits_directly_in_it():
    inside = _asset("music/theme.mp3")
    assets = [_asset("top.png"), inside, _asset("music/covers/moose.png")]
    folders = _folders(
        "logos", "music", "music/covers", "music/covers/old", "music/live"
    )

    folder = _service(assets, folders=folders)[0].folder("music", page=1)

    assert folder.path == "music"
    assert folder.folders == ("music/covers", "music/live")
    assert folder.files.rows == (inside,)


def test_the_top_level_holds_the_files_and_folders_outside_every_folder():
    top = _asset("top.png")
    service, _ = _service(
        [top, _asset("music/a.png")], folders=_folders("music", "music/covers")
    )

    folder = service.folder("", page=1)

    assert (folder.path, folder.folders) == ("", ("music",))
    assert folder.files.rows == (top,)


def test_there_is_no_folder_at_a_path_that_was_never_made():
    with pytest.raises(NotFoundError, match="musi"):
        _service(folders=_folders("music"))[0].folder("musi", page=1)


def test_folders_lists_every_folder():
    assert _service(folders=_folders("a", "a/b"))[0].folders() == ("a", "a/b")


@pytest.mark.parametrize(
    ("parent", "made"), (("", "covers"), ("music", "music/covers"))
)
def test_create_folder_makes_it_inside_its_parent(parent, made):
    folders = _folders("music")
    service, _ = _service(folders=folders)

    assert service.create_folder(parent, "covers") == made

    folders.add.assert_called_once_with(made)


def test_create_folder_needs_a_parent_that_exists():
    folders = _folders()
    service, _ = _service(folders=folders)

    with pytest.raises(NotFoundError):
        service.create_folder("music", "covers")

    folders.add.assert_not_called()


def test_create_folder_refuses_the_path_of_a_file():
    folders = _folders("music")
    service, _ = _service([_asset("music/covers")], folders=folders)

    with pytest.raises(FolderPathTakenError):
        service.create_folder("music", "covers")

    folders.add.assert_not_called()


def test_delete_folder_removes_an_empty_folder():
    transaction = MagicMock()
    folders = _folders("music", "music-live")
    assets = [_asset("music.png"), _asset("music-live/a.png")]
    service, _ = _service(assets, folders=folders, transaction=transaction)

    service.delete_folder("music")

    transaction.atomic.assert_called_once_with()
    folders.delete.assert_called_once_with("music")


@pytest.mark.parametrize(
    ("assets", "paths"),
    (([_asset("music/a.png")], ["music"]), ([], ["music", "music/covers"])),
)
def test_delete_folder_refuses_a_folder_that_holds_something(assets, paths):
    folders = _folders(*paths)
    service, _ = _service(assets, folders=folders)

    with pytest.raises(FolderNotEmptyError):
        service.delete_folder("music")

    folders.delete.assert_not_called()


@pytest.mark.parametrize("path", ("", "gone"))
def test_delete_folder_finds_no_folder_at_the_top_or_at_an_unknown_path(path):
    folders = _folders("music")
    service, _ = _service(folders=folders)

    with pytest.raises(NotFoundError):
        service.delete_folder(path)

    folders.delete.assert_not_called()


def test_move_stores_each_file_in_the_folder_then_removes_the_old_file():
    transaction, pages, folders = MagicMock(), MagicMock(), _folders("music")
    assets = [_asset("assets/2026/10/a.png"), _asset("b.png")]
    service, repo = _mover(
        assets, folders=folders, pages=pages, transaction=transaction
    )
    repo.read.side_effect = lambda path: path.encode()

    service.move(["assets/2026/10/a.png", "b.png"], "music")

    transaction.atomic.assert_called_once_with()
    assert repo.write.call_args_list == [
        call_to("music/a.png", content=b"assets/2026/10/a.png"),
        call_to("music/b.png", content=b"b.png"),
    ]
    assert repo.rename.call_args_list == [
        call_to("assets/2026/10/a.png", "music/a.png"),
        call_to("b.png", "music/b.png"),
    ]
    repo.remove.assert_not_called()
    for call in transaction.on_commit.call_args_list:
        assert call.kwargs == {"robust": True}
        call.args[0]()
    assert repo.remove.call_args_list == [
        call_to("assets/2026/10/a.png"),
        call_to("b.png"),
    ]
    assert folders.add.call_args_list == [call_to("assets/2026/10"), call_to("")]
    pages.clear.assert_called_once_with()


def test_move_to_the_top_level_drops_the_folders_from_the_path():
    service, repo = _mover([_asset("music/a.png")], folders=_folders("music"))

    service.move(["music/a.png"], "")

    repo.rename.assert_called_once_with("music/a.png", "a.png")


def test_move_locks_the_files_before_it_reads_them():
    transaction = MagicMock()
    service, repo = _mover(folders=_folders("music"), transaction=transaction)
    calls = MagicMock()
    calls.attach_mock(transaction.atomic.return_value.__enter__, "begin")
    calls.attach_mock(repo.lock, "lock")
    calls.attach_mock(repo.files, "files")

    service.move(["a.png"], "music")

    assert calls.mock_calls[:3] == [
        call_to.begin(),
        call_to.lock(["a.png"]),
        call_to.files(["a.png"]),
    ]


def test_move_claims_the_new_path_before_it_writes_the_file_there():
    service, repo = _mover(folders=_folders("music"))
    repo.read.return_value = b"bytes"
    calls = MagicMock()
    calls.attach_mock(repo.read, "read")
    calls.attach_mock(repo.rename, "rename")
    calls.attach_mock(repo.write, "write")

    service.move(["a.png"], "music")

    assert calls.mock_calls == [
        call_to.read("a.png"),
        call_to.rename("a.png", "music/a.png"),
        call_to.write("music/a.png", content=b"bytes"),
    ]


def test_move_leaves_a_file_that_is_already_in_the_folder():
    pages = MagicMock()
    service, repo = _mover(
        [_asset("music/a.png")], folders=_folders("music"), pages=pages
    )

    service.move(["music/a.png"], "music")

    repo.write.assert_not_called()
    repo.rename.assert_not_called()
    pages.clear.assert_not_called()


def test_move_refuses_every_file_when_a_name_is_taken_in_the_folder():
    pages = MagicMock()
    assets = [_asset("a.png"), _asset("music/a.png"), _asset("b.png")]
    service, repo = _mover(assets, folders=_folders("music"), pages=pages)

    with pytest.raises(MediaMoveError) as refusal:
        service.move(["a.png", "b.png"], "music")

    assert (refusal.value.taken, refusal.value.too_long) == (("music/a.png",), ())
    repo.write.assert_not_called()
    repo.rename.assert_not_called()
    pages.clear.assert_not_called()


def test_move_refuses_to_give_a_file_the_path_of_a_folder():
    service, repo = _mover(folders=_folders("music", "music/a.png", "old"))

    with pytest.raises(MediaMoveError) as refusal:
        service.move(["old/a.png"], "music")

    assert refusal.value.taken == ("music/a.png",)
    repo.rename.assert_not_called()


def test_move_asks_only_about_the_new_paths():
    service, repo = _mover(folders=_folders("music"))

    service.move(["a.png"], "music")

    (asked,) = repo.list_all.call_args_list
    assert list(asked.kwargs["paths"]) == ["music/a.png"]


def test_move_refuses_two_files_that_would_share_a_name():
    service, repo = _mover(folders=_folders("music", "new", "old"))

    with pytest.raises(MediaMoveError) as refusal:
        service.move(["old/a.png", "new/a.png"], "music")

    assert refusal.value.taken == ("music/a.png",)
    repo.write.assert_not_called()


def test_move_refuses_a_path_past_the_length_limit():
    name = "a" * (PATH_LENGTH - len("music/"))
    service, repo = _mover(folders=_folders("m", "music"))

    service.move([name], "m")
    with pytest.raises(MediaMoveError) as refusal:
        service.move([f"{name}b"], "music")

    assert (refusal.value.taken, refusal.value.too_long) == ((), (f"music/{name}b",))
    repo.rename.assert_called_once_with(name, f"m/{name}")


def test_move_needs_a_folder_that_exists():
    service, repo = _mover()

    with pytest.raises(NotFoundError):
        service.move(["a.png"], "music")

    repo.write.assert_not_called()


def test_unused_files_come_a_page_at_a_time():
    assets = [_asset(f"assets/{index}.png") for index in range(PANEL_PAGE_SIZE + 1)]
    service, repo = _service()
    repo.list_unused.return_value = assets

    files = service.unused(page=2)

    assert files.rows == tuple(assets[PANEL_PAGE_SIZE:])
    assert (files.page, files.pages, files.total) == (2, 2, len(assets))


def test_upload_stores_the_file():
    service, repo = _service()
    data = {"folder": "", "name": "cover.png", "content": MagicMock(), "alt": "A moose"}

    service.upload(data)

    repo.add.assert_called_once_with(data)


def test_upload_needs_a_folder_that_exists():
    service, repo = _service()

    with pytest.raises(NotFoundError):
        service.upload({"folder": "music", "name": "a.png", "content": b"", "alt": ""})

    repo.add.assert_not_called()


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
    transaction, folders = MagicMock(), _folders()
    service, repo = _service(folders=folders, transaction=transaction)
    repo.files.return_value = [_file("assets/a.png"), _file("assets/b.png")]
    repo.delete.return_value = ["assets/a.png", "assets/b.png"]

    service.delete(["assets/a.png", "assets/b.png"])

    assert folders.add.call_args_list == [call_to("assets"), call_to("assets")]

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
