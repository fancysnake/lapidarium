"""The content panel's Media pages: folders, uploads, alt texts, moves and deletes."""

from http import HTTPStatus
from urllib.parse import urlencode

import pytest
from django.contrib.auth import get_user_model
from django.core.files.storage import default_storage
from django.core.files.uploadedfile import SimpleUploadedFile
from django.utils import timezone

from lapidarium.links.db.django.models import Friend, MediaAsset, MediaFolder, Profile
from lapidarium.pacts.media import MediaUseKind
from lapidarium.specs import PANEL_PAGE_SIZE

pytestmark = [pytest.mark.django_db, pytest.mark.usefixtures("media_root")]

_PNG = (
    b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x06"
    b"\x00\x00\x00\x1f\x15\xc4\x89\x00\x00\x00\rIDATx\x9cc\xf8\xff\xff?\x00\x05"
    b"\xfe\x02\xfe\xa75\x81\x84\x00\x00\x00\x00IEND\xaeB`\x82"
)


@pytest.fixture(name="staff_user")
def staff_user_fixture():
    return get_user_model().objects.create_user("helper", password="pw", is_staff=True)


@pytest.fixture(name="staff")
def staff_fixture(browser, staff_user):
    browser.force_login(staff_user)
    return browser


def _upload(client, name="cover.png", *, alt="A moose", folder=""):
    return client.post(
        f"/panel/media/?folder={folder}",
        {"file": SimpleUploadedFile(name, _PNG), "alt": alt},
    )


def _folders():
    return sorted(MediaFolder.objects.values_list("path", flat=True))


def test_the_media_page_is_for_staff(browser):
    response = browser.get("/panel/media/")

    assert response.status_code == HTTPStatus.FOUND
    assert response["Location"].startswith("/admin/login/")


def test_the_media_page_of_a_site_without_files_says_so(staff):
    response = staff.get("/panel/media/")

    assert response.status_code == HTTPStatus.OK
    folder = response.context["folder"]
    assert (folder.path, folder.folders) == ("", ())
    files = folder.files
    assert (files.rows, files.page, files.pages, files.total) == ((), 1, 1, 0)
    assert response.context["folders"] == ()
    assert not response.context["saved"]
    assert not response.context["upload"].is_bound
    assert not response.context["new_folder"].is_bound
    assert "No file yet." in response.text
    assert 'aria-current="page">Media</a>' in response.text


def test_the_media_page_lists_the_newest_file_first(staff):
    _upload(staff, "rules.pdf", alt="")
    _upload(staff, "cover.png")

    response = staff.get("/panel/media/")

    rows = response.context["folder"].files.rows
    cover, rules = (MediaAsset.objects.get(alt=alt) for alt in ("A moose", ""))
    assert [(row.path, row.url, row.alt) for row in rows] == [
        (cover.file.name, cover.file.url, "A moose"),
        (rules.file.name, rules.file.url, ""),
    ]
    assert f'<img class="media-thumb" src="{cover.file.url}"' in response.text
    assert '<span class="media-thumb">PDF</span>' in response.text
    assert f'href="/panel/media/file/{rules.file.name}">rules.pdf</a>' in response.text
    assert f'value="{rules.file.name}"' in response.text
    assert 'action="/panel/media/delete/"' in response.text
    assert 'value="A moose"' in response.text
    assert 'action="/panel/media/alt/"' in response.text
    assert '<input type="hidden" name="page" value="1">' in response.text
    assert 'maxlength="510"' in response.text


def test_an_upload_at_the_top_level_stores_the_file_there(staff):
    response = _upload(staff)

    assert response.status_code == HTTPStatus.FOUND
    assert response["Location"] == "/panel/media/?saved=file"
    asset = MediaAsset.objects.get()
    assert asset.alt == "A moose"
    assert asset.file.name == "cover.png"
    assert asset.file.read() == _PNG
    saved = staff.get(response["Location"])
    assert saved.context["saved"] == "file"
    assert "The file is uploaded." in saved.text


def test_an_upload_without_a_file_keeps_the_form(staff):
    response = staff.post("/panel/media/", {"alt": "A moose"})

    assert response.status_code == HTTPStatus.OK
    assert response.context["upload"].errors == {"file": ["This field is required."]}
    assert not MediaAsset.objects.exists()


