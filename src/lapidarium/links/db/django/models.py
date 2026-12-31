"""ORM models, internal to the adapter."""

from __future__ import annotations

from functools import partial
from typing import ClassVar

from django.core.exceptions import ValidationError
from django.core.files.images import get_image_dimensions
from django.core.validators import RegexValidator
from django.db import models
from django.db.models import F, Q
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from lapidarium.pacts.content import (
    ALT_LENGTH,
    DEFAULT_PARTS,
    FIELD_DEFAULTS,
    LONG_LENGTH,
    PATH_LENGTH,
    SHORT_LENGTH,
    SUMMARY_MAX_LENGTH,
    TYPE_DEFAULTS,
    DoorPick,
    EntryStatus,
    FieldKind,
    Outcome,
    PartKind,
    TypeRole,
    UrlKind,
    enum_choices,
)
from lapidarium.pacts.site import BUTTON_SIZE

HEX_COLOUR = RegexValidator(r"^#[0-9a-fA-F]{6}$", _("Use #rrggbb."))


class MediaAsset(models.Model):
    file = models.FileField(
        _("file"), upload_to="assets/%Y/%m/", max_length=PATH_LENGTH, unique=True
    )
    alt = models.CharField(
        _("alt text"),
        max_length=ALT_LENGTH,
        blank=True,
        help_text=_("Required for images; for memes, transcribe the text."),
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        # `-pk` orders files stored in the same instant, as an import does.
        ordering: ClassVar = ["-created_at", "-pk"]
        verbose_name = _("media asset")
        verbose_name_plural = _("media assets")

    def __str__(self) -> str:
        return self.file.name or ""


class MediaFolder(models.Model):
    """A folder the owner made or emptied; a folder that holds a file needs no row."""

    path = models.CharField(max_length=PATH_LENGTH, unique=True)

    def __str__(self) -> str:
        return str(self.path)


def web_button(pk: int) -> None:
    """Validate that the asset is an image of exactly `BUTTON_SIZE`."""
    asset = MediaAsset.objects.get(pk=pk)
    try:
        file = asset.file.open("rb")
    except OSError:
        size = None
    else:
        with file:
            try:
                size = get_image_dimensions(file)
            except ValueError:
                size = None
    if size != BUTTON_SIZE:
        width, height = BUTTON_SIZE
        msg = _("A button is an %(width)dx%(height)d image.")
        raise ValidationError(msg, params={"width": width, "height": height})


class EntryType(models.Model):
    key = models.SlugField(_("key"), max_length=SHORT_LENGTH, unique=True)
    label = models.CharField(_("label"), max_length=SHORT_LENGTH)
    label_plural = models.CharField(_("plural label"), max_length=SHORT_LENGTH)
    route = models.SlugField(
        _("route"),
        max_length=SHORT_LENGTH,
        unique=True,
        help_text=_("URL segment of the list, in the site language."),
    )
    colour = models.CharField(
        _("colour"),
        max_length=7,
        validators=[HEX_COLOUR],
        default=TYPE_DEFAULTS["colour"],
    )
    tint = models.CharField(
        _("tint"),
        max_length=7,
        validators=[HEX_COLOUR],
        blank=True,
        default=TYPE_DEFAULTS["tint"],
        help_text=_("Light background; derived from the colour when blank."),
    )
    icon = models.CharField(
        _("icon"), max_length=SHORT_LENGTH, blank=True, default=TYPE_DEFAULTS["icon"]
    )
    order = models.PositiveIntegerField(_("order"), default=TYPE_DEFAULTS["order"])
    in_menu = models.BooleanField(_("in menu"), default=TYPE_DEFAULTS["in_menu"])
    role = models.CharField(
        _("role"),
        max_length=32,
        choices=enum_choices(TypeRole),
        default=TYPE_DEFAULTS["role"],
    )
    allowed_parts = models.JSONField(
        _("allowed parts"), default=partial(list, DEFAULT_PARTS), blank=True
    )
    required_parts = models.JSONField(_("required parts"), default=list, blank=True)
    door_enabled = models.BooleanField(
        _("door on the home page"), default=TYPE_DEFAULTS["door_enabled"]
    )
    door_label = models.CharField(
        _("door label"),
        max_length=SHORT_LENGTH,
        blank=True,
        default=TYPE_DEFAULTS["door_label"],
    )
    door_pick = models.CharField(
        _("door pick"),
        max_length=32,
        choices=enum_choices(DoorPick),
        default=TYPE_DEFAULTS["door_pick"],
    )
    door_min_entries = models.PositiveIntegerField(
        _("door minimum entries"), default=TYPE_DEFAULTS["door_min_entries"]
    )
    list_filters = models.JSONField(_("list filters"), default=list, blank=True)
    has_detail_page = models.BooleanField(
        _("has detail pages"), default=TYPE_DEFAULTS["has_detail_page"]
    )

    class Meta:
        ordering: ClassVar = ["order", "label"]
        verbose_name = _("content type")
        verbose_name_plural = _("content types")

    def __str__(self) -> str:
        return str(self.label)


class FieldDefinition(models.Model):
    entry_type = models.ForeignKey(
        EntryType, on_delete=models.CASCADE, related_name="fields"
    )
    key = models.SlugField(_("key"), max_length=SHORT_LENGTH)
    label = models.CharField(_("label"), max_length=SHORT_LENGTH)
    kind = models.CharField(
        _("kind"),
        max_length=32,
        choices=enum_choices(FieldKind),
        default=FieldKind.TEXT.value,
    )
    required = models.BooleanField(_("required"), default=FIELD_DEFAULTS["required"])
    choices = models.JSONField(
        _("choices"), default=list, blank=True, help_text=_("For choice fields.")
    )
    url_kind = models.CharField(
        _("URL validator"),
        max_length=32,
        choices=enum_choices(UrlKind),
        default=FIELD_DEFAULTS["url_kind"],
        help_text=_("For URL fields."),
    )
    target_type = models.ForeignKey(
        EntryType,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="+",
        verbose_name=_("target type"),
        help_text=_("For relation fields."),
    )
    show_on_card = models.BooleanField(
        _("show on card"), default=FIELD_DEFAULTS["show_on_card"]
    )
    show_in_metadata_panel = models.BooleanField(
        _("show in metadata panel"), default=FIELD_DEFAULTS["show_in_metadata_panel"]
    )
    order = models.PositiveIntegerField(_("order"), default=TYPE_DEFAULTS["order"])

    class Meta:
        ordering: ClassVar = ["order", "pk"]
        verbose_name = _("field")
        verbose_name_plural = _("fields")
        constraints: ClassVar = [
            models.UniqueConstraint(
                fields=["entry_type", "key"], name="field_key_unique_per_type"
            )
        ]

    def __str__(self) -> str:
        return str(self.label)


class Tag(models.Model):
    name = models.CharField(_("name"), max_length=SHORT_LENGTH, unique=True)

    class Meta:
        ordering: ClassVar = ["name"]
        verbose_name = _("tag")
        verbose_name_plural = _("tags")
        constraints: ClassVar = [
            models.CheckConstraint(
                condition=~Q(name__contains=","),
                name="tag_name_without_comma",
                violation_error_message=_("A tag name cannot contain a comma."),
            )
        ]

    def __str__(self) -> str:
        return str(self.name)


class Entry(models.Model):
    type = models.ForeignKey(
        EntryType,
        on_delete=models.PROTECT,
        related_name="entries",
        verbose_name=_("type"),
    )
    slug = models.SlugField(_("slug"), max_length=LONG_LENGTH)
    title = models.CharField(_("title"), max_length=LONG_LENGTH)
    summary = models.CharField(
        _("summary"),
        max_length=SUMMARY_MAX_LENGTH,
        help_text=_("One sentence for cards and link previews."),
    )
    date = models.DateField(_("date"), null=True, blank=True)
    start_at = models.DateTimeField(_("starts"), null=True, blank=True)
    end_at = models.DateTimeField(_("ends"), null=True, blank=True)
    location = models.CharField(_("location"), max_length=LONG_LENGTH, blank=True)
    is_online = models.BooleanField(_("online"), default=False)
    external_url = models.URLField(
        _("external page"),
        blank=True,
        help_text=_("Canonical page elsewhere, e.g. itch.io or GitHub."),
    )
    status = models.CharField(
        _("status"),
        max_length=16,
        choices=enum_choices(EntryStatus),
        default=EntryStatus.DRAFT.value,
    )
    outcome = models.CharField(
        _("outcome"), max_length=16, choices=enum_choices(Outcome), blank=True
    )
    featured = models.BooleanField(_("featured"), default=False)
    hide_from_whats_new = models.BooleanField(_("hide from what's new"), default=False)
    license = models.CharField(_("license"), max_length=SHORT_LENGTH, blank=True)
    cover = models.ForeignKey(
        MediaAsset,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
        verbose_name=_("cover"),
    )
    tags = models.ManyToManyField(
        Tag, blank=True, related_name="entries", verbose_name=_("tags")
    )
    metadata = models.JSONField(_("metadata"), default=dict, blank=True)
    search_text = models.TextField(editable=False, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering: ClassVar = ["-date", "-start_at", "-created_at"]
        verbose_name = _("entry")
        verbose_name_plural = _("entries")
        constraints: ClassVar = [
            models.UniqueConstraint(
                fields=["type", "slug"], name="entry_slug_unique_per_type"
            ),
            models.CheckConstraint(
                condition=Q(end_at__isnull=True)
                | Q(start_at__isnull=True)
                | Q(end_at__gte=F("start_at")),
                name="entry_ends_after_start",
                violation_error_message=_("Ends before it starts."),
            ),
        ]

    def __str__(self) -> str:
        return str(self.title)

    def refresh_search_text(self) -> None:
        """Denormalise everything worth finding into one column."""
        texts = [
            self.title,
            self.summary,
            *(str(value) for value in self.metadata.values()),
            *self.tags.values_list("name", flat=True),
            *self.parts.exclude(text="").values_list("text", flat=True),
            *self.parts.exclude(caption="").values_list("caption", flat=True),
        ]
        self.search_text = "\n".join(texts)
        Entry.objects.filter(pk=self.pk).update(search_text=self.search_text)


class Part(models.Model):
    entry = models.ForeignKey(Entry, on_delete=models.CASCADE, related_name="parts")
    order = models.PositiveIntegerField(_("order"), default=TYPE_DEFAULTS["order"])
    kind = models.CharField(
        _("kind"),
        max_length=16,
        choices=enum_choices(PartKind),
        default=PartKind.TEXT.value,
    )
    text = models.TextField(_("text"), blank=True, help_text=_("Markdown."))
    url = models.URLField(_("URL"), blank=True)
    asset = models.ForeignKey(
        MediaAsset,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="parts",
        verbose_name=_("file"),
    )
    caption = models.CharField(_("caption"), max_length=LONG_LENGTH, blank=True)
    options = models.JSONField(_("options"), default=dict, blank=True)

    class Meta:
        ordering: ClassVar = ["order", "pk"]
        verbose_name = _("part")
        verbose_name_plural = _("parts")

    def __str__(self) -> str:
        return f"{self.kind} #{self.order}"


class Relation(models.Model):
    from_entry = models.ForeignKey(
        Entry, on_delete=models.CASCADE, related_name="relations"
    )
    to_entry = models.ForeignKey(
        Entry,
        on_delete=models.CASCADE,
        related_name="backlinks",
        verbose_name=_("entry"),
    )
    role = models.SlugField(_("role"), max_length=SHORT_LENGTH)
    order = models.PositiveIntegerField(_("order"), default=TYPE_DEFAULTS["order"])

    class Meta:
        ordering: ClassVar = ["order", "pk"]
        verbose_name = _("relation")
        verbose_name_plural = _("relations")
        constraints: ClassVar = [
            models.UniqueConstraint(
                fields=["from_entry", "to_entry", "role"], name="relation_unique"
            ),
            models.CheckConstraint(
                condition=~Q(from_entry=F("to_entry")),
                name="relation_not_to_self",
                violation_error_message=_("An entry cannot link to itself."),
            ),
        ]

    def __str__(self) -> str:
        return f"{self.from_entry} → {self.role} → {self.to_entry}"


class SyndicationLink(models.Model):
    entry = models.ForeignKey(
        Entry, on_delete=models.CASCADE, related_name="syndication"
    )
    platform = models.CharField(_("platform"), max_length=SHORT_LENGTH)
    url = models.URLField(_("URL"))

    class Meta:
        ordering: ClassVar = ["pk"]
        verbose_name = _("syndication link")
        verbose_name_plural = _("syndication links")

    def __str__(self) -> str:
        return str(self.url)


class Profile(models.Model):
    """Singleton: the person the site is about."""

    name = models.CharField(_("name"), max_length=SHORT_LENGTH)
    handle = models.CharField(_("handle"), max_length=SHORT_LENGTH, blank=True)
    tagline = models.CharField(_("tagline"), max_length=LONG_LENGTH, blank=True)
    photo = models.ForeignKey(
        MediaAsset,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
        verbose_name=_("photo"),
    )
    bio = models.TextField(_("bio"), blank=True, help_text=_("Markdown."))
    email = models.EmailField(_("e-mail"), blank=True)
    button = models.ForeignKey(
        MediaAsset,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
        validators=[web_button],
        verbose_name=_("button"),
        help_text=_("The site's own 88x31 button, for friends to link back with."),
    )
    friends_title = models.CharField(
        _("friends title"),
        max_length=SHORT_LENGTH,
        blank=True,
        help_text=_("Heading of the friends section; “Friends” when blank."),
    )
    friends_intro = models.TextField(
        _("friends intro"), blank=True, help_text=_("Markdown.")
    )

    class Meta:
        verbose_name = _("profile")
        verbose_name_plural = _("profile")

    def __str__(self) -> str:
        return str(self.name)


class Maintenance(models.Model):
    """Singleton: hides the whole site from visitors who are not signed in."""

    starts_at = models.DateTimeField(_("starts"), default=timezone.now)
    ends_at = models.DateTimeField(
        _("ends"),
        null=True,
        blank=True,
        help_text=_("The site goes live by itself then; stays hidden when blank."),
    )
    title = models.CharField(
        _("title"),
        max_length=SHORT_LENGTH,
        blank=True,
        help_text=_(
            "The heading above the reason; when blank, there is none"
            " and the tab reads “Under maintenance”."
        ),
    )
    reasons = models.TextField(
        _("reasons"),
        blank=True,
        help_text=_("One per line; each visit shows one, picked at random."),
    )

    class Meta:
        verbose_name = _("maintenance")
        verbose_name_plural = _("maintenance")

    def __str__(self) -> str:
        now = timezone.now()
        on = self.starts_at <= now and (self.ends_at is None or now < self.ends_at)
        return str(_("On") if on else _("Off"))


class Link(models.Model):
    platform = models.CharField(_("platform"), max_length=SHORT_LENGTH)
    url = models.URLField(_("URL"))
    label = models.CharField(_("label"), max_length=SHORT_LENGTH)
    order = models.PositiveIntegerField(_("order"), default=TYPE_DEFAULTS["order"])

    class Meta:
        ordering: ClassVar = ["order", "pk"]
        verbose_name = _("link")
        verbose_name_plural = _("links")

    def __str__(self) -> str:
        return str(self.label)


class Friend(models.Model):
    """A site the owner recommends, unlike a `Link`, which is the owner's own."""

    name = models.CharField(_("name"), max_length=SHORT_LENGTH)
    url = models.URLField(_("URL"))
    button = models.ForeignKey(
        MediaAsset,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
        validators=[web_button],
        verbose_name=_("button"),
        help_text=_("An 88x31 image; without one, the name shows as a text button."),
    )
    order = models.PositiveIntegerField(_("order"), default=TYPE_DEFAULTS["order"])

    class Meta:
        ordering: ClassVar = ["order", "pk"]
        verbose_name = _("friend")
        verbose_name_plural = _("friends")

    def __str__(self) -> str:
        return str(self.name)


class Showcase(models.Model):
    title = models.CharField(_("title"), max_length=SHORT_LENGTH)
    intro = models.TextField(_("intro"), blank=True, help_text=_("Markdown."))
    hidden = models.BooleanField(
        _("hidden"), default=False, help_text=_("Kept, but not on the home page.")
    )
    order = models.PositiveIntegerField(_("order"), default=TYPE_DEFAULTS["order"])

    class Meta:
        ordering: ClassVar = ["order", "pk"]
        verbose_name = _("showcase")
        verbose_name_plural = _("showcases")

    def __str__(self) -> str:
        return str(self.title)


class ShowcaseItem(models.Model):
    showcase = models.ForeignKey(
        Showcase, on_delete=models.CASCADE, related_name="items"
    )
    entry = models.ForeignKey(
        Entry, on_delete=models.CASCADE, related_name="+", verbose_name=_("entry")
    )
    order = models.PositiveIntegerField(_("order"), default=TYPE_DEFAULTS["order"])

    class Meta:
        ordering: ClassVar = ["order", "pk"]
        verbose_name = _("showcase entry")
        verbose_name_plural = _("showcase entries")
        constraints: ClassVar = [
            models.UniqueConstraint(
                fields=["showcase", "entry"],
                name="showcase_item_unique",
                violation_error_message=_("This entry is in the showcase already."),
            )
        ]

    def __str__(self) -> str:
        return str(self.entry)


class ExternalItem(models.Model):
    source = models.CharField(_("source"), max_length=SHORT_LENGTH)
    external_id = models.CharField(_("external id"), max_length=LONG_LENGTH)
    title = models.CharField(_("title"), max_length=LONG_LENGTH)
    url = models.URLField(_("URL"))
    published_at = models.DateTimeField(_("published"))
    thumbnail_url = models.URLField(_("thumbnail"), blank=True)
    entry = models.ForeignKey(
        Entry,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="external_items",
        verbose_name=_("entry"),
    )

    class Meta:
        ordering: ClassVar = ["-published_at"]
        verbose_name = _("external item")
        verbose_name_plural = _("external items")
        constraints: ClassVar = [
            models.UniqueConstraint(
                fields=["source", "external_id"], name="external_item_unique"
            )
        ]

    def __str__(self) -> str:
        return str(self.title)
