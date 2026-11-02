"""Pydantic API contracts."""

from pydantic import BaseModel


class Health(BaseModel):
    status: str
    env: str
    version: str
    database: str
