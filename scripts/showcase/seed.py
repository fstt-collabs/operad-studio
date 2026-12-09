"""Populate the showcase using the same stores and execution services as the API."""

from collections.abc import Iterator
from contextlib import contextmanager

from operad_studio.api.data_file_store import DataFileStore
from operad_studio.api.db import SessionLocal
from operad_studio.api.pipeline_store import PipelineStore
from operad_studio.api.project_store import ProjectStore
from operad_studio.api.run_store import RunStore
from operad_studio.artifacts.store import ArtifactStore
from operad_studio.blocks import builtin_registry, builtin_runner_registry
from operad_studio.blocks.context import BlockContext
from operad_studio.pipelines import PipelineExecutor, PipelineManager
from operad_studio.runs.supervisor import RunSupervisor

from scripts.showcase import (
    bike_sharing,
    defective,
    delivery,
    digits,
    empty,
    energy,
    iris,
    test_blocks,
)
from scripts.showcase.examples import Example
from scripts.showcase.home import ShowcaseError
from scripts.showcase.reconcile import Records
from scripts.showcase.runs import CompletedExample, ExampleRuns, validate


class Showcase:
    def __init__(
        self, records: Records, manager: PipelineManager, runs: ExampleRuns
    ) -> None:
        self.records = records
        self.manager = manager
        self.runs = runs

    def save(self, project_id: str, example: Example) -> CompletedExample | None:
        wired = validate(example, self.manager)
        saved = self.records.pipeline(project_id, example.definition)
        if wired is None:
            print(f"  {saved.name}: invalid draft")
        elif example.status is None:
            print(f"  {saved.name}: ready to run")
        else:
            result = self.runs.complete(saved, wired, example)
            print(f"  {saved.name}: {example.status}")
            return result
        return None


@contextmanager
def _showcase() -> Iterator[Showcase]:
    data_files = DataFileStore()
    artifacts = ArtifactStore(session_factory=SessionLocal)
    projects = ProjectStore(data_files=data_files, artifacts=artifacts)
    executor = PipelineExecutor(builtin_runner_registry(), max_block_workers=1)
    supervisor = RunSupervisor(
        executor=executor,
        store=RunStore(),
        context=BlockContext(run_id="", data_files=data_files, artifacts=artifacts),
        isolate=False,
    )
    try:
        yield Showcase(
            Records(projects, data_files, PipelineStore()),
            PipelineManager(builtin_registry()),
            ExampleRuns(supervisor, artifacts),
        )
    finally:
        supervisor.shutdown(wait=True)
        executor.close()


def _energy_project(showcase: Showcase) -> None:
    project = showcase.records.project(energy.NAME)
    data = showcase.records.file(project, energy.FILE_NAME, energy.CSV)
    print(energy.NAME)
    showcase.save(project, energy.overview(data))
    fit = showcase.save(project, energy.evaluate(data))
    if fit is None:
        raise ShowcaseError("Energy training did not produce a run")
    readings = showcase.records.file(
        project, energy.PREDICTION_FILE_NAME, energy.PREDICTION_CSV
    )
    showcase.save(
        project, energy.predict(readings, fit.artifacts[("fit", "sklearn.model")])
    )
    for example in (
        energy.trends(data),
        energy.high_consumption(data),
        energy.cross_validated(data),
    ):
        showcase.save(project, example)


def _delivery_project(showcase: Showcase) -> None:
    project = showcase.records.project(delivery.NAME)
    data = showcase.records.file(project, delivery.FILE_NAME, delivery.CSV)
    print(delivery.NAME)
    for example in (
        delivery.prepare(data),
        delivery.classify(data),
        delivery.distribution(data),
        delivery.route_summary(data),
        delivery.tree_evaluation(data),
    ):
        showcase.save(project, example)


def _iris_project(showcase: Showcase) -> None:
    project = showcase.records.project(iris.NAME)
    data = showcase.records.file(project, iris.FILE_NAME, iris.csv_bytes())
    print(iris.NAME)
    for example in (
        iris.visualize(data),
        iris.export_features(data),
        iris.classify(data),
        iris.cluster(data),
        iris.compare(data),
    ):
        showcase.save(project, example)


def _bike_sharing_project(showcase: Showcase) -> None:
    project = showcase.records.project(bike_sharing.NAME)
    data = showcase.records.file(
        project, bike_sharing.FILE_NAME, bike_sharing.csv_bytes()
    )
    print(bike_sharing.NAME)
    showcase.save(project, bike_sharing.compare(data))


def _digits_project(showcase: Showcase) -> None:
    project = showcase.records.project(digits.NAME)
    training_csv, holdout_csv = digits.csv_files()
    training = showcase.records.file(project, digits.TRAIN_FILE, training_csv)
    holdout = showcase.records.file(project, digits.HOLDOUT_FILE, holdout_csv)
    print(digits.NAME)
    fit = showcase.save(project, digits.train_network(training))
    if fit is None:
        raise ShowcaseError("Digit training did not produce a run")
    showcase.save(
        project, digits.predict(holdout, fit.artifacts[("train", "torch.checkpoint")])
    )
    showcase.save(project, digits.compare(training, holdout))


def _errors_project(showcase: Showcase) -> None:
    project = showcase.records.project(defective.NAME)
    data = showcase.records.file(project, energy.FILE_NAME, energy.CSV)
    print(defective.NAME)
    for factory in (
        defective.missing_connection,
        defective.incompatible_connection,
        defective.unknown_target,
        defective.unknown_column,
        defective.unknown_filter_column,
        defective.empty_chart,
    ):
        showcase.save(project, factory(data))


def _test_project(showcase: Showcase) -> None:
    project = showcase.records.project(test_blocks.NAME)
    print(test_blocks.NAME)
    for example in (
        test_blocks.ordered_numbers(),
        test_blocks.quick_timer(),
        test_blocks.manual_timer(),
        test_blocks.mock_etl(),
        test_blocks.batch_numbers(),
        test_blocks.chained_timers(),
    ):
        showcase.save(project, example)


def seed() -> None:
    with _showcase() as showcase:
        # Empty projects first: the projects page sorts by recent activity,
        # so they fill in after the named projects instead of pushing them
        # onto the second page.
        for name in empty.NAMES:
            showcase.records.project(name)
        print(f"Prepared {len(empty.NAMES)} empty projects")
        _test_project(showcase)
        _errors_project(showcase)
        _delivery_project(showcase)
        _energy_project(showcase)
        _iris_project(showcase)
        _bike_sharing_project(showcase)
        _digits_project(showcase)