def test_a_row_saves_its_alt_text_and_returns_to_its_page(staff):
    _upload(staff, alt="")
    path = MediaAsset.objects.get().file.name

    response = staff.post(
        "/panel/media/alt/", {"path": path, "alt": "A moose", "page": "1"}
    )

    assert response.status_code == HTTPStatus.FOUND
    assert response["Location"] == "/panel/media/?page=1&saved=alt"
    assert MediaAsset.objects.get().alt == "A moose"
    saved = staff.get(response["Location"])
    assert saved.context["saved"] == "alt"
    assert "The alt text is saved." in saved.text


@pytest.mark.parametrize(
    "change", ({"alt": "a" * 511}, {"path": ""}, {"page": "0"}, {"page": "x"})
)
def test_a_row_the_page_could_not_have_sent_is_refused(staff, change):
    _upload(staff)
    path = MediaAsset.objects.get().file.name

    response = staff.post(
        "/panel/media/alt/", {"path": path, "alt": "New", "page": "1"} | change
    )

    assert response.status_code == HTTPStatus.BAD_REQUEST
    assert MediaAsset.objects.get().alt == "A moose"


def test_a_file_that_is_gone_has_no_alt_text_to_save(staff):
    response = staff.post(
        "/panel/media/alt/", {"path": "assets/gone.png", "alt": "x", "page": "1"}
    )

    assert response.status_code == HTTPStatus.NOT_FOUND


def test_saving_alt_text_is_for_staff(browser):
    response = browser.post("/panel/media/alt/")

    assert response.status_code == HTTPStatus.FOUND
    assert response["Location"].startswith("/admin/login/")


def test_alt_text_is_saved_by_post_only(staff):
    response = staff.get("/panel/media/alt/")

    assert response.status_code == HTTPStatus.METHOD_NOT_ALLOWED


def test_files_stored_in_the_same_instant_list_the_last_stored_first(staff):
    MediaAsset.objects.bulk_create(
        MediaAsset(file=f"{name}.png") for name in ("first", "second")
    )
    MediaAsset.objects.update(created_at=timezone.now())

    rows = staff.get("/panel/media/").context["folder"].files.rows

    assert [row.path for row in rows] == ["second.png", "first.png"]


def test_the_media_page_comes_a_page_at_a_time(staff):
    MediaAsset.objects.bulk_create(
        MediaAsset(file=f"{index}.png") for index in range(PANEL_PAGE_SIZE + 1)
    )

    response = staff.get("/panel/media/?page=2")

    files = response.context["folder"].files
    assert (len(files.rows), files.page, files.pages) == (1, 2, 2)
    assert 'rel="prev"' in response.text


@pytest.mark.parametrize("page", ("3", "0", "x"))
def test_the_media_page_has_no_page_it_cannot_read(staff, page):
    assert staff.get(f"/panel/media/?page={page}").status_code == HTTPStatus.NOT_FOUND


def test_the_file_page_is_for_staff(browser):
    response = browser.get("/panel/media/file/assets/cover.png")

    assert response.status_code == HTTPStatus.FOUND
    assert response["Location"].startswith("/admin/login/")


def test_there_is_no_file_page_for_a_path_no_file_has(staff):
    response = staff.get("/panel/media/file/assets/gone.png")

    assert response.status_code == HTTPStatus.NOT_FOUND


def test_the_file_page_of_an_unused_file_offers_to_delete_it(staff):
    _upload(staff)
    asset = MediaAsset.objects.get()

    response = staff.get(f"/panel/media/file/{asset.file.name}")

    assert response.status_code == HTTPStatus.OK
    file = response.context["file"]
    assert (file.asset.path, file.asset.url, file.asset.alt, file.uses) == (
        asset.file.name,
        asset.file.url,
        "A moose",
        (),
    )
    assert response.context["section"] == "media"
    assert 'aria-current="true">Media</a>' in response.text
    assert "Nothing uses this file." in response.text
    assert (
        f'<input type="hidden" name="path" value="{asset.file.name}">' in response.text
    )


