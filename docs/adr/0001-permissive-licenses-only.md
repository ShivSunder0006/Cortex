# 0001: Train only on permissively licensed data and models

**Status:** accepted, 2026-12-25

**Decision.** Every dataset used for training, and every model we fine-tune or distil from, must allow
commercial use without a revenue limit. [data_licenses.md](../data_licenses.md) lists each one.

**Why.** The weights are published for startups and recruiters to try. A non-commercial license on one
training set would put that in doubt for all of them.

**Consequences**
- MS MARCO, ANLI, DialogSum, TACRED, CoNLL-2003 and AG News from the original brief are not used.
- `all-MiniLM-L6-v2` is only a comparison baseline, because it was trained on MS MARCO.
- Scores may be lower than models trained on MS MARCO. We report that openly.
- ShareAlike data (CC-BY-SA) is allowed. Whether ShareAlike reaches trained weights is legally
  unsettled, so every model card credits its sources. This is not legal advice.

**Revisit if** a needed task has no permissive dataset and synthetic data does not close the gap.
