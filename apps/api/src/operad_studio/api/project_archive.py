"""Versioned transfer of saved project definitions and input files."""

from collections.abc import Callable
from contextlib import suppress
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from json import loads
from math import isfinite
from typing import Annotated, BinaryIO, Literal
from uuid import uuid4
from zipfile import ZIP_DEFLATED, BadZipFile, ZipFile
from zlib import error as CompressionError

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, ValidationError
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from operad_studio import __version__
from operad_studio.api.data_file_store import DataFileNotFoundError, DataFileStore
from operad_studio.api.db import SessionLocal
from operad_studio.api.errors import UnknownProjectError
from operad_studio.api.models import DataFile, Pipeline, Project
from operad_studio.api.project_store import DuplicateProjectNameError
from operad_studio.api.schemas import ProjectInfo
from operad_studio.blocks import BlockRegistry
from operad_studio.pipelines import PipelineManager
from operad_studio.pipelines.models import PipelineDefinition

ARCHIVE_FORMAT = "operad-studio/project"
ARCHIVE_VERSION = 1
MAX_ARCHIVE_BYTES = 1024**3
MAX_MANIFEST_BYTES = 8 * 1024**2
MAX_FILES = 2000
CHUNK_SIZE = 1024**2

ProjectName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
FileName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
FileId = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{32}$")]


class ArchiveError(ValueError):
    """The archive cannot be read or produced safely."""


class ArchivedFile(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: FileId
    name: FileName
    size: Annotated[int, Field(strict=True, ge=0, le=MAX_ARCHIVE_BYTES)]
    checksum: Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]

    @property
    def entry(self) -> str:
        return f"files/{self.id}"