@pytest.mark.usefixtures("demo")
def test_the_file_page_lists_every_place_that_uses_the_file(staff):
    los = MediaAsset.objects.get(file="assets/demo/los.svg")
    Profile.objects.update(photo=los, button=los)
    Friend.objects.create(name="Ada", url="https://ada.example.org", button=los)

    response = staff.get("/panel/media/file/assets/demo/los.svg")

    assert [use.kind for use in response.context["file"].uses] == [
        MediaUseKind.COVER,
        MediaUseKind.COVER,
        MediaUseKind.PART,
        MediaUseKind.PHOTO,
        MediaUseKind.BUTTON,
        MediaUseKind.FRIEND,
    ]
    for text in (
        "Cover of the entry:",
        "Part of the entry:",
        'article/jak-prowadzic-one-shoty/">Jak prowadzić one-shoty</a>',
        "The profile photo",
        "The profile button",
        '<a href="/admin/lapidarium_db/friend/">Ada</a>',
        "A used file cannot be deleted.",
    ):
        assert text in response.text
    assert 'action="/panel/media/delete/"' not in response.text


def test_deleting_removes_unused_files_and_their_stored_files(
    staff, media_root, *, django_capture_on_commit_callbacks
):
    _upload(staff, "a.png")
    _upload(staff, "b.png")
    _upload(staff, "kept.png")
    kept = MediaAsset.objects.get(file__endswith="kept.png").file.name
    gone = [a.file.name for a in MediaAsset.objects.exclude(file=kept)]

    with django_capture_on_commit_callbacks(execute=True):
        response = staff.post("/panel/media/delete/", {"path": gone})

    assert response.status_code == HTTPStatus.FOUND
    assert response["Location"] == "/panel/media/?saved=deleted"
    assert [asset.file.name for asset in MediaAsset.objects.all()] == [kept]
    assert [(media_root / name).exists() for name in (kept, *gone)] == [
        True,
        False,
        False,
    ]
    assert "The files are deleted." in staff.get(response["Location"]).text


@pytest.mark.django_db(transaction=True)
def test_a_file_the_storage_refuses_to_remove_does_not_keep_the_others(
    staff, media_root, *, monkeypatch, caplog
):
    _upload(staff, "a.png")
    _upload(staff, "b.png")
    names = [asset.file.name for asset in MediaAsset.objects.all()]
    delete = default_storage.delete
    refused = []

    def refuse_the_first(name):
        if not refused:
            refused.append(name)
            raise OSError(name)
        delete(name)

    monkeypatch.setattr(default_storage, "delete", refuse_the_first)

    response = staff.post("/panel/media/delete/", {"path": names})

    assert response.status_code == HTTPStatus.FOUND
    assert not MediaAsset.objects.exists()
    assert [name for name in names if (media_root / name).exists()] == refused
    assert refused[0] in caplog.text


@pytest.mark.usefixtures("demo")
def test_deleting_is_refused_for_every_file_when_one_is_used(
    staff, media_root, *, django_capture_on_commit_callbacks
):
    _upload(staff)
    free = MediaAsset.objects.get(alt="A moose").file.name
    used = "assets/demo/krotkie-nogi.svg"

    with django_capture_on_commit_callbacks(execute=True):
        response = staff.post("/panel/media/delete/", {"path": [free, used]})

    assert response.status_code == HTTPStatus.CONFLICT
    (file,) = response.context["files"]
    assert file.asset.path == used
    assert [(use.kind, use.entry.slug) for use in file.uses] == [
        (MediaUseKind.COVER, "krotkie-nogi"),
        (MediaUseKind.PART, "krotkie-nogi"),
    ]
    assert response.context["section"] == "media"
    assert "Nothing is deleted: 1 file is still used" in response.text
    assert f'href="/panel/media/file/{used}">krotkie-nogi.svg</a>' in response.text
    assert ">Krótkie nogi</a>" in response.text
    assert set(
        MediaAsset.objects.filter(file__in=[free, used]).values_list("file", flat=True)
    ) == {free, used}
    assert (media_root / free).exists()
    assert (media_root / used).exists()


