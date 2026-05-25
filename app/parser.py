import re
from datetime import datetime
from typing import Optional

LEVEL = r"(?P<level>TRACE|DEBUG|INFO(?:RMATION)?|NOTICE|WARN(?:ING)?|ERROR|SEVERE|CRITICAL|FATAL)"
TS_ISO = (
    r"(?P<ts>\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}"
    r"(?:[.,]\d+)?(?:Z|[+-]\d{2}:?\d{2})?)"
)
TS_TIME = r"(?P<ts>\d{2}:\d{2}:\d{2}(?:[.,]\d+)?)"

PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("iso", re.compile(
        rf"^{TS_ISO}\s+\[?{LEVEL}\]?\s*[:\-]?\s*(?:\[[^\]]+\]\s+)?(?P<msg>.*)$",
        re.IGNORECASE,
    )),
    ("bracketed", re.compile(
        rf"^\[{TS_ISO}\]\s+\[?{LEVEL}\]?\s*[:\-]?\s*(?P<msg>.*)$",
        re.IGNORECASE,
    )),
    ("mc_thread", re.compile(
        rf"^\[{TS_TIME}\]\s+\[[^\]]*?/?{LEVEL}\]\s*[:\-]?\s*(?P<msg>.*)$",
        re.IGNORECASE,
    )),
    ("mc_simple", re.compile(
        rf"^\[{TS_TIME}\s+{LEVEL}\]\s*[:\-]?\s*(?P<msg>.*)$",
        re.IGNORECASE,
    )),
    ("time_level", re.compile(
        rf"^\[?{TS_TIME}\]?\s+\[?{LEVEL}\]?\s*[:\-]?\s*(?P<msg>.*)$",
        re.IGNORECASE,
    )),
]

HEURISTIC = re.compile(rf"\b{LEVEL}\b", re.IGNORECASE)

LEVEL_ALIAS = {"WARN": "WARNING", "SEVERE": "ERROR", "INFORMATION": "INFO"}
KNOWN_LEVELS = {"TRACE", "DEBUG", "INFO", "NOTICE", "WARNING", "ERROR", "CRITICAL", "FATAL"}


def normalize_ts(ts: str) -> Optional[str]:
    s = ts.replace(",", ".").replace(" ", "T")
    if s.endswith("Z"):
        s = s[:-1] + "+00:00"
    if re.match(r"^\d{2}:\d{2}:\d{2}", s):
        s = "1970-01-01T" + s
    try:
        return datetime.fromisoformat(s).isoformat()
    except ValueError:
        return None


def normalize_windows_ts(ts: str) -> Optional[str]:
    """Convert Windows Event Viewer timestamp (DD-MM-YYYY HH:MM:SS) to ISO format"""
    try:
        dt = datetime.strptime(ts, "%d-%m-%Y %H:%M:%S")
        return dt.isoformat()
    except ValueError:
        return None


def detect_format(sample_lines: list[str]) -> Optional[str]:
    # Windows Event Viewer export: tab-separated header row with "Level" and a date column
    if sample_lines and "\t" in sample_lines[0]:
        headers = [h.strip().lower() for h in sample_lines[0].split("\t")]
        if "level" in headers and any("date" in h for h in headers):
            return "windows"
    
    best_name: Optional[str] = None
    best_hits = 0
    for name, rx in PATTERNS:
        hits = sum(1 for ln in sample_lines if rx.match(ln))
        if hits > best_hits:
            best_name, best_hits = name, hits
    return best_name


def _normalize_level(raw: str) -> str:
    u = raw.upper()
    return LEVEL_ALIAS.get(u, u)


def _parse_windows(text: str) -> list[dict]:
    """Parse Windows Event Viewer logs (tab-separated with multi-line messages)"""
    lines = text.splitlines()
    entries: list[dict] = []
    
    # Skip header row
    if not lines:
        return entries
    
    # Check if first line is a header
    if "\t" in lines[0] and "level" in lines[0].lower():
        lines = lines[1:]
    
    i = 0
    line_no = 1
    while i < len(lines):
        line = lines[i]
        if not line.strip():
            i += 1
            line_no += 1
            continue
        
        # Split by tab
        parts = line.split("\t")
        
        # Windows format: Level, Date and Time, Source, Event ID, Task Category, Message
        # Check if this is a new entry (has at least 6 tab-separated fields)
        if len(parts) >= 6:
            level = parts[0].strip()
            ts = parts[1].strip()
            source = parts[2].strip()
            event_id = parts[3].strip()
            task_category = parts[4].strip()
            message = parts[5].strip().strip('"') if len(parts) > 5 else ""
            
            # Handle multi-line messages (next lines that don't have tabs or have fewer fields)
            j = i + 1
            while j < len(lines):
                next_line = lines[j]
                # If next line is empty, skip it
                if not next_line.strip():
                    j += 1
                    line_no += 1
                    continue
                # If next line looks like a new entry (has tabs and starts with a known level), stop
                next_parts = next_line.split("\t")
                if len(next_parts) >= 6 and _normalize_level(next_parts[0].strip()) in KNOWN_LEVELS:
                    break
                # Otherwise, append to message
                message += "\n" + next_line.strip('"')
                j += 1
                line_no += 1
            
            entries.append({
                "line_no": line_no,
                "ts": normalize_windows_ts(ts),
                "level": _normalize_level(level),
                "message": message,
                "raw": line,
                "source": source,
                "event_id": event_id,
                "task_category": task_category,
            })
            
            i = j
        else:
            # This is a continuation line without tabs - skip it (already handled above)
            i += 1
            line_no += 1
    
    return entries


def parse(text: str, format: Optional[str] = None) -> tuple[Optional[str], list[dict]]:
    lines = text.splitlines()
    sample = [ln for ln in lines[:100] if ln.strip()]
    
    if format and format != "auto":
        fmt = format
    else:
        fmt = detect_format(sample)
    
    # Handle Windows Event Viewer format specially
    if fmt == "windows":
        entries = _parse_windows(text)
        return fmt, entries
    
    rx = dict(PATTERNS).get(fmt) if fmt else None

    entries: list[dict] = []
    for i, raw in enumerate(lines, start=1):
        if not raw.strip():
            continue
        m = rx.match(raw) if rx else None
        if m:
            entries.append({
                "line_no": i,
                "ts": normalize_ts(m["ts"]),
                "level": _normalize_level(m["level"]),
                "message": m["msg"].rstrip(),
                "raw": raw,
            })
            continue
        h = HEURISTIC.search(raw)
        if h:
            entries.append({
                "line_no": i,
                "ts": None,
                "level": _normalize_level(h["level"]),
                "message": raw.strip(),
                "raw": raw,
            })
        else:
            entries.append({
                "line_no": i, "ts": None, "level": None,
                "message": None, "raw": raw,
            })
    return fmt, entries
