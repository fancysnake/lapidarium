import datetime as dt
from operator import itemgetter
from typing import TYPE_CHECKING

from django import forms
from django.core.validators import MaxLengthValidator
from django.utils.translation import gettext_lazy as _

from lapidarium.pacts.content import (
    ALT_LENGTH,
    BUILTIN_DEFAULTS,
    LONG_LENGTH,
    PLAIN_FIELD_KINDS,
    ROLE_BUILTINS,
    ROLE_REQUIRED,
    SHORT_LENGTH,
    SUMMARY_MAX_LENGTH,
    TYPE_DEFAULTS,
    EntryStatus,
    FieldKind,
    Outcome,
    PartKind,
    RelationRole,
    enum_choices,
)
from lapidarium.pacts.editing import METADATA_ERRORS
from lapidarium.pacts.theme import HEX_COLOUR

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping

    from django.http import QueryDict
    from django.utils.functional import _StrOrPromise

    from lapidarium.pacts.content import (
        EntryTypeDTO,
        FieldDefinitionDTO,
        MetadataFitDTO,
        MetadataValue,
        PartData,
        PartDTO,
        RelationData,
        SettingDefault,
        SyndicationData,
        UploadData,
    )
    from lapidarium.pacts.editing import EntryEditData, EntryFormDTO
    from lapidarium.pacts.purposes import (
        NewTypeData,
        PurposeDTO,
        TypeChangeData,
        TypeSettingsData,
    )
    from lapidarium.pacts.site import ProfileDTO, ProfileTextData

_MESSAGE_MAX_LENGTH = 5000
# The longest address the profile column stores.
_EMAIL_MAX_LENGTH = 254
_NAME_MAX_LENGTH = 100
_FOLDER_NAME_MAX_LENGTH = 50
_PART_CHOICES = enum_choices(PartKind)
_FIELD = "field_"
_KIND = "kind_"
_REMOVE = "remove_"


class HoneypotForm(forms.Form):
    # Hidden from people; whatever lands here was filled in by a bot.
    website = forms.CharField(required=False)

    @property
    def caught(self) -> bool:
        """Whether a bot filled the trap; read after `is_valid()`."""
        return bool(self.cleaned_data["website"])


class NewsletterForm(HoneypotForm):
    email = forms.EmailField(label=_("Your e-mail"))


class ContactForm(HoneypotForm):
    name = forms.CharField(label=_("Your name"), max_length=100)
    email = forms.EmailField(label=_("Your e-mail"))
    message = forms.CharField(
        label=_("Message"), max_length=_MESSAGE_MAX_LENGTH, widget=forms.Textarea
    )


def _text() -> forms.TextInput:
    return forms.TextInput(attrs={"class": "input"})


def _long_text() -> forms.Textarea:
    return forms.Textarea(attrs={"class": "input", "rows": 7})


class ProfileForm(forms.Form):
    name = forms.CharField(label=_("Name"), max_length=SHORT_LENGTH, widget=_text())
    handle = forms.CharField(
        label=_("Handle"), max_length=SHORT_LENGTH, required=False, widget=_text()
    )
    tagline = forms.CharField(
        label=_("Tagline"), max_length=LONG_LENGTH, required=False, widget=_text()
    )
    bio = forms.CharField(
        label=_("Bio"), required=False, help_text=_("Markdown."), widget=_long_text()
    )
    email = forms.EmailField(
        label=_("E-mail for the contact form"),
        max_length=_EMAIL_MAX_LENGTH,
        required=False,
        help_text=_("Leave blank to turn the contact form off."),
        widget=forms.EmailInput(attrs={"class": "input", "spellcheck": "false"}),
    )
    friends_title = forms.CharField(
        label=_("Heading of the friends section"),
        max_length=SHORT_LENGTH,
        required=False,
        help_text=_("“Friends” when blank."),
        widget=_text(),
    )
    friends_intro = forms.CharField(
        label=_("Intro of the friends section"),
        required=False,
        help_text=_("Markdown."),
        widget=_long_text(),
    )

    def __init__(self, data: QueryDict | None, *, profile: ProfileDTO | None) -> None:
        initial = profile.model_dump(include=set(self.base_fields)) if profile else {}
        super().__init__(data, initial=initial)

    def to_data(self) -> ProfileTextData:
        cleaned = self.cleaned_data
        return {
            "name": cleaned["name"],
            "handle": cleaned["handle"],
            "tagline": cleaned["tagline"],
            "bio": cleaned["bio"],
            "email": cleaned["email"],
            "friends_title": cleaned["friends_title"],
            "friends_intro": cleaned["friends_intro"],
        }


