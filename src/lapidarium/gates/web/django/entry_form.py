"""The form of one entry, built from the entry's type."""

import dataclasses
import datetime as dt
from enum import StrEnum
from operator import itemgetter
from typing import TYPE_CHECKING

from django import forms
from django.utils.functional import Promise
from django.utils.translation import gettext
from django.utils.translation import gettext_lazy as _
from pydantic import BaseModel, ConfigDict

from lapidarium.gates.web.django.forms import long_text_input, text_input
from lapidarium.pacts.content import (
    BUILTIN_DEFAULTS,
    LONG_LENGTH,
    ROLE_BUILTINS,
    SHORT_LENGTH,
    SUMMARY_MAX_LENGTH,
    EntryStatus,
    FieldKind,
    Outcome,
    PartKind,
    RelationRole,
    TypeRole,
)
from lapidarium.pacts.editing import LINK_NAMES, METADATA_NAMES, PART_NAMES
from lapidarium.pacts.messages import Message

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable, Mapping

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

# A choice of at most this many options shows every option on the page.
_RADIO_MAX = 5


class Tier(StrEnum):
    """How much the type wants an input."""

    REQUIRED = "required"
    RECOMMENDED = "recommended"


class Fold(StrEnum):
    """How a folded block starts: shut, or open once it is used."""

    CLOSED = "closed"
    OPEN = "open"


# Labels are lazy translations, and a row holds the bound field it shows.
_LAYOUT = ConfigDict(frozen=True, arbitrary_types_allowed=True)


class Row(BaseModel):
    model_config = _LAYOUT

    field: forms.BoundField
    tier: Tier | None


class Block(BaseModel):
    model_config = _LAYOUT

    legend: str | Promise
    tier: Tier | None
    rows: tuple[Row, ...]
    fold: Fold | None


class Section(BaseModel):
    model_config = _LAYOUT

    key: str
    title: str | Promise
    why: str | Promise
    blocks: tuple[Block, ...]
    # The blocks under "More options", their names, and whether it starts open.
    more: tuple[Block, ...]
    more_names: str
    more_open: bool


class Step(BaseModel):
    """A thing to give, the key of its section, and whether the form holds it."""

    model_config = _LAYOUT

    label: str | Promise
    section: str
    done: bool


class Todo(BaseModel):
    model_config = _LAYOUT

    required: tuple[Step, ...]
    recommended: tuple[Step, ...]
    # How many required things the form does not hold.
    missing: int


def _by_section[T]() -> dict[str, list[T]]:
    return {key: [] for key in _TITLES}


@dataclasses.dataclass
class _Plan:
    """Where each input goes, noted as the form makes the inputs."""

    # Per section: the names of its lone inputs, its titled blocks, and its
    # blocks under "More options".
    lone: dict[str, list[str]] = dataclasses.field(default_factory=_by_section)
    blocks: dict[
        str, list[tuple[_StrOrPromise, Tier | None, list[str], Fold | None]]
    ] = dataclasses.field(default_factory=_by_section)
    more: dict[str, list[tuple[_StrOrPromise, list[str]]]] = dataclasses.field(
        default_factory=_by_section
    )
    # What the type requires or recommends: its tier, label, section, the inputs
    # that can give it, and whether the stored entry holds it.
    wanted: list[tuple[Tier, _StrOrPromise, str, list[str], bool]] = dataclasses.field(
        default_factory=list
    )
    tiers: dict[str, Tier | None] = dataclasses.field(default_factory=dict)
    # The inputs that hold a stored value which no longer fits.
    misfits: set[str] = dataclasses.field(default_factory=set)


_TITLES: Mapping[str, _StrOrPromise] = {
    "basics": _("The basics"),
    "when": _("When"),
    "content": _("Content"),
    "details": _("Details"),
    "lists": _("On lists and cards"),
    "connections": _("Connections"),
    "publishing": _("Publishing"),
}
_WHYS: Mapping[str, _StrOrPromise] = {
    "basics": _("What it is called, and what it is in one sentence."),
    "when": _("The dates place the entry in the calendar or on the timeline."),
    "content": _("What a visitor reads, watches and hears, in this order."),
    "details": _("The facts of the type. Cards and list filters use them."),
    "lists": _("What makes the entry easy to spot and to find."),
    "connections": _("Where the entry belongs, and what it goes with."),
    "publishing": _("The address of the entry and the switches you rarely touch."),
}


