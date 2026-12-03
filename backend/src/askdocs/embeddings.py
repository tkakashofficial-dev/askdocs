"""Embedding models: turn text into vectors of numbers that capture meaning.

C# comparison: Embedder is an interface (Protocol = structural interface; any class with these
methods fits, no `: IEmbedder` needed). FastEmbedEmbedder is the default implementation.
"""

from collections.abc import Sequence
from pathlib import Path
from typing import Protocol

from fastembed import TextEmbedding
from tokenizers import Tokenizer

DEFAULT_MODEL = "BAAI/bge-small-en-v1.5"
# BGE models are trained to match short queries to passages using this instruction.
BGE_QUERY_PREFIX = "Represent this sentence for searching relevant passages: "


class Embedder(Protocol):
    dim: int

    def embed_documents(self, texts: Sequence[str]) -> list[list[float]]: ...

    def embed_query(self, text: str) -> list[float]: ...

    def count_tokens(self, text: str) -> int: ...


class FastEmbedEmbedder:
    """Local, free embeddings on CPU with an ONNX model (no API key, no GPU)."""

    def __init__(self, model_name: str = DEFAULT_MODEL, cache_dir: Path | None = None) -> None:
        self._model = TextEmbedding(model_name, cache_dir=str(cache_dir) if cache_dir else None)
        self._tokenizer = Tokenizer.from_pretrained(model_name)
        self._tokenizer.no_truncation()  # we count tokens; truncation would hide long texts
        self.dim = int(self._model.embedding_size)

    def embed_documents(self, texts: Sequence[str]) -> list[list[float]]:
        return [vector.tolist() for vector in self._model.passage_embed(list(texts))]

    def embed_query(self, text: str) -> list[float]:
        vector = next(iter(self._model.embed([BGE_QUERY_PREFIX + text])))
        return [float(x) for x in vector]

    def count_tokens(self, text: str) -> int:
        return len(self._tokenizer.encode(text, add_special_tokens=False).ids)