def _parts(label: _StrOrPromise) -> forms.TypedMultipleChoiceField:
    return forms.TypedMultipleChoiceField(
        label=label,
        choices=_PART_CHOICES,
        coerce=PartKind,
        required=False,
        widget=forms.CheckboxSelectMultiple,
    )


class _TypeForm(forms.Form):
    """Settings both type forms hold, plus a label input per field of the type."""

    label = forms.CharField(
        label=_("Name of one"), max_length=_NAME_MAX_LENGTH, widget=_text()
    )
    label_plural = forms.CharField(
        label=_("Name of many"), max_length=_NAME_MAX_LENGTH, widget=_text()
    )
    route = forms.SlugField(
        label=_("Address"),
        max_length=_NAME_MAX_LENGTH,
        widget=_text(),
        help_text=_("The list lives at /address/ on the site."),
    )
    colour = forms.RegexField(
        rf"^{HEX_COLOUR}\Z",
        label=_("Colour"),
        widget=forms.TextInput(attrs={"type": "color"}),
    )
    allowed_parts = _parts(_("Parts an entry may hold"))
    required_parts = _parts(_("Parts an entry must hold"))
    in_menu = forms.BooleanField(label=_("Show in the menu"), required=False)
    has_detail_page = forms.BooleanField(
        label=_("Each entry has its own page"), required=False
    )
    door_enabled = forms.BooleanField(
        label=_("Show a door on the home page"), required=False
    )

    def __init__(
        self,
        data: QueryDict | None,
        *,
        initial: Mapping[str, SettingDefault | list[PartKind]],
        labels: Mapping[str, str],
        labels_required: bool,
    ) -> None:
        super().__init__(data, initial=dict(initial))
        self._labelled = list(labels)
        for key, label in labels.items():
            self.fields[_FIELD + key] = forms.CharField(
                label=label,
                initial=label,
                max_length=_NAME_MAX_LENGTH,
                required=labels_required,
                widget=_text(),
            )

    @property
    def field_labels(self) -> list[forms.BoundField]:
        return [self[_FIELD + key] for key in self._labelled]

    def _labels(self) -> dict[str, str]:
        return {
            field.name.removeprefix(_FIELD): self.cleaned_data[field.name]
            for field in self.field_labels
        }

    def _settings(self) -> TypeSettingsData:
        data = self.cleaned_data
        return {
            "colour": data["colour"],
            "label": data["label"],
            "label_plural": data["label_plural"],
            "route": data["route"],
            "allowed_parts": data["allowed_parts"],
            "required_parts": data["required_parts"],
            "in_menu": data["in_menu"],
            "has_detail_page": data["has_detail_page"],
            "door_enabled": data["door_enabled"],
        }


