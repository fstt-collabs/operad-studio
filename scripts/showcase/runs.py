"""Validate showcase examples and retain matching run history."""

from __future__ import annotations

from dataclasses import dataclass
from time import monotonic, sleep

from operad_studio.api.run_store import RunStore
from operad_studio.api.schemas import PipelineDetail
from operad_studio.artifacts.store import (
    ArtifactIntegrityError,
    ArtifactNotFoundError,
    ArtifactStore,
)
from operad_studio.pipelines import PipelineManager
from operad_studio.pipelines.errors import PipelineDefinitionError
from operad_studio.pipelines.models import WiredPipeline
from operad_studio.runs.models import RunRecord
from operad_studio.runs.supervisor import RunSupervisor
from operad_studio.status import RunStatus

from scripts.showcase.examples import ArtifactOutput, Example
from scripts.showcase.home import ShowcaseError


def validate(example: Example, manager: PipelineManager) -> WiredPipeline | None:
    data = example.definition.model_dump(mode="json")
    try:
        wired = manager.parse(data)
    except PipelineDefinitionError as error:
        if example.invalid is not None and isinstance(error, example.invalid):
            return None
        raise ShowcaseError(f"{example.definition.name}: {error}") from error
    if example.invalid is not None:
        raise ShowcaseError(f"{example.definition.name}: expected an invalid draft")
    report = manager.validate(data)
    if report.issues:
        messages = "; ".join(
            f"{issue.block or 'pipeline'}: {issue.message}" for issue in report.issues
        )
        raise ShowcaseError(f"{example.definition.name}: {messages}")
    return wired


def _wait_for_run(store: RunStore, run_id: str) -> RunRecord:
    deadline = monotonic() + 60
    while monotonic() < deadline:
        run = store.get(run_id)
        if run is None:
            raise ShowcaseError(f"Run {run_id} disappeared")
        if run.status not in {RunStatus.PENDING, RunStatus.RUNNING}:
            return run
        sleep(0.05)
    raise ShowcaseError(f"Run {run_id} timed out")


def _expected_outcome(run: RunRecord, example: Example) -> bool:
    if run.status != example.status:
        return False
    if example.error_contains is None:
        return True
    return any(
        example.error_contains in (block.error or "")
        for block in run.blocks
        if block.status == RunStatus.FAILED
    )


@dataclass(frozen=True)
class CompletedExample:
    run_id: str
    artifacts: dict[ArtifactOutput, str]


class ExampleRuns:
    def __init__(self, supervisor: RunSupervisor, artifacts: ArtifactStore):
        self.supervisor = supervisor
        self.store = supervisor.store
        self.artifacts = artifacts

    def _matching_result(
        self, run: RunRecord, example: Example
    ) -> CompletedExample | None:
        if not _expected_outcome(run, example):
            return None
        records = self.store.artifacts(run.id) or ()
        artifacts = {
            (artifact.block, artifact.kind): artifact.id for artifact in records
        }
        exports = {
            artifact.filename: artifact.id
            for artifact in records
            if artifact.kind == "dataset.export"
        }
        matched = {}
        for key in example.artifacts:
            if key not in artifacts:
                return None
            matched[key] = artifacts[key]
        if any(name not in exports for name in example.exports):
            return None
        for artifact_id in (
            *matched.values(),
            *(exports[name] for name in example.exports),
        ):
            try:
                self.artifacts.verified_checksum(artifact_id)
            except (ArtifactIntegrityError, ArtifactNotFoundError):
                return None
        return CompletedExample(run.id, matched)

    def _previous(
        self, saved: PipelineDetail, wired: WiredPipeline, example: Example
    ) -> CompletedExample | None:
        if example.status is None:
            raise ShowcaseError(f"{saved.name}: no seed run was requested")
        versions = {step.id: step.definition.version for step in wired.steps}
        for run_id in self.store.completed_ids(saved.id, example.status):
            snapshot = self.store.get_snapshot(run_id)
            if (
                snapshot is not None
                and snapshot.definition == saved.definition
                and snapshot.block_versions == versions
            ):
                run = self.store.get(run_id)
                if run is None:
                    continue
                result = self._matching_result(run, example)
                if result is not None:
                    return result
        return None

    def complete(
        self, saved: PipelineDetail, wired: WiredPipeline, example: Example
    ) -> CompletedExample:
        previous = self._previous(saved, wired, example)
        if previous is not None:
            return previous
        run_id = self.supervisor.start(
            wired,
            project_id=saved.project_id,
            pipeline_id=saved.id,
            definition=saved.definition,
        )
        run = _wait_for_run(self.store, run_id)
        result = self._matching_result(run, example)
        if result is None:
            errors = ", ".join(block.error for block in run.blocks if block.error)
            raise ShowcaseError(
                f"{saved.name}: run {run_id} ended as {run.status} "
                f"without the expected {example.status} result. {errors}"
            )
        return result
