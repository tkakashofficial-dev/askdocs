"""Embedding models: turn text into vectors of numbers that capture meaning.

C# comparison: Embedder is an interface (Protocol = structural interface; any class with these
methods fits, no `: IEmbedder` needed). FastEmbedEmbedder is the default implementation.
"""

from collections.abc import Sequence
from pathlib import Path
from typing import Protocol

from fastembed import TextEmbedding
from langchain_google_genai import GoogleGenerativeAIEmbeddings
from pydantic import SecretStr
from tokenizers import Tokenizer

from askdocs.config import Settings

DEFAULT_MODEL = "BAAI/bge-small-en-v1.5"
# BGE models are trained to match short queries to passages using this instruction.
BGE_QUERY_PREFIX = "Represent this sentence for searching relevant passages: "
# Chunks embedded per model call. FastEmbed's default (256) needs a lot of working memory:
# embedding 200 chunks peaked at 1,889 MB with 256 and 409 MB with 16 (measured Dec 2026). The
# smaller batch keeps the API inside a small container; the speed is about the same on CPU.
EMBED_BATCH_SIZE = 16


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
        vectors = self._model.passage_embed(list(texts), batch_size=EMBED_BATCH_SIZE)
        return [vector.tolist() for vector in vectors]

    def embed_query(self, text: str) -> list[float]:
        vector = next(iter(self._model.embed([BGE_QUERY_PREFIX + text])))
        return [float(x) for x in vector]

    def count_tokens(self, text: str) -> int:
        return len(self._tokenizer.encode(text, add_special_tokens=False).ids)


class GeminiEmbedder:
    """Google's embedding API (free tier). Used in the evaluation to compare with local vectors.

    output_dimensionality=384: Gemini embeddings are trained so the first N numbers still work on
    their own (Matryoshka learning), so they fit the same vector(384) column as bge-small.
    Chunk sizes are still counted with the local bge tokenizer, so both setups get the same chunks.
    """

    def __init__(self, api_key: SecretStr, model: str = "gemini-embedding-2", dim: int = 384):
        self._client = GoogleGenerativeAIEmbeddings(
            model=model, api_key=api_key, output_dimensionality=dim
        )
        self._tokenizer = Tokenizer.from_pretrained(DEFAULT_MODEL)
        self._tokenizer.no_truncation()
        self.dim = dim

    def embed_documents(self, texts: Sequence[str]) -> list[list[float]]:
        return self._client.embed_documents(list(texts), task_type="RETRIEVAL_DOCUMENT")

    def embed_query(self, text: str) -> list[float]:
        return self._client.embed_query(text, task_type="RETRIEVAL_QUERY")

    def count_tokens(self, text: str) -> int:
        return len(self._tokenizer.encode(text, add_special_tokens=False).ids)


def build_embedder(settings: Settings) -> Embedder:
    if settings.embedding_provider == "gemini":
        if not settings.gemini_api_key:
            raise ValueError("EMBEDDING_PROVIDER=gemini needs GEMINI_API_KEY")
        return GeminiEmbedder(settings.gemini_api_key, settings.gemini_embedding_model)
    return FastEmbedEmbedder(cache_dir=settings.models_cache_dir)