class NewTypeForm(_TypeForm):
    """A type to create from a purpose, opening on what the purpose suggests."""

    key = forms.SlugField(
        label=_("Key"),
        max_length=_NAME_MAX_LENGTH,
        required=False,
        widget=_text(),
        help_text=_("Names the type in exports. Made from the name when blank."),
    )

    def __init__(self, data: QueryDict | None, *, purpose: PurposeDTO) -> None:
        super().__init__(
            data,
            initial={
                "label": purpose.label,
                "label_plural": purpose.label_plural,
                "route": purpose.route,
                "colour": TYPE_DEFAULTS["colour"],
                # A purpose never narrows the media an entry may hold.
                "allowed_parts": list(PartKind),
                "in_menu": TYPE_DEFAULTS["in_menu"],
                "has_detail_page": TYPE_DEFAULTS["has_detail_page"],
                "door_enabled": TYPE_DEFAULTS["door_enabled"],
            },
            labels={field.key: field.label for field in purpose.fields},
            labels_required=False,
        )

    def to_data(self) -> NewTypeData:
        """Return the cleaned type; read after `is_valid()`."""
        return {
            "settings": self._settings(),
            "key": self.cleaned_data["key"],
            "labels": {key: label for key, label in self._labels().items() if label},
        }


class ChangeTypeForm(_TypeForm):
    """New settings for a type, opening on the ones it has."""

    new_field_label = forms.CharField(
        label=_("Name of a new field"),
        max_length=_NAME_MAX_LENGTH,
        required=False,
        widget=_text(),
        help_text=_("Leave blank to add none."),
    )
    new_field_kind = forms.ChoiceField(
        label=_("Kind of the new field"),
        choices=enum_choices(PLAIN_FIELD_KINDS),
        initial=FieldKind.TEXT.value,
        widget=forms.Select(attrs={"class": "input"}),
    )

    def __init__(self, data: QueryDict | None, *, entry_type: EntryTypeDTO) -> None:
        super().__init__(
            data,
            initial={
                "label": entry_type.label,
                "label_plural": entry_type.label_plural,
                "route": entry_type.route,
                "colour": entry_type.colour,
                "allowed_parts": list(entry_type.allowed_parts),
                "required_parts": list(entry_type.required_parts),
                "in_menu": entry_type.in_menu,
                "has_detail_page": entry_type.has_detail_page,
                "door_enabled": entry_type.door_enabled,
            },
            labels={field.key: field.label for field in entry_type.fields},
            labels_required=True,
        )
        for field in entry_type.fields:
            # A choice or relation field keeps its kind, or takes a plain one.
            kinds = dict.fromkeys((field.kind, *PLAIN_FIELD_KINDS))
            named = {"field": field.label}
            self.fields[_KIND + field.key] = forms.ChoiceField(
                label=_("Kind of “%(field)s”") % named,
                choices=enum_choices(kinds),
                initial=field.kind.value,
                widget=forms.Select(attrs={"class": "input"}),
            )
            self.fields[_REMOVE + field.key] = forms.BooleanField(
                label=_("Remove “%(field)s”") % named, required=False
            )

    @property
    def field_rows(
        self,
    ) -> list[tuple[str, forms.BoundField, forms.BoundField, forms.BoundField]]:
        """The key, label, kind and removal inputs of each field of the type."""
        return [
            (key, self[_FIELD + key], self[_KIND + key], self[_REMOVE + key])
            for key in self._labelled
        ]

    def to_data(self) -> TypeChangeData:
        """Return the cleaned settings; read after `is_valid()`."""
        data = self.cleaned_data
        label = data["new_field_label"]
        kind = FieldKind(data["new_field_kind"])
        rows = self.field_rows
        return {
            "settings": self._settings(),
            "labels": self._labels(),
            "kinds": {key: FieldKind(data[kind.name]) for key, _, kind, _ in rows},
            "removed": [key for key, *_, remove in rows if data[remove.name]],
            "added": {"label": label, "kind": kind} if label else None,
        }


class UploadForm(forms.Form):
    file = forms.FileField(label=_("File"))
    alt = forms.CharField(
        label=_("Alt text"),
        max_length=ALT_LENGTH,
        required=False,
        help_text=_("Required for images; for memes, transcribe the text."),
        widget=_text(),
    )

    def to_data(self, folder: str) -> UploadData:
        file = self.cleaned_data["file"]
        return {
            "folder": folder,
            "name": file.name,
            "content": file,
            "alt": self.cleaned_data["alt"],
        }


