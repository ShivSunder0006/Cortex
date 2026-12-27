"""Trains one CortexAnswer model on one GPU: an encoder plus one small layer that marks the answer.

    python -m cortex_ml.train.answerer --config configs/train_answer.yaml --model answer-17m --lr 5e-5
    python -m cortex_ml.train.answerer --config configs/train_answer_notes.yaml --training 17m-taught

The second form reads model, learning rate and epochs from `trainings` in the config. With a `teacher`, a
part of the loss compares the marks with those of an already trained model.

Saves regularly and continues from the last save. It stops early if the loss is not a number, or if the first
steps show that the time limit is too short.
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
from torch import nn

from cortex_ml.data.hub import model_folder
from cortex_ml.data.retrieval_sets import read_jsonl
from cortex_ml.generation.spans import Window, load_tokenizer, passage_text, windows
from cortex_ml.train.common import Budget, latest_checkpoint, mark_complete, write_report


class SpanModel(nn.Module):
    def __init__(self, folder: str, tiny: dict | None = None):
        super().__init__()
        from transformers import AutoConfig, AutoModel

        # Weights stay in FP32. Autocast does the FP16 work, and loss scaling needs FP32 gradients.
        self.encoder = (
            AutoModel.from_config(AutoConfig.from_pretrained(folder, **tiny))
            if tiny
            else AutoModel.from_pretrained(folder, dtype=torch.float32)
        )
        self.head = nn.Linear(self.encoder.config.hidden_size, 2)
        nn.init.normal_(self.head.weight, std=0.02)
        nn.init.zeros_(self.head.bias)

    def forward(self, ids: torch.Tensor, mask: torch.Tensor) -> torch.Tensor:
        return self.head(self.encoder(input_ids=ids, attention_mask=mask).last_hidden_state)

    def save(self, folder: Path, tokenizer_file: Path) -> None:
        from safetensors.torch import save_file

        self.encoder.save_pretrained(folder)
        head = {k: v.detach().cpu().contiguous() for k, v in self.head.state_dict().items()}
        save_file(head, folder / "span_head.safetensors")
        (folder / "tokenizer.json").write_bytes(tokenizer_file.read_bytes())

    @classmethod
    def load(cls, folder: Path) -> SpanModel:
        from safetensors.torch import load_file

        model = cls(str(folder))
        model.head.load_state_dict(load_file(folder / "span_head.safetensors"))
        return model.eval()


def pad(parts: list[Window], pad_id: int) -> tuple[torch.Tensor, torch.Tensor]:
    width = max(len(p.ids) for p in parts)
    ids = torch.full((len(parts), width), pad_id)
    mask = torch.zeros((len(parts), width), dtype=torch.long)
    for i, p in enumerate(parts):
        ids[i, : len(p.ids)] = torch.tensor(p.ids)
        mask[i, : len(p.ids)] = 1
    return ids, mask


def target(parts: list[Window], start: int, end: int) -> tuple[Window, int, int] | None:
    """The part of the passage that holds the whole answer, and the pieces where it starts and ends."""
    for part in parts:
        first = next((i for i, (a, b) in enumerate(part.offsets) if a <= start < b), None)
        last = next((i for i, (a, b) in enumerate(part.offsets) if a < end <= b), None)
        if first is not None and last is not None:
            return part, part.first + first, part.first + last
    return None


def examples(rows: list[dict], tokenizer) -> tuple[list[tuple[Window, int, int]], int]:
    """One example per row. Place 0, the [CLS] piece, stands for "no answer"."""
    texts = [passage_text(r["title"], r["text"], r.get("day", "")) for r in rows]
    out, lost = [], 0
    for row, text, parts in zip(
        rows, texts, windows(tokenizer, [r["question"] for r in rows], texts), strict=True
    ):
        if row["kind"] != "answer":
            out.append((parts[0], 0, 0))
            continue
        start = len(text) - len(row["text"]) + row["start"]
        found = target(parts, start, start + len(row["answers"][0]))
        if found:
            out.append(found)
        else:
            lost += 1
    return out, lost


def batches(sizes: list[int], batch: int, seed: int) -> list[list[int]]:
    """Random batches of texts of similar length. The same seed gives the same order, so a run can go on."""
    rng = random.Random(seed)
    order = list(range(len(sizes)))
    rng.shuffle(order)
    out = []
    for i in range(0, len(order), batch * 50):
        near = sorted(order[i : i + batch * 50], key=lambda j: sizes[j])
        out += [near[k : k + batch] for k in range(0, len(near), batch)]
    rng.shuffle(out)
    return [b for b in out if len(b) == batch]


def only_passage(logits: torch.Tensor, parts: list[Window]) -> torch.Tensor:
    """Only the passage and [CLS] can be marked, not the question."""
    allowed = torch.zeros(logits.shape[:2], dtype=torch.bool)
    allowed[:, 0] = True
    for i, p in enumerate(parts):
        allowed[i, p.first : p.first + len(p.offsets)] = True
    return logits.float().masked_fill(~allowed.to(logits.device).unsqueeze(-1), -1e9)


def teacher_loss(
    logits: torch.Tensor, taught: torch.Tensor, parts: list[Window], heat: float
) -> torch.Tensor:
    """How far the marks are from the teacher's. A higher `heat` also shows what the teacher nearly marked."""
    own = (only_passage(logits, parts) / heat).log_softmax(1)
    goal = (only_passage(taught, parts) / heat).log_softmax(1)
    return nn.functional.kl_div(own, goal, log_target=True, reduction="sum") / len(parts) / 2 * heat**2


