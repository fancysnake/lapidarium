"""Colour maths on `#rrggbb` strings: WCAG contrast, mixing, tints."""

from __future__ import annotations

import math
from typing import TYPE_CHECKING

from lapidarium.specs import TINT_MIX

if TYPE_CHECKING:
    from collections.abc import Iterable

WHITE = "#ffffff"
# The last 8-bit channel whose sRGB value, over 255, is at most 0.04045.
_LINEAR_LAST_CHANNEL = 10


def _rgb(colour: str) -> tuple[int, int, int]:
    value = colour.removeprefix("#")
    red, green, blue = (int(value[i : i + 2], 16) for i in range(0, 6, 2))
    return red, green, blue


def _luminance(colour: str) -> float:
    def linear(channel: int) -> float:
        srgb = channel / 255
        if channel <= _LINEAR_LAST_CHANNEL:
            return srgb / 12.92
        return math.pow((srgb + 0.055) / 1.055, 2.4)

    red, green, blue = (linear(c) for c in _rgb(colour))
    return 0.2126 * red + 0.7152 * green + 0.0722 * blue


def contrast_ratio(first: str, second: str) -> float:
    """WCAG contrast ratio of two `#rrggbb` colours."""
    lighter, darker = sorted((_luminance(first), _luminance(second)), reverse=True)
    return (lighter + 0.05) / (darker + 0.05)


def mix(colour: str, background: str, *, share: float) -> str:
    """`share` of `colour` laid over `background`, as `#rrggbb`."""
    channels = zip(_rgb(colour), _rgb(background), strict=True)
    mixed = (round(c * share + b * (1 - share)) for c, b in channels)
    return "#" + "".join(f"{c:02x}" for c in mixed)


def tint_over(colour: str, background: str) -> str:
    """Return the tint a page mixes from `colour` over `background`."""
    return mix(colour, background, share=TINT_MIX)


def lowest_contrast(colour: str, backgrounds: Iterable[str]) -> float:
    """Return the weakest of `colour`'s contrasts with `backgrounds`."""
    return min(contrast_ratio(colour, background) for background in backgrounds)