class ArchivedPipeline(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: ProjectName
    definition: PipelineDefinition


class ProjectManifest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    format: Literal["operad-studio/project"] = ARCHIVE_FORMAT
    version: Literal[1] = ARCHIVE_VERSION
    app_version: str
    name: ProjectName
    pipelines: list[ArchivedPipeline]
    files: Annotated[list[ArchivedFile], Field(max_length=MAX_FILES)]


class ImportedProject(BaseModel):
    project: ProjectInfo
    warnings: list[str]


def _copy_verified(source: BinaryIO, destination: BinaryIO, file: ArchivedFile) -> None:
    digest = sha256()
    size = 0
    while chunk := source.read(CHUNK_SIZE):
        size += len(chunk)
        if size > file.size:
            break
        digest.update(chunk)
        destination.write(chunk)
    if size != file.size or digest.hexdigest() != file.checksum:
        raise ArchiveError(f"Data file {file.name!r} failed size or checksum verification.")


def _finite_float(value: str) -> float:
    result = float(value)
    if not isfinite(result):
        raise ValueError("non-finite JSON number")
    return result


def _read_manifest(archive: ZipFile) -> ProjectManifest:
    entries = archive.infolist()
    names = {entry.filename for entry in entries}
    if len(entries) > MAX_FILES + 1 or len(entries) != len(names):
        raise ArchiveError("The project archive contains too many entries or duplicate entries.")
    if "manifest.json" not in names:
        raise ArchiveError("This ZIP is missing manifest.json for an Operad Studio project.")
    if archive.getinfo("manifest.json").file_size > MAX_MANIFEST_BYTES:
        raise ArchiveError("The project archive manifest exceeds 8 MiB.")
    try:
        raw = loads(
            archive.read("manifest.json"), parse_float=_finite_float, parse_constant=_finite_float
        )
    except (ValueError, RecursionError) as error:
        raise ArchiveError("The project archive manifest is not valid JSON.") from error
    if not isinstance(raw, dict) or raw.get("format") != ARCHIVE_FORMAT:
        raise ArchiveError("This file is not an Operad Studio project archive.")
    version = raw.get("version")
    if type(version) is not int or version != ARCHIVE_VERSION:
        raise ArchiveError(
            f"Unsupported project archive version {str(version)[:40]}. "
            f"This app supports version {ARCHIVE_VERSION}. Use a compatible Operad Studio version."
        )
    try:
        manifest = ProjectManifest.model_validate(raw)
    except ValidationError as error:
        first = error.errors(include_input=False)[0]
        location = ".".join(map(str, first["loc"]))
        raise ArchiveError(
            f"Invalid project archive manifest at {location}: {first['msg']}"
        ) from error

    for label, values in (
        ("data file IDs", [file.id for file in manifest.files]),
        ("data file names", [file.name for file in manifest.files]),
        ("pipeline names", [pipeline.name for pipeline in manifest.pipelines]),
    ):
        if len(set(values)) != len(values):
            raise ArchiveError(f"The project archive contains duplicate {label}.")
    for file in manifest.files:
        if file.entry not in names or archive.getinfo(file.entry).file_size != file.size:
            raise ArchiveError(
                f"Data file {file.name!r} is missing from the archive or has the wrong size."
            )
    if names != {"manifest.json", *(file.entry for file in manifest.files)}:
        raise ArchiveError("The project archive contains entries not listed in its manifest.")
    if sum(file.size for file in manifest.files) > MAX_ARCHIVE_BYTES:
        raise ArchiveError("The project archive contains more than 1 GiB of data files.")
    return manifest


class ProjectArchiveStore:
    def __init__(
        self,
        registry: BlockRegistry,
        data_files: DataFileStore,
        session_factory: Callable[[], Session] = SessionLocal,
    ) -> None:
        self._manager = PipelineManager(registry)
        self._data_files = data_files
        self._sessions = session_factory

    def export(self, project_id: str, destination: BinaryIO) -> str:
        with self._sessions() as session:
            project = session.get(Project, project_id)
            if project is None:
                raise UnknownProjectError(project_id)
            pipelines = session.scalars(
                select(Pipeline)
                .where(Pipeline.project_id == project_id)
                .order_by(Pipeline.created_at, Pipeline.id)
            ).all()
            files = session.scalars(
                select(DataFile)
                .where(DataFile.project_id == project_id)
                .order_by(DataFile.created_at, DataFile.id)
            ).all()
            try:
                definitions = [
                    ArchivedPipeline(
                        name=row.name,
                        definition=PipelineDefinition.model_validate(
                            {**row.definition, "name": row.name}
                        ),
                    )
                    for row in pipelines
                ]
                manifest = ProjectManifest(
                    app_version=__version__,
                    name=project.name,
                    pipelines=definitions,
                    files=[
                        ArchivedFile(id=row.id, name=row.name, size=row.size, checksum=row.checksum)
                        for row in files
                    ],
                )
            except ValidationError as error:
                raise ArchiveError(
                    "The project has invalid saved definitions or file metadata."
                ) from error

        manifest_bytes = manifest.model_dump_json().encode()
        if len(manifest_bytes) > MAX_MANIFEST_BYTES:
            raise ArchiveError("The project archive manifest exceeds 8 MiB.")
        if sum(file.size for file in manifest.files) > MAX_ARCHIVE_BYTES:
            raise ArchiveError("The project contains more than 1 GiB of data files.")
        with ZipFile(destination, "w", compression=ZIP_DEFLATED, compresslevel=3) as archive:
            archive.writestr("manifest.json", manifest_bytes)
            for file in manifest.files:
                try:
                    with (
                        self._data_files.open_binary(file.id) as source,
                        archive.open(file.entry, "w") as target,
                    ):
                        _copy_verified(source, target, file)
                except DataFileNotFoundError as error:
                    raise ArchiveError(
                        f"Data file {file.name!r} is no longer available."
                    ) from error
        if destination.tell() > MAX_ARCHIVE_BYTES:
            raise ArchiveError("The project archive exceeds the 1 GiB transfer limit.")
        return manifest.name

    def restore(self, source: BinaryIO, name: str | None) -> ImportedProject:
        try:
            with ZipFile(source) as archive:
                manifest = _read_manifest(archive)
                return self._restore(archive, manifest, name)
        except (BadZipFile, EOFError, NotImplementedError, RuntimeError, CompressionError) as error:
            raise ArchiveError(
                "Could not read the project ZIP. It may be damaged or encrypted."
            ) from error

    def _restore(
        self, archive: ZipFile, manifest: ProjectManifest, requested_name: str | None
    ) -> ImportedProject:
        file_ids = {file.id: uuid4().hex for file in manifest.files}
        warnings: list[str] = []
        definitions = [
            self._prepare_pipeline(pipeline, file_ids, warnings) for pipeline in manifest.pipelines
        ]
        project_id = uuid4().hex
        now = datetime.now(UTC)
        directory = self._data_files.root / project_id
        try:
            with self._sessions() as session:
                used_names = set(session.scalars(select(Project.name)))
                name = requested_name or manifest.name
                if requested_name and name in used_names:
                    raise DuplicateProjectNameError(name)
                number = 2
                while name in used_names:
                    suffix = f" ({number})"
                    name = f"{manifest.name[: 100 - len(suffix)].rstrip()}{suffix}"
                    number += 1

                project = Project(id=project_id, name=name, created_at=now)
                session.add(project)
                for index, file in enumerate(manifest.files):
                    file_id = file_ids[file.id]
                    directory.mkdir(parents=True, exist_ok=True)
                    with (
                        archive.open(file.entry) as data,
                        (directory / file_id).open("xb") as output,
                    ):
                        _copy_verified(data, output, file)
                    project.data_files.append(
                        DataFile(
                            id=file_id,
                            name=file.name,
                            path=f"{project_id}/{file_id}",
                            size=file.size,
                            checksum=file.checksum,
                            created_at=now + timedelta(microseconds=index),
                        )
                    )
                for index, definition in enumerate(definitions):
                    created = now + timedelta(microseconds=index)
                    project.pipelines.append(
                        Pipeline(
                            id=uuid4().hex,
                            name=definition.name,
                            definition=definition.model_dump(mode="json"),
                            created_at=created,
                            updated_at=created,
                        )
                    )
                try:
                    session.commit()
                except IntegrityError as error:
                    raise DuplicateProjectNameError(name) from error
        except BaseException:
            with suppress(OSError):
                self._data_files.remove_project_bytes(project_id, list(file_ids.values()))
            raise
        return ImportedProject(
            project=ProjectInfo(id=project_id, name=name, created_at=now),
            warnings=list(dict.fromkeys(warnings)),
        )

    def _prepare_pipeline(
        self,
        pipeline: ArchivedPipeline,
        file_ids: dict[str, str],
        warnings: list[str],
    ) -> PipelineDefinition:
        definition = pipeline.definition.model_copy(update={"name": pipeline.name})
        for issue in self._manager.validate(definition.model_dump(mode="json")).issues:
            if issue.severity == "error" and issue.code != "invalid_block_config":
                raise ArchiveError(f"Pipeline {pipeline.name!r}: {issue.message}.")
            location = ".".join((issue.block or "", *map(str, issue.field_path or ()))).strip(".")
            prefix = f"{pipeline.name} · {location}" if location else pipeline.name
            warnings.append(f"{prefix}: {issue.message}")

        if any(block.block_version is None for block in definition.blocks):
            warnings.append(f"{pipeline.name}: some blocks have no recorded version.")
        blocks = []
        for block in definition.blocks:
            config = dict(block.config)
            file_id = config.get("file_id")
            prefix = f"{pipeline.name} · {block.id}"
            if isinstance(file_id, str) and file_id:
                if file_id in file_ids:
                    config["file_id"] = file_ids[file_id]
                else:
                    config.pop("file_id")
                    warnings.append(f"{prefix}: select a replacement for the missing data file.")
            if config.get("artifact_id"):
                config.pop("artifact_id")
                warnings.append(f"{prefix}: regenerate and select the artifact used by this block.")
            if block.block == "deep_learning.image_dataset":
                warnings.append(
                    f"{prefix}: update image file IDs embedded in the dataset before running."
                )
            blocks.append(block.model_copy(update={"config": config}))
        return definition.model_copy(update={"blocks": tuple(blocks)})