class FolderForm(forms.Form):
    """The name of a new folder inside the folder at `parent`."""

    name = forms.RegexField(
        label=_("New folder"),
        regex=r"^[a-z0-9][a-z0-9_-]*$",
        max_length=_FOLDER_NAME_MAX_LENGTH,
        help_text=_(
            "Lowercase letters, digits, hyphens and underscores. "
            "The name becomes a part of the address of each file in the folder."
        ),
        widget=_text(),
    )

    def __init__(self, data: QueryDict | None, *, parent: str) -> None:
        super().__init__(data)
        # Folders keep to a part of the path, so a file name still fits after them.
        room = MaxLengthValidator(
            max(SHORT_LENGTH - len(parent) - 1, 0),
            _("The path of the folder would be too long. Use a shorter name."),
        )
        self.fields["name"].validators.append(room)


class AltForm(forms.Form):
    """The alt text of the file at `path`, as one row of the media list posts it."""

    path = forms.CharField(label=_("File"))
    alt = forms.CharField(label=_("Alt text"), max_length=ALT_LENGTH, required=False)
    folder = forms.CharField(required=False)
    page = forms.IntegerField(min_value=1)


_META = "meta_"
# The longest address a URL column stores.
_URL_MAX_LENGTH = 200
_BLANK_CHOICE = ("", "—")
# The inputs a part of each kind takes; the page shows no other.
_PART_INPUTS: Mapping[PartKind, tuple[str, ...]] = {
    PartKind.TEXT: ("text",),
    PartKind.VIDEO: ("url", "caption"),
    PartKind.AUDIO: ("url", "asset", "caption"),
    PartKind.IMAGE: ("asset", "caption"),
    PartKind.FILE: ("asset", "caption"),
    PartKind.LINK: ("url", "caption"),
}
_PART_LABELS: Mapping[PartKind, _StrOrPromise] = {
    PartKind.TEXT: _("Text"),
    PartKind.VIDEO: _("Video"),
    PartKind.AUDIO: _("Audio"),
    PartKind.IMAGE: _("Image"),
    PartKind.FILE: _("File"),
    PartKind.LINK: _("Link"),
}
_ROLE_LABELS: Mapping[str, _StrOrPromise] = {
    RelationRole.PART_OF: _("Part of"),
    RelationRole.RELATED: _("Related to"),
}
_OUTCOME_LABELS: Mapping[str, _StrOrPromise] = {
    Outcome.ONGOING: _("Ongoing"),
    Outcome.FINISHED: _("Finished"),
    Outcome.ABANDONED: _("Abandoned"),
}

type _Block = tuple[_StrOrPromise, list[forms.BoundField]]


def _date() -> forms.DateInput:
    return forms.DateInput(attrs={"class": "input", "type": "date"}, format="%Y-%m-%d")


def _moment(label: _StrOrPromise, *, required: bool) -> forms.DateTimeField:
    return forms.DateTimeField(
        label=label,
        required=required,
        widget=forms.DateTimeInput(
            attrs={"class": "input", "type": "datetime-local"}, format="%Y-%m-%dT%H:%M"
        ),
    )


def _select() -> forms.Select:
    return forms.Select(attrs={"class": "input"})


def _builtin_fields(required: frozenset[str]) -> dict[str, forms.Field]:
    """Return an input for each role-dependent built-in, in form order."""
    return {
        "date": forms.DateField(
            label=_("Date"), required="date" in required, widget=_date()
        ),
        "start_at": _moment(_("Starts"), required="start_at" in required),
        "end_at": _moment(_("Ends"), required="end_at" in required),
        "location": forms.CharField(
            label=_("Location"),
            max_length=LONG_LENGTH,
            required="location" in required,
            widget=_text(),
        ),
        "is_online": forms.BooleanField(label=_("Online"), required=False),
        "outcome": forms.ChoiceField(
            label=_("Outcome"),
            choices=[_BLANK_CHOICE, *_OUTCOME_LABELS.items()],
            required="outcome" in required,
            widget=_select(),
        ),
    }


