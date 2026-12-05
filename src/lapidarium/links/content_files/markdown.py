"""Export format v3: YAML for types and the profile, markdown for entries.

```text
lapidarium.yaml               format version
profile.yaml                  profile, links and friends
showcases.yaml                showcases, each listing its entries as <type>/<slug>
types/<key>.yaml              type settings and fields
content/<type>/<slug>.md      frontmatter (built-ins, metadata, parts, relations,
                              syndication); text parts are the body, in order
assets.yaml                   alt text per asset path
assets/<asset path>           the files, under the paths entries refer to
```

Keys left at their default are not written, and may be left out by hand.
"""

from __future__ import annotations

import datetime as dt
import shutil
from contextlib import contextmanager
from enum import StrEnum
from pathlib import Path, PurePosixPath
from typing import TYPE_CHECKING, override

import yaml
from pydantic import TypeAdapter, ValidationError

from lapidarium.pacts.content import (
    BUILTIN_DEFAULTS,
    EXPORT_FORMAT_VERSION,
    FIELD_DEFAULTS,
    NESTED_ASSETS_VERSION,
    READABLE_FORMAT_VERSIONS,
    TYPE_DEFAULTS,
    AssetData,
    BundleValidationError,
    ContentStoreProtocol,
    EntryData,
    EntryTypeData,
    NotFoundError,
    PartKind,
    ShowcaseData,
)
from lapidarium.pacts.site import FriendData, LinkData, ProfileData

if TYPE_CHECKING:
    from collections.abc import Generator, Mapping

    from lapidarium.pacts.content import ContentBundle, SettingDefault

DEMOS = Path(__file__).resolve().parent / "demos"
MANIFEST = "lapidarium.yaml"
PART_BREAK = "<!-- part -->"
_FENCE = "---\n"
ASSETS = "assets"

type Json = str | int | float | bool | dt.date | list[Json] | dict[str, Json] | None


def _as_json(defaults: Mapping[str, SettingDefault]) -> dict[str, Json]:
    return {k: [*v] if isinstance(v, tuple) else v for k, v in defaults.items()}


_TYPE_DEFAULTS = {**_as_json(TYPE_DEFAULTS), "fields": []}
_FIELD_DEFAULTS = _as_json(FIELD_DEFAULTS)
_ENTRY_DEFAULTS: dict[str, Json] = {
    **BUILTIN_DEFAULTS,
    "external_url": "",
    "status": "draft",
    "featured": False,
    "hide_from_whats_new": False,
    "license": "",
    "cover": "",
    "tags": [],
    "metadata": {},
    "parts": [],
    "relations": [],
    "syndication": [],
    "created_at": None,
    "updated_at": None,
}
_PART_DEFAULTS: dict[str, Json] = {
    "text": "",
    "url": "",
    "asset": "",
    "caption": "",
    "options": {},
}
_PROFILE_DEFAULTS: dict[str, Json] = {
    "handle": "",
    "tagline": "",
    "photo": "",
    "bio": "",
    "email": "",
    "button": "",
    "friends_title": "",
    "friends_intro": "",
}
_FRIEND_DEFAULTS: dict[str, Json] = {"button": ""}
_SHOWCASE_DEFAULTS: dict[str, Json] = {"intro": "", "hidden": False, "entries": []}

_TYPE = TypeAdapter(EntryTypeData)
_ENTRY = TypeAdapter(EntryData)
_PROFILE = TypeAdapter(ProfileData)
_LINKS = TypeAdapter(list[LinkData])
_FRIENDS = TypeAdapter(list[FriendData])
_SHOWCASES = TypeAdapter(list[ShowcaseData])