@pytest.mark.parametrize("method", ("get", "post"))
def test_the_unused_list_is_for_staff(browser, method):
    response = getattr(browser, method)("/panel/media/unused/")

    assert response.status_code == HTTPStatus.FOUND
    assert response["Location"].startswith("/admin/login/")


def test_the_unused_list_of_a_site_that_uses_every_file_says_so(staff):
    asset = MediaAsset.objects.create(file="assets/photo.png")
    Profile.objects.create(name="Ada", photo=asset)

    response = staff.get("/panel/media/unused/")

    assert response.status_code == HTTPStatus.OK
    files = response.context["files"]
    assert (files.rows, files.page, files.pages, files.total) == ((), 1, 1, 0)
    assert not response.context["saved"]
    assert response.context["section"] == "media"
    assert "Every file is used." in response.text
    assert 'aria-current="true">Media</a>' in response.text


def test_the_unused_list_holds_the_files_nothing_uses(staff):
    photo = MediaAsset.objects.create(file="assets/photo.png")
    Profile.objects.create(name="Ada", photo=photo)
    MediaAsset.objects.create(file="assets/free.png", alt="A moose")

    response = staff.get("/panel/media/unused/")

    files = response.context["files"]
    assert [(row.path, row.alt) for row in files.rows] == [
        ("assets/free.png", "A moose")
    ]
    assert (files.page, files.pages, files.total) == (1, 1, 1)
    assert 'href="/panel/media/file/assets/free.png">free.png</a>' in response.text
    assert 'value="assets/free.png"' in response.text
    assert 'action="/panel/media/unused/"' in response.text
    assert "<td>A moose</td>" in response.text
    assert "photo.png" not in response.text


def test_the_media_page_links_to_the_unused_list(staff):
    response = staff.get("/panel/media/")

    assert 'href="/panel/media/unused/">Files used nowhere</a>' in response.text


def test_the_unused_list_comes_a_page_at_a_time(staff):
    MediaAsset.objects.bulk_create(
        MediaAsset(file=f"assets/{index}.png") for index in range(PANEL_PAGE_SIZE + 1)
    )

    response = staff.get("/panel/media/unused/?page=2")

    files = response.context["files"]
    assert (len(files.rows), files.page, files.pages) == (1, 2, 2)
    assert 'rel="prev"' in response.text


@pytest.mark.parametrize("page", ("3", "0", "x"))
def test_the_unused_list_has_no_page_it_cannot_read(staff, page):
    response = staff.get(f"/panel/media/unused/?page={page}")

    assert response.status_code == HTTPStatus.NOT_FOUND


def test_deleting_from_the_unused_list_returns_to_it(
    staff, *, django_capture_on_commit_callbacks
):
    _upload(staff, "a.png")
    _upload(staff, "b.png")
    gone = [asset.file.name for asset in MediaAsset.objects.all()]

    with django_capture_on_commit_callbacks(execute=True):
        response = staff.post("/panel/media/unused/", {"path": gone})

    assert response.status_code == HTTPStatus.FOUND
    assert response["Location"] == "/panel/media/unused/?saved=deleted"
    assert not MediaAsset.objects.exists()
    assert "The files are deleted." in staff.get(response["Location"]).text


def test_deleting_nothing_from_the_unused_list_says_so_there(staff):
    response = staff.post("/panel/media/unused/")

    assert response.status_code == HTTPStatus.FOUND
    assert response["Location"] == "/panel/media/unused/?saved=none"
    assert "no file was selected" in staff.get(response["Location"]).text


def test_deleting_with_no_file_selected_says_so(staff):
    response = staff.post("/panel/media/delete/")

    assert response.status_code == HTTPStatus.FOUND
    assert response["Location"] == "/panel/media/?saved=none"
    assert "no file was selected" in staff.get(response["Location"]).text


def test_deleting_a_path_no_file_has_is_not_found(staff):
    _upload(staff)
    path = MediaAsset.objects.get().file.name

    response = staff.post("/panel/media/delete/", {"path": [path, "assets/gone.png"]})

    assert response.status_code == HTTPStatus.NOT_FOUND
    assert MediaAsset.objects.count() == 1


