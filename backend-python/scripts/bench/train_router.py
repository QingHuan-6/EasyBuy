"""冻结本地 BGE-M3。仅训练集拟合，验证集校准与选型，最后一次性评估留出集。"""

import json
from collections import Counter
from itertools import product
from pathlib import Path

import numpy as np
from scipy.optimize import minimize_scalar
from scipy.special import softmax
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import f1_score, log_loss

OUT = Path(__file__).resolve().parents[2] / ".local/bench/local-router-v1"


def knn(x, train, y, n):
    sim = x @ train.T
    idx = np.argsort(-sim, axis=1)[:, :5]
    weights = 1 / np.maximum(1e-6, 1 - np.take_along_axis(sim, idx, axis=1))
    votes = (np.eye(n)[y[idx]] * weights[:, :, None]).sum(axis=1)
    # 平滑确保未获票的类别有有限的对数概率。
    return np.log(votes + 0.1)


def fit_gate(p, y):
    best = None
    scores = np.sort(p, axis=1)
    for threshold, gap in product(
        [0.5, 0.6, 0.7, 0.8, 0.9, 0.95], [0.1, 0.2, 0.3, 0.4, 0.5]
    ):
        mask = (scores[:, -1] >= threshold) & (scores[:, -1] - scores[:, -2] >= gap)
        count = int(mask.sum())
        if count < 5:
            continue
        acc = float(np.mean(p.argmax(1)[mask] == y[mask]))
        if acc >= 0.95:
            candidate = (count, acc, threshold, gap)
            if best is None or candidate > best:
                best = candidate
    return list(best) if best else [0, None, 1.1, 1.1]


def metrics(p, y, gate):
    pred = p.argmax(1)
    scores = np.sort(p, axis=1)
    use = (scores[:, -1] >= gate[2]) & (scores[:, -1] - scores[:, -2] >= gate[3])
    return dict(
        n=len(y),
        correct=int((pred == y).sum()),
        macro_f1=round(f1_score(y, pred, average="macro"), 4),
        accepted=int(use.sum()),
        accepted_correct=int((use & (pred == y)).sum()),
        nll=round(log_loss(y, p, labels=np.arange(p.shape[1])), 4),
    )


def main():
    rows = [
        json.loads(line)
        for line in (OUT / "features.jsonl").read_text("utf8").splitlines()
    ]
    sets = {
        k: [r for r in rows if r["split"] == k]
        for k in ("train", "valid", "test", "probe")
    }
    assert len({(r["family"], r["split"]) for r in rows if "family" in r}) == len(
        {r["family"] for r in rows if "family" in r}
    )
    labels = sorted({r["label"] for r in sets["train"]})
    X = {k: np.array([r["vector"] for r in g]) for k, g in sets.items()}
    y = {
        k: np.array([labels.index(r["label"]) for r in g])
        for k, g in sets.items()
        if k != "probe"
    }
    lr = LogisticRegression(C=10, class_weight="balanced", max_iter=1000).fit(
        X["train"], y["train"]
    )
    models = {
        "lr": lr.decision_function,
        "knn": lambda x: knn(x, X["train"], y["train"], len(labels)),
    }
    report = dict(
        sizes={k: len(g) for k, g in sets.items()},
        train_counts=Counter(r["label"] for r in sets["train"]),
        embedding_ms=np.percentile(
            [r["embedding_ms"] for r in rows], [50, 95]
        ).tolist(),
    )
    for name, fn in models.items():
        z = fn(X["valid"])
        t = minimize_scalar(
            lambda temp: log_loss(
                y["valid"], softmax(z / temp, axis=1), labels=np.arange(len(labels))
            ),
            bounds=(0.05, 10),
            method="bounded",
        ).x
        p = softmax(z / t, axis=1)
        gate = fit_gate(p, y["valid"])
        report[name] = dict(
            temperature=t, gate=gate, valid=metrics(p, y["valid"], gate)
        )
    winner = max(
        models, key=lambda k: (report[k]["gate"][0], report[k]["valid"]["macro_f1"])
    )
    report["winner"] = winner
    for name, fn in models.items():
        z = fn(X["test"])
        t = report[name]["temperature"]
        gate = report[name]["gate"]
        p = softmax(z / t, axis=1)
        report[name]["test"] = metrics(p, y["test"], gate)
        report[name]["uncalibrated_test_nll"] = metrics(
            softmax(z, axis=1), y["test"], gate
        )["nll"]
        predictions = []
        for split in ("test", "probe"):
            for row, probs in zip(sets[split], softmax(fn(X[split]) / t, axis=1)):
                a, b = probs.argsort()[-2:][::-1]
                predictions.append(
                    dict(
                        split=split,
                        group=row["group"],
                        query=row["query"],
                        label=row.get("label"),
                        intent=labels[a],
                        confidence=round(probs[a], 5),
                        margin=round(probs[a] - probs[b], 5),
                        accepted=bool(
                            probs[a] >= gate[2] and probs[a] - probs[b] >= gate[3]
                        ),
                    )
                )
        (OUT / (name + "-predictions.json")).write_text(
            json.dumps(predictions, ensure_ascii=False, indent=2), "utf8"
        )
    artifact = dict(
        model="BAAI/bge-m3",
        kind=winner,
        labels=labels,
        temperature=report[winner]["temperature"],
        threshold=report[winner]["gate"][2],
        margin=report[winner]["gate"][3],
    )
    if winner == "lr":
        artifact.update(weights=lr.coef_.tolist(), bias=lr.intercept_.tolist())
    else:
        artifact.update(samples=X["train"].tolist(), targets=y["train"].tolist())
    (OUT / "router.json").write_text(json.dumps(artifact), "utf8")
    (OUT / "metrics.json").write_text(json.dumps(report, indent=2), "utf8")
    print(report)


if __name__ == "__main__":
    main()
