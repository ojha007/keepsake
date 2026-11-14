# Working on Keepsake on your computer

Everything runs in Docker, like the rest of the project. Nothing to install apart from Docker Desktop.

## The web app with sample data: `make dev`

```
make dev
```

Open **http://localhost:5173**. It's the real app with a **fake API built in** (`web/dev/mock-api.js`): about 400 made-up photos over six years, people, albums, two iCloud accounts (one mid-archive, one needing Reconnect), and a map. No AWS, no sign-in, no cost.

- Edit anything in `web/src/` and the page updates as you save.
- Favourites, albums and names you change last until you stop it (Ctrl+C).
- Accounts can't be changed here; that needs the real thing.

## The web app with your real photos: `make dev-live`

This runs the app on your computer but talks to **your deployed Keepsake**: the same photos and data, at `localhost`. Signing in always returns to the deployed address, so you borrow the session from there:

1. Open your Keepsake (`make open` prints the address) in **Chrome or Firefox** and sign in.
2. Open the developer tools: **Application** (Chrome) or **Storage** (Firefox), then **Cookies**. Copy the value of `__Host-keepsake`.
3. Run:
   ```
   make dev-live SESSION=<the value you copied>
   ```
4. Open **http://localhost:5173**, also in Chrome or Firefox (Safari won't keep the photo cookies on `localhost`).

The local server only listens on your Mac (not your network). It forwards `/api` and `/media` to your Keepsake and adds the session to API calls. **Anything you change here changes your real Keepsake**: favourites, albums, names, archive runs.

The session lasts 30 days, or until you sign out on the deployed site. Treat the value like a password and don't paste it anywhere else.

## Tests

| Command | What |
|---|---|
| `make test` | Everything |
| `make test-api` | API and archiver (Python, against fake AWS) |
| `make test-web` | Web app components (Vitest) |
| `make lint` | Shell scripts (ShellCheck) |

## Backend changes

There's no local copy of the API or archiver; they need AWS (DynamoDB, S3, SSM) and, for the archiver, iCloud. Change the code, run `make test`, then deploy just that part:

- `make push-api`: API and indexer (about a minute)
- `make push-archiver`: archiver (used from the next run)
- `make web`: website only
- `make deploy`: everything, including infrastructure

## How the code is laid out

One rule everywhere: a file, class or function does one thing, and its first lines say what. Packages list their
modules in their `__init__.py`. When something grows a second job, split it out.

```
archiver/
  archive.py        the container's command: MODE=link or MODE=archive
  archiving/        the run, one step per module: survey (list iCloud, load the ledger, adopt icloudpd's files,
                    repair name clashes), selection, batches (download -> upload -> previews -> ledger), free_up, jobs
  icloud/           pyicloud: client (sign in, list, delete), assets, links (refresh), streaming (one download)
  make_previews.py  previews in parallel; the work is in previewing/ (files, exif, video, jpegs, media, item)
  ledger.py, state.py, analyze.py
api/app/
  api.py            the Lambda entry point; web/ is the HTTP layer (request, router, middleware)
  routes/           one module per area; each route says who may call it (Access.PUBLIC / MEMBER / ADMIN)
  services/         the logic routes and jobs share: places, library, cards, months, trips, backfill, dates, merge, storage ...
  store/            DynamoDB, S3 Vectors and AWS clients, used as store.<name> (settings, rows, households, accounts,
                    photos, vectors, embeddings)
  indexer.py        the indexer Lambda; the work is in indexing/ (items, faces, collections, tags, months, geo, placenames)
  data/             place names (GeoNames), rebuilt with api/tools/build_placenames.py
  background.py     background jobs by name (worker.py runs them from the queue)
```

## How the web app is laid out

```
web/src/
  views/          one per page (Photos, Albums, an album, Hidden/Recently Deleted, People, Map, Settings, ...)
  components/
    ui/           shared pieces: Icon, ModalDialog, ToastHost, AppHeader, SearchBar, MemberFilter
    photos/       PhotoGrid, PeriodCards, SelectionBar, TimelineRail, MemoriesStrip, AccountAlerts, SimpleViewer
    viewer/       PhotoViewer and its parts: ViewerToolbar, ViewerFilmstrip, ViewerDetails; Slideshow
    albums/  people/  settings/
  composables/    reusable behaviour (Vue's useX functions):
    usePagedItems     a list that loads a page at a time (every photo list uses it)
    useViewer         opening a photo through the URL (?photo=), so Back closes it
    useCarousel       the viewer's swipe / slide / zoom / pan gestures
    useDetailsPanel   details: side panel (remembered) or bottom sheet on phones (starts closed)
    useDragToClose    drag a bottom sheet down to close it
    useAutoHide       controls that fade out while you look
    usePhotoViews     Years · Months · Days · All Photos
    useTimelineJump   jumping to a month, loading newer photos, back to newest
    useMonthAtTop     which month is at the top of the screen (the year rail's marker)
    useNearScreen, useDragSelect, usePinchSteps, useWakeLock
    useKeyboard, useMediaQuery, useScrollLock, usePhotoDetail, usePreload
  lib/            no Vue: the API client, formatting, layout maths, downloads, hide/delete actions, icons.js
```

- Import with the `@/` alias (`import Icon from "@/components/ui/Icon.vue"`), not `../../`.
- Icons: add the drawing to `lib/icons.js` and use `<Icon name="…" />`; no inline `<svg>` in components.
- A new photo list: `const { items, loading, hasMore, load, more } = usePagedItems((cursor) => api.something(cursor))`,
  then `<PhotoGrid :items="items" :loading="loading" :has-more="hasMore" @more="more" />`.
- Composables have unit tests in `web/tests/composables.test.js`.
