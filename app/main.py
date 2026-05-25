from pathlib import Path
from typing import Literal, Optional

from fastapi import FastAPI, File, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from . import db
from .parser import parse

app = FastAPI(title="Log Analyzer")
STATIC_DIR = Path(__file__).parent / "static"


@app.on_event("startup")
def _startup() -> None:
    db.init_db()


FormatChoice = Literal["auto", "iso", "bracketed", "mc_thread", "mc_simple", "time_level", "windows"]


@app.post("/api/uploads")
async def upload(
    file: UploadFile = File(...),
    format: Optional[FormatChoice] = Query(
        None,
        description="Log format. Omit or pass 'auto' to detect.",
    ),
):
    raw = await file.read()
    text = raw.decode("utf-8", errors="replace")
    fmt, entries = parse(text, format=format)
    with db.connect() as c:
        cur = c.execute(
            "INSERT INTO uploads (filename, line_count, format) VALUES (?, ?, ?)",
            (file.filename, len(entries), fmt),
        )
        upload_id = cur.lastrowid
        c.executemany(
            "INSERT INTO entries (upload_id, line_no, ts, level, message, raw, source, event_id, task_category) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            [
                (upload_id, e["line_no"], e["ts"], e["level"], e["message"], e["raw"],
                 e.get("source"), e.get("event_id"), e.get("task_category"))
                for e in entries
            ],
        )
    return {
        "id": upload_id,
        "filename": file.filename,
        "line_count": len(entries),
        "format": fmt,
    }


@app.get("/api/uploads")
def list_uploads():
    with db.connect() as c:
        rows = c.execute(
            "SELECT id, filename, uploaded_at, line_count, format "
            "FROM uploads ORDER BY id DESC"
        ).fetchall()
    return [dict(r) for r in rows]


@app.get("/api/uploads/{upload_id}")
def get_upload(upload_id: int):
    with db.connect() as c:
        row = c.execute(
            "SELECT id, filename, uploaded_at, line_count, format "
            "FROM uploads WHERE id = ?",
            (upload_id,),
        ).fetchone()
    if not row:
        raise HTTPException(404, "Upload not found")
    return dict(row)


@app.delete("/api/uploads/{upload_id}", status_code=204)
def delete_upload(upload_id: int):
    with db.connect() as c:
        cur = c.execute("DELETE FROM uploads WHERE id = ?", (upload_id,))
    if cur.rowcount == 0:
        raise HTTPException(404, "Upload not found")


@app.get("/api/uploads/{upload_id}/entries")
def list_entries(
    upload_id: int,
    level: Optional[list[str]] = Query(None),
    q: Optional[str] = None,
    ts_from: Optional[str] = None,
    ts_to: Optional[str] = None,
    limit: int = Query(100, ge=1, le=1000),
    offset: int = Query(0, ge=0),
):
    where = ["upload_id = ?"]
    params: list = [upload_id]
    if level:
        where.append("level IN (" + ",".join("?" * len(level)) + ")")
        params.extend(level)
    if q:
        where.append("(message LIKE ? OR raw LIKE ?)")
        params.extend([f"%{q}%", f"%{q}%"])
    if ts_from:
        where.append("ts >= ?")
        params.append(ts_from)
    if ts_to:
        where.append("ts <= ?")
        params.append(ts_to)
    sql_where = " WHERE " + " AND ".join(where)

    with db.connect() as c:
        total = c.execute(f"SELECT COUNT(*) FROM entries{sql_where}", params).fetchone()[0]
        rows = c.execute(
            f"SELECT id, line_no, ts, level, message, raw FROM entries{sql_where} "
            f"ORDER BY line_no LIMIT ? OFFSET ?",
            params + [limit, offset],
        ).fetchall()
    return {"total": total, "entries": [dict(r) for r in rows]}


@app.get("/api/uploads/{upload_id}/metrics")
def metrics(upload_id: int):
    with db.connect() as c:
        levels = c.execute(
            "SELECT COALESCE(level, 'UNPARSED') AS level, COUNT(*) AS n "
            "FROM entries WHERE upload_id = ? GROUP BY level ORDER BY n DESC",
            (upload_id,),
        ).fetchall()
        rng = c.execute(
            "SELECT MIN(ts) AS lo, MAX(ts) AS hi FROM entries "
            "WHERE upload_id = ? AND ts IS NOT NULL",
            (upload_id,),
        ).fetchone()
        lo, hi = (rng["lo"], rng["hi"]) if rng else (None, None)
        same_day = bool(lo and hi and lo[:10] == hi[:10])
        bucket_len = 16 if same_day or not lo else 13
        timeline = c.execute(
            "SELECT substr(ts, 1, ?) AS bucket, "
            "COALESCE(level, 'UNPARSED') AS level, COUNT(*) AS n "
            "FROM entries WHERE upload_id = ? AND ts IS NOT NULL "
            "GROUP BY bucket, level ORDER BY bucket",
            (bucket_len, upload_id),
        ).fetchall()
    return {
        "level_counts": [dict(r) for r in levels],
        "timeline": [dict(r) for r in timeline],
        "bucket": "minute" if bucket_len == 16 else "hour",
    }


app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


@app.get("/")
def root():
    return FileResponse(STATIC_DIR / "index.html")
