import datetime as dt

import pytest

from lapidarium.links.content_files.markdown import ContentFilesStore
from lapidarium.pacts.content import BundleValidationError, NotFoundError
from tests.factories import profile_data, showcase_data

ENTRY = """---
title: Moose
summary: One sentence.
date: 2026-03-14
status: published
tags: [sci-fi]
metadata:
  system: Mothership
parts:
  - kind: text
  - kind: image
    asset: assets/moose.svg
  - kind: text
relations:
  - role: part_of
    to: project/saga
---
First section.

<!-- part -->

Second section.
"""


@pytest.fixture(name="bundle_dir")
def bundle_dir_fixture(tmp_path):
    (tmp_path / "lapidarium.yaml").write_text("format: 1\n", encoding="utf-8")
    (tmp_path / "types").mkdir()
    (tmp_path / "types" / "session.yaml").write_text(
        "key: session\nlabel: Session\nlabel_plural: Sessions\nroute: sessions\n"
        "allowed_parts: [text, image]\n"
        "fields:\n  - {key: system, label: System, kind: text}\n",
        encoding="utf-8",
    )
    (tmp_path / "content" / "session").mkdir(parents=True)
    (tmp_path / "content" / "session" / "moose.md").write_text(ENTRY, encoding="utf-8")
    (tmp_path / "assets").mkdir()
    (tmp_path / "assets" / "moose.svg").write_bytes(b"<svg/>")
    (tmp_path / "assets.yaml").write_text(
        "- {path: assets/moose.svg, alt: A moose}\n", encoding="utf-8"
    )
    return tmp_path


def test_demos_are_listed_and_unknown_ones_refused():
    store = ContentFilesStore()

    assert store.demo_names() == ("dev", "ttrpg")
    with pytest.raises(NotFoundError):
        store.read_demo("photography")


def test_read_fills_defaults_and_splits_the_body_into_text_parts(bundle_dir):
    bundle = ContentFilesStore().read(bundle_dir)

    assert bundle["profile"] is None
    assert not bundle["links"]
    assert bundle["assets"] == [
        {"path": "assets/moose.svg", "alt": "A moose", "content": b"<svg/>"}
    ]
    assert len(bundle["types"]) == 1
    entry_type = bundle["types"][0]
    assert entry_type["role"] == "thing"
    assert not entry_type["tint"]
    assert entry_type["fields"][0]["url_kind"] == "any"
    assert len(bundle["entries"]) == 1
    entry = bundle["entries"][0]
    assert entry["type"] == "session"
    assert entry["slug"] == "moose"
    assert entry["date"] == dt.date(2026, 3, 14)
    assert entry["featured"] is False
    assert [(p["kind"], p["text"], p["asset"]) for p in entry["parts"]] == [
        ("text", "First section.", ""),
        ("image", "", "assets/moose.svg"),
        ("text", "Second section.", ""),
    ]
    assert entry["relations"] == [
        {"role": "part_of", "target_type": "project", "target_slug": "saga"}
    ]


def test_write_produces_what_read_parses(bundle_dir, tmp_path_factory):
    store = ContentFilesStore()
    bundle = store.read(bundle_dir)
    target = tmp_path_factory.mktemp("export")
    (target / "content" / "session").mkdir(parents=True)
    (target / "content" / "session" / "deleted.md").write_text("stale")
    (target / ".git").mkdir()

    store.write(target, bundle)

    assert store.read(target) == bundle
    assert not (target / "content" / "session" / "deleted.md").exists()
    assert (target / ".git").exists()
    assert not (target / "profile.yaml").exists()
    written = (target / "content" / "session" / "moose.md").read_text(encoding="utf-8")
    assert written == (
        "---\n"
        "title: Moose\n"
        "summary: One sentence.\n"
        "date: 2026-03-14\n"
        "status: published\n"
        "tags:\n"
        "- sci-fi\n"
        "metadata:\n"
        "  system: Mothership\n"
        "parts:\n"
        "- kind: text\n"
        "- kind: image\n"
        "  asset: assets/moose.svg\n"
        "- kind: text\n"
        "relations:\n"
        "- role: part_of\n"
        "  to: project/saga\n"
        "---\n"
        "\n"
        "First section.\n"
        "\n"
        "<!-- part -->\n"
        "\n"
        "Second section.\n"
    )
    assert (target / "types" / "session.yaml").read_text(encoding="utf-8") == (
        "key: session\n"
        "label: Session\n"
        "label_plural: Sessions\n"
        "route: sessions\n"
        "allowed_parts:\n"
        "- text\n"
        "- image\n"
        "fields:\n"
        "- key: system\n"
        "  label: System\n"
        "  kind: text\n"
    )