class ContentFilesStore(ContentStoreProtocol):
    def __init__(self, demos: Path = DEMOS) -> None:
        self._demos = demos

    @override
    def demo_names(self) -> tuple[str, ...]:
        return tuple(sorted(p.name for p in self._demos.iterdir() if p.is_dir()))

    @override
    def read_demo(self, name: str) -> ContentBundle:
        if name not in self.demo_names():
            raise NotFoundError(name)
        return self.read(self._demos / name)

    @override
    def read(self, root: Path) -> ContentBundle:
        errors: dict[str, list[str]] = {}
        with _collect(errors, MANIFEST):
            manifest = (
                yaml.safe_load((root / MANIFEST).read_text(encoding="utf-8")) or {}
            )
            if manifest.get("format") not in READABLE_FORMAT_VERSIONS:
                msg = f"Expected format {EXPORT_FORMAT_VERSION}."
                raise ValueError(msg)
        if errors:
            raise BundleValidationError(errors)
        bundle: ContentBundle = {
            "profile": None,
            "links": [],
            "friends": [],
            "showcases": [],
            "types": [],
            "entries": [],
            "assets": [],
        }
        if (root / "profile.yaml").exists():
            with _collect(errors, "profile.yaml"):
                raw = yaml.safe_load(
                    (root / "profile.yaml").read_text(encoding="utf-8")
                )
                bundle["links"] = _LINKS.validate_python(raw.pop("links", []))
                bundle["friends"] = _FRIENDS.validate_python(
                    [_FRIEND_DEFAULTS | friend for friend in raw.pop("friends", [])]
                )
                bundle["profile"] = _PROFILE.validate_python(_PROFILE_DEFAULTS | raw)
        if (root / "showcases.yaml").exists():
            with _collect(errors, "showcases.yaml"):
                bundle["showcases"] = _read_showcases(root / "showcases.yaml")
        for path in sorted((root / "types").glob("*.yaml")):
            with _collect(errors, f"types/{path.name}"):
                bundle["types"].append(_read_type(path))
        for path in sorted((root / "content").glob("*/*.md")):
            with _collect(errors, f"content/{path.parent.name}/{path.name}"):
                bundle["entries"].append(_read_entry(path))
        if (root / "assets.yaml").exists():
            with _collect(errors, "assets.yaml"):
                nested = manifest["format"] >= NESTED_ASSETS_VERSION
                bundle["assets"] = [
                    _read_asset(
                        root,
                        str(item["path"]),
                        alt=str(item.get("alt", "")),
                        nested=nested,
                    )
                    for item in yaml.safe_load(
                        (root / "assets.yaml").read_text(encoding="utf-8")
                    )
                ]
        if errors:
            raise BundleValidationError(errors)
        return bundle

    @override
    def write(self, root: Path, bundle: ContentBundle) -> None:
        for owned in ("types", "content", ASSETS):
            shutil.rmtree(root / owned, ignore_errors=True)
        (root / "types").mkdir(parents=True)
        (root / MANIFEST).write_text(
            _dump({"format": EXPORT_FORMAT_VERSION}), encoding="utf-8"
        )
        if bundle["profile"]:
            profile = _PROFILE.dump_python(bundle["profile"], mode="python")
            profile["links"] = _LINKS.dump_python(bundle["links"], mode="python")
            profile["friends"] = [
                _without_defaults(friend, _FRIEND_DEFAULTS)
                for friend in _FRIENDS.dump_python(bundle["friends"], mode="python")
            ]
            (root / "profile.yaml").write_text(_dump(profile), encoding="utf-8")
        else:
            (root / "profile.yaml").unlink(missing_ok=True)
        if bundle["showcases"]:
            (root / "showcases.yaml").write_text(
                _showcases_file(bundle["showcases"]), encoding="utf-8"
            )
        else:
            (root / "showcases.yaml").unlink(missing_ok=True)
        for entry_type in bundle["types"]:
            path = root / "types" / f"{entry_type['key']}.yaml"
            path.write_text(_type_file(entry_type), encoding="utf-8")
        for entry in bundle["entries"]:
            path = root / "content" / entry["type"] / f"{entry['slug']}.md"
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(_entry_file(entry), encoding="utf-8")
        alts: Json = [{"path": a["path"], "alt": a["alt"]} for a in bundle["assets"]]
        (root / "assets.yaml").write_text(_dump(alts), encoding="utf-8")
        for asset in bundle["assets"]:
            path = _asset_file(root, asset["path"], nested=True)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(asset["content"])


@contextmanager
def _collect(errors: dict[str, list[str]], where: str) -> Generator[None]:
    try:
        yield
    except ValidationError as exc:
        errors.setdefault(where, []).extend(
            f"{'.'.join(str(part) for part in e['loc'])}: {e['msg']}"
            for e in exc.errors()
        )
    except (OSError, ValueError, KeyError, TypeError, yaml.YAMLError) as exc:
        errors.setdefault(where, []).append(str(exc))


class _Dumper(yaml.SafeDumper):
    """Safe YAML that writes enum members as their plain values."""


_Dumper.add_multi_representer(
    StrEnum, lambda dumper, member: dumper.represent_str(member.value)
)


def _dump(data: Json) -> str:
    return yaml.dump(data, Dumper=_Dumper, allow_unicode=True, sort_keys=False)


def _without_defaults(data: dict[str, Json], defaults: dict[str, Json]) -> Json:
    return {k: v for k, v in data.items() if k not in defaults or v != defaults[k]}


def _asset_file(root: Path, path: str, *, nested: bool) -> Path:
    """Return where the bundle keeps the file of the asset at `path`.

    `nested` bundles keep it under `assets/`; older ones keep it at `path`
    itself, which then starts with `assets/`.
    """
    pure = PurePosixPath(path)
    msg = f"Asset paths stay under {ASSETS}/, got {path!r}."
    if not pure.parts or pure.is_absolute() or ".." in pure.parts:
        raise ValueError(msg)
    if nested:
        return root / ASSETS / pure
    if pure.parts[0] != ASSETS:
        raise ValueError(msg)
    return root / pure


