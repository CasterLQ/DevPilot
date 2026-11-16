"""M0 storage feasibility probe; production publishing/authorization is not implemented."""

import json
import os
import re
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "backend" / "src"))

from agno.knowledge.embedder.fastembed import FastEmbedEmbedder
from agno.vectordb.lancedb import LanceDb
from devpilot.knowledge import ProjectKnowledge


class GenerationProbe:
    def __init__(self, root):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)

    def directory(self, generation):
        if not re.fullmatch(r"[a-zA-Z0-9_-]+", generation):
            raise ValueError("Invalid generation")
        return self.root / generation

    def build(self, generation, documents):
        directory = self.directory(generation)
        directory.mkdir(exist_ok=False)
        knowledge = ProjectKnowledge(Path(documents), directory, project_id="m0-project")
        count = knowledge.reindex()
        (directory / "ready.json").write_text(
            json.dumps({"documents": str(Path(documents).resolve()), "count": count}),
            encoding="utf-8",
        )

    def publish(self, generation):
        if not (self.directory(generation) / "ready.json").is_file():
            raise ValueError("Generation not ready")
        temporary = self.root / "active.tmp"
        temporary.write_text(generation, encoding="utf-8")
        temporary.replace(self.root / "active")

    def active_generation(self):
        return (self.root / "active").read_text(encoding="utf-8")

    def read(self, generation, barrier=False):
        directory = self.directory(generation)
        metadata = json.loads((directory / "ready.json").read_text(encoding="utf-8"))
        # The old application wrapper takes an exclusive lock even for search.
        # Probe the immutable storage generation directly, without changing legacy code.
        index = LanceDb(
            uri=str(directory),
            table_name="project_docs",
            embedder=FastEmbedEmbedder(
                id="sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2", dimensions=384
            ),
        )
        assert metadata["count"] > 0
        if barrier:
            rendezvous = self.root / "readers-ready"
            rendezvous.mkdir(exist_ok=True)
            (rendezvous / str(os.getpid())).touch()
            deadline = time.monotonic() + 60
            while len(list(rendezvous.iterdir())) < 2:
                if time.monotonic() > deadline:
                    raise TimeoutError("Second reader did not open the same generation")
                time.sleep(0.02)
        results = index.search("审批事务与重试规范")
        return {
            "generation": generation,
            "documents": sorted({r.meta_data["source"] for r in results}),
        }


if __name__ == "__main__":
    print(
        json.dumps(
            GenerationProbe(sys.argv[1]).read(sys.argv[2], "--barrier" in sys.argv),
            ensure_ascii=False,
        )
    )
