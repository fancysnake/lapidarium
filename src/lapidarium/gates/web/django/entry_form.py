"""The form of one entry, built from the entry's type."""

import datetime as dt
from operator import itemgetter
from typing import TYPE_CHECKING

from django import forms
from django.utils.translation import gettext
from django.utils.translation import gettext_lazy as _

from lapidarium.gates.web.django.forms import long_text_input, text_input
from lapidarium.pacts.content import (
    BUILTIN_DEFAULTS,
    LONG_LENGTH,
    ROLE_BUILTINS,
    ROLE_REQUIRED,
    SHORT_LENGTH,
    SUMMARY_MAX_LENGTH,
    EntryStatus,
    FieldKind,
    Outcome,
    PartKind,
    RelationRole,
)
from lapidarium.pacts.editing import METADATA_ERRORS
from lapidarium.pacts.messages import Message

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping

    from django.http import QueryDict
    from django.utils.functional import _StrOrPromise

    from lapidarium.pacts.content import (
        FieldDefinitionDTO,
        MetadataFitDTO,
        MetadataValue,
        PartData,
        PartDTO,
        RelationData,
        SyndicationData,
    )
    from lapidarium.pacts.editing import EntryEditData, EntryFormDTO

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
            widget=text_input(),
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
    FieldKind.TEXT: (forms.CharField, text_input),
    FieldKind.LONG_TEXT: (forms.CharField, long_text_input),
    FieldKind.URL: (forms.URLField, _url),
    FieldKind.DATE: (forms.DateField, _date),
    FieldKind.NUMBER: (forms.FloatField, _number),
    FieldKind.BOOL: (forms.BooleanField, forms.CheckboxInput),
    FieldKind.CHOICE: (forms.ChoiceField, _select),
}


def _metadata_field(
    field: FieldDefinitionDTO, fit: MetadataFitDTO | None, *, stored: object = ""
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
            _("The stored value “%(stored)s” no longer fits: %(reason)s") % {
                "stored": stored,
                "reason": fit.misfit,
            }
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


def _short_tags(tags: str) -> None:
    """Refuse a tag longer than a tag name may be."""
    if any(len(tag.strip()) > SHORT_LENGTH for tag in tags.split(",")):
        raise forms.ValidationError(
            _("A tag may have at most %(limit)d characters."),
            params={"limit": SHORT_LENGTH},
        )


class EntryForm(forms.Form):
    """One entry of a type: `exposed` holds what it must have, `advanced` the rest.

    A part takes only the inputs of its kind. The form adds at most one part
    of each kind, one link of each role and one syndication link per save.
    """

    title = forms.CharField(
        label=_("Title"), max_length=LONG_LENGTH, widget=text_input()
    )
    summary = forms.CharField(
        label=_("Summary"),
        max_length=SUMMARY_MAX_LENGTH,
        help_text=_("One sentence for cards and link previews."),
        widget=text_input(),
    )
    published = forms.BooleanField(label=_("Published on the site"), required=False)
    slug = forms.SlugField(
        label=_("Address"),
        max_length=LONG_LENGTH,
        required=False,
        help_text=_(
            "The last part of the entry's address. Made from the title when blank."
        ),
        widget=text_input(),
    )
    tags = forms.CharField(
        label=_("Tags"),
        required=False,
        help_text=_("Separate tags with commas."),
        validators=[_short_tags],
        widget=text_input(),
    )
    external_url = forms.URLField(
        label=_("External page"),
        max_length=_URL_MAX_LENGTH,
        required=False,
        help_text=_("Canonical page elsewhere, e.g. itch.io or GitHub."),
        widget=forms.URLInput(attrs={"class": "input"}),
    )
    license = forms.CharField(
        label=_("License"), max_length=SHORT_LENGTH, required=False, widget=text_input()
    )
    featured = forms.BooleanField(label=_("Featured"), required=False)
    hide_from_whats_new = forms.BooleanField(
        label=_("Hide from “What's new”"), required=False
    )

    def __init__(self, data: QueryDict | None, *, page: EntryFormDTO) -> None:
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
        # The untitled block that opens each section, then its titled blocks.
        self._exposed_lead = ["title", "summary"]
        self._advanced_lead = ["slug"]
        self._exposed: list[tuple[_StrOrPromise, list[str]]] = []
        self._advanced: list[tuple[_StrOrPromise, list[str]]] = []
        self._misfits: set[str] = set()
        self._add_scalars()
        self._advanced_lead.extend(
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

    def _place(self, name: str, field: forms.Field, *, exposed: bool) -> None:
        """Add `field` to the untitled block of the exposed or the advanced inputs."""
        self.fields[name] = field
        (self._exposed_lead if exposed else self._advanced_lead).append(name)

    def _add_scalars(self) -> None:
        """Add the built-ins of the type's role and its metadata fields."""
        entry_type = self._page.entry_type
        required = ROLE_REQUIRED[entry_type.role]
        for name, field in _builtin_fields(required).items():
            if name in ROLE_BUILTINS[entry_type.role]:
                self._place(name, field, exposed=name in required)
        for definition in entry_type.fields:
            if definition.kind != FieldKind.RELATION:
                fit = self._page.fits.get(definition.key)
                stored = (
                    self._page.entry.metadata.get(definition.key, "")
                    if self._page.entry
                    else ""
                )
                field = _metadata_field(definition, fit, stored=stored)
                self._place(_META + definition.key, field, exposed=field.required)
                if fit and fit.misfit:
                    self._misfits.add(_META + definition.key)

    def _part_block(self, prefix: str, kind: PartKind) -> list[str]:
        """Add the inputs a part of `kind` takes and return their names."""
        inputs: dict[str, forms.Field] = {
            "text": forms.CharField(
                label=_("Text"),
                required=False,
                help_text=_("Markdown."),
                widget=long_text_input(),
            ),
            "url": forms.CharField(
                label=_("Address (URL)"),
                max_length=_URL_MAX_LENGTH,
                required=False,
                widget=text_input(),
            ),
            "asset": forms.ChoiceField(
                label=_("File"), choices=self._assets, required=False, widget=_select()
            ),
            "caption": forms.CharField(
                label=_("Caption"),
                max_length=LONG_LENGTH,
                required=False,
                widget=text_input(),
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
        for role, targets in page.targets.items():
            if not targets and role not in page.required_roles:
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
                required=role in page.required_roles,
                widget=_select(),
            )
            if role in page.required_roles:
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
            label=_("Platform"),
            max_length=SHORT_LENGTH,
            required=False,
            widget=text_input(),
        )
        self.fields["syn_url"] = forms.URLField(
            label=_("Address on the platform"),
            max_length=_URL_MAX_LENGTH,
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
        return self._blocks(
            [("", self._exposed_lead), *self._exposed, ("", ["published"])]
        )

    @property
    def advanced(self) -> list[_Block]:
        """Everything the entry can do without."""
        return self._blocks([("", self._advanced_lead), *self._advanced])

    @property
    def advanced_open(self) -> bool:
        """Whether an advanced input has an error or a misfit stored value."""
        hidden = [field for _, fields in self.advanced for field in fields]
        return bool(
            self.non_field_errors()
            or any(f.errors or f.name in self._misfits for f in hidden)
        )

    def place_errors(self, errors: Mapping[str, list[Message | str]]) -> None:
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
                text = (
                    message.translated(gettext)
                    if isinstance(message, Message)
                    else message
                )
                self.add_error(name if name in self.fields else None, text)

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