def test_friends_round_trip_and_leave_a_blank_button_out(bundle_dir):
    (bundle_dir / "profile.yaml").write_text(
        "name: Mira\n"
        "friends:\n"
        "- name: Ada\n"
        "  url: https://ada.example.org\n"
        "  button: assets/moose.svg\n"
        "- name: Bo\n"
        "  url: https://bo.example.org\n",
        encoding="utf-8",
    )
    store = ContentFilesStore()

    bundle = store.read(bundle_dir)
    store.write(bundle_dir, bundle)

    assert bundle["friends"] == [
        {"name": "Ada", "url": "https://ada.example.org", "button": "assets/moose.svg"},
        {"name": "Bo", "url": "https://bo.example.org", "button": ""},
    ]
    assert bundle["profile"] == profile_data()
    assert store.read(bundle_dir) == bundle
    written = (bundle_dir / "profile.yaml").read_text(encoding="utf-8")
    assert written.endswith(
        "friends:\n"
        "- name: Ada\n"
        "  url: https://ada.example.org\n"
        "  button: assets/moose.svg\n"
        "- name: Bo\n"
        "  url: https://bo.example.org\n"
    )


def test_showcases_round_trip_and_leave_defaults_out(bundle_dir):
    showcases = (
        "- title: Start here\n"
        "  intro: The best of it.\n"
        "  entries:\n"
        "  - session/moose\n"
        "  - project/saga\n"
        "- title: Later\n"
        "  hidden: true\n"
    )
    (bundle_dir / "showcases.yaml").write_text(showcases, encoding="utf-8")
    store = ContentFilesStore()

    bundle = store.read(bundle_dir)
    store.write(bundle_dir, bundle)

    assert bundle["showcases"] == [
        showcase_data(
            "Start here",
            intro="The best of it.",
            entries=[("session", "moose"), ("project", "saga")],
        ),
        showcase_data("Later", hidden=True),
    ]
    assert (bundle_dir / "showcases.yaml").read_text(encoding="utf-8") == showcases


def test_empty_showcases_file_means_no_showcases(bundle_dir):
    (bundle_dir / "showcases.yaml").write_text("", encoding="utf-8")

    assert not ContentFilesStore().read(bundle_dir)["showcases"]


@pytest.mark.parametrize("document", ("{}\n", "false\n", "title: Start\n"))
def test_read_refuses_showcases_that_are_not_a_list(bundle_dir, document):
    (bundle_dir / "showcases.yaml").write_text(document, encoding="utf-8")

    with pytest.raises(BundleValidationError) as caught:
        ContentFilesStore().read(bundle_dir)

    assert caught.value.errors == {"showcases.yaml": ["Expected a list of showcases."]}


@pytest.mark.parametrize("entries", ("{session/moose: project/saga}", "session/moose"))
def test_read_refuses_showcase_entries_that_are_not_a_list(bundle_dir, entries):
    (bundle_dir / "showcases.yaml").write_text(
        f"- title: Start\n  entries: {entries}\n", encoding="utf-8"
    )

    with pytest.raises(BundleValidationError) as caught:
        ContentFilesStore().read(bundle_dir)

    assert caught.value.errors == {
        "showcases.yaml": ["Expected a list of <type>/<slug> entries."]
    }


def test_read_refuses_refs_without_a_type(bundle_dir):
    (bundle_dir / "showcases.yaml").write_text(
        "- title: Start\n  entries: [moose]\n", encoding="utf-8"
    )
    moose = bundle_dir / "content" / "session" / "moose.md"
    moose.write_text(ENTRY.replace("to: project/saga", "to: saga"), encoding="utf-8")

    with pytest.raises(BundleValidationError) as caught:
        ContentFilesStore().read(bundle_dir)

    assert caught.value.errors == {
        "showcases.yaml": ["Expected <type>/<slug>, got 'moose'."],
        "content/session/moose.md": ["Expected <type>/<slug>, got 'saga'."],
    }


def test_write_without_showcases_removes_their_file(bundle_dir):
    (bundle_dir / "showcases.yaml").write_text("- title: Old\n", encoding="utf-8")
    store = ContentFilesStore()

    store.write(bundle_dir, {**store.read(bundle_dir), "showcases": []})

    assert not (bundle_dir / "showcases.yaml").exists()


def test_read_refuses_a_format_it_does_not_know(tmp_path):
    (tmp_path / "lapidarium.yaml").write_text("format: 4\n", encoding="utf-8")

    with pytest.raises(BundleValidationError) as caught:
        ContentFilesStore().read(tmp_path)

    assert caught.value.errors == {"lapidarium.yaml": ["Expected format 3."]}


def test_read_requires_a_manifest(tmp_path):
    with pytest.raises(BundleValidationError) as caught:
        ContentFilesStore().read(tmp_path)

    assert list(caught.value.errors) == ["lapidarium.yaml"]


def test_read_reports_every_broken_file(bundle_dir):
    (bundle_dir / "profile.yaml").write_text("handle: nameless\n", encoding="utf-8")
    (bundle_dir / "types" / "song.yaml").write_text(
        "key: song\nlabel: Song\nlabel_plural: Songs\nroute: songs\nrole: jukebox\n",
        encoding="utf-8",
    )
    content = bundle_dir / "content" / "session"
    (content / "bare.md").write_text("Just text.\n", encoding="utf-8")
    (content / "count.md").write_text(
        "---\ntitle: T\nsummary: S\nparts:\n  - kind: text\n---\n", encoding="utf-8"
    )
    (bundle_dir / "assets.yaml").write_text(
        "- {path: ../secret.txt, alt: ''}\n", encoding="utf-8"
    )

    with pytest.raises(BundleValidationError) as caught:
        ContentFilesStore().read(bundle_dir)

    assert caught.value.errors == {
        "profile.yaml": ["name: Field required"],
        "types/song.yaml": [
            (
                "role: Input should be 'thing', 'container_outcome',"
                " 'container_timespan', 'calendar' or 'container_section'"
            )
        ],
        "content/session/bare.md": ["Expected YAML frontmatter between --- lines."],
        "content/session/count.md": ["1 text parts listed, 0 in the body."],
        "assets.yaml": ["Asset paths stay under assets/, got '../secret.txt'."],
    }


