"""One lazy ONNX model per process, with bounded inference memory."""

from functools import lru_cache
from threading import RLock

from agno.knowledge.embedder.fastembed import FastEmbedEmbedder
from fastembed import TextEmbedding

MODEL_ID = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
_inference_lock = RLock()


@lru_cache(maxsize=1)
def _client(model):
    return TextEmbedding(model_name=model, threads=1, enable_cpu_mem_arena=False)


class BoundedFastEmbedder(FastEmbedEmbedder):
    @property
    def client(self):
        return _client(self.id)

    def get_embedding(self, text):
        # Includes lazy initialization: concurrent first searches must not load
        # several model copies or run simultaneous ONNX working sets.
        with _inference_lock:
            return super().get_embedding(text)


@lru_cache(maxsize=1)
def get_embedder(model=MODEL_ID, dimensions=384):
    return BoundedFastEmbedder(id=model, dimensions=dimensions)
