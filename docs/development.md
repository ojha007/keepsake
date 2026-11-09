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