def _number() -> forms.NumberInput:
    return forms.NumberInput(attrs={"class": "input", "step": "any"})


def _url() -> forms.URLInput:
    return forms.URLInput(attrs={"class": "input"})


_METADATA_INPUTS: Mapping[
    FieldKind, tuple[type[forms.Field], Callable[[], forms.Widget]]
] = {
    FieldKind.TEXT: (forms.CharField, _text),
    FieldKind.LONG_TEXT: (forms.CharField, _long_text),
    FieldKind.URL: (forms.URLField, _url),
    FieldKind.DATE: (forms.DateField, _date),
    FieldKind.NUMBER: (forms.FloatField, _number),
    FieldKind.BOOL: (forms.BooleanField, forms.CheckboxInput),
    FieldKind.CHOICE: (forms.ChoiceField, _select),
}


def _metadata_field(
    field: FieldDefinitionDTO, fit: MetadataFitDTO | None
) -> forms.Field:
    """Return the input of a field of the type, opening on the stored value."""
    initial: MetadataValue | dt.date | None = fit.value if fit else None
    if field.kind == FieldKind.DATE and initial is not None:
        initial = dt.date.fromisoformat(str(initial))
    field_class, widget = _METADATA_INPUTS[field.kind]
    made = field_class(
        label=field.label,
        required=field.required and field.kind.can_be_missing,
        initial=initial,
        widget=widget(),
        help_text=(
            _("The stored value no longer fits: %(reason)s") % {"reason": fit.misfit}
            if fit and fit.misfit
            else ""
        ),
    )
    if isinstance(made, forms.ChoiceField):
        made.choices = [_BLANK_CHOICE, *((c, c) for c in field.choices)]
    return made


def _part_inputs(part: PartDTO) -> dict[str, str]:
    """Return what the inputs of a part hold, its file by path."""
    return {
        "text": part.text,
        "url": part.url,
        "asset": part.asset.path if part.asset else "",
        "caption": part.caption,
    }


def _part(
    kind: PartKind, *, inputs: Mapping[str, str], options: dict[str, str]
) -> PartData:
    """Return a part of `kind`; an input its kind does not take stays blank."""
    return {
        "kind": kind,
        "text": inputs.get("text", ""),
        "url": inputs.get("url", ""),
        "asset": inputs.get("asset", ""),
        "caption": inputs.get("caption", ""),
        "options": options,
    }


