# Log Analyzer

A small web app for uploading log files, parsing them into structured entries, and exploring them with filters and charts.

## Quick start

```bash
docker compose up --build
```

Then open http://localhost:8000.

Upload one of the sample files in `samples/` to see it in action.

## Features

- **Multi-format parsing.** Auto-detects ISO timestamps, bracketed timestamps, Minecraft thread/level logs, and Windows Event Viewer TSV exports. Falls back to a heuristic when no format matches.
- **Filters.** By level (multi-select), free-text substring, and timestamp range.
- **Charts.** Donut chart of level distribution; stacked bar chart of levels over time (minute or hour buckets).
- **Persistent storage.** SQLite mounted on a Docker volume — uploads survive container restarts.
- **One container.** No external services, no environment variables required.

## Sample logs

`samples/` ships three formats to test against:

- `sample.log` — ISO-timestamped application log
- `minecraft.log` — Minecraft server log (`[HH:MM:SS] [Thread/LEVEL]`)
- `windows.log` — Windows Event Viewer TSV export with multi-line quoted messages

## Project structure

```
app/
  main.py        FastAPI app and API routes
  parser.py      Format detection + per-format parsers
  db.py          SQLite schema, connection helper, in-place migration
  static/        Vanilla JS + Chart.js frontend
samples/         Example log files
tests/           Parser unit tests
Dockerfile
docker-compose.yml
```

## API

| Method | Path                     | Purpose                                       |
| ------ | ------------------------ | --------------------------------------------- |
| POST   | `/api/uploads`           | Upload a log file (multipart, field `file`)   |
| GET    | `/api/uploads`           | List uploads                                  |
| DELETE | `/api/uploads/{id}`      | Delete an upload and its entries (CASCADE)    |
| GET    | `/api/uploads/{id}/entries` | List parsed entries with filters           |
| GET    | `/api/uploads/{id}/metrics` | Level counts + timeline buckets            |

Interactive docs: http://localhost:8000/docs.

## Running tests

```bash
pip install -r requirements.txt pytest
pytest
```

## Tech stack

- **FastAPI** — async-ready, auto-generates OpenAPI docs, `Literal` types give free query-param validation.
- **SQLite** — file-based, zero config, well-suited to a single-container app with a mounted volume.
- **Vanilla JS + Chart.js** — no build step, no framework lock-in; loads as static files served by FastAPI.
- **Docker** — single-image deploy, runs on any host that speaks containers.
