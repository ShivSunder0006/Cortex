"""Phase 0 smoke test: does two-GPU FP16 training work, how fast is it, and can it resume?

It trains Ettin-17M to match two noisy copies of the same made-up sentence. The model it produces is
useless on purpose. What matters is the report: examples per second, memory per GPU, and resuming.

    accelerate launch --num_processes 2 --mixed_precision fp16 \\
        -m cortex_ml.train.smoke_ddp configs/smoke_ddp.yaml
"""

from __future__ import annotations

import argparse
import math
import random
import time
from pathlib import Path

import torch
import torch.nn.functional as F
import yaml
from accelerate import Accelerator
from accelerate.utils import set_seed
from transformers import AutoConfig, AutoModel, AutoTokenizer

from cortex_ml.train.common import Budget, HubMirror, latest_checkpoint, mark_complete, write_report

WORDS = [
    "kiln",
    "glaze",
    "note",
    "meeting",
    "paper",
    "review",
    "budget",
    "flight",
    "recipe",
    "garden",
    "sensor",
    "model",
    "query",
    "index",
    "memory",
    "schedule",
    "invoice",
    "contract",
    "lecture",
    "draft",
    "figure",
    "method",
    "result",
    "question",
    "answer",
    "source",
    "date",
    "place",
    "person",
]


def sentence(rng: random.Random) -> str:
    return " ".join(rng.choices(WORDS, k=rng.randint(12, 60)))


def build(config: dict):
    tokenizer = AutoTokenizer.from_pretrained(config["model"])
    if config.get("tiny_random_model"):  # lets the test suite run this file on a CPU in seconds
        shape = AutoConfig.from_pretrained(
            config["model"], num_hidden_layers=1, hidden_size=32, intermediate_size=64, num_attention_heads=2
        )
        return tokenizer, AutoModel.from_config(shape)
    # Trainable weights stay in FP32. Autocast does the FP16 work, and loss scaling needs FP32 gradients.
    return tokenizer, AutoModel.from_pretrained(config["model"], dtype=torch.float32)


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("config", type=Path)
    config = yaml.safe_load(parser.parse_args().config.read_text(encoding="utf-8"))

    accelerator = Accelerator()
    set_seed(config["seed"], device_specific=True)
    budget = Budget(config["max_minutes"])
    folder = Path(config["output"])
    checkpoints = folder / "checkpoints"

    mirror = HubMirror(config.get("hub_repo") if accelerator.is_main_process else None)
    if accelerator.is_main_process and latest_checkpoint(checkpoints) is None:
        mirror.restore(checkpoints)
    accelerator.wait_for_everyone()

    tokenizer, model = build(config)
    optimizer = torch.optim.AdamW(model.parameters(), lr=config["learning_rate"])
    model, optimizer = accelerator.prepare(model, optimizer)

    step = 0
    if checkpoint := latest_checkpoint(checkpoints):
        accelerator.load_state(checkpoint)
        step = int(checkpoint.name.split("-")[1])
        accelerator.print(f"Resumed from step {step}")
    resumed_from = step

    def save() -> None:
        target = checkpoints / f"step-{step}"
        accelerator.save_state(target)
        if accelerator.is_main_process:
            mark_complete(target, {"step": step})
            mirror.upload(target)
        accelerator.wait_for_everyone()

    # Seeding with the step means a resumed run sees new data, not the same batches again.
    rng = random.Random(f"{config['seed']}-{accelerator.process_index}-{step}")
    losses, warmup, timed_from = [], 5, None
    model.train()
    while step < config["max_steps"]:
        # All processes must stop on the same step, or the others wait forever.
        stop = torch.tensor(float(budget.spent), device=accelerator.device)
        if accelerator.reduce(stop, "sum").item() > 0:
            break
        texts = [sentence(rng) for _ in range(config["batch_per_gpu"])]
        batch = tokenizer(
            texts, padding="max_length", truncation=True, max_length=config["max_tokens"], return_tensors="pt"
        ).to(accelerator.device)
        with accelerator.autocast():
            # Dropout is off in this model family, so hiding random words makes the two copies differ.
            views = []
            for _ in range(2):
                hide = torch.rand(batch["input_ids"].shape, device=accelerator.device) < 0.15
                ids = batch["input_ids"].masked_fill(
                    hide & (batch["attention_mask"] == 1), tokenizer.mask_token_id
                )
                views.append(ids)
            both = model(
                input_ids=torch.cat(views), attention_mask=batch["attention_mask"].repeat(2, 1)
            ).last_hidden_state[:, 0]
        a, b = F.normalize(both.float(), dim=-1).chunk(2)
        loss = F.cross_entropy(a @ b.T / 0.05, torch.arange(len(a), device=a.device))
        if not math.isfinite(loss.item()):
            raise SystemExit(
                f"Loss became {loss.item()} at step {step}. Stopping instead of wasting GPU time."
            )
        accelerator.backward(loss)
        accelerator.clip_grad_norm_(model.parameters(), 1.0)
        optimizer.step()
        optimizer.zero_grad()
        step += 1
        losses.append(loss.item())
        if step - resumed_from == warmup:
            timed_from = time.monotonic()
        if step % config["save_every"] == 0:
            save()
        if step % 20 == 0:
            accelerator.print(f"step {step}  loss {loss.item():.4f}  {budget.used:.1f} min")

    if latest_checkpoint(checkpoints) != checkpoints / f"step-{step}" and step > resumed_from:
        save()

    timed_steps = step - resumed_from - warmup
    rate = timed_steps / (time.monotonic() - timed_from) if timed_from and timed_steps > 0 else None
    peak = torch.tensor(
        torch.cuda.max_memory_allocated() / 1e9 if torch.cuda.is_available() else 0.0,
        device=accelerator.device,
    )
    peaks = accelerator.gather(peak.unsqueeze(0)).tolist()
    if accelerator.is_main_process:
        write_report(
            folder / "report.json", config,
            processes=accelerator.num_processes,
            device=torch.cuda.get_device_name() if torch.cuda.is_available() else "cpu",
            precision=accelerator.mixed_precision,
            resumed_from=resumed_from, final_step=step,
            first_loss=losses[0] if losses else None, last_loss=losses[-1] if losses else None,
            steps_per_second=rate,
            examples_per_second=rate and rate * config["batch_per_gpu"] * accelerator.num_processes,
            peak_gpu_memory_gb=peaks, minutes=budget.used,
        )  # fmt: skip
        accelerator.print((folder / "report.json").read_text(encoding="utf-8"))
    accelerator.end_training()


if __name__ == "__main__":
    main()
