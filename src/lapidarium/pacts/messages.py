"""Error messages that keep their template and values until a gate translates them."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping


@dataclass(frozen=True, init=False)
class Message:
    """English text with a %-template and its values, for a gate to translate.

    The template is marked for the catalogue where the message is made. A value
    that is a `Message` is translated too. `str()` renders the English text.
    """

    template: str
    values: Mapping[str, Message | str | float]

    def __init__(self, template: str, **values: Message | str | float) -> None:
        object.__setattr__(self, "template", template)
        object.__setattr__(self, "values", values)

    def translated(self, gettext: Callable[[str], str]) -> str:
        values = {
            name: value.translated(gettext) if isinstance(value, Message) else value
            for name, value in self.values.items()
        }
        return gettext(self.template) % values

    def __str__(self) -> str:
        return self.translated(str)
