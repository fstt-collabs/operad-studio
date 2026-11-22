"""Create and list projects in the application database."""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from operad_studio.api.db import SessionLocal
from operad_studio.api.models import Project
from operad_studio.api.schemas import ProjectInfo
from operad_studio.api.timestamps import as_utc


class DuplicateProjectNameError(Exception):
    """Raised when a project with the same name already exists."""


class ProjectStore:
    """Persist projects in ``app.db``.

    The store holds no state: each call opens a fresh session from the shared
    engine, so it can be used from request handlers and background work alike.
    ``session_factory`` is injectable for tests.
    """

    def __init__(self, session_factory: Callable[[], Session] = SessionLocal) -> None:
        self._sessions = session_factory

    def create(self, name: str) -> ProjectInfo:
        """Insert a new project and return its stored metadata."""
        stripped = name.strip()
        if not stripped:
            raise ValueError("project name cannot be blank")
        project = Project(id=uuid4().hex, name=stripped, created_at=datetime.now(UTC))
        with self._sessions() as session:
            session.add(project)
            try:
                session.commit()
            except IntegrityError as error:
                session.rollback()
                raise DuplicateProjectNameError(stripped) from error
        return ProjectInfo(id=project.id, name=project.name, created_at=as_utc(project.created_at))

    def list(self) -> list[ProjectInfo]:
        """Return projects oldest first, in creation order."""
        with self._sessions() as session:
            rows = session.scalars(select(Project).order_by(Project.created_at, Project.id)).all()
            return [
                ProjectInfo(id=row.id, name=row.name, created_at=as_utc(row.created_at))
                for row in rows
            ]
