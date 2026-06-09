"""Optional database helper used by the scenario_runner SPEC integrations."""

import itertools
import os
from typing import Any, Dict, Optional


class _InsertResult:
    def __init__(self, inserted_id: int):
        self.inserted_id = inserted_id


class NullCollection:
    """In-memory no-op collection with the small pymongo surface used here."""

    _ids = itertools.count(1)

    def count_documents(self, query: Dict[str, Any], limit: int = 0) -> int:
        return 0

    def insert_one(self, document: Dict[str, Any]) -> _InsertResult:
        return _InsertResult(next(self._ids))

    def update_one(self, query: Dict[str, Any], update: Dict[str, Any], upsert: bool = False) -> _InsertResult:
        return _InsertResult(next(self._ids))


class NullDatabase:
    def __getitem__(self, name: str) -> NullCollection:
        return NullCollection()


class DBHelper:
    """Return a MongoDB database when configured, otherwise a no-op database."""

    def __init__(
        self,
        uri: Optional[str] = None,
        database_name: Optional[str] = None,
    ):
        self.uri = uri or os.environ.get("CAPCO_MONGO_URI")
        self.database_name = database_name or os.environ.get("CAPCO_MONGO_DB", "capco")

    def get_db(self):
        if not self.uri:
            return NullDatabase()

        try:
            from pymongo import MongoClient
        except ImportError:
            return NullDatabase()

        return MongoClient(self.uri)[self.database_name]