def test_deleting_is_for_staff(browser):
    response = browser.post("/panel/media/delete/")

    assert response.status_code == HTTPStatus.FOUND
    assert response["Location"].startswith("/admin/login/")


def test_deleting_takes_a_post(staff):
    assert (
        staff.get("/panel/media/delete/").status_code == HTTPStatus.METHOD_NOT_ALLOWED
    )


def test_a_new_folder_opens_once_it_is_made(staff):
    response = staff.post("/panel/media/folder/new/", {"name": "music"})

    assert response.status_code == HTTPStatus.FOUND
    assert response["Location"] == "/panel/media/?folder=music"
    assert _folders() == ["music"]
    opened = staff.get(response["Location"])
    folder = opened.context["folder"]
    assert (folder.path, folder.folders) == ("music", ())
    assert folder.files.total == 0
    assert opened.context["folders"] == ("music",)
    assert '<h1 class="panel-title">music</h1>' in opened.text
    assert "No file in this folder." in opened.text
    assert 'action="/panel/media/folder/delete/"' in opened.text


def test_a_folder_is_made_inside_the_open_folder(staff):
    staff.post("/panel/media/folder/new/", {"name": "music"})

    response = staff.post("/panel/media/folder/new/?folder=music", {"name": "covers"})

    assert response["Location"] == "/panel/media/?folder=music%2Fcovers"
    assert _folders() == ["music", "music/covers"]
    inner = staff.get(response["Location"])
    assert '<a href="/panel/media/?folder=music"' in inner.text
    assert 'aria-current="page">covers</a>' in inner.text
    outer = staff.get("/panel/media/?folder=music")
    assert outer.context["folder"].folders == ("music/covers",)
    assert 'href="/panel/media/?folder=music%2Fcovers">covers/</a>' in outer.text
    assert 'action="/panel/media/folder/delete/"' not in outer.text


def test_making_a_folder_that_exists_opens_it(staff):
    staff.post("/panel/media/folder/new/", {"name": "music"})

    response = staff.post("/panel/media/folder/new/", {"name": "music"})

    assert response["Location"] == "/panel/media/?folder=music"
    assert _folders() == ["music"]


def test_a_folder_does_not_take_the_name_of_a_file(staff):
    _upload(staff, "music")

    response = staff.post("/panel/media/folder/new/", {"name": "music"})

    assert response.status_code == HTTPStatus.OK
    assert response.context["new_folder"].errors == {
        "name": ["A file already has this name. Use another name."]
    }
    assert not MediaFolder.objects.exists()


@pytest.mark.parametrize("name", ("Music", "żółw", "a/b", "-a", "a b", "a" * 51, ""))
def test_a_folder_name_that_does_not_fit_an_address_keeps_the_form(staff, name):
    response = staff.post("/panel/media/folder/new/", {"name": name})

    assert response.status_code == HTTPStatus.OK
    assert list(response.context["new_folder"].errors) == ["name"]
    assert not response.context["upload"].is_bound
    assert not MediaFolder.objects.exists()


def test_a_folder_is_not_made_where_folders_are_too_deep(staff):
    deep = "/".join(["a" * 49, "b" * 49])
    MediaFolder.objects.create(path=deep)

    response = staff.post(f"/panel/media/folder/new/?folder={deep}", {"name": "c"})

    assert response.context["new_folder"].errors == {
        "name": ["The path of the folder would be too long. Use a shorter name."]
    }
    assert _folders() == [deep]
    query = urlencode({"folder": deep})
    assert f'action="/panel/media/?{query}"' in response.text
    assert f'action="/panel/media/folder/new/?{query}"' in response.text


@pytest.mark.parametrize(
    ("url", "data"),
    (
        ("/panel/media/", {"file": SimpleUploadedFile("a.png", _PNG), "alt": ""}),
        ("/panel/media/folder/new/", {"name": "covers"}),
        ("/panel/media/folder/new/", {"name": "Covers"}),
    ),
)
def test_there_is_no_page_for_a_folder_that_was_never_made(staff, *, url, data):
    get = staff.get("/panel/media/?folder=music")
    post = staff.post(f"{url}?folder=music", data)

    assert (get.status_code, post.status_code) == (HTTPStatus.NOT_FOUND,) * 2
    assert not MediaFolder.objects.exists()
    assert not MediaAsset.objects.exists()


