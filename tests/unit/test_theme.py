from unittest.mock import MagicMock

import pytest

from lapidarium.mills.theme import ThemeService
from lapidarium.pacts.theme import REQUIRED_TOKENS, ProblemLevel, ThemeDTO, ThemeProblem
from lapidarium.specs import CONTRAST_FLOOR

COMPLETE = dict.fromkeys(REQUIRED_TOKENS, "1rem") | {
    "--color-bg": "#ffffff",
    "--color-surface": "#ffffff",
    "--color-text": "#151515",
    "--color-brand": "#151515",
    "--color-brand-contrast": "#ffffff",
    "--color-type-default": "#151515",
    "--color-type-default-tint": "#f1f1ee",
}


def _theme(key="base", **overrides):
    return ThemeDTO(
        **{
            "key": key,
            "name": key.title(),
            "version": "1.0.0",
            "engine": "0.1",
            "fonts": (),
            "tokens_href": f"themes/{key}/tokens.css",
            "stylesheet_href": None,
            "tokens": {},
            "dark_tokens": {},
            "templates": (),
            **overrides,
        }
    )


def _service(*, base=None, active=None, engine="0.1.0", templates=frozenset()):
    store = MagicMock()
    base = base or _theme(tokens=COMPLETE)
    store.layers.return_value = (base, active) if active else (base,)
    store.engine_templates.return_value = templates
    return ThemeService(store=store, engine_version=engine)


def _codes(problems):
    return [p.code for p in problems]


def test_a_complete_theme_has_no_problems():
    assert _service().check() == []


def test_active_tokens_override_the_base():
    active = _theme("green", tokens={"--color-bg": "#fafafa"})

    service = _service(active=active)

    assert service.colours().background == "#fafafa"
    assert service.active().key == "green"


def test_a_theme_without_dark_tokens_has_no_dark_colours():
    assert _service().dark_colours() is None


def test_the_dark_background_is_the_dark_scheme_one():
    base = _theme(tokens=COMPLETE, dark_tokens={"--color-bg": "#121212"})

    assert _service(base=base).dark_colours().background == "#121212"


def test_the_surface_is_the_active_one_in_each_scheme():
    base = _theme(
        tokens=COMPLETE | {"--color-surface": "#f4f4f4"},
        dark_tokens={"--color-bg": "#121212", "--color-surface": "#1c1c1c"},
    )

    service = _service(base=base)

    assert service.colours().surface == "#f4f4f4"
    assert service.dark_colours().surface == "#1c1c1c"


def test_a_type_fallback_colour_must_read_on_the_surface():
    base = _theme(tokens=COMPLETE | {"--color-surface": "#404040"})

    problems = _service(base=base).check()

    assert [(p.code, p.message) for p in problems] == [
        (
            ThemeProblem.LOW_CONTRAST,
            (
                "--color-type-default on --color-surface (light) has contrast"
                " 1.76:1, needs 4.5:1."
            ),
        )
    ]


def test_a_dark_surface_even_white_cannot_read_on_is_a_problem():
    dark = {
        "--color-bg": "#121212",
        "--color-surface": "#808080",
        "--color-text": "#eeeeee",
        "--color-brand": "#eeeeee",
        "--color-brand-contrast": "#151515",
        "--color-type-default": "#ffffff",
        "--color-type-default-tint": "#2a2a2a",
    }
    base = _theme(tokens=COMPLETE, dark_tokens=dark)

    problems = _service(base=base).check()

    assert [p.message for p in problems] == [
        (
            "--color-type-default on --color-surface (dark) has contrast"
            " 3.95:1, needs 4.5:1."
        ),
        (
            "No type colour reads on --color-surface (dark): white has"
            " contrast 3.95:1 with it, needs 4.5:1."
        ),
    ]


def test_a_dark_surface_is_checked_when_the_page_backgrounds_match():
    dark = {"--color-bg": "#ffffff", "--color-surface": "#808080"}
    base = _theme(tokens=COMPLETE, dark_tokens=dark)

    problems = _service(base=base).check()

    assert [(p.code, p.message) for p in problems] == [
        (
            ThemeProblem.LOW_CONTRAST,
            (
                "No type colour reads on --color-surface (dark): white has"
                " contrast 3.95:1 with it, needs 4.5:1."
            ),
        )
    ]


