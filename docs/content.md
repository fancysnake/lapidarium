---
description: "Set up a lapidarium portfolio site from nothing in the admin: profile, links, friends, content types, fields, entries, showcases, and what appears where."
---

# Content

A new instance has no content types, so its public site is an empty frame.
This page sets one up from nothing in the admin, in the order each step
depends on the last; [How it works](concepts.md) explains the model behind
them. To start from files instead, write a bundle in the
[export format](export-format.md) and run [`import_content`](cli.md#import_content).

1. [Profile](#profile): who the site is about.
2. [Links](#links): where else to find them.
3. [Friends](#friends): sites they like.
4. [Content types](#content-types): what kinds of work the site shows.
5. [Fields](#fields): what each kind records beyond a title.
6. [Entries](#entries): the work itself.
7. [Showcases](#showcases): entries to feature on the home page.
8. [Maintenance](#maintenance): publish the site when it is ready.

[What appears where](#what-appears-where) says which of these settings drive
the menu, the home page and the feeds.

## Profile

**Admin → Profile.** One per site; the admin refuses a second.

| Field | Shown as |
|---|---|
| Name | logo text, feed titles, footer copyright; until set, `SITE_NAME` |
| Handle | next to the logo |
| Tagline | the home page lead, the meta description, the RSS description |
| Photo | the logo image (else the name's first letter), the home and about pictures, the link preview image |
| Bio | the about page, in Markdown |
| E-mail | turns on the contact form; messages go here |
| Button, friends title, friends intro | the [friends](#friends) section |

Without an e-mail, `/contact/` is a 404 and every link to it disappears. The
form sends through `EMAIL_URL` (see [Configuration](configuration.md#mail-and-newsletter)).

## Links

**Admin → Links.** Platform, URL, label and order of each profile elsewhere:
YouTube, itch.io, GitHub, Mastodon. They are listed in the footer and on the
about page.

## Friends

**Admin → Friends.** Sites the owner likes, in the spirit of an old-web
webring: name, URL, an optional 88×31 button and order. A friend without a
button shows as a text button of the same size. They are listed at the end of
the about page, with `rel="external noopener"`.

Three profile fields shape the section: *friends title* (else "Friends"),
*friends intro* in Markdown, and *button*, the site's own 88×31 image. Under
the list, *Link back here* shows the HTML a friend can paste to link back,
and how it looks: that button, or the site's name as a plain link. The admin
refuses a button image of any other size.

## Content types

**Admin → Content types.** A type is a kind of work: a session, a song, a talk,
a repository. Each gets its own list page, its own colour, and a section in
the admin sidebar. Types are data, so adding one needs no code and no
migration.

**The content panel** (`/panel/`) is open to every staff account. It has its
own look, which no theme changes, and five pages:

- **Desk** has a button for each type, the drafts, the entries changed last
  and the coming events. A button opens the panel's form for a new entry of
  that type.
- **All entries** lists every entry, drafts among them. Filter the list by
  type and by status, or find an entry by its title. A title opens the entry's
  form.
- **Structure** shows the types by what they are for: pieces of work, events,
  projects, activities and sections. Each type lists its address, the types
  its entries are part of, the types it holds, and its entry count, which
  opens the type's entries in the panel.
- **Media** keeps the uploaded files in folders. The page opens on the top
  level and shows the folders and the files there; a folder's name opens the
  folder. Each folder lists its files newest first, with a thumbnail for
  images. Upload a file into the open folder, or change a file's alt text in
  its row. Make a folder inside the open one by its name: lowercase letters,
  digits, hyphens and underscores. A folder cannot take the name of a file, and
  a file uploaded under the name of a folder gets a suffix. A file's address
  holds its folder path, so
  `music/covers/moose.png` is served at `/media/music/covers/moose.png`. To
  move files, tick them, pick a folder and press **Move**; a file's page moves
  that one file. A move changes the file's address, and the old address stops
  working. Every cover, part, photo and button that uses the file keeps it; a
  link typed by hand into a text does not follow. The panel moves no file
  onto another: when a file or folder has the name, it moves none and lists
  the names. Delete a folder from its page once it is empty. A file uploaded
  in the admin lands in `assets/<year>/<month>`, which the panel shows as
  folders like any other. A file's name opens its
  page, which lists every place that uses the file: entry covers, entry
  parts, the profile photo, the profile button and friends' buttons. A link
  typed by hand into a text is not counted. Delete one file from its page, or
  tick several in the list and delete them together. The panel deletes only
  files nothing uses; if one ticked file is used, it deletes none and lists
  the uses. The admin can still delete a used file. **Files used nowhere**
  lists every file that nothing uses; tick the ones to remove and delete
  them together.
- **Site** holds the profile's texts: name, handle, tagline, bio, the e-mail
  behind the contact form, and the heading and intro of the friends section.
  The photo and the site's button change in the admin.

A superuser also gets an **Admin** link in the panel's header.

**The entry form** adds and changes an entry in the panel. Its sections follow
the order a visitor meets the entry: the basics, the dates, the content, the
details of the type, lists and cards, connections, and publishing. A type
without a page of its own, such as a meme, starts with its content.

Each input shows how much it matters:

- **required**: a published entry of the type must have it. These are the
  title, the summary, and what the type requires, such as the start of an
  event, a required field or a required part.
- **recommended**: something on the site uses it. These are a field a card
  shows or a list filters by, the date a list sorts by, the cover, the tags of
  a type whose list filters by tag, and the project or section the entry is
  part of.
- No mark: optional. The rare ones sit under **More options**, and that line
  names what is inside. It opens by itself when one of its inputs has an error.

The box beside the form lists what is required and what is worth adding, and
marks what the entry has. It updates when you save.

**Save as draft** saves an entry that has a title, whatever else is missing.
A draft must still be correct in what it does have: a broken address or a part
the type does not allow is refused. **Publish** puts the entry on the site, and
applies every rule of the type first. A published entry has **Save** and
**Unpublish: back to a draft**. Content files follow the same rule: an import
accepts a draft that lacks what its type requires.

- A new entry gets its address from its title. Under More options in
  Publishing you can type another one, or change it later; the old address
  then stops working.
- A field with five choices or fewer shows every choice as a button.
- A part shows only the inputs of its kind: a text has its text, an image its
  file and caption. Each save adds at most one part of each kind. **Position**
  orders the parts, and **Remove this part** drops one. Upload a file on the
  Media page first; the form then offers it for covers and parts.
- Each save adds at most one link of each role to another entry, and one
  address of the same entry elsewhere.
- A save is refused when the entry changed after the form opened, for example
  in another tab. Open the entry again and repeat your changes.
- **Delete this entry**, under the form, removes the entry, its parts and
  every link to it. The files stay in Media.

To a published entry the form applies every rule of the type: required fields
and parts, the parts it allows, and the rules for links between entries.

The form checks the account's permissions. A new entry needs the permission
to add entries, a change the permission to change them, and a deletion the
permission to delete them. Without that permission, the panel answers
"forbidden".

To create a type, pick a purpose in the panel, such as a job, a craft or a
section. The form opens on the purpose's suggested names, address and fields.
**Preview** shows what the type will be before **Create** saves it. Settings a
purpose rarely needs (the key, the parts an entry may or must hold, the menu,
single-entry pages, the home page door) sit under **Advanced**. A purpose is a
starting point: the type does not remember it. Once the type is created, the
panel offers **Add its first entry**. A type is a kind of thing; each thing is
an entry. For a craft such as songwriting, create the type "Craft", then add
"Songwriting" as an entry.

To change a type, follow its name on the Structure page. The form holds
the same settings as the create form, except the key. It also renames the
type's fields, removes them, changes their kind and adds one field per save.
A new choice or relation field stays in the admin, and so does a change of
kind to either of them.

A rename is always safe: entries keep their values. The panel refuses to
remove a field or change its kind while entries use it, because each of those
entries would lose its value on the next save. An entry uses a field when it
holds a value for it; a blank and a switch left off are no value. An entry
uses a relation field when it links through it. The refusal says how many
entries use the field and links to a page that lists them. Clear the value or
remove the link in each entry, then save the change again. Removing a field
also removes it from the type's list filters. The admin does not check any of
this.

**Preview** lists what the
change does to the entries the type already has, with how many:

| Change | Effect on entries |
|---|---|
| A new address | they move to a new address |
| Single-entry pages switched off or on | they lose or get their own pages |
| A part no longer allowed | those that hold it cannot be saved until the part is removed |
| A part newly required | those without it cannot be saved until they get one |

**Save** stores a change with no such effect at once. Otherwise it shows the
effects and waits until you tick **I agree to these effects**. If the effects
differ from the ones you agreed to, the panel asks again.

### Names and address

| Field | Rule |
|---|---|
| Label, plural label | singular and plural names, in the site's language |
| Key | slug, unique; prefilled from the label; the type's name in exports |
| Route | slug, unique, not taken; prefilled from the plural; the list is at `/<route>/` |
| Order | position in the menu, then by label |

A route can't be taken: the fixed pages (`about`, `new`, `search`,
`newsletter`, `contact`, `healthz`, `panel`) and the first segment of `ADMIN_URL`,
`MEDIA_URL` and `/static/` are matched first. The admin refuses such a route
and names its owner. A type saved on one earlier is flagged in the route
column of the type list.

### Role

The role says what the type's entries are in time, and which built-in date
fields they carry.

| Role | Built-in fields | Required | Use it for |
|---|---|---|---|
| `thing` | date | — | a finished piece: a song, a post, a repo |
| `calendar` | start, end, location, online | start | something that happens: events, sessions to come |
| `container_timespan` | start, end | start | a period other entries belong to: a season, a residency |
| `container_outcome` | outcome, start, end | outcome | a project that ends somewhere: ongoing, finished, abandoned |
| `container_section` | — | — | a grouping with no end: a wiki section, a set of docs |

Calendar entries feed the upcoming block on their list, the "next up" box on
the home page and `/calendar.ics`. Only container entries can be the target of
a *part of* relation. Outcomes and timespans make up the timeline on the about
page; sections stay off it.

A type's role locks with its first entry: the admin shows it read-only, and an
import that changes it fails. For a different role, create a new type.

### Page

| Field | Choices |
|---|---|
| Has detail page | off for types too small for a page of their own: list items then link to `/<route>/#<slug>` |

### Look

| Field | Rule |
|---|---|
| Colour | `#rrggbb`; must reach 4.5:1 against the theme's background and against the tint |
| Tint | `#rrggbb`, or blank to mix 12% of the colour into the background |
| Icon | a [Material Symbols](https://fonts.google.com/icons) name, used in the admin sidebar only |
| In menu | whether the type appears in the site menu |

The admin refuses a colour that does not read. The admin and the panel's type
settings show the colour the dark scheme will use, lightened where the dark
background needs it.

### Parts

**Allowed parts** are the building blocks an entry of this type may use;
**required parts** must each appear at least once. A talk might allow text,
video, file and link and require video. Required parts must be allowed.

**List filters** are the filters on the type's list page: `year`, `tag`, or the
key of any of its fields except long text and URL fields.

### Home page door

A door is the type's tile on the home page, showing one entry.

| Field | Rule |
|---|---|
| Door enabled | off by default |
| Door label | the tile's heading; blank uses the plural label |
| Door pick | `latest_featured`, `latest`, `upcoming`, `random_featured` |
| Door minimum entries | the door stays hidden until the type has this many published entries |

The featured picks fall back to any entry when none is featured; `upcoming`
falls back to the newest.

## Fields

Fields are rows inline on the type. They record what an entry of that type
has beyond the common fields: a session's system, a talk's event.

| Kind | Holds |
|---|---|
| `text` | one line |
| `long_text` | several lines |
| `url` | a full http(s) address; *URL kind* restricts it to `youtube`, `itch` or `github` |
| `date` | a date |
| `number` | a number |
| `bool` | yes or no; *required* has no effect, since no is an answer |
| `choice` | one of *choices*, a comma-separated list |
| `relation` | links to entries of *target type* |

| Flag | Effect |
|---|---|
| Key | slug, unique on the type; the name in exports and list filters |
| Required | the entry cannot be saved without it |
| Show on card | the value appears on the entry's card in lists |
| Show in metadata panel | the value appears in the detail page's side panel; on by default |
| Order | position in the form and the panel |

A choice field needs its choices and a relation field its target type. A
relation field records no value of its own: each link becomes a relation with
the field's key as its role, and *required* means at least one link.

## Entries

**Admin → the type's section.** The form is built from the type: its role's
built-in fields, its own fields, and the parts it allows.

| Field | Rule |
|---|---|
| Title | the page heading |
| Slug | unique within the type; the page is at `/<route>/<slug>/` |
| Summary | one sentence, at most 200 characters, for cards and link previews |
| Status | `draft` or `published`; only published entries are public or exported |
| Featured | preferred by the featured door picks |
| Hide from what's new | keeps the entry off the home feed and RSS |
| Cover | an image for cards and the page header |
| Tags | free tags, shared across types |
| External URL | the canonical page elsewhere, if there is one |
| License | shown on the page |

### Parts

An entry is a sequence of parts, in order:

| Part | Needs | Notes |
|---|---|---|
| Text | text | Markdown |
| Video | URL | YouTube, Vimeo and PeerTube are embedded and load only when played |
| Audio | URL or asset | |
| Image | asset with alt text | the admin refuses an image without alt text |
| File | asset | a download; `download_label` in options replaces the link text |
| Link | URL | a card linking out |

An entry's page takes its shape from its parts. An entry that starts with a
video or audio part shows its players above the text. An entry of images only
shows them in a grid. Any other entry shows its parts in the order they
were written. A type's list is a grid of images while every entry of the type
holds only images.

Every URL must be http(s). Upload images and files under **Admin → Media
assets** first, with alt text that says what the image shows; for an image of
text, transcribe the text.

### Relations

Relations link one entry to another:

- *part of* puts an entry in a container: a session in a campaign. It must
  point at a container type and must not form a loop.
- *related* links two entries; each shows the other.
- Each relation field on the type adds a role of its own.

A published entry cannot link to a draft, and an entry cannot go back to draft
while published entries link to it. Publish the containers first.

**Syndication links** record where else the entry is posted: platform and URL.

## Showcases

**Admin → Showcases.** A band on the home page of entries picked by hand:
"start with these games", "songs people ask for". Each has a title, an
optional intro in Markdown, its entries in order, and its own order among the
showcases. *Hidden* keeps a showcase without showing it.

Each entry shows its title, its summary and a "Take a look" link. When every
entry is of one type, the band takes that type's colour; a mix takes the
theme's neutral one. Drafts never show, and a showcase with no published entry
left does not appear. Showcases sit between the hero and the doors, and leave
the doors' picks alone.

## Maintenance

**Admin → Maintenance.** A new instance starts in maintenance: visitors who are
not signed in get one page wherever they go, while you fill in the site from
the admin and preview it signed in. An instance that already had a profile or
entries when it gained this switch starts live.

| Field | Effect |
|---|---|
| Starts | before it, the site stays live |
| Ends | shown as "back by"; the site goes live by itself then |
| Title | the heading above the reason, and the browser tab's title; when blank, no heading, and the tab reads "Under maintenance" |
| Reasons | one per line; each visit shows one at random |

The page shows the profile's name, tagline and photo. It answers `503 Service
Unavailable` with `noindex`, so search engines do not index the empty site,
and with `Retry-After` when an end is set. The admin, `/healthz/` and uploads
stay open. In the list, *Turn on* sets *Starts* to now and clears *Ends*;
*Turn off* sets *Ends* to now.

## What appears where

| Place | Shows |
|---|---|
| Menu | every type with *in menu*, by order, then About and Search |
| Home | the profile's tagline and photo, the next calendar entry, the showcases, a door per type, the five newest lines of what's new |
| What's new (`/new/`) | published entries, newest change first, marked added or updated |
| Type list (`/<route>/`) | its published entries, twelve a page, with its filters; calendar types split upcoming from archive |
| About (`/about/`) | bio, links, the timeline of outcome and timespan containers, and friends |
| Footer | links, the newsletter form, RSS and iCal, the contact link |
| `/rss.xml` | what's new |
| `/calendar.ics` | upcoming calendar entries |
| `/search/` | published entries whose title, summary, field values, tags, text or captions contain the query |

Every content change clears the cached pages, so an edit shows on the next
request.

## A first type, end to end

A musician's site with songs:

1. Profile: name, tagline, photo, e-mail.
2. Type *Song* / *Songs*, key `song`, route `songs`, role `thing`, a colour that
   passes, door enabled.
3. Allowed parts: text, audio, video. Required: audio.
4. Fields: `album` (`text`, show on card), `released` (`date`), list filters
   `year` and `tag`.
5. An entry: title, summary, an audio part, a text part with the lyrics,
   status published.

The home page now has a *Songs* door, the menu a *Songs* item, and
`/songs/` a list. To see a complete set, load a demo
(`import_content --demo dev` or `--demo ttrpg`) on a local instance and read
its types in the admin.
