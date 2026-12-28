"""Vector search with the embedding models under test."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Sequence
from dataclasses import asdict, dataclass
from pathlib import Path

import numpy as np


@dataclass(frozen=True)
class EmbedderSpec:
    name: str
    path: str
    pooling: str
    max_tokens: int = 512
    query_prefix: str = ""


def quantize(vectors: np.ndarray) -> np.ndarray:
    """Port of VectorSpace.quantize in Library.kt: unit vectors to 8-bit integers. Kotlin rounds halves up."""
    return np.clip(np.floor(vectors * 127 + 0.5), -127, 127).astype(np.int8)


class Embedder:
    def __init__(self, spec: EmbedderSpec, device: str | None = None):
        import torch
        from transformers import AutoModel, AutoTokenizer

        self.spec = spec
        self.torch = torch
        self.device = device or ("cuda" if torch.cuda.is_available() else "cpu")
        self.tokenizer = AutoTokenizer.from_pretrained(spec.path)
        self.model = AutoModel.from_pretrained(spec.path, dtype=torch.float32).eval().to(self.device)
        self.weights = weights_digest(Path(spec.path))

    def encode(self, texts: Sequence[str], batch_tokens: int = 8_192) -> np.ndarray:
        """Unit-length vectors. Texts of similar length share a batch, so little time goes to padding."""
        torch = self.torch
        ids = [
            self.tokenizer(t, truncation=True, max_length=self.spec.max_tokens, split_special_tokens=True)[
                "input_ids"
            ]
            for t in texts
        ]
        order = sorted(range(len(texts)), key=lambda i: -len(ids[i]))
        out: np.ndarray | None = None
        start = 0
        with torch.inference_mode():
            while start < len(order):
                width = len(ids[order[start]])
                batch = order[start : start + max(1, batch_tokens // width)]
                start += len(batch)
                padded = torch.full((len(batch), width), self.tokenizer.pad_token_id)
                mask = torch.zeros((len(batch), width), dtype=torch.long)
                for row, i in enumerate(batch):
                    padded[row, : len(ids[i])] = torch.tensor(ids[i])
                    mask[row, : len(ids[i])] = 1
                mask = mask.to(self.device)
                hidden = self.model(input_ids=padded.to(self.device), attention_mask=mask).last_hidden_state
                if self.spec.pooling == "CLS":
                    pooled = hidden[:, 0]
                else:
                    weight = mask.unsqueeze(-1).to(hidden.dtype)
                    pooled = (hidden * weight).sum(1) / weight.sum(1)
                pooled = torch.nn.functional.normalize(pooled, dim=1).cpu().numpy()
                if out is None:
                    out = np.empty((len(texts), pooled.shape[1]), dtype=np.float32)
                out[batch] = pooled
        assert out is not None, "nothing to encode"
        return out

    def encode_cached(self, texts: Sequence[str], folder: Path) -> np.ndarray:
        key = hashlib.sha256(json.dumps([asdict(self.spec), self.weights, list(texts)]).encode()).hexdigest()
        file = folder / f"{self.spec.name}-{key[:16]}.npy"
        if not file.exists():
            folder.mkdir(parents=True, exist_ok=True)
            vectors = self.encode(texts)
            partial = file.with_suffix(".partial.npy")
            np.save(partial, vectors)
            partial.replace(file)
        return np.load(file)


def weights_digest(folder: Path) -> str:
    digest = hashlib.sha256()
    for file in sorted([*folder.glob("*.safetensors"), *folder.glob("pytorch_model.bin")])[:1]:
        with file.open("rb") as f:
            while block := f.read(1 << 20):
                digest.update(block)
    return digest.hexdigest()


def vector_search[T](
    queries: np.ndarray, documents: np.ndarray, ids: Sequence[T], limit: int
) -> list[list[T]]:
    """Cosine similarity over 8-bit vectors, like the app. Ties go to the earlier document."""
    # Products of whole numbers are exact here. Dividing the documents by their length first would give equal
    # vectors slightly different scores. The rounding at the end is the one in sqlite-vec.
    docs = quantize(documents).astype(np.float32)
    lengths = np.maximum(np.linalg.norm(docs.astype(np.float64), axis=1), 1e-9)
    results = []
    for query in quantize(queries).astype(np.float32):
        length = max(np.linalg.norm(query.astype(np.float64)), 1e-9)
        distances = (1 - (docs @ query) / (lengths * length)).astype(np.float32)
        order = np.argsort(distances, kind="stable")[:limit]
        results.append([ids[i] for i in order])
    return results
