"""Embedding models: turn text into vectors of numbers that capture meaning.

C# comparison: Embedder is an interface (Protocol = structural interface; any class with these
methods fits, no `: IEmbedder` needed). FastEmbedEmbedder is the default implementation.
"""

from collections.abc import Sequence
from pathlib import Path
from typing import Protocol

from langchain_google_genai import GoogleGenerativeAIEmbeddings
from pydantic import SecretStr
from tokenizers import Tokenizer

from askdocs.config import Settings
from askdocs.workers_ai import WorkersAI, WorkersAIError, workers_ai_from_settings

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
        # Imported here: a server that uses Workers AI never loads the ONNX runtime.
        from fastembed import TextEmbedding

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


class CloudflareEmbedder:
    """bge-small-en-v1.5 on Cloudflare Workers AI: the same model as FastEmbedEmbedder, run by
    Cloudflare, so the server needs no model in memory.

    pooling="cls": FastEmbed's bge-small takes the first token's vector (CLS) too; Cloudflare's
    default is "mean", and the two kinds of vectors cannot be compared. The query instruction
    and the token counting (local tokenizer, a few MB) are the same as the local embedder, so
    both produce the same chunks.
    """

    dim = 384
    # Texts per request (each chunk is about 200 tokens; the model reads at most 512 per text).
    batch_size = 50

    def __init__(self, client: WorkersAI, model: str = "@cf/baai/bge-small-en-v1.5") -> None:
        self._ai = client
        self._model = model
        self._tokenizer = Tokenizer.from_pretrained(DEFAULT_MODEL)
        self._tokenizer.no_truncation()

    def _embed(self, texts: list[str]) -> list[list[float]]:
        result = self._ai.run(self._model, {"text": texts, "pooling": "cls"})
        vectors = result.get("data") if isinstance(result, dict) else None
        if not isinstance(vectors, list) or len(vectors) != len(texts):
            raise WorkersAIError(f"Workers AI {self._model}: unexpected embedding response")
        if any(len(v) != self.dim for v in vectors):
            raise WorkersAIError(f"Workers AI {self._model}: vectors are not {self.dim} long")
        return [[float(x) for x in v] for v in vectors]

    def embed_documents(self, texts: Sequence[str]) -> list[list[float]]:
        items = list(texts)
        vectors: list[list[float]] = []
        for start in range(0, len(items), self.batch_size):
            vectors += self._embed(items[start : start + self.batch_size])
        return vectors

    def embed_query(self, text: str) -> list[float]:
        return self._embed([BGE_QUERY_PREFIX + text])[0]

    def count_tokens(self, text: str) -> int:
        return len(self._tokenizer.encode(text, add_special_tokens=False).ids)


def build_embedder(settings: Settings) -> Embedder:
    if settings.embedding_provider == "cloudflare":
        return CloudflareEmbedder(
            workers_ai_from_settings(settings), settings.cloudflare_embedding_model
        )
    if settings.embedding_provider == "gemini":
        if not settings.gemini_api_key:
            raise ValueError("EMBEDDING_PROVIDER=gemini needs GEMINI_API_KEY")
        return GeminiEmbedder(settings.gemini_api_key, settings.gemini_embedding_model)
    return FastEmbedEmbedder(cache_dir=settings.models_cache_dir)
