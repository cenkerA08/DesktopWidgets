"""What's new after an update, read without a network request.

The build bundles release_notes.json with this version's notes and the notes
of earlier versions ("history"), so someone who skipped an update sees what
every version since their last one brought, newest first. The bundled notes
win over the copy the updater saved from GitHub: they are the source of truth.
"""
import json
import sys
from pathlib import Path


def _version_key(version: str) -> tuple:
    try:
        return tuple(int(part) for part in str(version).split('.'))
    except ValueError:
        return ()


def _read(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding='utf-8'))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def all_notes(data_dir) -> dict:
    """version -> notes text, from the saved copy and then the bundle (which wins)."""
    from desktop_widgets.version import CHANGELOG
    bundle = Path(getattr(sys, '_MEIPASS', Path(__file__).resolve().parents[2]))
    notes = {version: '\n'.join(lines) for version, lines in CHANGELOG.items() if lines}
    for data in (_read(Path(data_dir) / 'release_notes.json'), _read(bundle / 'release_notes.json')):
        for entry in data.get('history') or []:
            if isinstance(entry, dict) and isinstance(entry.get('body'), str) and entry['body'].strip():
                notes[str(entry.get('version'))] = entry['body'].strip()
        if isinstance(data.get('body'), str) and data['body'].strip() and data.get('version'):
            notes[str(data['version'])] = data['body'].strip()
    return notes


def load_notes(version, data_dir, since: str = ''):
    """Lines for "What's new": this version's notes, or, when updating from an
    older version (`since`), every version after it up to this one."""
    notes = all_notes(data_dir)
    current, previous = _version_key(version), _version_key(since)
    if previous and current:
        versions = sorted((v for v in notes if previous < _version_key(v) <= current),
                          key=_version_key, reverse=True)
    else:
        versions = [version] if version in notes else []
    if len(versions) <= 1:
        return notes[versions[0]].splitlines() if versions else []
    lines = []
    for v in versions:
        body = [line for line in notes[v].splitlines() if not line.startswith('# ')]
        lines += [f"# What's new in {v}"] + body + [""]
    return lines