def test_an_upload_lands_in_the_open_folder(staff, media_root):
    staff.post("/panel/media/folder/new/", {"name": "music"})

    response = _upload(staff, folder="music")

    assert response["Location"] == "/panel/media/?folder=music&saved=file"
    asset = MediaAsset.objects.get()
    assert asset.file.name == "music/cover.png"
    assert asset.file.url == "/media/music/cover.png"
    assert (media_root / "music" / "cover.png").read_bytes() == _PNG
    assert "The file is uploaded." in staff.get(response["Location"]).text


def test_a_second_upload_of_a_name_gets_a_name_of_its_own(staff):
    _upload(staff)
    _upload(staff)

    first, second = sorted(asset.file.name for asset in MediaAsset.objects.all())
    assert first == "cover.png"
    assert second.startswith("cover_")


def test_a_folder_shows_only_what_it_holds(staff):
    staff.post("/panel/media/folder/new/", {"name": "music"})
    _upload(staff, "top.png")
    _upload(staff, "inside.png", folder="music")

    top = staff.get("/panel/media/")
    music = staff.get("/panel/media/?folder=music")

    assert [row.path for row in top.context["folder"].files.rows] == ["top.png"]
    assert top.context["folder"].folders == ("music",)
    assert [row.path for row in music.context["folder"].files.rows] == [
        "music/inside.png"
    ]
    assert '<input type="hidden" name="folder" value="music">' in music.text
    assert 'formaction="/panel/media/move/"' in music.text
    assert '<option value="">The top level</option>' in music.text
    assert '<option value="music">music</option>' in top.text
    assert '<option value="music">music</option>' not in music.text


def test_the_top_level_offers_no_move_while_there_is_no_folder(staff):
    _upload(staff)

    assert 'formaction="/panel/media/move/"' not in staff.get("/panel/media/").text


def test_a_file_stored_from_the_admin_shows_its_month_folders(staff):
    asset = MediaAsset.objects.create(file=SimpleUploadedFile("cover.png", _PNG))
    year, month = asset.file.name.split("/")[1:3]

    response = staff.get(f"/panel/media/?folder=assets/{year}/{month}")

    assert response.context["folders"] == (
        "assets",
        f"assets/{year}",
        f"assets/{year}/{month}",
    )
    assert [row.path for row in response.context["folder"].files.rows] == [
        asset.file.name
    ]
    assert staff.get("/panel/media/").context["folder"].folders == ("assets",)


def test_moving_files_changes_their_addresses_and_keeps_their_uses(
    staff, media_root, *, django_capture_on_commit_callbacks
):
    staff.post("/panel/media/folder/new/", {"name": "music"})
    staff.post("/panel/media/folder/new/?folder=music", {"name": "covers"})
    _upload(staff, "a.png")
    _upload(staff, "b.png")
    _upload(staff, "kept.png")
    button = MediaAsset.objects.get(file="a.png")
    friend = Friend.objects.create(
        name="Ada", url="https://ada.example.org", button=button
    )

    with django_capture_on_commit_callbacks(execute=True):
        response = staff.post(
            "/panel/media/move/",
            {"path": ["a.png", "b.png"], "to": "music/covers", "folder": ""},
        )

    assert response.status_code == HTTPStatus.FOUND
    assert response["Location"] == "/panel/media/?saved=moved"
    assert sorted(asset.file.name for asset in MediaAsset.objects.all()) == [
        "kept.png",
        "music/covers/a.png",
        "music/covers/b.png",
    ]
    friend.refresh_from_db()
    assert friend.button.pk == button.pk
    assert friend.button.file.url == "/media/music/covers/a.png"
    assert (media_root / "music/covers/a.png").read_bytes() == _PNG
    assert [
        (media_root / name).exists() for name in ("a.png", "b.png", "kept.png")
    ] == [False, False, True]
    assert "The files are moved." in staff.get(response["Location"]).text


