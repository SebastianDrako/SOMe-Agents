"""Embedders. The default is EmbeddingGemma 2 (ONNX, local). HashEmbedder is for tests."""

from __future__ import annotations

import hashlib
from typing import Literal, Protocol

import numpy as np

Kind = Literal["query", "document"]


class Embedder(Protocol):
    name: str
    dim: int

    def embed(self, texts: list[str], kind: Kind) -> np.ndarray: ...


def _normalize(x: np.ndarray) -> np.ndarray:
    n = np.linalg.norm(x, axis=1, keepdims=True)
    n[n == 0] = 1
    return x / n


class GemmaEmbedder:
    """EmbeddingGemma 2, text encoder only, via onnxruntime."""

    REPO = "onnx-community/embeddinggemma-2-ONNX"

    def __init__(self, variant: str = "model_quantized", dim: int = 768, batch_size: int = 32):
        import onnxruntime as ort
        from huggingface_hub import hf_hub_download
        from tokenizers import Tokenizer

        hf_hub_download(self.REPO, f"onnx/{variant}.onnx_data")
        self._session = ort.InferenceSession(hf_hub_download(self.REPO, f"onnx/{variant}.onnx"))
        self._tok = Tokenizer.from_file(hf_hub_download(self.REPO, "tokenizer.json"))
        self.name = f"embeddinggemma-2/{variant}/{dim}"
        self.dim = dim
        self.batch_size = batch_size

    @staticmethod
    def _prefix(text: str, kind: Kind) -> str:
        if kind == "query":
            return f"task: search result | query: {text}"
        # Documents may bring their own title ("title: … | text: …"), which Gemma recommends.
        return text if text.startswith("title: ") else f"title: none | text: {text}"

    def embed(self, texts: list[str], kind: Kind) -> np.ndarray:
        out = []
        for i in range(0, len(texts), self.batch_size):
            chunk = [self._prefix(t, kind) for t in texts[i:i + self.batch_size]]
            enc = self._tok.encode_batch(chunk)
            length = max(len(e.ids) for e in enc)
            ids = np.array([e.ids + [0] * (length - len(e.ids)) for e in enc], dtype=np.int64)
            mask = np.array([[1] * len(e.ids) + [0] * (length - len(e.ids)) for e in enc], dtype=np.int64)
            empty = np.zeros((0, 512), np.float32)
            vec = self._session.run(["sentence_embedding"], {
                "input_ids": ids, "attention_mask": mask,
                "image_features": empty, "video_features": empty, "audio_features": empty,
            })[0][:, : self.dim]
            out.append(vec)
        return _normalize(np.concatenate(out).astype(np.float32))


class HashEmbedder:
    """Deterministic bag-of-character-trigrams embedder. Only for tests and offline development."""

    def __init__(self, dim: int = 256):
        self.name = f"hash/{dim}"
        self.dim = dim

    def embed(self, texts: list[str], kind: Kind) -> np.ndarray:
        m = np.zeros((len(texts), self.dim), np.float32)
        for i, t in enumerate(texts):
            s = f"  {t.lower()}  "
            for j in range(len(s) - 2):
                h = int(hashlib.md5(s[j:j + 3].encode()).hexdigest()[:8], 16)
                m[i, h % self.dim] += 1
        return _normalize(m)


class CachedEmbedder:
    """Wraps an embedder with a persistent cache in the store."""

    def __init__(self, inner: Embedder, store):
        self.inner = inner
        self.store = store
        self.name = inner.name
        self.dim = inner.dim

    def embed(self, texts: list[str], kind: Kind) -> np.ndarray:
        cached = self.store.get_embeddings(self.name, kind, texts)
        missing = [t for t in dict.fromkeys(texts) if t not in cached]
        if missing:
            vecs = self.inner.embed(missing, kind)
            new = dict(zip(missing, vecs))
            self.store.put_embeddings(self.name, kind, new)
            cached.update(new)
        return np.stack([cached[t] for t in texts]) if texts else np.zeros((0, self.dim), np.float32)
