from __future__ import annotations

from datetime import datetime
from pathlib import Path

from src.utils.io_utils import ensure_directory, resolve_path


def append_daily_markdown_log(
    logs_dir: str | Path,
    title: str,
    body: str,
    timestamp: datetime | None = None,
) -> Path:
    ts = datetime.now() if timestamp is None else timestamp
    directory = ensure_directory(logs_dir)
    daily_path = resolve_path(Path(directory) / f"{ts.date().isoformat()}.md")

    entry_lines = [
        f"## {ts.strftime('%H:%M:%S')} {title}",
        "",
        body.rstrip(),
        "",
    ]
    entry_text = "\n".join(entry_lines)

    if daily_path.exists():
        prefix = daily_path.read_text(encoding="utf-8")
        if prefix and not prefix.endswith("\n"):
            prefix += "\n"
        daily_path.write_text(prefix + "\n" + entry_text, encoding="utf-8")
    else:
        header = [
            "# ECM_SOP_Unified Daily Log",
            "",
            f"Date: {ts.date().isoformat()}",
            "",
            entry_text,
        ]
        daily_path.write_text("\n".join(header), encoding="utf-8")
    return daily_path
