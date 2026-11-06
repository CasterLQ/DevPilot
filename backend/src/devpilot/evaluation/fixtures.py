import hashlib
import re
import threading
from pathlib import Path

from pydantic import SecretStr

from devpilot.config import Settings
from devpilot.evaluation.artifacts import atomic_json, digest


def isolated_settings(runtime, directory, mode):
    settings = dict(runtime["settings"])
    if mode == "mock_smoke":
        settings.update(
            model_provider="mock",
            model_id="devpilot-offline-mock",
            model_api_key=SecretStr(""),
            model_base_url="",
        )
        cfg = Settings(_env_file=None, **settings)
    elif mode == "real_model_frozen_fixture":
        # Explicit real-mode CLI only. Credentials are never put in the runtime JSON.
        online = Settings()
        if (
            online.model_provider != settings["model_provider"]
            or online.model_id != settings["model_id"]
        ):
            raise ValueError("Online provider/model differ from frozen protocol")
        cfg = Settings(
            _env_file=None,
            **settings,
            model_api_key=online.model_api_key,
            model_base_url=online.model_base_url,
        )
    else:
        raise ValueError("Unknown evaluation mode")
    return cfg.model_copy(
        update={
            "database_url": "sqlite:///" + (directory / "case.db").as_posix(),
            "workspace_root": directory / "workspace",
            "knowledge_dir": directory / "knowledge",
            "vector_dir": directory / "vectors",
            "github_repository": "",
            "github_token": SecretStr(""),
            "github_write_token": SecretStr(""),
            "projects_file": None,
        }
    )


def materialize(runtime, cfg):
    cfg.workspace_root.mkdir(parents=True, exist_ok=True)
    cfg.knowledge_dir.mkdir(parents=True, exist_ok=True)
    mapping = {}
    initial = set(runtime["initial_source_ids"])
    snapshot = {
        "mode": "controlled_frozen_fixture",
        "limited_sample": True,
        "issues": [],
        "commits": [],
    }
    for source in runtime["sources"]:
        if source["id"] not in initial:
            continue
        if source["kind"] == "document":
            name = source["id"] + ".md"
            content = source["content"]
            (cfg.knowledge_dir / name).write_text(content, encoding="utf-8")
            evidence_id = f"knowledge:{source['project_id']}:{name}:{hashlib.sha256(content.encode()).hexdigest()[:12]}"
            mapping[evidence_id] = source["id"]
            mapping[name] = source["id"]
        elif source["kind"] in ("issue", "commit"):
            reference = "fixture:" + source["id"]
            mapping[reference] = source["id"]
            if source["kind"] == "issue":
                number = int(re.search(r"#(\d+)", source["content"])[1])
                snapshot["issues"].append(
                    {
                        "id": number,
                        "state": "open",
                        "title": source["content"],
                        "body": source["content"],
                        "source": reference,
                    }
                )
            else:
                snapshot["commits"].append(
                    {"sha": "c201", "message": source["content"], "source": reference}
                )
    atomic_json(cfg.workspace_root / "repo.json", snapshot)
    (cfg.workspace_root / "research.txt").write_text(
        "Frozen local repository evidence; retry statements require verification.\n",
        encoding="utf-8",
    )
    return mapping


class RecordedKnowledge:
    def __init__(self, runtime, cfg, directory):
        from fastembed import TextEmbedding

        from devpilot.knowledge import ProjectKnowledge

        self.runtime = runtime
        self.searches = []
        self.lock = threading.Lock()
        self.path = directory / "retrievals.json"
        self.kb = ProjectKnowledge(
            cfg.knowledge_dir,
            cfg.vector_dir,
            cfg.embedding_model,
            cfg.embedding_dimensions,
            cfg.retrieval_min_score,
            runtime["subject"]["project_id"],
        )
        client = TextEmbedding(model_name=cfg.embedding_model, local_files_only=True, threads=2)
        self.kb.embedder.fastembed_client = client
        model_dir = Path(client.model._model_dir)
        hashes = {
            p.relative_to(model_dir).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(model_dir.rglob("*"))
            if p.is_file()
        }
        if not hashes:
            raise ValueError("Embedding artifact hash unavailable")
        self.embedding_hash = digest(hashes)
        atomic_json(directory / "embedding-files.json", hashes)
        self.count = self.kb.reindex()

    def search(self, query):
        hits = [] if self.runtime["fault"] == "knowledge_empty" else self.kb.search(query)
        with self.lock:
            self.searches.append(
                {
                    "query": query,
                    "stable_ids": [h["source"].removesuffix(".md") for h in hits],
                    "hits": hits,
                    "controlled_fault": self.runtime["fault"] == "knowledge_empty",
                }
            )
            atomic_json(self.path, self.searches)
        return hits