def _date() -> forms.DateInput:
    return forms.DateInput(attrs={"class": "input", "type": "date"}, format="%Y-%m-%d")


def _moment(label: _StrOrPromise) -> forms.DateTimeField:
    return forms.DateTimeField(
        label=label,
        required=False,
        widget=forms.DateTimeInput(
            attrs={"class": "input", "type": "datetime-local"}, format="%Y-%m-%dT%H:%M"
        ),
    )


def _select() -> forms.Select:
    return forms.Select(attrs={"class": "input"})


def _choices(
    options: Iterable[tuple[str, _StrOrPromise]],
) -> tuple[list[tuple[str, _StrOrPromise]], forms.Select | forms.RadioSelect]:
    """Return the options after a blank one, and a widget for them.

    A few options all show on the page; many fold into a list.
    """
    found = list(options)
    if len(found) <= _RADIO_MAX:
        return [("", _("Not set")), *found], forms.RadioSelect()
    return [_BLANK_CHOICE, *found], _select()


def _builtin_fields() -> dict[str, forms.Field]:
    """Return an input for each role-dependent built-in, in form order."""
    outcomes, widget = _choices(_OUTCOME_LABELS.items())
    return {
        "outcome": forms.ChoiceField(
            label=_("Outcome"), choices=outcomes, required=False, widget=widget
        ),
        "date": forms.DateField(
            label=_("Date"),
            required=False,
            help_text=_("Sorts the list of the type."),
            widget=_date(),
        ),
        "start_at": _moment(_("Starts")),
        "end_at": _moment(_("Ends")),
        "location": forms.CharField(
            label=_("Place"),
            max_length=LONG_LENGTH,
            required=False,
            widget=text_input(),
        ),
        "is_online": forms.BooleanField(label=_("It happens online"), required=False),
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
    field: FieldDefinitionDTO, fit: MetadataFitDTO | None
) -> forms.Field:
    """Return the input of a field of the type, opening on the stored value."""
    initial: MetadataValue | dt.date | None = fit.value if fit else None
    if field.kind == FieldKind.DATE and initial is not None:
        initial = dt.date.fromisoformat(str(initial))
    field_class, widget = _METADATA_INPUTS[field.kind]
    made = field_class(
        label=field.label,
        required=False,
        initial=initial,
        widget=widget(),
        help_text=(
            _("The stored value “%(stored)s” no longer fits: %(reason)s") % {
                "stored": fit.stored,
                "reason": fit.misfit,
            }
            if fit and fit.misfit
            else ""
        ),
    )
    if isinstance(made, forms.ChoiceField):
        # The widget first: setting the choices fills the widget in place.
        choices, made.widget = _choices((c, c) for c in field.choices)
        made.choices = choices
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
    """One entry of a type, as sections in the order a visitor meets the entry.

    A section shows what the type requires and what is recommended; the rest
    sits under its "More options". Only the title is required to save: the
    content rules decide what a published entry must hold.

    A part takes only the inputs of its kind. The form adds at most one part
    of each kind, one link of each role and one syndication link per save.
    """

    title = forms.CharField(
        label=_("Title"), max_length=LONG_LENGTH, widget=text_input()
    )
    summary = forms.CharField(
        label=_("Summary"),
        max_length=SUMMARY_MAX_LENGTH,
        required=False,
        help_text=_("One sentence for cards and link previews."),
        widget=text_input(),
    )
    status = forms.ChoiceField(
        choices=[(status, status) for status in EntryStatus],
        initial=EntryStatus.DRAFT,
        required=False,
        widget=forms.HiddenInput(),
    )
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
    featured = forms.BooleanField(
        label=_("Featured: the home page may pick it"), required=False
    )
    hide_from_whats_new = forms.BooleanField(
        label=_("Keep it out of “What's new”"), required=False
    )

    def __init__(self, data: QueryDict | None, *, page: EntryFormDTO) -> None:
        entry = page.entry
        super().__init__(
            data,
            initial=(
                entry.model_dump(include={*self.base_fields, *BUILTIN_DEFAULTS})
                | {
                    "cover": entry.cover.path if entry.cover else "",
                    "tags": ", ".join(entry.tags),
                }
                if entry
                else {}
            ),
        )
        self._page = page
        self.fields["version"] = forms.CharField(
            initial=page.version, required=False, widget=forms.HiddenInput()
        )
        self._stored_parts = entry.parts if entry else ()
        self._stored_links = entry.relations if entry else ()
        self._stored_syndication = entry.syndication if entry else ()
        self._assets = [_BLANK_CHOICE, *((a.path, a.path) for a in page.assets)]
        self.fields["cover"] = forms.ChoiceField(
            label=_("Cover"),
            choices=self._assets,
            required=False,
            help_text=_("The picture on the card and on link previews."),
            widget=_select(),
        )
        self._plan = _Plan()
        self._put("basics", "title", wanted="title")
        self._put("basics", "summary", wanted="summary")
        self._add_scalars()
        self._put("lists", "cover", wanted="cover")
        self._put("lists", "tags", wanted="tags")
        self._add_parts()
        self._add_links()
        for name in ("slug", "featured", "hide_from_whats_new", "external_url"):
            self._put("publishing", name)
        self._put("publishing", "license")
        self._add_syndication()

    def _tier(self, wanted: str) -> Tier | None:
        if wanted in self._page.required:
            return Tier.REQUIRED
        return Tier.RECOMMENDED if wanted in self._page.recommended else None

    def _want(
        self,
        wanted: str,
        label: _StrOrPromise,
        *,
        section: str,
        names: list[str],
        held: bool = False,
    ) -> Tier | None:
        """Note what gives `wanted`, and return how much the type wants it."""
        if tier := self._tier(wanted):
            self._plan.wanted.append((tier, label, section, names, held))
        return tier

    def _put(
        self,
        section: str,
        name: str,
        *,
        wanted: str = "",
        held: bool = False,
        show: bool = False,
    ) -> None:
        """Place a lone input: in the section when the type wants it, else under More.

        `held` tells whether the stored entry gives `wanted` outside this input;
        `show` keeps the input in the section even when the type does not want it.
        """
        tier = self._want(
            wanted,
            self.fields[name].label or "",
            section=section,
            names=[name],
            held=held,
        )
        self._plan.tiers[name] = tier
        if tier or show:
            self._plan.lone[section].append(name)
        else:
            self._plan.more[section].append(("", [name]))

    def _add_scalars(self) -> None:
        """Add the built-ins of the type's role and its metadata fields."""
        entry_type = self._page.entry_type
        dated = entry_type.role != TypeRole.THING
        section = "when" if dated else "details"
        for name, field in _builtin_fields().items():
            if name in ROLE_BUILTINS[entry_type.role]:
                self.fields[name] = field
                # The dates all show: they are few and read together.
                self._put(section, name, wanted=name, show=dated)
        for definition in entry_type.fields:
            if definition.kind != FieldKind.RELATION:
                fit = self._page.fits.get(definition.key)
                name = _META + definition.key
                self.fields[name] = _metadata_field(definition, fit)
                if fit and fit.misfit:
                    self._plan.misfits.add(name)
                self._put("details", name, wanted=METADATA_NAMES + definition.key)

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
                label=_("File"),
                choices=self._assets,
                required=False,
                help_text=_("Upload new files on the Media page first."),
                widget=_select(),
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
        """Add a block per part of the entry, then one per kind the type allows.

        The block of a kind the type requires and the entry lacks stays open;
        the block of any other kind is folded until it is used.
        """
        entry_type = self._page.entry_type
        parts = self._stored_parts
        blocks = self._plan.blocks["content"]
        for index, part in enumerate(parts):
            prefix = f"part_{index}_"
            names = self._part_block(prefix, part.kind)
            stored = _part_inputs(part)
            for name in names:
                self.fields[name].initial = stored[name.removeprefix(prefix)]
            self.fields[prefix + "order"] = forms.IntegerField(
                label=_("Position"),
                min_value=1,
                initial=index + 1,
                required=False,
                widget=forms.NumberInput(attrs={"class": "input"}),
            )
            self.fields[prefix + "remove"] = forms.BooleanField(
                label=_("Remove this part"), required=False
            )
            names = [*names, prefix + "order", prefix + "remove"]
            blocks.append((_PART_LABELS[part.kind], None, names, None))
        held = {part.kind for part in parts}
        for kind in entry_type.allowed_parts:
            names = self._part_block(f"new_{kind}_", kind)
            tier = self._want(
                PART_NAMES + kind,
                _PART_LABELS[kind],
                section="content",
                names=names,
                held=kind in held,
            )
            if tier and kind not in held:
                blocks.append((_PART_LABELS[kind], tier, names, None))
            else:
                legend = _("Add: %(kind)s") % {"kind": _PART_LABELS[kind]}
                blocks.append((legend, None, names, Fold.CLOSED))

    def _add_links(self) -> None:
        """Add a removal switch per link of the entry and a select per role."""
        page = self._page
        links = self._stored_links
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
        if names:
            self._plan.blocks["connections"].append(
                (_("Linked now"), None, names, None)
            )
        linked = {link.role for link in links}
        for role, targets in page.targets.items():
            wanted = LINK_NAMES + role
            if not targets and wanted not in page.required:
                continue
            name = f"link_{role}"
            self.fields[name] = forms.ChoiceField(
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
                required=False,
                widget=_select(),
            )
            self._put("connections", name, wanted=wanted, held=role in linked)

    def _role_label(self, role: str) -> _StrOrPromise:
        return _ROLE_LABELS.get(role) or self._page.roles.get(role, role)

    def _add_syndication(self) -> None:
        """Add a removal switch per syndication link and the inputs of a new one."""
        links = self._stored_syndication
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
        self._plan.more["publishing"].append(
            (legend, [*names, "syn_platform", "syn_url"])
        )

    def _rows(self, names: list[str]) -> tuple[Row, ...]:
        return tuple(
            Row(field=self[name], tier=self._plan.tiers.get(name)) for name in names
        )

    def sections(self) -> tuple[Section, ...]:
        """Return the sections that hold an input, in page order.

        A type without a detail page is its content, so that comes first.
        "More options" starts open when an input under it has an error or
        holds a stored value that no longer fits.
        """
        keys = list(_TITLES)
        if not self._page.entry_type.has_detail_page:
            keys.remove("content")
            keys.insert(0, "content")
        found: list[Section] = []
        for key in keys:
            blocks: list[Block] = []
            if self._plan.lone[key]:
                blocks.append(
                    Block(
                        legend="",
                        tier=None,
                        rows=self._rows(self._plan.lone[key]),
                        fold=None,
                    )
                )
            for legend, tier, names, fold in self._plan.blocks[key]:
                rows = self._rows(names)
                used = any(row.field.value() or row.field.errors for row in rows)
                blocks.append(
                    Block(
                        legend=legend,
                        tier=tier,
                        rows=rows,
                        fold=Fold.OPEN if fold and used else fold,
                    )
                )
            more = tuple(
                Block(legend=legend, tier=None, rows=self._rows(names), fold=None)
                for legend, names in self._plan.more[key]
            )
            hidden = [row.field for block in more for row in block.rows]
            if blocks or more:
                found.append(
                    Section(
                        key=key,
                        title=_TITLES[key],
                        why=_WHYS[key],
                        blocks=tuple(blocks),
                        more=more,
                        more_names=", ".join(
                            str(block.legend or block.rows[0].field.label).lower()
                            for block in more
                        ),
                        more_open=any(
                            f.errors or f.name in self._plan.misfits for f in hidden
                        ),
                    )
                )
        return tuple(found)

    def todo(self) -> Todo:
        """Return what is required, what is recommended, and how much is missing.

        The count is of the required things the form does not hold.
        """
        found: dict[Tier, list[Step]] = {Tier.REQUIRED: [], Tier.RECOMMENDED: []}
        for tier, label, section, names, held in self._plan.wanted:
            done = held or any(self[name].value() for name in names)
            found[tier].append(Step(label=label, section=section, done=done))
        required = tuple(found[Tier.REQUIRED])
        return Todo(
            required=required,
            recommended=tuple(found[Tier.RECOMMENDED]),
            missing=sum(not step.done for step in required),
        )

    def place_errors(self, errors: Mapping[str, list[Message | str]]) -> None:
        """Put each message of the content rules on the input it is about."""
        for key, messages in errors.items():
            name: str | None = key
            if key.startswith(METADATA_NAMES):
                name = _META + key.removeprefix(METADATA_NAMES)
            elif key == "syndication":
                name = "syn_url"
            for message in messages:
                text = (
                    message.translated(gettext)
                    if isinstance(message, Message)
                    else message
                )
                shown = name in self.fields and name != "status"
                self.add_error(name if shown else None, text)

    def _parts(self) -> list[PartData]:
        data = self.cleaned_data
        kept: list[tuple[int, PartData]] = []
        parts = self._stored_parts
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
        links = self._stored_links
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
        links = self._stored_syndication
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
            # A post without a pressed button keeps the status the form opened on.
            "status": EntryStatus(data["status"] or self["status"].initial),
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
