"""Reconcile showcase records with the application's own persistence stores."""

from operad_studio.api.data_file_store import (
    DataFileIntegrityError,
    DataFileNotFoundError,
    DataFileStore,
)
from operad_studio.api.pipeline_store import PipelineStore
from operad_studio.api.project_store import ProjectStore
from operad_studio.api.schemas import PipelineDetail
from operad_studio.pipelines.models import PipelineDefinition

from scripts.showcase.home import ShowcaseError


class Records:
    def __init__(
        self, projects: ProjectStore, files: DataFileStore, pipelines: PipelineStore
    ):
        self.projects = projects
        self.files = files
        self.pipelines = pipelines
        self.project_ids = {project.name: project.id for project in projects.list()}

    def project(self, name: str) -> str:
        if name not in self.project_ids:
            self.project_ids[name] = self.projects.create(name).id
        return self.project_ids[name]

    def file(self, project_id: str, name: str, content: bytes) -> str:
        for file in self.files.list(project_id):
            if file.name != name:
                continue
            try:
                if self.files.read(file.id) == content:
                    return file.id
            except (DataFileIntegrityError, DataFileNotFoundError):
                pass
            raise ShowcaseError(
                f"Showcase fixture {name!r} has changed. Restore it or choose a fresh home."
            )
        return self.files.save(project_id, name, content).id

    def pipeline(
        self, project_id: str, definition: PipelineDefinition
    ) -> PipelineDetail:
        for pipeline in self.pipelines.list(project_id):
            if pipeline.name != definition.name:
                continue
            detail = self.pipelines.get(pipeline.id)
            if detail is not None and detail.definition == definition:
                return detail
            updated = self.pipelines.update(pipeline.id, definition.name, definition)
            if updated is None:
                raise ShowcaseError(
                    f"Showcase pipeline {definition.name!r} was removed during seeding"
                )
            return updated
        return self.pipelines.create(project_id, definition.name, definition)