_EMPTY = {
    "profile": None,
    "links": [],
    "friends": [],
    "showcases": [],
    "types": [],
    "entries": [],
    "assets": [],
}


def test_read_of_an_empty_bundle(tmp_path):
    (tmp_path / "lapidarium.yaml").write_text("format: 1\n", encoding="utf-8")

    assert ContentFilesStore().read(tmp_path) == _EMPTY


def test_read_takes_format_one_and_drops_its_layout_setting(tmp_path):
    (tmp_path / "lapidarium.yaml").write_text("format: 1\n", encoding="utf-8")
    (tmp_path / "types").mkdir()
    (tmp_path / "types" / "song.yaml").write_text(
        "key: song\nlabel: Song\nlabel_plural: Songs\nroute: songs\n"
        "colour: '#123456'\nlayout: media_first\n",
        encoding="utf-8",
    )

    types = ContentFilesStore().read(tmp_path)["types"]

    assert [entry_type["key"] for entry_type in types] == ["song"]
    assert "layout" not in types[0]


def test_write_keeps_every_file_under_assets_whatever_its_folder(tmp_path):
    store = ContentFilesStore()
    bundle = {
        **_EMPTY,
        "assets": [
            {"path": "music/covers/moose.svg", "alt": "A moose", "content": b"<svg/>"},
            {"path": "top.txt", "alt": "", "content": b"top"},
        ],
    }

    store.write(tmp_path, bundle)

    assert (tmp_path / "lapidarium.yaml").read_text(encoding="utf-8") == "format: 3\n"
    assert (tmp_path / "assets/music/covers/moose.svg").read_bytes() == b"<svg/>"
    assert (tmp_path / "assets/top.txt").read_bytes() == b"top"
    assert store.read(tmp_path) == bundle


@pytest.mark.parametrize("version", (1, 2))
def test_read_of_an_older_format_takes_files_at_their_own_path(tmp_path, version):
    (tmp_path / "lapidarium.yaml").write_text(f"format: {version}\n", encoding="utf-8")
    (tmp_path / "assets").mkdir()
    (tmp_path / "assets" / "moose.svg").write_bytes(b"<svg/>")
    (tmp_path / "assets.yaml").write_text(
        "- {path: assets/moose.svg, alt: A moose}\n", encoding="utf-8"
    )

    assert ContentFilesStore().read(tmp_path)["assets"] == [
        {"path": "assets/moose.svg", "alt": "A moose", "content": b"<svg/>"}
    ]


def test_read_keeps_the_nested_layout_after_the_format_moves_on(tmp_path, monkeypatch):
    for name, value in (
        ("EXPORT_FORMAT_VERSION", 4),
        ("READABLE_FORMAT_VERSIONS", frozenset({3, 4})),
    ):
        monkeypatch.setattr(f"lapidarium.links.content_files.markdown.{name}", value)
    (tmp_path / "lapidarium.yaml").write_text("format: 3\n", encoding="utf-8")
    (tmp_path / "assets.yaml").write_text("- path: a.png\n", encoding="utf-8")
    (tmp_path / "assets").mkdir()
    (tmp_path / "assets" / "a.png").write_bytes(b"png")

    bundle = ContentFilesStore().read(tmp_path)

    assert [asset["content"] for asset in bundle["assets"]] == [b"png"]


def test_read_of_an_older_format_refuses_a_file_outside_assets(tmp_path):
    (tmp_path / "lapidarium.yaml").write_text("format: 2\n", encoding="utf-8")
    (tmp_path / "assets.yaml").write_text("- {path: types/x.yaml}\n", encoding="utf-8")

    with pytest.raises(BundleValidationError) as caught:
        ContentFilesStore().read(tmp_path)

    assert caught.value.errors == {
        "assets.yaml": ["Asset paths stay under assets/, got 'types/x.yaml'."]
    }


@pytest.mark.parametrize("path", ("../secret.txt", "/etc/passwd", ""))
def test_read_refuses_a_file_outside_the_assets_folder(tmp_path, path):
    (tmp_path / "lapidarium.yaml").write_text("format: 3\n", encoding="utf-8")
    (tmp_path / "assets.yaml").write_text(
        f"- {{path: '{path}', alt: ''}}\n", encoding="utf-8"
    )

    with pytest.raises(BundleValidationError) as caught:
        ContentFilesStore().read(tmp_path)

    assert caught.value.errors == {
        "assets.yaml": [f"Asset paths stay under assets/, got {path!r}."]
    }
