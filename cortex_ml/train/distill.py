"""The loss with which a small search model learns from a teacher."""

from __future__ import annotations

import torch
from sentence_transformers.sentence_transformer.losses import CachedMultipleNegativesRankingLoss
from sentence_transformers.util import all_gather, all_gather_with_grad
from torch import Tensor
from torch.nn.functional import cross_entropy, normalize


class DistillLoss(CachedMultipleNegativesRankingLoss):
    """Up to three goals, each with its weight.

    copy: every text gets the same vector as from the teacher.
    rank: each question sorts the passages of the batch like the teacher.
    contrast: each question prefers its right passage, as when training without a teacher.

    `labels` holds the row in `teacher` for every text of an example.
    """

    def __init__(self, model, teacher: Tensor, weights: dict[str, float], **options):
        super().__init__(model, **options)
        unknown = set(weights) - {"copy", "rank", "contrast"}
        if unknown or not any(weights.values()):
            raise ValueError(f"weights need copy, rank or contrast, got {weights}")
        self.weights = weights
        # Not a buffer: it would be saved with every checkpoint and sent between the GPUs.
        self.teacher = [teacher]

    def _teacher(self, rows: Tensor) -> Tensor:
        if self.teacher[0].device != rows.device:
            self.teacher[0] = self.teacher[0].to(rows.device)
        return normalize(self.teacher[0][rows].float(), dim=-1)

    def _copy(self, texts: list[Tensor], labels: Tensor) -> Tensor:
        same = [(normalize(t, dim=-1) * self._teacher(labels[:, i])).sum(-1) for i, t in enumerate(texts)]
        return 1 - torch.stack(same).mean()

    def _rank(self, texts: list[Tensor], labels: Tensor) -> Tensor:
        """Passages of both GPUs, in the same order for the model and the teacher."""
        documents, rows = texts[1:], [labels[:, i].contiguous() for i in range(1, len(texts))]
        if self.gather_across_devices:
            documents = [all_gather_with_grad(d) for d in documents]
            rows = [all_gather(r) for r in rows]
        own = normalize(texts[0], dim=-1) @ normalize(torch.cat(documents), dim=-1).T
        wanted = (self._teacher(labels[:, 0]) @ self._teacher(torch.cat(rows)).T * self.scale).softmax(-1)
        least = -(wanted * wanted.clamp_min(1e-12).log()).sum(-1).mean()  # makes a perfect copy score 0
        return cross_entropy(own * self.scale, wanted) - least

    def calculate_loss(self, reps, labels=None, *, with_backward: bool = False) -> Tensor:
        total = torch.zeros((), device=reps[0][0].device)
        with torch.autocast(total.device.type, enabled=False):
            for goal, term in (("copy", self._copy), ("rank", self._rank)):
                if weight := self.weights.get(goal, 0):
                    value = weight * term([torch.cat(r).float() for r in reps], labels)
                    if with_backward:
                        value.backward()
                        value = value.detach()
                    total = total + value
            if weight := self.weights.get("contrast", 0):
                if weight != 1:
                    raise ValueError("contrast is 0 or 1, change the other weights instead")
                total = total + super().calculate_loss(
                    [[p.float() for p in r] for r in reps], labels, with_backward=with_backward
                )
        return total
