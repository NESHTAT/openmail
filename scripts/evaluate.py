"""uv run python -m scripts.evaluate — local rules only, no credentials required."""

import json
from pathlib import Path
from time import perf_counter

from backend.intelligence import analyze

corpus = json.loads((Path(__file__).resolve().parents[1] / "tests/corpus.json").read_text())
correct = tp = fp = fn = cited = 0
start = perf_counter()
for subject, body, category, task in corpus:
    result = analyze(subject, body)
    predicted = bool(result["task"])
    correct += result["category"] == category
    tp += task and predicted
    fp += not task and predicted
    fn += task and not predicted
    cited += predicted and result["task"] in body
elapsed = perf_counter() - start
print(
    json.dumps(
        dict(
            n=len(corpus),
            category_correct=correct,
            tp=tp,
            fp=fp,
            fn=fn,
            verbatim=cited,
            precision=tp / (tp + fp) if tp + fp else None,
            recall=tp / (tp + fn),
            seconds=elapsed,
        )
    )
)
