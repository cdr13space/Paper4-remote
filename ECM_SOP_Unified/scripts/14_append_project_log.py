from __future__ import annotations

import os
from pathlib import Path

from _common import ensure_output_dirs, load_config
from src.utils.logbook import append_daily_markdown_log
from src.utils.io_utils import resolve_path


def main() -> None:
    config = load_config()
    ensure_output_dirs(config)

    title = os.getenv("LOG_TITLE", "").strip() or "Session Update"
    body_text = os.getenv("LOG_BODY_TEXT", "").strip()
    body_file = os.getenv("LOG_BODY_FILE", "").strip()

    if body_file:
        body = resolve_path(Path(body_file)).read_text(encoding="utf-8")
    else:
        body = body_text
    if not body.strip():
        raise ValueError("Provide LOG_BODY_TEXT or LOG_BODY_FILE to append a project log entry.")

    log_path = append_daily_markdown_log(
        logs_dir=Path(config["paths"]["project_root"]) / "logs",
        title=title,
        body=body,
    )
    print(f"Appended project log to {log_path}.")


if __name__ == "__main__":
    main()
