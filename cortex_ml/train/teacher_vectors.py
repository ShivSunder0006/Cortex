"""Writes the teacher's vector for every training text, shortened to the size of the small model's vectors.

    python -m cortex_ml.train.teacher_vectors configs/train_embed.yaml --part 0 --parts 2   # one per GPU
    python -m cortex_ml.train.teacher_vectors configs/train_embed.yaml --parts 2 --join

If the teacher has more numbers per vector than the small model, `size` in the config shortens its vectors:
they are turned so that the first ones hold most of the information, and the rest is cut off. The small model
can then learn to give the same vectors.
"""

from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np
import yaml

from cortex_ml.data.hub import model_folder
from cortex_ml.data.retrieval_sets import read_jsonl
from cortex_ml.train.common import write_report


def passage_text(p: dict) -> str:
    return f"{p['title']}\n{p['text']}" if p["title"] else p["text"]  # as in embedding_text()


def question_rows(pairs: Path, passages: int) -> dict[str, int]:
    """The row of each question in the vector file. Passages come first, in the order of their file."""
    return {q: passages + i for i, q in enumerate(dict.fromkeys(r["question"] for r in read_jsonl(pairs)))}


def training_texts(pairs: Path, passages: Path) -> list[str]:
    texts = [passage_text(p) for p in read_jsonl(passages)]
    return texts + list(question_rows(pairs, len(texts)))


def main_axes(vectors: np.ndarray, size: int) -> tuple[np.ndarray, float]:
    """The `size` directions that hold most of the vectors, and how much of them they hold.

    The average is not subtracted, because search compares directions from zero.
    """
    vectors = vectors.astype(np.float64)
    strength, axes = np.linalg.eigh(vectors.T @ vectors)
    return axes[:, ::-1][:, :size].astype(np.float32), float(strength[::-1][:size].sum() / strength.sum())


def shorten(vectors: np.ndarray, axes: np.ndarray) -> np.ndarray:
    short = vectors @ axes
    return short / np.linalg.norm(short, axis=1, keepdims=True)


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("config", type=Path)
    parser.add_argument("--part", type=int, default=0)
    parser.add_argument("--parts", type=int, default=1)
    parser.add_argument("--join", action="store_true")
    args = parser.parse_args()
    config = yaml.safe_load(args.config.read_text(encoding="utf-8"))
    teacher, folder = config["teacher"], Path(config["vectors"])
    texts = training_texts(Path(config["pairs"]), Path(config["passages"]))
    folder.mkdir(parents=True, exist_ok=True)
    if not args.join:
        from cortex_ml.retrieval.dense import Embedder, EmbedderSpec

        path = teacher.get("path") or model_folder(teacher["name"], teacher["repo"], teacher["commit"])
        embedder = Embedder(
            EmbedderSpec(teacher["name"], str(path), teacher["pooling"], config["max_tokens"])
        )
        own = texts[args.part :: args.parts]
        blocks = []
        for start in range(0, len(own), 20_000):
            blocks.append(embedder.encode(own[start : start + 20_000], teacher.get("batch_tokens", 16_384)))
            print(f"part {args.part}: {min(start + 20_000, len(own)):,} of {len(own):,} texts", flush=True)
        np.save(folder / f"part-{args.part}.npy", np.concatenate(blocks))
        return

    parts = [np.load(folder / f"part-{i}.npy") for i in range(args.parts)]
    full = np.empty((len(texts), parts[0].shape[1]), dtype=np.float32)
    for i, part in enumerate(parts):
        full[i :: args.parts] = part  # fails if a part belongs to other texts
    size, short, kept = teacher.get("size") or full.shape[1], full, 1.0
    if size != full.shape[1]:
        sample = np.random.default_rng(config["seed"]).permutation(len(full))[:100_000]
        axes, kept = main_axes(full[sample], size)
        short = shorten(full, axes)
    if not np.isfinite(short).all():
        raise SystemExit("Some teacher vectors are not numbers")
    np.save(folder / "vectors.npy", short.astype(np.float16))
    for i in range(args.parts):
        (folder / f"part-{i}.npy").unlink()
    write_report(folder / "report.json", config, texts=len(texts), size=size, kept=kept)
    print(f"{len(texts):,} vectors with {size} numbers, which hold {kept:.1%} of the teacher's")


if __name__ == "__main__":
    main()
