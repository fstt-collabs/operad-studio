"""Reconcile showcase records with the application's own persistence stores."""

from operad_studio.api.data_file_store import DataFileStore
from operad_studio.api.pipeline_store import PipelineStore
from operad_studio.api.project_store import ProjectStore
from operad_studio.api.schemas import PipelineDetail
from operad_studio.pipelines.models import PipelineDefinition

from scripts.showcase.home import ShowcaseError


class Records:
    def __init__(self, projects: ProjectStore, files: DataFileStore, pipelines: PipelineStore):
        self.projects = projects
        self.files = files
        self.pipelines = pipelines
        self.project_ids = {project.name: project.id for project in projects.list()}

    def project(self, name: str) -> str:
        if name not in self.project_ids:
            self.project_ids[name] = self.projects.create(name).id
        return self.project_ids[name]
