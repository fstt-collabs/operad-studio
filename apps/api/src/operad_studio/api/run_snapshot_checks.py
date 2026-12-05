"""Compare a saved run's dependencies against the current installation."""

import hashlib

from operad_studio.api.data_file_store import DataFileIntegrityError
from operad_studio.artifacts.errors import ArtifactIntegrityError, ArtifactNotFoundError
from operad_studio.blocks.context import BlockContext
from operad_studio.blocks.registry import BlockRegistry
from operad_studio.issues import ValidationIssue
from operad_studio.runs.snapshots import RunSnapshot, SnapshotInput


def check_block_versions(snapshot: RunSnapshot, registry: BlockRegistry) -> list[ValidationIssue]:
    issues = []
    for instance in snapshot.definition.blocks:
        expected = snapshot.block_versions[instance.block]
        if instance.block not in registry:
            issues.append(
                ValidationIssue(
                    code="snapshot_block_missing",
                    block=instance.id,
                    message=f"Block {instance.block!r} ({expected}) is unavailable.",
                )
            )
            continue
        actual = registry.get(instance.block).version
        if actual != expected:
            issues.append(
                ValidationIssue(
                    code="snapshot_block_changed",
                    block=instance.id,
                    message=f"Block {instance.block!r} changed from {expected} to {actual}.",
                )
            )
    return issues


def check_input(dependency: SnapshotInput, context: BlockContext) -> ValidationIssue | None:
    label = f"{dependency.kind.replace('_', ' ').capitalize()} {dependency.id!r}"
    try:
        data = (
            context.read_data_file(dependency.id)
            if dependency.kind == "data_file"
            else context.read_artifact(dependency.id)
        )
    except (FileNotFoundError, ArtifactNotFoundError):
        return ValidationIssue(
            code="snapshot_input_missing", block=dependency.block, message=f"{label} is missing."
        )
    except (DataFileIntegrityError, ArtifactIntegrityError):
        return ValidationIssue(
            code="snapshot_input_changed",
            block=dependency.block,
            message=f"{label} failed checksum verification.",
        )
    except OSError:
        return ValidationIssue(
            code="snapshot_input_unreadable",
            block=dependency.block,
            message=f"{label} could not be read.",
        )
    if hashlib.sha256(data).hexdigest() != dependency.checksum:
        return ValidationIssue(
            code="snapshot_input_changed",
            block=dependency.block,
            message=f"{label} differs from the input recorded by this run.",
        )
    return None
