"""End-to-end checks for the source-only showcase command."""

from __future__ import annotations

import csv
import hashlib
import json
import os
import sqlite3
import subprocess
import sys
from contextlib import closing
from pathlib import Path
from shutil import copytree

import pytest

from operad_studio.paths import find_repo_root


def seed_command(home: Path, *args: str, env: dict[str, str] | None = None):
    root = find_repo_root()
    assert root is not None
    return subprocess.run(
        [sys.executable, "-m", "scripts.seed_showcase", "--home", str(home), *args],
        cwd=root,
        env=env,
        check=False,
        capture_output=True,
        text=True,
        timeout=120,
    )


def query(home: Path, sql: str, *params: object) -> list[sqlite3.Row]:
    with closing(sqlite3.connect(home / "data" / "app.db")) as connection:
        connection.row_factory = sqlite3.Row
        return connection.execute(sql, params).fetchall()


@pytest.fixture(scope="module")
def seeded_home(tmp_path_factory: pytest.TempPathFactory) -> Path:
    home = tmp_path_factory.mktemp("showcase")
    result = seed_command(home)
    assert result.returncode == 0, result.stdout + result.stderr
    return home


def test_showcase_contains_eighteen_labeled_projects(seeded_home: Path) -> None:
    names = [row["name"] for row in query(seeded_home, "SELECT name FROM projects")]
    assert len(names) == 18
    assert all(name.startswith("Seed: ") for name in names)


def test_empty_projects_cover_the_second_projects_page(seeded_home: Path) -> None:
    names = query(
        seeded_home,
        "SELECT name FROM projects WHERE name LIKE 'Seed: Empty %' ORDER BY name",
    )
    assert [row["name"] for row in names] == [f"Seed: Empty {n:02d}" for n in range(1, 12)]


@pytest.mark.parametrize("table", ["pipelines", "data_files", "pipeline_runs"])
def test_empty_projects_have_no_related_records(seeded_home: Path, table: str) -> None:
    assert not query(
        seeded_home,
        f"""SELECT child.id FROM {table} AS child
            JOIN projects AS project ON child.project_id = project.id
            WHERE project.name LIKE 'Seed: Empty %'""",
    )


@pytest.mark.parametrize(
    ("project", "count"),
    [
        ("Seed: Energy analysis", 6),
        ("Seed: Delivery analysis", 5),
        ("Seed: Iris analysis", 5),
        ("Seed: Bike sharing demand", 1),
        ("Seed: Handwritten digit recognition", 3),
        ("Seed: Pipeline errors", 6),
        ("Seed: Test blocks", 6),
    ],
)
def test_substantive_pipeline_counts(seeded_home: Path, project: str, count: int) -> None:
    rows = query(
        seeded_home,
        """SELECT pipeline.id FROM pipelines AS pipeline
           JOIN projects AS project ON pipeline.project_id = project.id
           WHERE project.name = ?""",
        project,
    )
    assert len(rows) == count


def test_rerun_keeps_seeded_records_and_timestamps(seeded_home: Path) -> None:
    tables = ("projects", "pipelines", "data_files", "pipeline_runs", "artifact_metadata")

    def contents(table: str) -> list[tuple]:
        rows = query(seeded_home, f"SELECT * FROM {table} ORDER BY id")
        return [tuple(row) for row in rows]

    before = {table: contents(table) for table in tables}
    second = seed_command(seeded_home)
    assert second.returncode == 0, second.stdout + second.stderr
    for table, expected in before.items():
        assert contents(table) == expected


def test_nonempty_unowned_home_is_untouched(tmp_path: Path) -> None:
    original = tmp_path / "private.txt"
    original.write_text("private data", encoding="utf-8")
    result = seed_command(tmp_path)
    assert result.returncode == 1
    assert "empty showcase directory" in result.stderr
    assert list(tmp_path.iterdir()) == [original]
    assert original.read_text(encoding="utf-8") == "private data"


