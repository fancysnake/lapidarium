"""The content panel's Media pages: staff list, upload, describe and delete files."""

from http import HTTPStatus

import pytest
from django.contrib.auth import get_user_model
from django.core.files.storage import default_storage
from django.core.files.uploadedfile import SimpleUploadedFile
from django.utils import timezone

from lapidarium.links.db.django.models import Friend, MediaAsset, Profile
from lapidarium.pacts.media import MediaUseKind
from lapidarium.specs import PANEL_PAGE_SIZE

pytestmark = [pytest.mark.django_db, pytest.mark.usefixtures("media_root")]

_PNG = (
    b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x06"
    b"\x00\x00\x00\x1f\x15\xc4\x89\x00\x00\x00\rIDATx\x9cc\xf8\xff\xff?\x00\x05"
    b"\xfe\x02\xfe\xa75\x81\x84\x00\x00\x00\x00IEND\xaeB`\x82"
)


@pytest.fixture(name="staff")
def staff_fixture(browser):
    browser.force_login(
        get_user_model().objects.create_user("helper", password="pw", is_staff=True)
    )
    return browser


def _upload(client, name="cover.png", *, alt="A moose"):
    return client.post(
        "/panel/media/", {"file": SimpleUploadedFile(name, _PNG), "alt": alt}
    )


def test_the_media_page_is_for_staff(browser):
    response = browser.get("/panel/media/")

    assert response.status_code == HTTPStatus.FOUND
    assert response["Location"].startswith("/admin/login/")


def test_the_media_page_of_a_site_without_files_says_so(staff):
    response = staff.get("/panel/media/")

    assert response.status_code == HTTPStatus.OK
    files = response.context["files"]
    assert (files.rows, files.page, files.pages, files.total) == ((), 1, 1, 0)
    assert not response.context["saved"]
    assert not response.context["upload"].is_bound
    assert "No file yet." in response.text
    assert 'aria-current="page">Media</a>' in response.text


def test_the_media_page_lists_the_newest_file_first(staff):
    _upload(staff, "rules.pdf", alt="")
    _upload(staff, "cover.png")

    response = staff.get("/panel/media/")

    rows = response.context["files"].rows
    cover, rules = (MediaAsset.objects.get(alt=alt) for alt in ("A moose", ""))
    assert [(row.path, row.url, row.alt) for row in rows] == [
        (cover.file.name, cover.file.url, "A moose"),
        (rules.file.name, rules.file.url, ""),
    ]
    assert f'<img class="media-thumb" src="{cover.file.url}"' in response.text
    assert '<span class="media-thumb">PDF</span>' in response.text
    assert f'href="/panel/media/file/{rules.file.name}">rules.pdf</a>' in response.text
    assert (
        f'name="path"\n                         value="{rules.file.name}"'
        in response.text
    )
    assert 'action="/panel/media/delete/"' in response.text
    assert 'value="A moose"' in response.text
    assert 'action="/panel/media/alt/"' in response.text
    assert '<input type="hidden" name="page" value="1">' in response.text
    assert 'maxlength="510"' in response.text


def test_an_upload_stores_the_file_and_returns_to_the_first_page(staff):
    response = _upload(staff)

    assert response.status_code == HTTPStatus.FOUND
    assert response["Location"] == "/panel/media/?saved=file"
    asset = MediaAsset.objects.get()
    assert asset.alt == "A moose"
    assert asset.file.name.startswith("assets/")
    assert asset.file.name.endswith("/cover.png")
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
        MediaAsset(file=f"assets/{name}.png") for name in ("first", "second")
    )
    MediaAsset.objects.update(created_at=timezone.now())

    rows = staff.get("/panel/media/").context["files"].rows

    assert [row.path for row in rows] == ["assets/second.png", "assets/first.png"]


def test_the_media_page_comes_a_page_at_a_time(staff):
    MediaAsset.objects.bulk_create(
        MediaAsset(file=f"assets/{index}.png") for index in range(PANEL_PAGE_SIZE + 1)
    )

    response = staff.get("/panel/media/?page=2")

    files = response.context["files"]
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


def test_the_unused_list_is_for_staff(browser):
    response = browser.get("/panel/media/unused/")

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
    assert (
        'name="path"\n                         value="assets/free.png"' in response.text
    )
    assert 'action="/panel/media/delete/"' in response.text
    assert '<input type="hidden" name="from" value="unused">' in response.text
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
        response = staff.post("/panel/media/delete/", {"path": gone, "from": "unused"})

    assert response.status_code == HTTPStatus.FOUND
    assert response["Location"] == "/panel/media/unused/?saved=deleted"
    assert not MediaAsset.objects.exists()
    assert "The files are deleted." in staff.get(response["Location"]).text


def test_deleting_nothing_from_the_unused_list_says_so_there(staff):
    response = staff.post("/panel/media/delete/", {"from": "unused"})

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