def test_a_dark_surface_is_checked_when_the_background_check_is_skipped():
    light = COMPLETE | {"--color-bg": "#767676"}
    dark = {"--color-bg": "#808080", "--color-surface": "#808080"}
    base = _theme(tokens=light, dark_tokens=dark)

    messages = [p.message for p in _service(base=base).check()]

    assert (
        "No type colour reads on --color-surface (dark): white has"
        " contrast 3.95:1 with it, needs 4.5:1."
    ) in messages


def test_a_dark_surface_lighter_than_the_light_one_is_not_a_problem():
    light = COMPLETE | {"--color-surface": "#404040", "--color-text": "#ffffff"}
    light |= {"--color-type-default": "#ffffff", "--color-bg": "#404040"}
    dark = {"--color-bg": "#404040", "--color-surface": "#808080"}
    base = _theme(tokens=light, dark_tokens=dark)

    problems = _service(base=base).check()

    assert [p.message for p in problems] == [
        "--color-brand on --color-bg (light) has contrast 1.76:1, needs 4.5:1.",
        (
            "--color-type-default on --color-type-default-tint (light) has contrast"
            " 1.13:1, needs 4.5:1."
        ),
        "--color-brand on --color-bg (dark) has contrast 1.76:1, needs 4.5:1.",
        (
            "--color-type-default on --color-type-default-tint (dark) has contrast"
            " 1.13:1, needs 4.5:1."
        ),
        (
            "--color-type-default on --color-surface (dark) has contrast"
            " 3.95:1, needs 4.5:1."
        ),
    ]


def test_each_layer_sets_its_dark_tokens_over_its_own_light_ones():
    # Over the base's dark #000000, --color-text would fail the contrast check.
    base = _theme(tokens=COMPLETE, dark_tokens={"--color-bg": "#000000"})
    active = _theme("x", tokens={"--color-bg": "#fafafa"})

    assert _service(base=base, active=active).check() == []


def test_a_dark_background_even_white_cannot_read_on_is_a_problem():
    # White on #808080 is 3.95:1, and less on its tint; the text tokens pass.
    dark = {"--color-bg": "#808080", "--color-surface": "#808080"}
    base = _theme(tokens=COMPLETE, dark_tokens=dark)

    problems = _service(base=base).check()

    assert [(p.code, p.message) for p in problems] == [
        (
            ThemeProblem.LOW_CONTRAST,
            (
                "No type colour reads on --color-bg (dark): white has contrast"
                " 3.23:1 with it or its tint, needs 4.5:1."
            ),
        )
    ]


def test_a_problem_takes_its_level_from_its_code():
    assert ThemeProblem.LOW_CONTRAST.level == ProblemLevel.ERROR
    assert ThemeProblem.STALE_OVERRIDE.level == ProblemLevel.WARNING


def test_the_page_loads_fonts_then_tokens_then_engine_css_then_theme_css():
    base = _theme(tokens=COMPLETE, fonts=("https://base",))
    active = _theme(
        "x",
        name="X",
        version="2.0",
        fonts=("https://x",),
        stylesheet_href="themes/x/theme.css",
    )

    theme = _service(base=base, active=active).active()

    assert (theme.key, theme.name, theme.version) == ("x", "X", "2.0")
    assert [(s.href, s.external) for s in theme.stylesheets] == [
        ("https://base", True),
        ("https://x", True),
        ("themes/base/tokens.css", False),
        ("themes/x/tokens.css", False),
        ("lapidarium/css/base.css", False),
        ("themes/x/theme.css", False),
    ]


def test_the_base_alone_loads_once():
    theme = _service().active()

    assert [s.href for s in theme.stylesheets] == [
        "themes/base/tokens.css",
        "lapidarium/css/base.css",
    ]


def test_missing_tokens_are_errors():
    base = _theme(tokens={k: v for k, v in COMPLETE.items() if k != "--gutter"})

    problems = _service(base=base).check()

    assert _codes(problems) == [ThemeProblem.MISSING_REQUIRED]
    assert "--gutter" in problems[0].message


def test_a_missing_colour_is_reported_once_not_contrast_checked():
    base = _theme(tokens={k: v for k, v in COMPLETE.items() if k != "--color-brand"})

    problems = _service(base=base).check()

    assert _codes(problems) == [ThemeProblem.MISSING_REQUIRED]
    assert "--color-brand" in problems[0].message


