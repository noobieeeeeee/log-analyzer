from app.parser import parse


def test_iso_format_detected():
    text = "\n".join([
        "2025-01-01 10:00:00,123 INFO  startup complete",
        "2025-01-01 10:00:01,456 ERROR boom: ConnectionError",
        "2025-01-01 10:00:02,789 DEBUG cache miss key=user:42",
    ])
    fmt, entries = parse(text)
    assert fmt == "iso"
    assert len(entries) == 3
    assert [e["level"] for e in entries] == ["INFO", "ERROR", "DEBUG"]
    assert entries[0]["ts"].startswith("2025-01-01T10:00:00")
    assert "startup complete" in entries[0]["message"]


def test_warn_normalized_to_warning():
    fmt, entries = parse("2025-01-01 10:00:00 WARN slow query")
    assert entries[0]["level"] == "WARNING"


def test_bracketed_format():
    text = "[2025-01-01T10:00:00] [ERROR] something broke"
    fmt, entries = parse(text)
    assert fmt == "bracketed"
    assert entries[0]["level"] == "ERROR"
    assert "something broke" in entries[0]["message"]


def test_unparsed_line_kept_with_null_fields():
    fmt, entries = parse("this is not a log line\nneither is this")
    assert fmt is None
    assert all(e["level"] is None and e["ts"] is None for e in entries)
    assert entries[0]["raw"] == "this is not a log line"


def test_blank_lines_skipped():
    text = "\n\n2025-01-01 10:00:00 INFO ok\n\n"
    fmt, entries = parse(text)
    assert len(entries) == 1
    assert entries[0]["line_no"] == 3


def test_minecraft_thread_format():
    text = "\n".join([
        "[10:23:45] [Server thread/INFO]: Starting minecraft server",
        "[10:23:46] [Server thread/WARN]: Slow tick",
        "[10:23:47] [main/ERROR]: Could not load world",
    ])
    fmt, entries = parse(text)
    assert fmt == "mc_thread"
    assert [e["level"] for e in entries] == ["INFO", "WARNING", "ERROR"]
    assert entries[0]["ts"].startswith("1970-01-01T10:23:45")
    assert "Starting minecraft server" in entries[0]["message"]


def test_minecraft_simple_format():
    text = "[10:23:45 INFO]: hi\n[10:23:46 ERROR]: bye"
    fmt, entries = parse(text)
    assert fmt == "mc_simple"
    assert [e["level"] for e in entries] == ["INFO", "ERROR"]


def test_heuristic_fallback_extracts_level_without_timestamp():
    text = "Something went ERROR here\nplain INFO message\nno level here"
    fmt, entries = parse(text)
    assert fmt is None
    assert entries[0]["level"] == "ERROR"
    assert entries[1]["level"] == "INFO"
    assert entries[2]["level"] is None


def test_explicit_format_override_skips_detection():
    text = "\n".join([
        "[10:23:45] [Server thread/INFO]: looks like minecraft",
        "[10:23:46] [Server thread/ERROR]: but parsed as iso",
    ])
    fmt, entries = parse(text, format="iso")
    assert fmt == "iso"
    assert all(e["ts"] is None for e in entries)
    assert entries[0]["level"] == "INFO"
    assert entries[1]["level"] == "ERROR"


def test_format_auto_runs_detection():
    text = "[10:23:45] [Server thread/INFO]: hi"
    fmt, _ = parse(text, format="auto")
    assert fmt == "mc_thread"


def test_severe_normalized_to_error():
    text = "[10:23:45 SEVERE]: crash"
    fmt, entries = parse(text)
    assert entries[0]["level"] == "ERROR"


def test_lowercase_levels_are_normalized():
    text = "2025-01-01 10:00:00 warn slow query\n2025-01-01 10:00:01 error boom"
    fmt, entries = parse(text)
    assert fmt == "iso"
    assert [e["level"] for e in entries] == ["WARNING", "ERROR"]


def test_windows_event_viewer_format():
    text = "\n".join([
        "Level\tDate and Time\tSource\tEvent ID\tTask Category",
        'Warning\t24-05-2026 13:28:01\tMicrosoft-Windows-WHEA-Logger\t17\tNone\t"A hardware error occurred.',
        "Component: PCI Express Root Port",
        'Secondary Device Name:"',
        'Error\t24-05-2026 13:27:38\tMicrosoft-Windows-Kernel-Power\t41\tNone\t"Reboot without clean shutdown."',
        'Information\t24-05-2026 13:27:15\tMicrosoft-Windows-WHEA-Logger\t17\tNone\t"corrected memory error"',
    ])
    fmt, entries = parse(text)
    assert fmt == "windows"
    assert len(entries) == 3
    assert [e["level"] for e in entries] == ["WARNING", "ERROR", "INFO"]
    assert entries[0]["ts"] == "2026-05-24T13:28:01"
    assert entries[0]["source"] == "Microsoft-Windows-WHEA-Logger"
    assert entries[0]["event_id"] == "17"
    assert "PCI Express Root Port" in entries[0]["message"]


def test_format_picked_by_majority():
    text = "\n".join([
        "2025-01-01 10:00:00 INFO a",
        "2025-01-01 10:00:01 INFO b",
        "[2025-01-01T10:00:02] [INFO] c",
    ])
    fmt, entries = parse(text)
    assert fmt == "iso"
    assert entries[2]["ts"] is None
    assert entries[2]["level"] == "INFO"