def test_a_month_folder_emptied_by_a_move_can_be_deleted(
    staff, *, django_capture_on_commit_callbacks
):
    asset = MediaAsset.objects.create(file=SimpleUploadedFile("cover.png", _PNG))
    month = asset.file.name.rpartition("/")[0]
    staff.post("/panel/media/folder/new/", {"name": "music"})

    with django_capture_on_commit_callbacks(execute=True):
        moved = staff.post(
            "/panel/media/move/",
            {"path": [asset.file.name], "to": "music", "folder": month},
        )
    deleted = staff.post("/panel/media/folder/delete/", {"path": month})

    assert (
        moved["Location"]
        == f"/panel/media/?folder={month.replace('/', '%2F')}&saved=moved"
    )
    year = month.rpartition("/")[0]
    assert (
        deleted["Location"]
        == f"/panel/media/?folder={year.replace('/', '%2F')}&saved=folder"
    )
    assert _folders() == ["assets", year, "music"]
    assert "The folder is deleted." in staff.get(deleted["Location"]).text


def test_the_cleanup_of_a_move_keeps_a_file_moved_onto_the_freed_address(
    staff, media_root, *, django_capture_on_commit_callbacks
):
    for name in ("music", "art"):
        staff.post("/panel/media/folder/new/", {"name": name})
    _upload(staff, "a.png")
    _upload(staff, "a.png", folder="art")

    with django_capture_on_commit_callbacks() as cleanups:
        staff.post(
            "/panel/media/move/", {"path": ["a.png"], "to": "music", "folder": ""}
        )
    staff.post("/panel/media/move/", {"path": ["art/a.png"], "to": "", "folder": "art"})
    for cleanup in cleanups:
        cleanup()

    assert (media_root / "a.png").read_bytes() == _PNG


def test_moving_with_no_file_selected_says_so(staff):
    staff.post("/panel/media/folder/new/", {"name": "music"})

    response = staff.post("/panel/media/move/", {"to": "", "folder": "music"})

    assert response["Location"] == "/panel/media/?folder=music&saved=unmoved"
    assert (
        "Nothing is moved: no file was selected." in staff.get(
            response["Location"]
        ).text
    )


def test_moving_is_refused_for_every_file_when_a_name_is_taken(staff, media_root):
    staff.post("/panel/media/folder/new/", {"name": "music"})
    _upload(staff, "a.png", folder="music")
    _upload(staff, "a.png")
    _upload(staff, "b.png")

    response = staff.post(
        "/panel/media/move/", {"path": ["a.png", "b.png"], "to": "music", "folder": ""}
    )

    assert response.status_code == HTTPStatus.CONFLICT
    assert (response.context["taken"], response.context["too_long"]) == (
        ("music/a.png",),
        (),
    )
    assert response.context["back"] == "/panel/media/"
    assert response.context["section"] == "media"
    assert "Nothing is moved" in response.text
    assert "1 file would take an address that is in use:" in response.text
    assert "<li>music/a.png</li>" in response.text
    assert sorted(asset.file.name for asset in MediaAsset.objects.all()) == [
        "a.png",
        "b.png",
        "music/a.png",
    ]
    assert not (media_root / "music" / "b.png").exists()


def test_moving_is_refused_when_an_address_would_be_too_long(staff):
    staff.post("/panel/media/folder/new/", {"name": "music"})
    name = "a" * 250 + ".png"
    MediaAsset.objects.create(file=name)

    response = staff.post(
        "/panel/media/move/", {"path": [name], "to": "music", "folder": ""}
    )

    assert response.status_code == HTTPStatus.CONFLICT
    assert response.context["too_long"] == (f"music/{name}",)
    assert "1 file would get an address that is too long:" in response.text
    assert MediaAsset.objects.get().file.name == name


@pytest.mark.parametrize(("path", "to"), (("gone.png", ""), ("a.png", "gone")))
def test_moving_an_unknown_file_or_into_an_unknown_folder_is_not_found(
    staff, *, path, to
):
    staff.post("/panel/media/folder/new/", {"name": "music"})
    _upload(staff, "a.png", folder="music")

    response = staff.post(
        "/panel/media/move/", {"path": [f"music/{path}"], "to": to, "folder": "music"}
    )

    assert response.status_code == HTTPStatus.NOT_FOUND
    assert MediaAsset.objects.get().file.name == "music/a.png"


