"""Log files in LOG_DIR (spec 006 AC-10, ADR 0010)."""

import json
import logging
from collections.abc import Iterator
from pathlib import Path

import pytest

from app.observability.logging import LOG_FILE_NAME, configure_logging


@pytest.fixture(autouse=True)
def restore_logging() -> Iterator[None]:
    root = logging.getLogger()
    handlers, level = root.handlers[:], root.level
    yield
    for handler in root.handlers:
        if handler not in handlers:
            handler.close()
    root.handlers[:], root.level = handlers, level


def test_without_a_directory_only_stdout(tmp_path: Path) -> None:
    configure_logging()
    handlers = logging.getLogger().handlers
    assert len(handlers) == 1
    assert isinstance(handlers[0], logging.StreamHandler)
    assert not isinstance(handlers[0], logging.FileHandler)


def test_json_lines_go_to_the_file_as_well(tmp_path: Path) -> None:
    log_dir = tmp_path / "logs"
    configure_logging("INFO", log_dir)
    logging.getLogger("test").info("document indexed", extra={"document_id": "d1"})
    for handler in logging.getLogger().handlers:
        handler.flush()
    lines = (log_dir / LOG_FILE_NAME).read_text().splitlines()
    entry = json.loads(lines[-1])
    assert entry["msg"] == "document indexed"
    assert entry["document_id"] == "d1"
    assert entry["level"] == "INFO"
    assert len(logging.getLogger().handlers) == 2  # stdout is kept


def test_the_file_is_rotated_by_size(tmp_path: Path) -> None:
    configure_logging("INFO", tmp_path, max_bytes=2_000, backups=2)
    log = logging.getLogger("test")
    for i in range(200):
        log.info("line", extra={"i": i})
    files = sorted(p.name for p in tmp_path.iterdir())
    assert files == [LOG_FILE_NAME, f"{LOG_FILE_NAME}.1", f"{LOG_FILE_NAME}.2"]
    assert all((tmp_path / f).stat().st_size <= 2_000 for f in files)
