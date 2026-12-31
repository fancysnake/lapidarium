from http import HTTPStatus
from typing import TYPE_CHECKING
from urllib.parse import urlencode

from django.contrib.admin.views.decorators import staff_member_required
from django.contrib.auth.decorators import permission_required
from django.http import Http404, HttpResponseBadRequest, HttpResponseRedirect
from django.urls import reverse
from django.utils.translation import gettext as _
from django.views.decorators.http import require_http_methods, require_POST

from lapidarium.gates.web.django.entry_form import EntryForm
from lapidarium.gates.web.django.forms import (
    AltForm,
    ChangeTypeForm,
    FolderForm,
    NewTypeForm,
    ProfileForm,
    UploadForm,
)
from lapidarium.gates.web.django.rendering import RootRequest, render_page
from lapidarium.pacts.content import EntryStatus, NotFoundError
from lapidarium.pacts.editing import EntryChangedError, EntryValidationError
from lapidarium.pacts.media import (
    FolderNotEmptyError,
    FolderPathTakenError,
    MediaInUseError,
    MediaMoveError,
    parent_folder,
)
from lapidarium.pacts.purposes import (
    ConsentNeededError,
    FieldsInUseError,
    TypeValidationError,
)

if TYPE_CHECKING:
    from django.forms import Form
    from django.http import HttpResponse

    from lapidarium.pacts.content import EntryTypeDTO
    from lapidarium.pacts.editing import EntryFormDTO
    from lapidarium.pacts.purposes import FieldUseDTO, TypeChangeData, TypeChangeDTO


def _add_errors(form: Form, error: TypeValidationError) -> None:
    for message in error.messages:
        form.add_error(None, message.translated(_))


@staff_member_required
def panel(request: RootRequest) -> HttpResponse:
    services = request.services
    return render_page(
        request,
        "lapidarium/pages/panel.html",
        desk=services.content.editing.desk(),
        mechanics=services.purposes.overview(),
        upcoming=services.catalogue.upcoming(),
    )


@staff_member_required
def panel_entries(request: RootRequest) -> HttpResponse:
    if (status := request.GET.get("status", "")) not in {"", *EntryStatus}:
        raise Http404
    try:
        page = int(request.GET.get("page", "1"))
    except ValueError as exc:
        raise Http404 from exc
    try:
        entries = request.services.content.editing.entries(
            type_key=request.GET.get("type", ""),
            status=EntryStatus(status) if status else None,
            query=request.GET.get("q", ""),
            page=page,
        )
    except NotFoundError as exc:
        raise Http404 from exc
    return render_page(request, "lapidarium/pages/panel_entries.html", entries=entries)


def _form_page(request: RootRequest, type_key: str, *, slug: str) -> EntryFormDTO:
    try:
        return request.services.content.editor.form(type_key, slug)
    except NotFoundError as exc:
        raise Http404 from exc


def _entry_page(request: RootRequest, type_key: str, *, slug: str) -> HttpResponse:
    """Show the form of an entry; a valid post saves it and opens the saved entry."""
    services = request.services
    page = _form_page(request, type_key, slug=slug)
    form = EntryForm(request.POST or None, page=page)
    if form.is_valid():
        try:
            saved = services.content.editor.save(
                type_key,
                slug,
                data=form.to_data(),
                version=form.cleaned_data["version"],
            )
        except NotFoundError as exc:
            raise Http404 from exc
        except EntryChangedError:
            page = _form_page(request, type_key, slug=slug)
            form = EntryForm(None, page=page)
            form.cleaned_data = {}  # add_error reads it; an unbound form has none
            form.add_error(
                None,
                _(
                    "This entry changed after this form opened, so nothing was"
                    " saved. Open the entry again and repeat your changes."
                ),
            )
        except EntryValidationError as exc:
            form.place_errors(exc.errors)
        else:
            if not request.user.has_perm("lapidarium_db.change_entry"):
                return HttpResponseRedirect(_page_url("panel_entries", type=type_key))
            address = reverse(
                "panel_entry", kwargs={"type_key": type_key, "slug": saved}
            )
            return HttpResponseRedirect(address + "?saved=1")
    return render_page(
        request,
        "lapidarium/pages/panel_entry.html",
        section="entries",
        entry_type=page.entry_type,
        entry=page.entry,
        form=form,
        sections=form.sections(),
        todo=form.todo(),
        saved=request.method == "GET" and "saved" in request.GET,
    )