def test_home_environment_points_at_the_target_instead_of_real_data(
    tmp_path_factory: pytest.TempPathFactory,
) -> None:
    tmp_path = tmp_path_factory.mktemp("iso")
    original = tmp_path / "private-home"
    private_file = original / "data" / "app.db"
    private_file.parent.mkdir(parents=True)
    private_file.write_bytes(b"private database")
    outside = tmp_path / "outside"
    env = {
        **os.environ,
        "OPERAD_STUDIO_HOME": str(original),
        "DATABASE_URL": f"sqlite:///{private_file.as_posix()}",
        "OPERAD_STUDIO_DATA_DIR": str(outside / "data"),
        "OPERAD_STUDIO_OUTPUTS_DIR": str(outside / "outputs"),
        "OPERAD_STUDIO_CONFIG_DIR": str(outside / "config"),
    }
    target = tmp_path / "showcase"
    result = seed_command(target, env=env)
    assert result.returncode == 0, result.stdout + result.stderr
    assert private_file.read_bytes() == b"private database"
    assert not outside.exists()
    assert query(target, "SELECT COUNT(*) FROM projects")[0][0] == 18


@pytest.mark.parametrize(
    ("pipeline", "statuses"),
    [
        ("Energy overview", ["succeeded"]),
        ("Evaluate an energy predictor", ["succeeded"]),
        ("Reuse the energy predictor", ["succeeded"]),
        ("Energy trends and correlations", ["succeeded"]),
        ("Inspect high-consumption readings", ["succeeded"]),
        ("Cross-validate an energy model", ["succeeded"]),
        ("Scale delivery features", ["succeeded"]),
        ("Classify late deliveries", ["succeeded"]),
        ("Delivery distance distribution", ["succeeded"]),
        ("Summarize delivery routes", ["succeeded"]),
        ("Evaluate a delivery decision tree", ["succeeded"]),
        ("Classify Iris species", ["succeeded"]),
        ("Compare Iris classifiers", ["succeeded"]),
        ("Cluster Iris measurements", ["succeeded"]),
        ("Compare daily bike rental models", ["succeeded"]),
        ("Compare digit classifiers after PCA", ["succeeded"]),
        ("Train a digit recognition network", ["succeeded"]),
        ("Score held-out digits from a checkpoint", ["succeeded"]),
        ("Explore Iris measurements", ["succeeded"]),
        ("Export selected Iris features", ["succeeded"]),
        ("Missing required connection", []),
        ("Incompatible connection", []),
        ("Unknown training target", ["failed"]),
        ("Unknown chart column", ["failed"]),
        ("Unknown filter column", ["failed"]),
        ("Chart an empty result", ["failed"]),
        ("Collect ordered numbers", ["succeeded"]),
        ("Quick pass-through timer", ["succeeded"]),
        ("Long timer for cancellation", []),
        ("Mock source transform and sink", ["succeeded"]),
        ("Collect a batch of measurements", ["succeeded"]),
        ("Chain timer stages", ["succeeded"]),
    ],
)
def test_pipeline_run_history(seeded_home: Path, pipeline: str, statuses: list[str]) -> None:
    rows = query(
        seeded_home,
        """SELECT run.status, run.finished_at FROM pipeline_runs AS run
           JOIN pipelines AS pipeline ON pipeline.id = run.pipeline_id
           WHERE pipeline.name = ?""",
        pipeline,
    )
    assert [row["status"] for row in rows] == statuses
    assert all(row["finished_at"] is not None for row in rows)


@pytest.mark.parametrize(
    ("pipeline", "block", "kind"),
    [
        ("Energy overview", "scatter", "plot"),
        ("Energy overview", "histogram", "plot"),
        ("Evaluate an energy predictor", "fit", "sklearn.model"),
        ("Evaluate an energy predictor", "residuals", "plot"),
        ("Classify late deliveries", "fit", "sklearn.model"),
        ("Classify late deliveries", "matrix", "plot"),
        ("Delivery distance distribution", "histogram", "plot"),
        ("Energy trends and correlations", "line", "plot"),
        ("Energy trends and correlations", "correlation", "plot"),
        ("Inspect high-consumption readings", "box", "plot"),
        ("Cross-validate an energy model", "fit", "sklearn.model"),
        ("Cross-validate an energy model", "scale", "sklearn.transformer"),
        ("Summarize delivery routes", "chart", "plot"),
        ("Evaluate a delivery decision tree", "fit", "sklearn.model"),
        ("Evaluate a delivery decision tree", "importance", "plot"),
        ("Classify Iris species", "forest", "sklearn.model"),
        ("Classify Iris species", "matrix", "plot"),
        ("Cluster Iris measurements", "scatter", "plot"),
        ("Compare daily bike rental models", "residuals", "plot"),
        ("Compare digit classifiers after PCA", "matrix", "plot"),
        ("Train a digit recognition network", "train", "torch.checkpoint"),
        ("Explore Iris measurements", "correlation", "plot"),
    ],
)
def test_run_artifact_has_matching_bytes(
    seeded_home: Path, pipeline: str, block: str, kind: str
) -> None:
    rows = query(
        seeded_home,
        """SELECT artifact.id, artifact.checksum, artifact.size
           FROM artifact_metadata AS artifact
           JOIN pipeline_runs AS run ON run.id = artifact.run_id
           WHERE run.pipeline = ? AND artifact.block = ? AND artifact.kind = ?""",
        pipeline,
        block,
        kind,
    )
    assert len(rows) == 1
    artifact = rows[0]
    content = (seeded_home / "data" / "artifacts" / "objects" / artifact["id"]).read_bytes()
    assert len(content) == artifact["size"]
    assert hashlib.sha256(content).hexdigest() == artifact["checksum"]
    if kind == "plot":
        assert content.startswith(b"\x89PNG\r\n\x1a\n")


