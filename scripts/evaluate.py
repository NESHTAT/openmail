"""uv run python -m scripts.evaluate — local rules only, no credentials required."""

import argparse
import json
from collections import Counter
from pathlib import Path
from time import perf_counter

from backend.intelligence import analyze


def evaluate_threads(corpus):
    tp = fp = fn = exact = 0
    for subject, body, expected in corpus:
        if len(set(expected)) != len(expected) or any(not q or q not in body for q in expected):
            raise ValueError(f"Invalid reference quotes: {subject}")
        found = analyze(subject, body)["requests"]
        matches = sum((Counter(found) & Counter(expected)).values())
        tp += matches
        fp += len(found) - matches
        fn += len(expected) - matches
        exact += found == expected
    return dict(n=len(corpus), exact=exact, tp=tp, fp=fp, fn=fn)


parser = argparse.ArgumentParser()
mode = parser.add_mutually_exclusive_group()
mode.add_argument("--extra", action="store_true", help="Evaluate the additional synthetic examples")
mode.add_argument("--threads", action="store_true", help="Compare all request quotes in order")
args = parser.parse_args()
name = (
    "corpus_threads.json" if args.threads else "corpus_extra.json" if args.extra else "corpus.json"
)
corpus = json.loads(
    (Path(__file__).resolve().parents[1] / "tests" / name).read_text(encoding="utf-8")
)
if args.threads:
    print(json.dumps(evaluate_threads(corpus)))
    raise SystemExit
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