@staff_member_required
@permission_required("lapidarium_db.add_entry", raise_exception=True)
@require_http_methods(["GET", "POST"])
def panel_entry_new(request: RootRequest, key: str) -> HttpResponse:
    """Add an entry of the type."""
    return _entry_page(request, key, slug="")


@staff_member_required
@permission_required("lapidarium_db.change_entry", raise_exception=True)
@require_http_methods(["GET", "POST"])
def panel_entry(request: RootRequest, type_key: str, *, slug: str) -> HttpResponse:
    """Change the entry."""
    return _entry_page(request, type_key, slug=slug)


@staff_member_required
@permission_required("lapidarium_db.delete_entry", raise_exception=True)
@require_POST
def panel_entry_delete(
    request: RootRequest, type_key: str, *, slug: str
) -> HttpResponse:
    """Delete the entry, then show the entries of its type."""
    try:
        request.services.content.editor.delete(type_key, slug)
    except NotFoundError as exc:
        raise Http404 from exc
    return HttpResponseRedirect(_page_url("panel_entries", type=type_key))


@staff_member_required
def panel_structure(request: RootRequest) -> HttpResponse:
    mechanics = request.services.purposes.overview()
    keys = {use.entry_type.key for mechanic in mechanics for use in mechanic.types}
    created = request.GET.get("created")
    return render_page(
        request,
        "lapidarium/pages/panel_structure.html",
        mechanics=mechanics,
        created=created if created in keys else None,
        changed="changed" in request.GET,
    )


@staff_member_required
@require_http_methods(["GET", "POST"])
def panel_new(request: RootRequest, purpose: str) -> HttpResponse:
    """One form: "Preview" shows the type it would make, "Create" saves it."""
    purposes = request.services.purposes
    try:
        chosen = purposes.purpose(purpose)
    except NotFoundError as exc:
        raise Http404 from exc
    form = NewTypeForm(request.POST or None, purpose=chosen)
    preview: EntryTypeDTO | None = None
    if form.is_valid():
        creating = "create" in request.POST
        act = purposes.create if creating else purposes.plan
        try:
            preview = act(purpose, form.to_data())
        except TypeValidationError as exc:
            _add_errors(form, exc)
        else:
            if creating:
                return HttpResponseRedirect(
                    f"{reverse('panel_structure')}?created={preview.key}"
                )
    return render_page(
        request,
        "lapidarium/pages/panel_new.html",
        section="structure",
        purpose=chosen,
        form=form,
        preview=preview,
    )


def _save_or_plan(
    request: RootRequest, key: str, *, data: TypeChangeData
) -> TypeChangeDTO | None:
    """Save the change on "Save" and return `None`; else return its preview."""
    changes = request.services.type_changes
    if "save" in request.POST:
        changes.change(key, data, consent=request.POST.get("agree", ""))
        return None
    return changes.plan_change(key, data)


@staff_member_required
@require_http_methods(["GET", "POST"])
def panel_change(request: RootRequest, key: str) -> HttpResponse:
    """One form: "Preview" shows the change, "Save" needs consent to its effects."""
    try:
        entry_type = request.services.type_changes.entry_type(key)
    except NotFoundError as exc:
        raise Http404 from exc
    form = ChangeTypeForm(request.POST or None, entry_type=entry_type)
    change: TypeChangeDTO | None = None
    in_use: tuple[FieldUseDTO, ...] = ()
    if form.is_valid():
        try:
            change = _save_or_plan(request, key, data=form.to_data())
        except ConsentNeededError as exc:
            change = exc.change
        except TypeValidationError as exc:
            _add_errors(form, exc)
        except FieldsInUseError as exc:
            in_use = exc.uses
        else:
            if change is None:
                return HttpResponseRedirect(reverse("panel_structure") + "?changed=1")
    return render_page(
        request,
        "lapidarium/pages/panel_change.html",
        section="structure",
        entry_type=entry_type,
        dark_colour=request.services.schema.derive_dark_colour(entry_type.colour),
        form=form,
        change=change,
        in_use=in_use,
    )


