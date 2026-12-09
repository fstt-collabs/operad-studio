"""Pagination parameters shared by list routes."""

from typing import Annotated

from fastapi import Query

ListLimit = Annotated[int | None, Query(ge=1, le=101)]
ListOffset = Annotated[int, Query(ge=0, le=2**31 - 1)]
