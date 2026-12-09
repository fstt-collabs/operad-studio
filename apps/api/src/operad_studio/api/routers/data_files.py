"""HTTP routes for project data files."""

from typing import Annotated, Literal
from zipfile import BadZipFile

import pandas as pd
from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status

from operad_studio.api.data_file_store import (
    DataFileHasActiveRunsError,
    DataFileIntegrityError,
    DataFileNotFoundError,
    DataFileStore,
    DuplicateDataFileNameError,
)
from operad_studio.api.errors import UnknownProjectError
from operad_studio.api.pagination import ListLimit, ListOffset
from operad_studio.api.schemas import CreateDataFileRequest, DataFileInfo
from operad_studio.api.table_preview import AGENT_SCAN_LIMIT, TableFormat, table_preview
from operad_studio.blocks.real import read_json_table

router = APIRouter(tags=["data-files"])


def _get_store(request: Request) -> DataFileStore:
    store: DataFileStore = request.app.state.data_file_store
    return store


DataFileStoreDep = Annotated[DataFileStore, Depends(_get_store)]


def _no_such_project(error: UnknownProjectError) -> HTTPException:
    return HTTPException(status_code=404, detail=f"unknown project {error.args[0]!r}")


@router.post("/projects/{project_id}/data-files", status_code=status.HTTP_201_CREATED)
def add_data_file(
    project_id: str, body: CreateDataFileRequest, store: DataFileStoreDep
) -> DataFileInfo:
    """Store the bytes and metadata for one project data file."""
    try:
        return store.save(project_id, body.name, body.content)
    except UnknownProjectError as error:
        raise _no_such_project(error) from error
    except DuplicateDataFileNameError as error:
        raise HTTPException(status_code=409, detail="data file name is already in use") from error


@router.get("/projects/{project_id}/data-files")
def list_data_files(
    project_id: str, store: DataFileStoreDep, limit: ListLimit = None, offset: ListOffset = 0
) -> list[DataFileInfo]:
    """List a project's data files oldest first."""
    try:
        return store.list(project_id, limit=limit, offset=offset)
    except UnknownProjectError as error:
        raise _no_such_project(error) from error


@router.get("/data-files/{file_id}")
def get_data_file(file_id: str, store: DataFileStoreDep) -> DataFileInfo:
    """Return one data file's metadata."""
    info = store.get(file_id)
    if info is None:
        raise HTTPException(status_code=404, detail=f"unknown data file {file_id!r}")
    return info


@router.delete("/data-files/{file_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_data_file(file_id: str, store: DataFileStoreDep) -> None:
    """Delete one project file and its stored bytes."""
    try:
        deleted = store.delete(file_id)
    except DataFileHasActiveRunsError as error:
        raise HTTPException(
            status_code=409, detail="cancel active runs before deleting a data file"
        ) from error
    if not deleted:
        raise HTTPException(status_code=404, detail=f"unknown data file {file_id!r}")


@router.get("/data-files/{file_id}/columns")
def get_data_file_columns(
    file_id: str,
    store: DataFileStoreDep,
    loader: Literal["csv", "excel", "json"] = "csv",
    sheet_index: Annotated[int, Query(ge=0)] = 0,
    sheet_name: str | None = None,
    lines: bool = False,
) -> list[str]:
    """Inspect the columns a dataset loader would expose."""
    try:
        with store.open_binary(file_id) as source:
            if loader == "excel":
                sheet = sheet_index if sheet_name is None else sheet_name
                columns = pd.read_excel(source, sheet_name=sheet, nrows=0).columns
            elif loader == "json":
                columns = read_json_table(source, lines=lines).columns
            else:
                columns = pd.read_csv(source, nrows=0).columns
    except DataFileNotFoundError:
        raise HTTPException(status_code=404, detail=f"unknown data file {file_id!r}") from None
    except (BadZipFile, ImportError, OSError, ValueError) as error:
        raise HTTPException(status_code=422, detail="Could not read dataset columns.") from error
    return [column for column in columns if isinstance(column, str)]


@router.get("/data-files/{file_id}/content")
def get_data_file_content(
    file_id: str,
    store: DataFileStoreDep,
    preview: bool = False,
    table: TableFormat | None = None,
    bounded: bool = False,
) -> Response:
    """Return a file's bytes or a bounded prefix with one byte to detect truncation."""
    try:
        if table is not None:
            with store.open_text_preview(file_id) as file:
                return table_preview(file, table, scan_limit=AGENT_SCAN_LIMIT if bounded else None)
        data = store.read(file_id, limit=64 * 1024 + 1 if preview else None)
    except DataFileNotFoundError:
        raise HTTPException(status_code=404, detail=f"unknown data file {file_id!r}") from None
    except DataFileIntegrityError:
        raise HTTPException(
            status_code=500, detail="data file failed checksum verification"
        ) from None
    return Response(content=data, media_type="application/octet-stream")