def _type_file(entry_type: EntryTypeData) -> str:
    data = _TYPE.dump_python(entry_type, mode="python")
    data["fields"] = [_without_defaults(f, _FIELD_DEFAULTS) for f in data["fields"]]
    return _dump(_without_defaults(data, _TYPE_DEFAULTS))


def _read_type(path: Path) -> EntryTypeData:
    loaded = yaml.safe_load(path.read_text(encoding="utf-8"))
    fields = [_FIELD_DEFAULTS | field for field in loaded.pop("fields", [])]
    return _TYPE.validate_python(_TYPE_DEFAULTS | loaded | {"fields": fields})


def _format_ref(type_key: str, slug: str) -> str:
    return f"{type_key}/{slug}"


def _parse_ref(ref: Json) -> tuple[str, str]:
    type_key, slash, slug = str(ref).partition("/")
    if not slash:
        msg = f"Expected <type>/<slug>, got {ref!r}."
        raise ValueError(msg)
    return type_key, slug


def _showcases_file(showcases: list[ShowcaseData]) -> str:
    data = _SHOWCASES.dump_python(showcases, mode="python")
    for showcase in data:
        showcase["entries"] = [
            _format_ref(e["type"], e["slug"]) for e in showcase["entries"]
        ]
    return _dump([_without_defaults(s, _SHOWCASE_DEFAULTS) for s in data])


def _parse_picks(refs: Json) -> list[dict[str, str]]:
    if not isinstance(refs, list):
        msg = "Expected a list of <type>/<slug> entries."
        raise TypeError(msg)
    return [dict(zip(("type", "slug"), _parse_ref(ref), strict=True)) for ref in refs]


def _read_showcases(path: Path) -> list[ShowcaseData]:
    if (loaded := yaml.safe_load(path.read_text(encoding="utf-8"))) is None:
        return []
    if not isinstance(loaded, list):
        msg = "Expected a list of showcases."
        raise TypeError(msg)
    return _SHOWCASES.validate_python(
        [
            _SHOWCASE_DEFAULTS | showcase | {
                "entries": _parse_picks(showcase.get("entries", []))
            }
            for showcase in loaded
        ]
    )


def _entry_file(entry: EntryData) -> str:
    data = _ENTRY.dump_python(entry, mode="python")
    data["parts"] = [
        _without_defaults(
            {
                k: v
                for k, v in part.items()
                if part["kind"] != PartKind.TEXT or k != "text"
            },
            _PART_DEFAULTS,
        )
        for part in data["parts"]
    ]
    data["relations"] = [
        {"role": r["role"], "to": _format_ref(r["target_type"], r["target_slug"])}
        for r in data["relations"]
    ]
    body = f"\n\n{PART_BREAK}\n\n".join(
        part["text"].strip() for part in entry["parts"] if part["kind"] == PartKind.TEXT
    )
    ordered = {key: data[key] for key in ("title", "summary", *_ENTRY_DEFAULTS)}
    front = _dump(_without_defaults(ordered, _ENTRY_DEFAULTS))
    return f"{_FENCE}{front}{_FENCE}" + (f"\n{body}\n" if body else "")


def _read_entry(path: Path) -> EntryData:
    text = path.read_text(encoding="utf-8")
    front, fence, body = text.removeprefix(_FENCE).partition(f"\n{_FENCE}")
    if not text.startswith(_FENCE) or not fence:
        msg = "Expected YAML frontmatter between --- lines."
        raise ValueError(msg)
    loaded = yaml.safe_load(front) or {}
    parts = [_PART_DEFAULTS | part for part in loaded.pop("parts", [])]
    text_parts = [part for part in parts if part.get("kind") == PartKind.TEXT]
    texts = [s.strip() for s in body.split(PART_BREAK)] if body.strip() else []
    if len(text_parts) != len(texts):
        msg = f"{len(text_parts)} text parts listed, {len(texts)} in the body."
        raise ValueError(msg)
    for part, section in zip(text_parts, texts, strict=True):
        part["text"] = section
    relations = [
        dict(
            zip(
                ("target_type", "target_slug"), _parse_ref(relation["to"]), strict=True
            ),
            role=relation["role"],
        )
        for relation in loaded.pop("relations", [])
    ]
    return _ENTRY.validate_python(
        _ENTRY_DEFAULTS | loaded | {
            "type": path.parent.name,
            "slug": path.stem,
            "parts": parts,
            "relations": relations,
        }
    )


def _read_asset(root: Path, path: str, *, alt: str, nested: bool) -> AssetData:
    content = _asset_file(root, path, nested=nested).read_bytes()
    return {"path": path, "alt": alt, "content": content}
