from devpilot.config import Settings
from devpilot.knowledge import ProjectKnowledge

settings = Settings()
kb = ProjectKnowledge(
    settings.knowledge_dir,
    settings.vector_dir,
    settings.embedding_model,
    settings.embedding_dimensions,
    settings.retrieval_min_score,
)
print(f"Indexed {kb.reindex()} documents")
hits = kb.search("研发分析 analysis reliability security database")
if not hits:
    raise SystemExit("Knowledge ingestion/search smoke failed")
print("Verified sources:", [hit["source"] for hit in hits])
