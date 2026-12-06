"""Sample both ends of a delimited table without retaining the full dataset."""

import csv
from collections import deque
from itertools import chain
from typing import Literal, TextIO

from fastapi import HTTPException
from fastapi.responses import JSONResponse

TableFormat = Literal["csv", "tsv"]
HEAD_ROWS, TAIL_ROWS = 12, 5
HEAD_COLUMNS, TAIL_COLUMNS = 6, 3
RECORD_LIMIT = 256 * 1024
CELL_LIMIT = 160


def table_preview(file: TextIO, format: TableFormat) -> JSONResponse:
    remaining = RECORD_LIMIT

    def lines():
        nonlocal remaining
        while line := file.readline(remaining + 1):
            remaining -= len(line)
            if remaining < 0:
                raise csv.Error("A table record is too large to preview.")
            yield line

    def shorten(value: str) -> str:
        return value if len(value) <= CELL_LIMIT else value[:CELL_LIMIT] + "…"

    try:
        source = lines()
        first = next(source, "")
        delimiter = "\t" if format == "tsv" else max(",;\t|", key=first.count)
        records = csv.reader(chain([first], source), delimiter=delimiter, strict=True)
        header = next(records, [])
        column_count = len(header)
        indexes = list(range(column_count))
        if column_count > HEAD_COLUMNS + TAIL_COLUMNS:
            indexes = indexes[:HEAD_COLUMNS] + indexes[-TAIL_COLUMNS:]
        columns = [{"index": index, "name": shorten(header[index])} for index in indexes]
        head = []
        tail = deque(maxlen=TAIL_ROWS)
        row_count = 0
        remaining = RECORD_LIMIT
        for row in records:
            remaining = RECORD_LIMIT
            row_count += 1
            values = [shorten(row[index]) if index < len(row) else "" for index in indexes]
            entry = {"number": row_count, "values": values}
            if row_count <= HEAD_ROWS:
                head.append(entry)
            else:
                tail.append(entry)
    except csv.Error as error:
        raise HTTPException(status_code=422, detail=f"Could not preview table: {error}") from error

    return JSONResponse(
        {
            "columns": columns,
            "columnCount": column_count,
            "rows": head + list(tail),
            "rowCount": row_count,
        },
    )
