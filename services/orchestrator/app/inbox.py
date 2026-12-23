from __future__ import annotations

import hashlib
from pathlib import Path
from threading import Event, Lock, Thread
from typing import Callable


MAX_LOCAL_INBOX_FILE_BYTES = 65536
ALLOWED_LOCAL_INBOX_SUFFIXES = frozenset({".txt", ".md", ".eml"})


class LocalInboxFolderWatcher:
    """Poll a local drop folder and ingest bounded UTF-8 text without changing source files."""

    def __init__(
        self,
        directory: Path,
        ingest: Callable[[str, str, str], bool],
        record_error: Callable[[str], None],
    ) -> None:
        self.directory = Path(directory).expanduser().resolve()
        self.ingest = ingest
        self.record_error = record_error
        self._lock = Lock()
        self._reported_errors: set[tuple[str, int, int, str]] = set()
        self._stop_event = Event()
        self._thread: Thread | None = None

    def start(self, interval_seconds: float = 5.0) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._thread = Thread(target=self._run, args=(interval_seconds,), name="daimon-local-inbox", daemon=True)
        self._thread.start()

    def stop(self, timeout_seconds: float = 1.0) -> None:
        self._stop_event.set()
        if self._thread is not None:
            self._thread.join(timeout_seconds)
            self._thread = None

    def _run(self, interval_seconds: float) -> None:
        while not self._stop_event.is_set():
            self.scan_once()
            self._stop_event.wait(interval_seconds)

    def _report_once(self, path: Path, size: int, modified_ns: int, code: str) -> None:
        signature = (path.name, size, modified_ns, code)
        if signature in self._reported_errors:
            return
        self._reported_errors.add(signature)
        self.record_error(code)

    def scan_once(self) -> dict[str, int]:
        result = {"imported": 0, "duplicates": 0, "skipped": 0}
        with self._lock:
            try:
                self.directory.mkdir(parents=True, exist_ok=True)
                candidates = sorted(self.directory.iterdir(), key=lambda path: path.name.casefold())
            except OSError:
                self.record_error("Não foi possível acessar a pasta de entrada local configurada.")
                result["skipped"] += 1
                return result

            for path in candidates:
                if path.suffix.casefold() not in ALLOWED_LOCAL_INBOX_SUFFIXES:
                    continue
                if path.is_symlink() or not path.is_file():
                    result["skipped"] += 1
                    continue
                try:
                    before = path.stat()
                    if before.st_size < 1 or before.st_size > MAX_LOCAL_INBOX_FILE_BYTES:
                        self._report_once(path, before.st_size, before.st_mtime_ns, "Arquivo de entrada fora do limite de 1 a 64 KiB; original preservado.")
                        result["skipped"] += 1
                        continue
                    content = path.read_bytes()
                    after = path.stat()
                    if before.st_size != after.st_size or before.st_mtime_ns != after.st_mtime_ns:
                        result["skipped"] += 1
                        continue
                    try:
                        text = content.decode("utf-8")
                    except UnicodeDecodeError:
                        self._report_once(path, after.st_size, after.st_mtime_ns, "Arquivo de entrada não é UTF-8 válido; original preservado.")
                        result["skipped"] += 1
                        continue
                    digest = hashlib.sha256(content).hexdigest()
                    created = self.ingest(path.name, text, digest)
                    result["imported" if created else "duplicates"] += 1
                except OSError:
                    result["skipped"] += 1
                    self._report_once(path, 0, 0, "Não foi possível ler um arquivo da pasta de entrada local; original preservado.")
        return result