class EntryForm(forms.Form):
    """One entry of a type: `exposed` holds what it must have, `advanced` the rest.

    A part takes only the inputs of its kind. The form adds at most one part
    of each kind, one link of each role and one syndication link per save.
    """

    title = forms.CharField(label=_("Title"), max_length=LONG_LENGTH, widget=_text())
    summary = forms.CharField(
        label=_("Summary"),
        max_length=SUMMARY_MAX_LENGTH,
        help_text=_("One sentence for cards and link previews."),
        widget=_text(),
    )
    published = forms.BooleanField(label=_("Published on the site"), required=False)
    slug = forms.SlugField(
        label=_("Address"),
        max_length=LONG_LENGTH,
        required=False,
        help_text=_(
            "The last part of the entry's address. Made from the title when blank."
        ),
        widget=_text(),
    )
    tags = forms.CharField(
        label=_("Tags"),
        required=False,
        help_text=_("Separate tags with commas."),
        widget=_text(),
    )
    external_url = forms.URLField(
        label=_("External page"),
        required=False,
        help_text=_("Canonical page elsewhere, e.g. itch.io or GitHub."),
        widget=forms.URLInput(attrs={"class": "input"}),
    )
    license = forms.CharField(
        label=_("License"), max_length=SHORT_LENGTH, required=False, widget=_text()
    )
    featured = forms.BooleanField(label=_("Featured"), required=False)
    hide_from_whats_new = forms.BooleanField(
        label=_("Hide from “What's new”"), required=False
    )

    def __init__(
        self,
        data: QueryDict | None,
        *,
        page: EntryFormDTO,
        fits: Mapping[str, MetadataFitDTO],
    ) -> None:
        entry = page.entry
        super().__init__(
            data,
            initial=(
                entry.model_dump(include={*self.base_fields, *BUILTIN_DEFAULTS})
                | {
                    "published": entry.status == EntryStatus.PUBLISHED,
                    "cover": entry.cover.path if entry.cover else "",
                    "tags": ", ".join(entry.tags),
                }
                if entry
                else {}
            ),
        )
        self._page = page
        self._assets = [_BLANK_CHOICE, *((a.path, a.path) for a in page.assets)]
        self.fields["cover"] = forms.ChoiceField(
            label=_("Cover"), choices=self._assets, required=False, widget=_select()
        )
        self._exposed: list[tuple[_StrOrPromise, list[str]]] = [
            ("", ["title", "summary"])
        ]
        self._advanced: list[tuple[_StrOrPromise, list[str]]] = [("", ["slug"])]
        self._add_scalars(fits)
        self._advanced[0][1].extend(
            [
                "cover",
                "tags",
                "external_url",
                "license",
                "featured",
                "hide_from_whats_new",
            ]
        )
        self._add_parts()
        self._add_links()
        self._add_syndication()
        self._exposed.append(("", ["published"]))

    def _place(self, name: str, field: forms.Field, *, exposed: bool) -> None:
        """Add `field` to the first block of the exposed or the advanced inputs."""
        self.fields[name] = field
        (self._exposed if exposed else self._advanced)[0][1].append(name)

    def _add_scalars(self, fits: Mapping[str, MetadataFitDTO]) -> None:
        """Add the built-ins of the type's role and its metadata fields."""
        entry_type = self._page.entry_type
        required = ROLE_REQUIRED[entry_type.role]
        for name, field in _builtin_fields(required).items():
            if name in ROLE_BUILTINS[entry_type.role]:
                self._place(name, field, exposed=name in required)
        for definition in entry_type.fields:
            if definition.kind != FieldKind.RELATION:
                field = _metadata_field(definition, fits.get(definition.key))
                self._place(_META + definition.key, field, exposed=field.required)

    def _part_block(self, prefix: str, kind: PartKind) -> list[str]:
        """Add the inputs a part of `kind` takes and return their names."""
        inputs: dict[str, forms.Field] = {
            "text": forms.CharField(
                label=_("Text"),
                required=False,
                help_text=_("Markdown."),
                widget=_long_text(),
            ),
            "url": forms.CharField(
                label=_("Address (URL)"),
                max_length=_URL_MAX_LENGTH,
                required=False,
                widget=_text(),
            ),
            "asset": forms.ChoiceField(
                label=_("File"), choices=self._assets, required=False, widget=_select()
            ),
            "caption": forms.CharField(
                label=_("Caption"),
                max_length=LONG_LENGTH,
                required=False,
                widget=_text(),
            ),
        }
        names = [prefix + name for name in _PART_INPUTS[kind]]
        for name in names:
            self.fields[name] = inputs[name.removeprefix(prefix)]
        return names

    def _add_parts(self) -> None:
        """Add a block per part of the entry, then one per kind the type allows."""
        entry_type = self._page.entry_type
        parts = self._page.entry.parts if self._page.entry else ()
        for index, part in enumerate(parts):
            prefix = f"part_{index}_"
            names = self._part_block(prefix, part.kind)
            stored = _part_inputs(part)
            for name in names:
                self.fields[name].initial = stored[name.removeprefix(prefix)]
            self.fields[prefix + "order"] = forms.IntegerField(
                label=_("Position"), min_value=1, initial=index + 1, required=False
            )
            self.fields[prefix + "remove"] = forms.BooleanField(
                label=_("Remove this part"), required=False
            )
            block = (
                _PART_LABELS[part.kind],
                [*names, prefix + "order", prefix + "remove"],
            )
            required = part.kind in entry_type.required_parts
            (self._exposed if required else self._advanced).append(block)
        held = {part.kind for part in parts}
        for kind in entry_type.allowed_parts:
            names = self._part_block(f"new_{kind}_", kind)
            if kind in entry_type.required_parts and kind not in held:
                self._exposed.append((_PART_LABELS[kind], names))
            else:
                legend = _("Add: %(kind)s") % {"kind": _PART_LABELS[kind]}
                self._advanced.append((legend, names))

    def _add_links(self) -> None:
        """Add a removal switch per link of the entry and a select per role."""
        page = self._page
        links = page.entry.relations if page.entry else ()
        names = []
        for index, link in enumerate(links):
            names.append(f"unlink_{index}")
            self.fields[names[-1]] = forms.BooleanField(
                label=_("Remove the link “%(role)s: %(title)s”") % {
                    "role": self._role_label(link.role),
                    "title": link.target.title,
                },
                required=False,
            )
        linked = {link.role for link in links}
        required = {
            f.key
            for f in page.entry_type.fields
            if f.kind == FieldKind.RELATION and f.required and f.key not in linked
        }
        for role, targets in page.targets.items():
            if not targets and role not in required:
                continue
            field = forms.ChoiceField(
                label=self._role_label(role),
                choices=[
                    _BLANK_CHOICE,
                    *(
                        (
                            f"{t.type_key}/{t.slug}",
                            (
                                t.title
                                if t.status == EntryStatus.PUBLISHED
                                else _("%(title)s (draft)") % {"title": t.title}
                            ),
                        )
                        for t in targets
                    ),
                ],
                required=role in required,
                widget=_select(),
            )
            if role in required:
                self._place(f"link_{role}", field, exposed=True)
            else:
                self.fields[f"link_{role}"] = field
                names.append(f"link_{role}")
        if names:
            self._advanced.append((_("Links to other entries"), names))

    def _role_label(self, role: str) -> _StrOrPromise:
        return _ROLE_LABELS.get(role) or self._page.roles.get(role, role)

    def _add_syndication(self) -> None:
        """Add a removal switch per syndication link and the inputs of a new one."""
        links = self._page.entry.syndication if self._page.entry else ()
        names = []
        for index, link in enumerate(links):
            names.append(f"syn_{index}_remove")
            self.fields[names[-1]] = forms.BooleanField(
                label=_("Remove “%(platform)s: %(url)s”") % {
                    "platform": link.platform,
                    "url": link.url,
                },
                required=False,
            )
        self.fields["syn_platform"] = forms.CharField(
            label=_("Platform"), max_length=SHORT_LENGTH, required=False, widget=_text()
        )
        self.fields["syn_url"] = forms.URLField(
            label=_("Address on the platform"),
            required=False,
            widget=forms.URLInput(attrs={"class": "input"}),
        )
        legend = _("The same entry elsewhere")
        self._advanced.append((legend, [*names, "syn_platform", "syn_url"]))

    def _blocks(self, blocks: list[tuple[_StrOrPromise, list[str]]]) -> list[_Block]:
        return [(legend, [self[name] for name in names]) for legend, names in blocks]

    @property
    def exposed(self) -> list[_Block]:
        """What the entry must have, as blocks of inputs under a legend."""
        return self._blocks(self._exposed)

    @property
    def advanced(self) -> list[_Block]:
        """Everything the entry can do without."""
        return self._blocks(self._advanced)

    @property
    def advanced_open(self) -> bool:
        """Whether an advanced input, or the entry as a whole, has an error."""
        hidden = (field for _, fields in self.advanced for field in fields)
        return bool(self.non_field_errors() or any(f.errors for f in hidden))

    def place_errors(self, errors: Mapping[str, list[str]]) -> None:
        """Put each message of the content rules on the input it is about."""
        for key, messages in errors.items():
            name: str | None = key
            if key.startswith(METADATA_ERRORS):
                name = _META + key.removeprefix(METADATA_ERRORS)
            elif key == "status":
                name = "published"
            elif key == "syndication":
                name = "syn_url"
            for message in messages:
                self.add_error(name if name in self.fields else None, message)

    def _parts(self) -> list[PartData]:
        data = self.cleaned_data
        kept: list[tuple[int, PartData]] = []
        parts = self._page.entry.parts if self._page.entry else ()
        for index, part in enumerate(parts):
            prefix = f"part_{index}_"
            if data[prefix + "remove"]:
                continue
            changed = {name: data[prefix + name] for name in _PART_INPUTS[part.kind]}
            kept.append(
                (
                    data[prefix + "order"] or index + 1,
                    _part(
                        part.kind,
                        inputs=_part_inputs(part) | changed,
                        options=dict(part.options),
                    ),
                )
            )
        kept.sort(key=itemgetter(0))
        added: list[PartData] = []
        for kind in self._page.entry_type.allowed_parts:
            values = {name: data[f"new_{kind}_{name}"] for name in _PART_INPUTS[kind]}
            if any(values.values()):
                added.append(_part(kind, inputs=values, options={}))
        return [*(part for _, part in kept), *added]

    def _relations(self) -> list[RelationData]:
        data = self.cleaned_data
        links = self._page.entry.relations if self._page.entry else ()
        relations: list[RelationData] = [
            {
                "role": link.role,
                "target_type": link.target.type_key,
                "target_slug": link.target.slug,
            }
            for index, link in enumerate(links)
            if not data[f"unlink_{index}"]
        ]
        for role in self._page.targets:
            if target := data.get(f"link_{role}"):
                target_type, target_slug = target.split("/", 1)
                relations.append(
                    {
                        "role": role,
                        "target_type": target_type,
                        "target_slug": target_slug,
                    }
                )
        return relations

    def _syndication(self) -> list[SyndicationData]:
        data = self.cleaned_data
        links = self._page.entry.syndication if self._page.entry else ()
        kept: list[SyndicationData] = [
            {"platform": link.platform, "url": link.url}
            for index, link in enumerate(links)
            if not data[f"syn_{index}_remove"]
        ]
        if data["syn_platform"] or data["syn_url"]:
            kept.append({"platform": data["syn_platform"], "url": data["syn_url"]})
        return kept

    def to_data(self) -> EntryEditData:
        """Return the cleaned entry; read after `is_valid()`."""
        data = self.cleaned_data
        tags = (tag.strip() for tag in data["tags"].split(","))
        return {
            "date": data.get("date"),
            "start_at": data.get("start_at"),
            "end_at": data.get("end_at"),
            "location": data.get("location", ""),
            "is_online": data.get("is_online", False),
            "outcome": data.get("outcome", ""),
            "slug": data["slug"],
            "title": data["title"],
            "summary": data["summary"],
            "external_url": data["external_url"],
            "status": EntryStatus.PUBLISHED if data["published"] else EntryStatus.DRAFT,
            "featured": data["featured"],
            "hide_from_whats_new": data["hide_from_whats_new"],
            "license": data["license"],
            "cover": data["cover"],
            "tags": list(dict.fromkeys(tag for tag in tags if tag)),
            "metadata": {
                f.key: data[_META + f.key]
                for f in self._page.entry_type.fields
                if f.kind != FieldKind.RELATION
            },
            "parts": self._parts(),
            "relations": self._relations(),
            "syndication": self._syndication(),
        }