def block_record(home: Path, pipeline: str, block: str) -> sqlite3.Row:
    rows = query(
        home,
        """SELECT block.outputs, block.error, block.status FROM block_runs AS block
           JOIN pipeline_runs AS run ON run.id = block.run_id
           WHERE run.pipeline = ? AND block.block = ?""",
        pipeline,
        block,
    )
    assert len(rows) == 1
    return rows[0]


def export_path(home: Path, filename: str) -> Path:
    rows = query(
        home,
        """SELECT artifact.id FROM artifact_metadata AS artifact
           JOIN pipeline_runs AS run ON artifact.run_id = run.id
           WHERE artifact.kind = 'dataset.export' AND artifact.filename = ?
           ORDER BY run.created_at DESC LIMIT 1""",
        filename,
    )
    assert len(rows) == 1
    return home / "data" / "artifacts" / "objects" / rows[0]["id"]


def test_repeatable_port_results_follow_slot_order_and_prefix(seeded_home: Path) -> None:
    collector = block_record(seeded_home, "Collect ordered numbers", "collector")
    assert json.loads(collector["outputs"]) == {"numbers": [100, 7, 2]}


def test_short_timer_preserves_its_input(seeded_home: Path) -> None:
    timer = block_record(seeded_home, "Quick pass-through timer", "timer")
    assert json.loads(timer["outputs"]) == {"value": 42}


def test_prediction_export_scores_a_separate_unlabeled_file(seeded_home: Path) -> None:
    with export_path(seeded_home, "showcase-energy-predictions.csv").open(newline="") as file:
        predictions = list(csv.DictReader(file))
    assert len(predictions) == 8
    assert set(predictions[0]) == {"temperature", "hours", "estimated_energy"}
    assert abs(float(predictions[0]["estimated_energy"]) - 16) < 4
    inputs = query(
        seeded_home,
        """SELECT run.pipeline, file.name FROM run_inputs AS input
           JOIN pipeline_runs AS run ON run.id = input.run_id
           JOIN data_files AS file ON file.id = input.resource_id
           WHERE run.pipeline IN ('Evaluate an energy predictor', 'Reuse the energy predictor')""",
    )
    assert {row["pipeline"]: row["name"] for row in inputs} == {
        "Evaluate an energy predictor": "energy.csv",
        "Reuse the energy predictor": "energy-new-readings.csv",
    }


def test_energy_cross_validation_scores_all_folds(seeded_home: Path) -> None:
    metrics = block_record(seeded_home, "Cross-validate an energy model", "metrics")
    values = json.loads(metrics["outputs"])["metrics"]["values"]
    assert values["successful_folds"] == 3
    assert values["failed_folds"] == 0
    assert 0 < values["mean_absolute_error_mean"] < 5


def test_transform_export_changes_features_but_keeps_labels(seeded_home: Path) -> None:
    with export_path(seeded_home, "showcase-deliveries-scaled.csv").open(newline="") as file:
        rows = list(csv.DictReader(file))
    assert len(rows) == 12
    assert {row["late"] for row in rows} == {"0", "1"}
    for column in ("distance_km", "load_kg"):
        assert abs(sum(float(row[column]) for row in rows)) < 1e-8


def test_iris_export_contains_selected_real_dataset_features(seeded_home: Path) -> None:
    with export_path(seeded_home, "showcase-iris-features.csv").open(newline="") as file:
        rows = list(csv.DictReader(file))
    assert len(rows) == 150
    assert set(rows[0]) == {"sepal length (cm)", "petal length (cm)", "target"}
    assert rows[0] == {
        "sepal length (cm)": "5.1",
        "petal length (cm)": "1.4",
        "target": "setosa",
    }