@pytest.mark.parametrize(
    "url",
    ("/panel/media/move/", "/panel/media/folder/new/", "/panel/media/folder/delete/"),
)
def test_moving_and_making_and_deleting_a_folder_are_for_staff_and_take_a_post(
    browser, staff_user, *, url
):
    anonymous = browser.post(url, {"path": "music"})
    browser.force_login(staff_user)

    assert anonymous.status_code == HTTPStatus.FOUND
    assert anonymous["Location"].startswith("/admin/login/")
    assert browser.get(url).status_code == HTTPStatus.METHOD_NOT_ALLOWED


def test_a_folder_that_holds_something_is_not_deleted(staff):
    staff.post("/panel/media/folder/new/", {"name": "music"})
    _upload(staff, folder="music")

    response = staff.post("/panel/media/folder/delete/", {"path": "music"})

    assert response["Location"] == "/panel/media/?folder=music&saved=full"
    assert _folders() == ["music"]
    assert (
        "The folder is not deleted: it is not empty." in staff.get(
            response["Location"]
        ).text
    )


@pytest.mark.parametrize("path", ("", "gone"))
def test_there_is_no_folder_to_delete_at_the_top_or_at_an_unknown_path(staff, path):
    response = staff.post("/panel/media/folder/delete/", {"path": path})

    assert response.status_code == HTTPStatus.NOT_FOUND


def test_a_row_in_a_folder_saves_its_alt_text_and_returns_to_the_folder(staff):
    staff.post("/panel/media/folder/new/", {"name": "music"})
    _upload(staff, alt="", folder="music")

    response = staff.post(
        "/panel/media/alt/",
        {"path": "music/cover.png", "alt": "A moose", "page": "1", "folder": "music"},
    )

    assert response["Location"] == "/panel/media/?folder=music&page=1&saved=alt"
    assert MediaAsset.objects.get().alt == "A moose"


def test_deleting_from_a_folder_returns_to_it(
    staff, *, django_capture_on_commit_callbacks
):
    staff.post("/panel/media/folder/new/", {"name": "music"})
    _upload(staff, folder="music")

    with django_capture_on_commit_callbacks(execute=True):
        response = staff.post(
            "/panel/media/delete/", {"path": ["music/cover.png"], "folder": "music"}
        )

    assert response["Location"] == "/panel/media/?folder=music&saved=deleted"
    assert not MediaAsset.objects.exists()
    assert _folders() == ["music"]


def test_the_file_page_offers_to_move_the_file_and_leads_back_to_its_folder(staff):
    staff.post("/panel/media/folder/new/", {"name": "music"})
    staff.post("/panel/media/folder/new/", {"name": "logos"})
    _upload(staff, folder="music")

    response = staff.get("/panel/media/file/music/cover.png")

    assert response.context["folders"] == ("logos", "music")
    assert response.context["back"] == "/panel/media/?folder=music"
    assert (
        '<a href="/panel/media/?folder=music">Back to its folder</a>' in response.text
    )
    assert 'action="/panel/media/move/"' in response.text
    assert '<input type="hidden" name="folder" value="music">' in response.text
    assert '<option value="">The top level</option>' in response.text
    assert '<option value="logos">logos</option>' in response.text
    assert '<option value="music">music</option>' not in response.text


def test_the_file_page_offers_no_move_while_there_is_nowhere_to_move_to(staff):
    _upload(staff)

    response = staff.get("/panel/media/file/cover.png")

    assert response.context["back"] == "/panel/media/"
    assert 'action="/panel/media/move/"' not in response.text


def test_a_folder_stays_once_its_last_file_is_deleted(
    staff, *, django_capture_on_commit_callbacks
):
    asset = MediaAsset.objects.create(file=SimpleUploadedFile("cover.png", _PNG))
    month = asset.file.name.rpartition("/")[0]

    with django_capture_on_commit_callbacks(execute=True):
        response = staff.post(
            "/panel/media/delete/", {"path": [asset.file.name], "folder": month}
        )

    opened = staff.get(response["Location"])
    assert opened.status_code == HTTPStatus.OK
    assert opened.context["folder"].path == month
    assert "The files are deleted." in opened.text