def loss_of(logits: torch.Tensor, parts: list[Window], first: list[int], last: list[int]) -> torch.Tensor:
    scores = only_passage(logits, parts)
    goals = torch.tensor([first, last], device=logits.device)
    return (
        nn.functional.cross_entropy(scores[..., 0], goals[0])
        + nn.functional.cross_entropy(scores[..., 1], goals[1])
    ) / 2


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--model")
    parser.add_argument("--lr", type=float)
    parser.add_argument("--training")
    args = parser.parse_args()
    config = yaml.safe_load(args.config.read_text(encoding="utf-8"))
    budget = Budget(config["max_minutes"])
    if args.training:
        chosen = config["trainings"][args.training]
        run, size, lr = args.training, chosen["model"], chosen["lr"]
    else:
        chosen = {"epochs": config["epochs"]}
        run, size, lr = f"{args.model}-lr{args.lr:g}", args.model, args.lr
    epochs, teacher_run = chosen["epochs"], chosen.get("teacher")
    folder = Path(config["output"]) / run
    if (folder / "train_report.json").exists():
        print(f"{run}: already finished")
        return
    device = "cuda" if torch.cuda.is_available() else "cpu"
    torch.manual_seed(config["seed"])

    m = config["models"][size]
    source = model_folder(m["name"], m["repo"], m["commit"])
    tokenizer = load_tokenizer(str(source / "tokenizer.json"))
    files = {Path(config["data"]) / f: times for f, times in config.get("files", {"train.jsonl": 1}).items()}
    rows = [r for f, times in files.items() for r in read_jsonl(f)[: config.get("limit")] * times]
    kept, lost = examples(rows, tokenizer)
    del rows
    plan = [
        b
        for e in range(epochs)
        for b in batches([len(x[0].ids) for x in kept], config["batch"], config["seed"] + e)
    ]
    print(f"{run}: {len(kept):,} rows, {lost} answers lost, {len(plan):,} steps on {device}", flush=True)

    settings = {k: config[k] for k in ("batch", "warmup", "seed")} | {"model": m, "lr": lr, "epochs": epochs}
    digest = {f.name: [hashlib.sha256(f.read_bytes()).hexdigest(), times] for f, times in files.items()}
    teacher = None
    if teacher_run:
        settings |= {k: config[k] for k in ("teacher_share", "temperature")} | {"teacher": teacher_run}
        teacher = (
            SpanModel.load(Path(config["output"]) / teacher_run / "model").to(device).requires_grad_(False)
        )
    key = hashlib.sha256(json.dumps([settings, digest, len(kept)], sort_keys=True).encode()).hexdigest()[:16]
    model = SpanModel(str(source), config.get("tiny_random_model")).to(device)
    plain = [p for p in model.parameters() if p.ndim < 2]
    decayed = [p for p in model.parameters() if p.ndim >= 2]
    groups = [{"params": decayed, "weight_decay": 0.01}, {"params": plain, "weight_decay": 0.0}]
    optimizer = torch.optim.AdamW(groups, lr=lr)
    warm = max(1, round(config["warmup"] * len(plan)))
    schedule = torch.optim.lr_scheduler.LambdaLR(
        optimizer, lambda s: min((s + 1) / warm, max(0.0, (len(plan) - s) / max(1, len(plan) - warm)))
    )
    scaler = torch.amp.GradScaler(device, enabled=device == "cuda")
    losses: list[float] = []
    checkpoints, step = folder / "checkpoints", 0
    if saved := latest_checkpoint(checkpoints):
        if json.loads((saved / "complete.json").read_text())["fingerprint"] != key:
            raise SystemExit(f"{saved} belongs to other settings or data")
        state = torch.load(saved / "state.pt", map_location=device, weights_only=True)
        model.load_state_dict(state["model"])
        for part, name in ((optimizer, "optimizer"), (schedule, "schedule"), (scaler, "scaler")):
            part.load_state_dict(state[name])
        step, losses = state["step"], state["losses"]
        print(f"{run}: goes on from step {step}", flush=True)

    model.train()
    from_step, since, total, projected = step, None, torch.zeros((), device=device), None
    while step < len(plan):
        picked = [kept[i] for i in plan[step]]
        parts = [x[0] for x in picked]
        ids, mask = pad(parts, tokenizer.token_to_id("[PAD]"))
        with torch.autocast(device, dtype=torch.float16, enabled=device == "cuda"):
            logits = model(ids.to(device), mask.to(device))
        loss = loss_of(logits, parts, [x[1] for x in picked], [x[2] for x in picked])
        if teacher:
            with torch.no_grad(), torch.autocast(device, dtype=torch.float16, enabled=device == "cuda"):
                taught = teacher(ids.to(device), mask.to(device))
            share = config["teacher_share"]
            loss = (1 - share) * loss + share * teacher_loss(logits, taught, parts, config["temperature"])
        scaler.scale(loss).backward()
        scaler.unscale_(optimizer)
        nn.utils.clip_grad_norm_(model.parameters(), 1.0)
        scaler.step(optimizer)
        scaler.update()
        optimizer.zero_grad(set_to_none=True)
        schedule.step()
        total += loss.detach()
        step += 1
        if since is None:  # The first step also pays for start-up, so it is not timed.
            since = time.monotonic()
        elif step - from_step == config["probe_steps"] + 1:
            total.item()  # wait for the GPU, so that the time is real
            rate = (time.monotonic() - since) / config["probe_steps"] / 60
            projected = budget.used + rate * (len(plan) - step)
            print(f"{run}: about {projected:.0f} minutes, limit {budget.minutes:.0f}", flush=True)
            if projected > budget.minutes:
                raise SystemExit("This would take longer than max_minutes allows. Nothing more is spent.")
        if step % config["log_every"] == 0:
            mean = total.item() / config["log_every"]
            if not math.isfinite(mean):
                raise SystemExit(f"Loss became {mean} at step {step}. Stopping to save GPU time.")
            losses.append(mean)
            total.zero_()
            print(
                f"{run}: step {step:,} of {len(plan):,}, loss {mean:.3f}, {budget.used:.0f} min", flush=True
            )
        if step % config["save_every"] == 0 and step < len(plan):
            place = checkpoints / f"step-{step}"
            place.mkdir(parents=True, exist_ok=True)
            torch.save({"model": model.state_dict(), "optimizer": optimizer.state_dict(),
                        "schedule": schedule.state_dict(), "scaler": scaler.state_dict(),
                        "step": step, "losses": losses}, place / "state.pt")  # fmt: skip
            mark_complete(place, {"step": step, "fingerprint": key})
            for old in checkpoints.glob("step-*"):
                if old != place:
                    for file in old.iterdir():
                        file.unlink()
                    old.rmdir()

    if not all(torch.isfinite(p).all() for p in model.parameters()):
        raise SystemExit("The finished model holds numbers that are not finite.")
    model.save(folder / "model", source / "tokenizer.json")
    peak = torch.cuda.max_memory_allocated() / 1e9 if device == "cuda" else 0.0
    write_report(
        folder / "train_report.json", settings, run=run, fingerprint=key, data_sha256=digest, rows=len(kept),
        answers_lost=lost, steps=len(plan), resumed_from=from_step, minutes=budget.used,
        projected_minutes=projected, peak_gpu_memory_gb=peak, losses=losses,
        device=torch.cuda.get_device_name() if device == "cuda" else "cpu",
    )  # fmt: skip
    print(f"{run}: finished in {budget.used:.0f} minutes", flush=True)


@torch.inference_mode()
def marks(model: SpanModel, parts: list[Window], pad_id: int, batch: int = 64) -> list[np.ndarray]:
    """The start and end numbers of every piece, for each part."""
    device = next(model.parameters()).device
    order = sorted(range(len(parts)), key=lambda i: -len(parts[i].ids))
    out: list[np.ndarray] = [np.empty(0)] * len(parts)
    for at in range(0, len(order), batch):
        chosen = order[at : at + batch]
        ids, mask = pad([parts[i] for i in chosen], pad_id)
        with torch.autocast(device.type, dtype=torch.float16, enabled=device.type == "cuda"):
            logits = model(ids.to(device), mask.to(device))
        for i, x in zip(chosen, logits.float().cpu().numpy(), strict=True):
            out[i] = x[: len(parts[i].ids)]
    return out


if __name__ == "__main__":
    main()