def test_iris_dataset_has_its_own_project(seeded_home: Path) -> None:
    rows = query(
        seeded_home,
        """SELECT project.name FROM data_files AS file
           JOIN projects AS project ON project.id = file.project_id
           WHERE file.name = 'iris.csv'""",
    )
    assert [row["name"] for row in rows] == ["Seed: Iris analysis"]


def test_iris_comparison_exports_ranked_cross_validation_scores(seeded_home: Path) -> None:
    with export_path(seeded_home, "showcase-iris-model-ranking.csv").open(newline="") as file:
        ranking = list(csv.DictReader(file))
    assert len(ranking) == 3
    assert {row["candidate"] for row in ranking} == {
        "Logistic regression",
        "Decision tree",
        "Random forest",
    }
    assert {row["metric"] for row in ranking} == {"f1_macro"}
    assert {row["successful_folds"] for row in ranking} == {"5"}
    assert {row["failed_folds"] for row in ranking} == {"0"}
    assert all(float(row["score_std"]) >= 0 for row in ranking)
    scores = [float(row["score"]) for row in ranking]
    assert all(0.8 < score <= 1 for score in scores)
    assert scores == sorted(scores, reverse=True)
    assert [int(row["rank"]) for row in ranking] == [scores.index(score) + 1 for score in scores]


def test_iris_clustering_exports_a_projection_and_assignment(seeded_home: Path) -> None:
    with export_path(seeded_home, "showcase-iris-clusters.csv").open(newline="") as file:
        rows = list(csv.DictReader(file))
    assert len(rows) == 150
    assert set(rows[0]) == {"target", "pca0", "pca1", "cluster"}
    assert {row["cluster"] for row in rows} == {"0", "1", "2"}


def test_bike_comparison_excludes_target_components_and_ranks_by_holdout_error(
    seeded_home: Path,
) -> None:
    split = block_record(seeded_home, "Compare daily bike rental models", "split")
    outputs = json.loads(split["outputs"])
    assert outputs["train"]["rows"] == 548
    assert outputs["test"]["rows"] == 183
    assert {"registered", "casual"}.isdisjoint(outputs["train"]["columns"])
    with export_path(seeded_home, "showcase-bike-demand-ranking.csv").open(newline="") as file:
        rows = list(csv.DictReader(file))
    assert {row["candidate"] for row in rows} == {
        "Linear regression",
        "Gradient boosting",
        "Random forest",
    }
    assert {row["metric"] for row in rows} == {"mean_absolute_error"}
    scores = [float(row["score"]) for row in rows]
    assert scores == sorted(scores)
    assert all(score > 0 for score in scores)


def test_digits_use_disjoint_training_and_holdout_images(seeded_home: Path) -> None:
    training = block_record(seeded_home, "Train a digit recognition network", "source")
    assert json.loads(training["outputs"])["data"]["rows"] == 1437
    (file,) = query(
        seeded_home, "SELECT project_id, id FROM data_files WHERE name = 'digits-training.csv'"
    )
    path = seeded_home / "data" / "files" / file["project_id"] / file["id"]
    with path.open(newline="") as source:
        training_ids = {row["image_id"] for row in csv.DictReader(source)}
    with export_path(seeded_home, "showcase-digits-ranking.csv").open(newline="") as file:
        ranks = list(csv.DictReader(file))
    assert {row["candidate"] for row in ranks} == {"RBF SVM", "Random forest"}
    assert all(float(row["score"]) > 0.9 for row in ranks)
    with export_path(seeded_home, "showcase-digits-predictions.csv").open(newline="") as file:
        rows = list(csv.DictReader(file))
    scored_ids = {row["image_id"] for row in rows}
    assert len(rows) == len(scored_ids) == 360
    assert training_ids.isdisjoint(scored_ids)
    assert {int(row["digit"]) for row in rows} == set(range(10))
    correct = sum(row["digit"] == row["predicted_digit"] for row in rows)
    assert correct / len(rows) > 0.9


