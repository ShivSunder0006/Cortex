"""Creates fixtures/trec_eval_golden.json with the reference library. Only needed to change the fixture.

docker run --rm -v "$PWD/fixtures:/f" python:3.12-slim \
    sh -c "pip install -q pytrec-eval-terrier==0.5.11 && python /f/make_trec_eval_golden.py"
"""

import json
import random
from pathlib import Path

import pytrec_eval

rng = random.Random(7)
docs = [f"d{i}" for i in range(300)]
qrels, run = {}, {}
for q in range(40):
    judged = rng.sample(docs, rng.randint(1, 60))
    grades = {d: rng.choice([0, 0, 1, 1, 2, 3]) for d in judged}
    grades[judged[0]] = max(1, grades[judged[0]])
    ranked = rng.sample(docs, rng.choice([3, 10, 100, 150]))
    # Put some relevant documents near the top, so scores are not all close to zero.
    ranked = list(dict.fromkeys(rng.sample(judged, min(len(judged), 4)) + ranked)) if q % 2 else ranked
    qrels[f"q{q}"], run[f"q{q}"] = grades, ranked

scored = {q: {d: float(len(r) - i) for i, d in enumerate(r)} for q, r in run.items()}
wanted = {"ndcg_cut.10", "recall.5,10", "map_cut.100"}
golden = pytrec_eval.RelevanceEvaluator(qrels, wanted).evaluate(scored)
# trec_eval has no cut-off for reciprocal rank, so give it only the first ten results.
top10 = {q: dict(list(s.items())[:10]) for q, s in scored.items()}
for q, v in pytrec_eval.RelevanceEvaluator(qrels, {"recip_rank"}).evaluate(top10).items():
    golden[q]["recip_rank"] = v["recip_rank"]
Path(__file__).with_name("trec_eval_golden.json").write_text(
    json.dumps({"qrels": qrels, "run": run, "golden": golden}, separators=(",", ":")) + "\n"
)
