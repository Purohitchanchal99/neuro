import os
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Settings:
    home: Path

    @classmethod
    def from_env(cls, home=None):
        home = home or os.environ.get("NEURONOX_KB_HOME") or Path.cwd()
        return cls(home=Path(home).resolve())

    @property
    def catalog_path(self):
        return self.home / "catalog" / "sources.json"

    @property
    def evidence_dir(self):
        return self.home / "catalog" / "licence_evidence"

    @property
    def db_path(self):
        return self.home / "data" / "neuronox_knowledge.sqlite"

    @property
    def knowledge_root(self):
        return self.home / "knowledge"

    @property
    def docs_dir(self):
        return self.home / "docs"

    @property
    def schemas_dir(self):
        return self.home / "schemas"