@staff_member_required
def panel_field(request: RootRequest, key: str, *, field: str) -> HttpResponse:
    """List the entries that keep a field from removal or a change of kind."""
    try:
        use = request.services.type_changes.field_use(key, field)
    except NotFoundError as exc:
        raise Http404 from exc
    return render_page(
        request,
        "lapidarium/pages/panel_field.html",
        section="structure",
        type_key=key,
        use=use,
    )


@staff_member_required
@require_http_methods(["GET", "POST"])
def panel_site(request: RootRequest) -> HttpResponse:
    site = request.services.site
    form = ProfileForm(request.POST or None, profile=site.chrome().profile)
    if form.is_valid():
        site.change_profile(form.to_data())
        return HttpResponseRedirect(reverse("panel_site") + "?saved=1")
    return render_page(
        request,
        "lapidarium/pages/panel_site.html",
        form=form,
        saved=not form.is_bound and "saved" in request.GET,
    )


def _page_url(name: str, **query: str | int) -> str:
    """Return the address of a panel page; a query value left empty is left out."""
    asked = urlencode({key: value for key, value in query.items() if value})
    return reverse(name) + (f"?{asked}" if asked else "")


def _show_folder(
    request: RootRequest, path: str, *, new_folder: FolderForm, upload: UploadForm
) -> HttpResponse:
    """Render the folder at `path` with the two forms as they stand."""
    media = request.services.content.media
    try:
        folder = media.folder(path, page=int(request.GET.get("page", "1")))
    except (ValueError, NotFoundError) as exc:
        raise Http404 from exc
    return render_page(
        request,
        "lapidarium/pages/panel_media.html",
        folder=folder,
        folders=media.folders(),
        upload=upload,
        new_folder=new_folder,
        saved=request.GET.get("saved", ""),
    )


@staff_member_required
@require_http_methods(["GET", "POST"])
def panel_media(request: RootRequest) -> HttpResponse:
    """Show the folder the query names; a post uploads a file there."""
    path = request.GET.get("folder", "")
    upload = UploadForm(request.POST or None, request.FILES or None)
    if upload.is_valid():
        try:
            request.services.content.media.upload(upload.to_data(path))
        except NotFoundError as exc:
            raise Http404 from exc
        return HttpResponseRedirect(_page_url("panel_media", folder=path, saved="file"))
    new_folder = FolderForm(None, parent=path)
    return _show_folder(request, path, new_folder=new_folder, upload=upload)


@staff_member_required
@require_POST
def panel_media_folder_new(request: RootRequest) -> HttpResponse:
    """Make a folder inside the folder the query names, then open it."""
    path = request.GET.get("folder", "")
    new_folder = FolderForm(request.POST, parent=path)
    if new_folder.is_valid():
        try:
            made = request.services.content.media.create_folder(
                path, new_folder.cleaned_data["name"]
            )
        except NotFoundError as exc:
            raise Http404 from exc
        except FolderPathTakenError:
            new_folder.add_error(
                "name", _("A file already has this name. Use another name.")
            )
        else:
            return HttpResponseRedirect(_page_url("panel_media", folder=made))
    upload = UploadForm(None, None)
    return _show_folder(request, path, new_folder=new_folder, upload=upload)


