"""Trains a search model on questions, right passages and, if there are any, wrong passages.

    accelerate launch --num_processes 2 -m cortex_ml.train.embedder configs/train_teacher.yaml

Needs the packages in kaggle/requirements-train.txt. Every other right passage in the batch, on both GPUs,
counts as a wrong one. With `vectors` in the config, the model learns from a teacher, see distill.py.
The run saves regularly and continues from the last save, also in a new session.
It stops early if the loss is not a number, or if the first steps show that the time limit is too short.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import random
import time
from pathlib import Path

import numpy as np
import torch
import yaml
from accelerate import PartialState
from datasets import Dataset, concatenate_datasets, load_dataset
from sentence_transformers.sentence_transformer import (
    SentenceTransformer,
    SentenceTransformerTrainer,
    SentenceTransformerTrainingArguments,
)
from sentence_transformers.sentence_transformer.losses import CachedMultipleNegativesRankingLoss
from sentence_transformers.sentence_transformer.modules import Normalize, Pooling, Transformer
from sentence_transformers.sentence_transformer.training_args import BatchSamplers
from transformers import AutoConfig, AutoModel, TrainerCallback

from cortex_ml.data.hub import model_folder
from cortex_ml.data.retrieval_sets import read_jsonl
from cortex_ml.train.common import Budget, HubMirror, latest_checkpoint, mark_complete, write_report
from cortex_ml.train.distill import DistillLoss
from cortex_ml.train.shorten import shorten_model
from cortex_ml.train.teacher_vectors import passage_text, question_rows

PREFIX = "checkpoint"  # The trainer's own name for its folders.


def build(config: dict, state: PartialState) -> SentenceTransformer:
    m = config["model"]
    with state.main_process_first():
        folder = Path(m["path"]) if "path" in m else model_folder(m["name"], m["repo"], m["commit"])
    if "layers" in m:  # start from a part of the model
        if state.is_main_process:
            shorten_model(folder, m["layers"], Path(config["output"]) / "shortened")
        state.wait_for_everyone()
        folder = Path(config["output"]) / "shortened"
    if shape := config.get("tiny_random_model"):  # lets the test suite run this file on a CPU in seconds
        tiny = Path(config["output"]) / "tiny"
        if state.is_main_process:
            AutoModel.from_config(AutoConfig.from_pretrained(folder, **shape)).save_pretrained(tiny)
        state.wait_for_everyone()
        encoder = Transformer(
            str(tiny), tokenizer_name_or_path=str(folder), max_seq_length=config["max_tokens"]
        )
    else:
        # Weights stay in FP32. Autocast does the FP16 work, and loss scaling needs FP32 gradients.
        encoder = Transformer(
            str(folder), max_seq_length=config["max_tokens"], model_kwargs={"dtype": torch.float32}
        )
    pooling = Pooling(encoder.get_embedding_dimension(), pooling_mode=m["pooling"].lower())
    return SentenceTransformer(modules=[encoder, pooling, Normalize()])


def load_pairs(config: dict, state: PartialState) -> Dataset:
    """Rows of texts: question, right passage, then `negatives` wrong ones.

    With `passages`, the pairs name their passages by line number in that file. See hard_negatives.py.
    `at_most` keeps a random part of a large source. `repeat` shows a source several times per epoch,
    each time with the next of its wrong passages.
    """
    count = config.get("negatives", 0)
    stored = read_jsonl(Path(config["passages"])) if config.get("passages") else None
    asked = question_rows(Path(config["pairs"]), len(stored)) if config.get("vectors") else None

    def texts(row: dict) -> dict:
        right, wrong = (row, row["wrong"][:count]) if count else (row, [])
        if stored is not None:
            right, wrong = stored[row["right"]], [stored[i] for i in wrong]
        out = {"question": row["question"], "right": passage_text(right)}
        out |= {f"wrong_{i}": passage_text(p) for i, p in enumerate(wrong)}
        if asked is not None:  # where the teacher's vectors of these texts are
            out["label"] = [asked[row["question"]], row["right"], *row["wrong"][:count]]
        return out

    with state.main_process_first():
        rows = load_dataset("json", data_files=config["pairs"], split="train")
        if limit := config.get("limit"):
            rows = rows.select(range(limit))
        if count:
            rows = rows.filter(lambda r: len(r["wrong"]) >= count)
        for source, most in (config.get("at_most") or {}).items():
            place = [i for i, s in enumerate(rows["source"]) if s == source]
            dropped = set(random.Random(config["seed"]).sample(place, max(0, len(place) - most)))
            rows = rows.select([i for i in range(len(rows)) if i not in dropped])
        copies = [rows]
        for source, times in (config.get("repeat") or {}).items():
            own = rows.filter(lambda r, source=source: r["source"] == source)
            for turn in range(1, times):

                def turned(row: dict, start: int = turn * count) -> dict:
                    start %= max(1, len(row["wrong"]))
                    return {"wrong": row["wrong"][start:] + row["wrong"][:start]}

                copies.append(own.map(turned) if count else own)
        rows = concatenate_datasets(copies)
        return rows.map(texts, remove_columns=rows.column_names)


class Guard(TrainerCallback):
    """Time limit, broken loss, and copies of the checkpoints."""

    def __init__(
        self, config: dict, fingerprint: str, budget: Budget, mirror: HubMirror, state: PartialState
    ):
        self.probe, self.fingerprint = config["probe_steps"], fingerprint
        self.budget, self.mirror, self.state = budget, mirror, state
        self.first = self.timed_from = None
        self.projected_minutes = None
        self.losses: list[float] = []

    def _any(self, flag: bool) -> bool:
        """True on every GPU if it is true on one. Otherwise one would stop and the other wait forever."""
        if self.state.num_processes == 1:
            return flag
        shared = torch.tensor(float(flag), device=self.state.device)
        torch.distributed.all_reduce(shared)
        return shared.item() > 0

    def on_step_end(self, args, state, control, **_):
        if self.first is None:  # The first step also pays for start-up, so it is not timed.
            self.first, self.timed_from = state.global_step, time.monotonic()
            return
        done = state.global_step - self.first
        if done == self.probe:
            rate = (time.monotonic() - self.timed_from) / done / 60
            self.projected_minutes = self.budget.used + rate * (state.max_steps - state.global_step)
            if state.is_world_process_zero:
                print(f"about {self.projected_minutes:.0f} minutes for this session, limit "
                      f"{self.budget.minutes:.0f}", flush=True)  # fmt: skip
            if self._any(self.projected_minutes > self.budget.minutes):
                raise SystemExit("This would take longer than max_minutes allows. Nothing more is spent.")
        if done % 10 == 0 and self._any(self.budget.spent):
            control.should_save = control.should_training_stop = True

    def on_log(self, args, state, control, logs=None, **_):
        loss = (logs or {}).get("loss")
        if loss is None:
            return
        if not math.isfinite(float(loss)):
            raise SystemExit(f"Loss became {loss} at step {state.global_step}. Stopping to save GPU time.")
        self.losses.append(float(loss))

    def on_save(self, args, state, control, **_):
        self.state.wait_for_everyone()
        if state.is_world_process_zero:
            checkpoint = Path(args.output_dir) / f"{PREFIX}-{state.global_step}"
            mark_complete(checkpoint, {"step": state.global_step, "fingerprint": self.fingerprint})
            self.mirror.upload(checkpoint)


def fingerprint(config: dict) -> str:
    """What must be the same for a run to be continued. Time limits and places may change."""
    free = {
        "max_minutes",
        "output",
        "hub_repo",
        "save_every",
        "probe_steps",
        "pairs",
        "passages",
        "vectors",
        "max_steps",
    }
    kept = {k: v for k, v in config.items() if k not in free}
    files = [config[k] for k in ("pairs", "passages") if config.get(k)]
    if config.get("vectors"):
        files.append(Path(config["vectors"]) / "vectors.npy")
    data = [hashlib.sha256(Path(f).read_bytes()).hexdigest() for f in files]
    return hashlib.sha256(json.dumps([kept, *data], sort_keys=True).encode()).hexdigest()[:16]


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("config", type=Path)
    config = yaml.safe_load(parser.parse_args().config.read_text(encoding="utf-8"))
    budget = Budget(config["max_minutes"])
    # Without a GPU, accelerate only connects the processes when it is told to use the CPU.
    state = PartialState(cpu=not torch.cuda.is_available())
    folder = Path(config["output"])
    checkpoints = folder / "checkpoints" / config["run"]
    mirror = HubMirror(config.get("hub_repo") if state.is_main_process else None, config["run"])
    if state.is_main_process and latest_checkpoint(checkpoints, PREFIX) is None:
        mirror.restore(checkpoints)
    state.wait_for_everyone()

    key = fingerprint(config)
    resume = latest_checkpoint(checkpoints, PREFIX)
    if resume and json.loads((resume / "complete.json").read_text())["fingerprint"] != key:
        raise SystemExit(f"{resume} belongs to other settings or data. Use another run name.")
    resumed_from = int(resume.name.split("-")[1]) if resume else 0
    if state.is_main_process:
        print(f"Resumed from step {resumed_from}" if resume else "Starting from the beginning", flush=True)

    model = build(config, state)
    pairs = load_pairs(config, state)
    if state.is_main_process:
        print(f"{state.num_processes} processes, {len(pairs):,} rows", flush=True)
    options = {
        "scale": config["scale"],
        "mini_batch_size": config["mini_batch"],
        "gather_across_devices": state.num_processes > 1,
    }
    if config.get("vectors"):
        teacher = torch.from_numpy(np.load(Path(config["vectors"]) / "vectors.npy"))
        loss = DistillLoss(model, teacher, config["weights"], **options)
    else:
        loss = CachedMultipleNegativesRankingLoss(model, **options)
    arguments = SentenceTransformerTrainingArguments(
        output_dir=str(checkpoints),
        per_device_train_batch_size=config["batch_per_gpu"],
        num_train_epochs=config["epochs"],
        max_steps=config.get("max_steps") or -1,
        learning_rate=config["learning_rate"],
        warmup_steps=config["warmup"],
        weight_decay=0.01,
        fp16=torch.cuda.is_available(),
        use_cpu=not torch.cuda.is_available(),
        batch_sampler=BatchSamplers.NO_DUPLICATES,
        dataloader_drop_last=True,
        logging_steps=config["log_every"],
        logging_nan_inf_filter=False,  # Otherwise a broken loss would be hidden from Guard.
        save_steps=config["save_every"],
        save_total_limit=2,
        seed=config["seed"],
        report_to="none",
        disable_tqdm=True,
    )
    guard = Guard(config, key, budget, mirror, state)
    trainer = SentenceTransformerTrainer(
        model=model, args=arguments, train_dataset=pairs, loss=loss, callbacks=[guard]
    )
    trainer.train(resume_from_checkpoint=str(resume) if resume else None)

    finished = trainer.state.global_step >= trainer.state.max_steps
    peak = torch.cuda.max_memory_allocated() / 1e9 if torch.cuda.is_available() else 0.0
    if state.is_main_process:
        if finished:
            model.save_pretrained(str(folder / "model"))
        write_report(
            folder / "report.json", config, fingerprint=key, processes=state.num_processes,
            device=torch.cuda.get_device_name() if torch.cuda.is_available() else "cpu",
            rows=len(pairs), resumed_from=resumed_from, final_step=trainer.state.global_step,
            planned_steps=trainer.state.max_steps, finished=finished,
            projected_minutes=guard.projected_minutes, minutes=budget.used, peak_gpu_memory_gb=peak,
            losses=guard.losses,
        )  # fmt: skip
        print("Finished" if finished else "Stopped at the time limit. Run again to continue.", flush=True)
    state.destroy_process_group()


if __name__ == "__main__":
    main()
