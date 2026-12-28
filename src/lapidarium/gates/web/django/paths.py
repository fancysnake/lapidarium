from __future__ import annotations

from typing import TYPE_CHECKING

from django.urls import reverse

if TYPE_CHECKING:
    from lapidarium.pacts.content import EntryDTO, EntryRefDTO


def entry_path(entry: EntryDTO | EntryRefDTO) -> str:
    """Path of an entry's page, or of its place on the list for list-only types."""
    if entry.has_detail_page:
        return reverse("detail", kwargs={"route": entry.route, "slug": entry.slug})
    return reverse("listing", kwargs={"route": entry.route}) + f"#{entry.slug}"