def _delete_media(request: RootRequest, *, back: str) -> HttpResponse:
    """Delete the posted files, or list what uses them and delete none.

    `back` names the page to return to, in the folder the post names.
    """
    folder = request.POST.get("folder", "")
    if not (paths := request.POST.getlist("path")):
        return HttpResponseRedirect(_page_url(back, folder=folder, saved="none"))
    try:
        request.services.content.media.delete(paths)
    except NotFoundError as exc:
        raise Http404 from exc
    except MediaInUseError as exc:
        return render_page(
            request,
            "lapidarium/pages/panel_media_in_use.html",
            status=HTTPStatus.CONFLICT,
            section="media",
            files=exc.files,
        )
    return HttpResponseRedirect(_page_url(back, folder=folder, saved="deleted"))


@staff_member_required
@require_POST
def panel_media_move(request: RootRequest) -> HttpResponse:
    """Move the posted files into the folder `to`, then return to their folder."""
    folder = request.POST.get("folder", "")
    if not (paths := request.POST.getlist("path")):
        return HttpResponseRedirect(
            _page_url("panel_media", folder=folder, saved="unmoved")
        )
    try:
        request.services.content.media.move(paths, request.POST.get("to", ""))
    except NotFoundError as exc:
        raise Http404 from exc
    except MediaMoveError as exc:
        return render_page(
            request,
            "lapidarium/pages/panel_media_move_refused.html",
            status=HTTPStatus.CONFLICT,
            section="media",
            taken=exc.taken,
            too_long=exc.too_long,
            back=_page_url("panel_media", folder=folder),
        )
    return HttpResponseRedirect(_page_url("panel_media", folder=folder, saved="moved"))


@staff_member_required
@require_POST
def panel_media_folder_delete(request: RootRequest) -> HttpResponse:
    """Delete the posted folder when it is empty, then show the folder above it."""
    path = request.POST.get("path", "")
    try:
        request.services.content.media.delete_folder(path)
    except NotFoundError as exc:
        raise Http404 from exc
    except FolderNotEmptyError:
        return HttpResponseRedirect(_page_url("panel_media", folder=path, saved="full"))
    return HttpResponseRedirect(
        _page_url("panel_media", folder=parent_folder(path), saved="folder")
    )


@staff_member_required
@require_http_methods(["GET", "POST"])
def panel_media_unused(request: RootRequest) -> HttpResponse:
    """List the files nothing uses; a post deletes the posted ones."""
    if request.method == "POST":
        return _delete_media(request, back="panel_media_unused")
    media = request.services.content.media
    try:
        files = media.unused(page=int(request.GET.get("page", "1")))
    except (ValueError, NotFoundError) as exc:
        raise Http404 from exc
    return render_page(
        request,
        "lapidarium/pages/panel_media_unused.html",
        section="media",
        files=files,
        saved=request.GET.get("saved", ""),
    )


@staff_member_required
@require_POST
def panel_media_alt(request: RootRequest) -> HttpResponse:
    """Change one file's alt text, then return to the list page of its row."""
    form = AltForm(request.POST)
    if not form.is_valid():
        return HttpResponseBadRequest()
    data = form.cleaned_data
    try:
        request.services.content.media.describe(data["path"], data["alt"])
    except NotFoundError as exc:
        raise Http404 from exc
    return HttpResponseRedirect(
        _page_url("panel_media", folder=data["folder"], page=data["page"], saved="alt")
    )


@staff_member_required
def panel_media_file(request: RootRequest, path: str) -> HttpResponse:
    """Show one file and every place that uses it."""
    try:
        file = request.services.content.media.file(path)
    except NotFoundError as exc:
        raise Http404 from exc
    return render_page(
        request,
        "lapidarium/pages/panel_media_file.html",
        section="media",
        file=file,
        folders=request.services.content.media.folders(),
        back=_page_url("panel_media", folder=parent_folder(path)),
    )


@staff_member_required
@require_POST
def panel_media_delete(request: RootRequest) -> HttpResponse:
    """Delete the files posted from the media list or a file's page."""
    return _delete_media(request, back="panel_media")