@pytest.mark.parametrize("token", ("--color-bg", "--color-surface"))
def test_a_theme_without_a_colour_the_checks_need_fails_to_load(token):
    base = _theme(tokens={k: v for k, v in COMPLETE.items() if k != token})

    with pytest.raises(ValueError, match=token):
        _service(base=base)


def test_low_contrast_is_an_error():
    active = _theme("pale", tokens={"--color-brand": "#dddddd"})

    problems = _service(active=active).check()

    assert [p.message.split(" has")[0] for p in problems] == [
        "--color-brand on --color-bg (light)",
        "--color-brand-contrast on --color-brand (light)",
    ]


def test_dark_tokens_are_checked_too():
    dark = {
        "--color-bg": "#111111",
        "--color-surface": "#111111",
        "--color-text": "#222222",
    }
    service = _service(active=_theme("night", dark_tokens=dark))

    problems = service.check()

    assert [p.message.split(" has")[0] for p in problems] == [
        "--color-text on --color-bg (dark)",
        "--color-brand on --color-bg (dark)",
        "--color-type-default on --color-bg (dark)",
    ]


@pytest.mark.parametrize(
    ("declared", "engine", "codes"),
    (
        (None, "0.1.0", [ThemeProblem.NO_ENGINE]),
        ("0.2", "0.1.0", [ThemeProblem.OTHER_ENGINE]),
        ("1.0", "1.4.2", []),
        ("1", "2.0.0", [ThemeProblem.OTHER_ENGINE]),
    ),
)
def test_engine_versions(*, declared, engine, codes):
    active = _theme("x", engine=declared)

    assert _codes(_service(active=active, engine=engine).check()) == codes


def test_overrides_of_templates_the_engine_lacks_are_warnings():
    active = _theme("x", templates=("lapidarium/base.html", "lapidarium/gone.html"))

    problems = _service(
        active=active, templates=frozenset({"lapidarium/base.html"})
    ).check()

    assert _codes(problems) == [ThemeProblem.STALE_OVERRIDE]
    assert "lapidarium/gone.html" in problems[0].message


def test_a_missing_colour_leaves_the_other_pairs_checked():
    tokens = {k: v for k, v in COMPLETE.items() if k != "--color-text"}
    base = _theme(tokens=tokens | {"--color-brand": "#dddddd"})

    assert ThemeProblem.LOW_CONTRAST in _codes(_service(base=base).check())


def test_a_pair_checked_twice_leaves_the_later_pairs_checked():
    tokens = COMPLETE | {
        "--color-type-default-tint": "#ffffff",
        "--color-surface": "#555555",
    }

    problems = _service(base=_theme(tokens=tokens)).check()

    assert [p.message.split(" has")[0] for p in problems] == [
        "--color-type-default on --color-surface (light)"
    ]


def test_a_pair_exactly_at_the_contrast_floor_passes(monkeypatch):
    monkeypatch.setattr(
        "lapidarium.mills.theme.contrast_ratio", lambda *_: CONTRAST_FLOOR
    )

    assert _service().check() == []


def test_white_exactly_at_the_contrast_floor_reads_on_a_dark_background(monkeypatch):
    monkeypatch.setattr(
        "lapidarium.mills.theme.lowest_contrast", lambda *_: CONTRAST_FLOOR
    )
    dark = {
        "--color-bg": "#121212",
        "--color-surface": "#121212",
        "--color-text": "#eeeeee",
        "--color-brand": "#eeeeee",
        "--color-brand-contrast": "#151515",
        "--color-type-default": "#ffffff",
        "--color-type-default-tint": "#2a2a2a",
    }

    assert _service(base=_theme(tokens=COMPLETE, dark_tokens=dark)).check() == []


def test_a_dark_surface_is_checked_when_the_dark_background_is_the_light_one():
    light = COMPLETE | {"--color-bg": "#808080"}
    dark = {"--color-bg": "#808080", "--color-surface": "#808080"}
    base = _theme(tokens=light, dark_tokens=dark)

    messages = [p.message for p in _service(base=base).check()]

    assert (
        "No type colour reads on --color-surface (dark): white has"
        " contrast 3.95:1 with it, needs 4.5:1."
    ) in messages
