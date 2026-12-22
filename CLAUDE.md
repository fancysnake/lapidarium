# CLAUDE.md

Django engine for creator portfolio sites. Python 3.14, Poetry, mise, PostgreSQL.
Plan and content model: `PLAN.md` (local, untracked). Content model and principles: `docs/concepts.md`.

## Commands

`mise tasks` is the source of truth. The commit gate is `mise run fullcheck`;
`mise run pr-fix` is the same without the tingle debt budget, and is what the
rituals repair until green.
Narrow first: `mise run lint:ruff`, `mise run test:unit`, `mise run test:int`.
Mutation tests: `mise run test:mutation` (mutmut over `mills`, killed by the
unit suite only); not part of the gate, CI runs it on pushes to `main`.
Dev server uses `db.sqlite3` (gitignored). For PostgreSQL: `mise run db`, then
set `DATABASE_URL` in `mise.local.toml`.
Docs site (MkDocs Material, `docs/`): `mise run site:dev` on :8001,
`mise run site:build`; `strict: true`, so a broken link or anchor fails both.
`docs/configuration.md` and `docs/cli.md` are guarded by integration tests:
a new env var or command needs its row or section.
Pull request rituals: `vekna cast`, listed in the README's Rituals section
(cabinet 7, vekna 1.3; both installed per user, configured under
`[projects.lapidarium.cabinet]` in the vekna user config, not in the repo).

## Architecture

GLIMPSE layers under `src/lapidarium/`, enforced by import-linter:
`pacts` (DTOs, protocols, enums) → `specs` (invariants) → `mills` (services, no
Django) → `links` (ORM, admin, external clients) → `gates` (views, commands) →
`inits` (DI, middleware) → `edges` (settings, wsgi). Load the `glimpse` skill
before adding or moving code.

- Views call `request.services.*` and render DTOs. ORM objects never leave `links`.
- Content types, field schemas, doors and colours are data (`EntryType`), not models.
- Admin is django-unfold, model-coupled, lives in `links/db/django/admin.py`.

## Rules

- Zero Node: no `package.json`, no bundler. Plain CSS, vanilla ES modules.
- Every page works without JavaScript; JS is progressive enhancement.
- No inline lint suppressions, no global rule disabling to get green.
- Templates: semantic HTML, stable BEM-ish component classes, type colour only
  through `--type-color` / `--type-tint` on `data-type` elements.
- Strings wrapped for i18n; schema changes get a reversible migration.