@pytest.mark.parametrize(
    ("training", "prediction"),
    [
        ("Evaluate an energy predictor", "Reuse the energy predictor"),
        ("Train a digit recognition network", "Score held-out digits from a checkpoint"),
    ],
)
def test_reused_model_is_recorded_as_a_run_input(
    seeded_home: Path, training: str, prediction: str
) -> None:
    rows = query(
        seeded_home,
        """SELECT artifact.checksum AS original, input.checksum AS consumed
           FROM run_inputs AS input
           JOIN artifact_metadata AS artifact ON artifact.id = input.resource_id
           JOIN pipeline_runs AS prediction ON prediction.id = input.run_id
           JOIN pipeline_runs AS training ON training.id = artifact.run_id
           WHERE input.kind = 'artifact'
             AND prediction.pipeline = ?
             AND training.pipeline = ?""",
        prediction,
        training,
    )
    assert len(rows) == 1
    assert rows[0]["original"] == rows[0]["consumed"]


def test_seed_runs_store_their_graph_and_block_versions(seeded_home: Path) -> None:
    rows = query(
        seeded_home,
        """SELECT snapshot.definition, snapshot.block_versions, pipeline.definition AS saved
           FROM pipeline_runs AS run
           JOIN pipelines AS pipeline ON pipeline.id = run.pipeline_id
           LEFT JOIN run_snapshots AS snapshot ON snapshot.run_id = run.id""",
    )
    assert len(rows) == 29
    for row in rows:
        definition = json.loads(row["definition"])
        assert definition == json.loads(row["saved"])
        assert set(json.loads(row["block_versions"])) == {
            block["id"] for block in definition["blocks"]
        }


@pytest.mark.parametrize(
    ("pipeline", "block", "column"),
    [
        ("Unknown training target", "fit", "missing_target"),
        ("Unknown chart column", "histogram", "missing_column"),
    ],
)
def test_seeded_failures_report_the_bad_column(
    seeded_home: Path, pipeline: str, block: str, column: str
) -> None:
    record = block_record(seeded_home, pipeline, block)
    assert record["status"] == "failed"
    assert column in record["error"]
    events = query(
        seeded_home,
        """SELECT event.payload FROM run_events AS event
           JOIN pipeline_runs AS run ON run.id = event.run_id
           WHERE run.pipeline = ? AND event.block = ? AND event.kind = 'block_failed'""",
        pipeline,
        block,
    )
    assert len(events) == 1
    issue = json.loads(events[0]["payload"])["issue"]
    assert issue["block"] == block
    assert column in issue["message"]


def test_verified_database_is_at_the_clean_migration_head(seeded_home: Path) -> None:
    assert query(seeded_home, "PRAGMA quick_check")[0][0] == "ok"
    assert not query(seeded_home, "PRAGMA foreign_key_check")
    assert [row[0] for row in query(seeded_home, "SELECT version_num FROM alembic_version")] == [
        "0012_artifact_retention"
    ]


def test_seed_repairs_missing_outputs_without_replacing_pipeline_ids(
    seeded_home: Path, tmp_path_factory: pytest.TempPathFactory
) -> None:
    home = tmp_path_factory.mktemp("fix")
    copytree(seeded_home, home, dirs_exist_ok=True)
    pipeline_ids = [row[0] for row in query(home, "SELECT id FROM pipelines ORDER BY id")]
    old_model = query(
        home,
        """SELECT artifact.id FROM artifact_metadata AS artifact
           JOIN pipeline_runs AS run ON artifact.run_id = run.id
           WHERE artifact.block = 'fit' AND artifact.kind = 'sklearn.model'
             AND run.pipeline = 'Evaluate an energy predictor'""",
    )[0][0]
    (home / "data" / "artifacts" / "objects" / old_model).unlink()
    export = export_path(home, "showcase-deliveries-scaled.csv")
    export.unlink()

    result = seed_command(home)
    assert result.returncode == 0, result.stdout + result.stderr
    assert pipeline_ids == [row[0] for row in query(home, "SELECT id FROM pipelines ORDER BY id")]
    new_export = export_path(home, "showcase-deliveries-scaled.csv")
    assert new_export != export
    assert new_export.is_file()
    saved = query(
        home, "SELECT definition FROM pipelines WHERE name = 'Reuse the energy predictor'"
    )
    definition = json.loads(saved[0]["definition"])
    new_model = next(
        block["config"]["artifact_id"]
        for block in definition["blocks"]
        if block["id"] == "artifact"
    )
    assert new_model != old_model
    assert (home / "data" / "artifacts" / "objects" / new_model).is_file()
