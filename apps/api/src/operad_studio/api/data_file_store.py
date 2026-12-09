"""Store project data files on disk with their metadata in ``app.db``."""

from __future__ import annotations

import hashlib
import uuid
from collections.abc import Callable
from contextlib import suppress
from datetime import UTC, datetime
from pathlib import Path
from typing import BinaryIO, TextIO

from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from operad_studio.api.db import SessionLocal
from operad_studio.api.errors import UnknownProjectError
from operad_studio.api.models import DataFile, PipelineRun, Project
from operad_studio.api.schemas import DataFileInfo
from operad_studio.api.timestamps import as_utc
from operad_studio.paths import get_paths
from operad_studio.status import RunStatus


class DuplicateDataFileNameError(Exception):
    """Raised when a project already has a data file with the same name."""


class DataFileNotFoundError(Exception):
    """Raised when a file row or its bytes do not exist."""


class DataFileIntegrityError(Exception):
    """Raised when a stored file no longer matches its recorded checksum."""


class DataFileHasActiveRunsError(Exception):
    """Raised when a file belongs to a project with a run in progress."""


class DataFileStore:
    """Write project files under ``<home>/data/files`` and index them in SQLite.

    A row holds the name, size, checksum, and a path relative to that root;
    the bytes live on disk. ``root`` and ``session_factory`` are injectable so
    tests can use a throwaway directory and database.
    """

    def __init__(
        self,
        session_factory: Callable[[], Session] = SessionLocal,
        root: Path | None = None,
    ) -> None:
        self._sessions = session_factory
        self._root = root

    @property
    def root(self) -> Path:
        """Directory holding the file contents."""
        return self._root if self._root is not None else get_paths().data / "files"

    def _path(self, row: DataFile) -> Path:
        return self.root / row.project_id / row.id

    def save(self, project_id: str, name: str, data: bytes) -> DataFileInfo:
        """Write ``data`` for a project and return its stored metadata."""
        stripped = name.strip()
        if not stripped:
            raise ValueError("data file name cannot be blank")
        row = DataFile(
            id=uuid.uuid4().hex,
            project_id=project_id,
            name=stripped,
            path="",  # filled in below, once the id exists
            size=len(data),
            checksum=hashlib.sha256(data).hexdigest(),
            created_at=datetime.now(UTC),
        )
        path = self._path(row)
        row.path = f"{project_id}/{row.id}"
        try:
            with self._sessions() as session:
                if session.get(Project, project_id) is None:
                    raise UnknownProjectError(project_id)
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(data)
                session.add(row)
                try:
                    session.commit()
                except IntegrityError as error:
                    session.rollback()
                    raise DuplicateDataFileNameError(stripped) from error
        except Exception:
            # The path holds a fresh uuid that nothing else references yet, so
            # removing it is safe even when the write itself was interrupted
            # halfway and left a partial file behind.
            with suppress(OSError):
                path.unlink(missing_ok=True)
            raise
        return self._info(row)

    def save_unique(self, project_id: str, name: str, data: bytes) -> DataFileInfo:
        """Save under the requested name or the first available numbered variant."""
        existing = {file.name for file in self.list(project_id)}
        candidate = name.strip()
        filename = Path(candidate)
        number = 2
        while True:
            if candidate not in existing:
                try:
                    return self.save(project_id, candidate, data)
                except DuplicateDataFileNameError:
                    # Another writer may claim the name after the list was read.
                    pass
            candidate = f"{filename.stem} ({number}){filename.suffix}"
            number += 1

    def list(
        self, project_id: str, *, limit: int | None = None, offset: int = 0
    ) -> list[DataFileInfo]:
        """Return a project's files oldest first."""
        with self._sessions() as session:
            if session.get(Project, project_id) is None:
                raise UnknownProjectError(project_id)
            rows = session.scalars(
                select(DataFile)
                .where(DataFile.project_id == project_id)
                .order_by(DataFile.created_at, DataFile.id)
                .offset(offset)
                .limit(limit)
            ).all()
            return [self._info(row) for row in rows]

    def get(self, file_id: str) -> DataFileInfo | None:
        """Return the metadata for one file, or ``None`` if it is unknown."""
        with self._sessions() as session:
            row = session.get(DataFile, file_id)
            return self._info(row) if row is not None else None

    def delete(self, file_id: str) -> bool:
        """Delete one file's metadata and local bytes."""
        with self._sessions() as session:
            session.execute(text("BEGIN IMMEDIATE"))
            row = session.get(DataFile, file_id)
            if row is None:
                return False
            active_run = session.scalar(
                select(PipelineRun.id)
                .where(
                    PipelineRun.project_id == row.project_id,
                    PipelineRun.status.in_((RunStatus.PENDING, RunStatus.RUNNING)),
                )
                .limit(1)
            )
            if active_run is not None:
                raise DataFileHasActiveRunsError(file_id)
            path = self._path(row)
            session.delete(row)
            session.commit()
        path.unlink(missing_ok=True)
        with suppress(OSError):
            path.parent.rmdir()
        return True

    def remove_project_bytes(self, project_id: str, file_ids: list[str]) -> None:
        """Remove file bytes after a project and its metadata have been deleted."""
        project_directory = self.root / project_id
        for file_id in file_ids:
            if len(file_id) == 32 and all(character in "0123456789abcdef" for character in file_id):
                (project_directory / file_id).unlink(missing_ok=True)
        with suppress(OSError):
            project_directory.rmdir()

    def _stored_file(self, file_id: str) -> DataFile:
        with self._sessions() as session:
            row = session.get(DataFile, file_id)
            if row is None:
                raise DataFileNotFoundError(file_id)
            return row

    def open_binary(self, file_id: str) -> BinaryIO:
        """Open stored bytes for inspection by a dataset reader."""
        try:
            return self._path(self._stored_file(file_id)).open("rb")
        except FileNotFoundError:
            raise DataFileNotFoundError(file_id) from None

    def open_text_preview(self, file_id: str) -> TextIO:
        try:
            return self._path(self._stored_file(file_id)).open(
                encoding="utf-8-sig", errors="replace", newline=""
            )
        except FileNotFoundError:
            raise DataFileNotFoundError(file_id) from None

    def read(
        self, file_id: str, *, limit: int | None = None, expected_checksum: str | None = None
    ) -> bytes:
        """Read a preview prefix, or read and verify the full file."""
        row = self._stored_file(file_id)
        if expected_checksum is not None and row.checksum != expected_checksum:
            raise DataFileIntegrityError(file_id)
        path = self._path(row)
        try:
            if limit is not None:
                with path.open("rb") as file:
                    return file.read(limit)
            data = path.read_bytes()
        except FileNotFoundError:
            raise DataFileNotFoundError(file_id) from None
        if hashlib.sha256(data).hexdigest() != row.checksum:
            raise DataFileIntegrityError(file_id)
        return data

    def verified_checksum(self, file_id: str, *, project_id: str | None) -> str:
        """Verify the current file without loading it all into memory."""
        row = self._stored_file(file_id)
        if project_id is not None and row.project_id != project_id:
            raise DataFileNotFoundError(file_id)
        try:
            with self._path(row).open("rb") as file:
                checksum = hashlib.file_digest(file, "sha256").hexdigest()
        except FileNotFoundError:
            raise DataFileNotFoundError(file_id) from None
        if checksum != row.checksum:
            raise DataFileIntegrityError(file_id)
        return checksum

    @staticmethod
    def _info(row: DataFile) -> DataFileInfo:
        return DataFileInfo(
            id=row.id,
            project_id=row.project_id,
            name=row.name,
            size=row.size,
            checksum=row.checksum,
            created_at=as_utc(row.created_at),
        )
