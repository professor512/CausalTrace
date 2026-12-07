"""
Failure-classifier evaluation — CausalTrace (CT-3.1.5)

    results = evaluate(rows)          # rows: classifier.dataset rows
    print(render_report(results))     # markdown (docs/results/failure_classifier_v2.md)

Protocol
--------
* Unit: one blamed, labelled node (`classification_rows`).
* Split: `StratifiedGroupKFold` (5 folds, fixed seed) grouped by base query,
  so the same customer query never appears in both train and test, only
  with a different fault. The four seed groups are excluded from CV and
  used as a separate held-out test (`seed_holdout`), mirroring how the
  shipped model is trained.
* Metrics: per-class precision / recall / F1 / support on the pooled
  out-of-fold predictions, macro-F1, accuracy, the confusion matrix, and
  the per-fold macro-F1 spread.
* Weakest class: lowest F1; ties broken by the mean out-of-fold
  probability assigned to the true class (lower = less certain), so a
  weakest class is named even when every F1 is 1.0.

Comparisons (same folds):
* `majority`    always the most frequent training class
* `role_only`   the most frequent training label for the node's role —
                how much does the node type alone explain?
* GBM ablations dropping one feature group at a time, plus
  `corrector_free` (role + out_* + io_*: features that need no corrected
  output, i.e. what survives a corrector that fails or is noisy)
* Stress test `leave_one_intent_out`: train on three query intents, test on
  the fourth: generalisation to a kind of request never seen in training.
  Scored over the classes that appear in training (a class the model never
  saw can't be predicted; those rows are reported, not scored).
* Stress test `leave_one_fault_out`: for every failure type produced by
  more than one fault mechanism (hook), train without one mechanism and
  test on it. This asks whether the classifier recognises a *new
  manifestation* of a known failure type, e.g. truncation at the executor
  when it only ever saw truncation at the critic. It is the test that
  separates the classes; in-distribution CV on this synthetic grid does not.

Headline weakest class (`headline_weakest`): the class with the lowest
recall under leave-one-fault-out, if any class drops below 1.0 there (ties
broken by the lower in-distribution mean probability of the true class);
otherwise the in-distribution weakest.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from typing import Callable, Iterable, Mapping, Optional

from classifier.dataset import DATASET_VERSION  # noqa: E402
import numpy as np

from classifier.dataset import classification_rows
from classifier.features import FEATURE_NAMES
from classifier.model import FailureClassifier
from classifier.taxonomy import FAILURE_TYPES

N_SPLITS = 5
SEED = 0

FEATURE_GROUPS = ("role", "causal", "diff", "final", "out", "io")


def group_of(name: str) -> str:
    return name.split("_", 1)[0]


def features_without(*groups: str) -> tuple:
    return tuple(n for n in FEATURE_NAMES if group_of(n) not in groups)


def features_only(*groups: str) -> tuple:
    return tuple(n for n in FEATURE_NAMES if group_of(n) in groups)


ABLATIONS = {
    "all_features": FEATURE_NAMES,
    "no_role": features_without("role"),
    "no_causal": features_without("causal"),
    "no_diff_final": features_without("diff", "final"),
    "no_out_io": features_without("out", "io"),
    "corrector_free": features_only("role", "out", "io"),
    "role_features_only": features_only("role"),
}


# ---------------------------------------------------------------------
# metrics
# ---------------------------------------------------------------------
def per_class_metrics(y_true: list, y_pred: list, classes=FAILURE_TYPES) -> dict:
    out = {}
    for c in classes:
        tp = sum(t == c and p == c for t, p in zip(y_true, y_pred))
        fp = sum(t != c and p == c for t, p in zip(y_true, y_pred))
        fn = sum(t == c and p != c for t, p in zip(y_true, y_pred))
        prec = tp / (tp + fp) if tp + fp else 0.0
        rec = tp / (tp + fn) if tp + fn else 0.0
        f1 = 2 * prec * rec / (prec + rec) if prec + rec else 0.0
        out[c] = {"precision": prec, "recall": rec, "f1": f1, "support": tp + fn}
    return out


def summary(y_true: list, y_pred: list) -> dict:
    pc = per_class_metrics(y_true, y_pred)
    present = [c for c in FAILURE_TYPES if pc[c]["support"] > 0]
    return {
        "accuracy": sum(t == p for t, p in zip(y_true, y_pred)) / len(y_true) if y_true else 0.0,
        "macro_f1": float(np.mean([pc[c]["f1"] for c in present])) if present else 0.0,
        "per_class": pc,
        "n": len(y_true),
    }


def confusion(y_true: list, y_pred: list) -> dict:
    m = {t: {p: 0 for p in FAILURE_TYPES} for t in FAILURE_TYPES}
    for t, p in zip(y_true, y_pred):
        m[t][p] += 1
    return m


def weakest_class(per_class: dict, true_class_proba: Optional[dict] = None) -> str:
    present = [c for c in FAILURE_TYPES if per_class[c]["support"] > 0]
    margin = true_class_proba or {}
    return min(present, key=lambda c: (per_class[c]["f1"], margin.get(c, 1.0), per_class[c]["support"]))


# ---------------------------------------------------------------------
# splits and predictors
# ---------------------------------------------------------------------
def grouped_folds(rows: list, n_splits: int = N_SPLITS, seed: int = SEED) -> list:
    """[(train_idx, test_idx)] grouped by base query, stratified by label."""
    from sklearn.model_selection import StratifiedGroupKFold

    y = [r["label"] for r in rows]
    groups = [r["group"] for r in rows]
    cv = StratifiedGroupKFold(n_splits=n_splits, shuffle=True, random_state=seed)
    return [(list(tr), list(te)) for tr, te in cv.split(np.zeros(len(rows)), y, groups)]


Predictor = Callable[[list, list], tuple]  # (train_rows, test_rows) -> (labels, true-class proba or None)


def gbm_predictor(feature_names=FEATURE_NAMES, backend: str = "hist_gb") -> Predictor:
    def run(train, test):
        clf = FailureClassifier(backend, feature_names=feature_names).fit(train)
        proba = clf.predict_proba([r["features"] for r in test])
        labels = [FAILURE_TYPES[int(np.argmax(p))] for p in proba]
        true_p = [float(p[FAILURE_TYPES.index(r["label"])]) for p, r in zip(proba, test)]
        return labels, true_p
    return run


def majority_predictor(train, test):
    top = Counter(r["label"] for r in train).most_common(1)[0][0]
    return [top] * len(test), None


def role_only_predictor(train, test):
    by_role = defaultdict(Counter)
    for r in train:
        by_role[r["agent_role"]][r["label"]] += 1
    overall = Counter(r["label"] for r in train).most_common(1)[0][0]
    return [by_role[r["agent_role"]].most_common(1)[0][0] if by_role[r["agent_role"]] else overall
            for r in test], None


def cross_validate(rows: list, predictor: Predictor, folds: list) -> dict:
    y_true, y_pred, true_p = [None] * len(rows), [None] * len(rows), [None] * len(rows)
    fold_f1 = []
    for tr, te in folds:
        labels, tp = predictor([rows[i] for i in tr], [rows[i] for i in te])
        for k, i in enumerate(te):
            y_true[i], y_pred[i] = rows[i]["label"], labels[k]
            true_p[i] = tp[k] if tp is not None else None
        fold_f1.append(summary([rows[i]["label"] for i in te], labels)["macro_f1"])
    res = summary(y_true, y_pred)
    res["fold_macro_f1"] = fold_f1
    res["confusion"] = confusion(y_true, y_pred)
    margin = None
    if all(p is not None for p in true_p):
        margin = {c: float(np.mean([p for p, t in zip(true_p, y_true) if t == c]))
                  for c in FAILURE_TYPES if any(t == c for t in y_true)}
    res["mean_true_class_proba"] = margin
    res["weakest_class"] = weakest_class(res["per_class"], margin)
    res["errors"] = [
        {"scenario": rows[i]["scenario"], "role": rows[i]["agent_role"], "true": y_true[i], "pred": y_pred[i]}
        for i in range(len(rows)) if y_true[i] != y_pred[i]
    ]
    return res


def holdout(train: list, test: list, predictor: Predictor) -> dict:
    labels, _ = predictor(train, test)
    res = summary([r["label"] for r in test], labels)
    res["errors"] = [{"scenario": r["scenario"], "true": r["label"], "pred": p}
                     for r, p in zip(test, labels) if r["label"] != p]
    res["seed_cases"] = {r["seed_case"]: {"true": r["label"], "pred": p}
                         for r, p in zip(test, labels) if r.get("seed_case")}
    return res


def leave_one_intent_out(rows: list, predictor: Predictor) -> dict:
    out = {}
    for intent in sorted({r["intent"] for r in rows}):
        train = [r for r in rows if r["intent"] != intent]
        test = [r for r in rows if r["intent"] == intent]
        seen = {r["label"] for r in train}
        labels, _ = predictor(train, test)
        scored = [(r["label"], p) for r, p in zip(test, labels) if r["label"] in seen]
        res = summary([t for t, _ in scored], [p for _, p in scored])
        res["n_unscored"] = len(test) - len(scored)
        res["classes_unseen_in_train"] = sorted({r["label"] for r in test} - seen)
        res["confusion"] = confusion([r["label"] for r in test], labels)
        out[intent] = res
    return out


def fault_key(row: Mapping) -> str:
    return f"{row['hook']}->{row['label']}"


def leave_one_fault_out(rows: list, predictor: Predictor) -> dict:
    """Hold out one (hook, label) mechanism whose label has another mechanism."""
    mechanisms = defaultdict(set)
    for r in rows:
        mechanisms[r["label"]].add(fault_key(r))
    out = {}
    for label in FAILURE_TYPES:
        if len(mechanisms[label]) < 2:
            continue
        for key in sorted(mechanisms[label]):
            train = [r for r in rows if fault_key(r) != key]
            test = [r for r in rows if fault_key(r) == key]
            labels, _ = predictor(train, test)
            out[key] = {
                "label": label, "n": len(test),
                "recall": sum(p == label for p in labels) / len(test),
                "predicted": dict(Counter(labels)),
            }
    return out


def recall_by_class(lofo: dict) -> dict:
    """Pooled recall per class over its held-out mechanisms."""
    hits, totals = Counter(), Counter()
    for r in lofo.values():
        hits[r["label"]] += round(r["recall"] * r["n"])
        totals[r["label"]] += r["n"]
    return {c: hits[c] / totals[c] for c in FAILURE_TYPES if totals[c]}


def permutation_importance(rows: list, folds: list, top: int = 10, seed: int = SEED) -> list:
    """Mean drop in out-of-fold accuracy when one feature's column is shuffled
    (model refit per fold, features permuted only in the test fold)."""
    from classifier.features import to_matrix

    rng = np.random.default_rng(seed)
    drops = defaultdict(list)
    for tr, te in folds:
        clf = FailureClassifier().fit([rows[i] for i in tr])
        X = to_matrix([rows[i]["features"] for i in te])
        y = np.array([rows[i]["label"] for i in te])
        base = float((np.array([str(p) for p in clf.estimator.predict(X)]) == y).mean())
        for j, name in enumerate(FEATURE_NAMES):
            if np.all(np.isnan(X[:, j])) or np.nanstd(X[:, j]) == 0:
                drops[name].append(0.0)
                continue
            Xp = X.copy()
            Xp[:, j] = rng.permutation(Xp[:, j])
            pred = np.array([str(p) for p in clf.estimator.predict(Xp)])
            drops[name].append(float(base - (pred == y).mean()))
    ranked = sorted(((float(np.mean(v)), k) for k, v in drops.items()), reverse=True)
    return [{"feature": k, "mean_accuracy_drop": round(v, 4)} for v, k in ranked[:top]]


# ---------------------------------------------------------------------
# the full evaluation
# ---------------------------------------------------------------------
def evaluate(rows: Iterable[Mapping], *, with_importance: bool = True, backend: str = "hist_gb") -> dict:
    labelled = classification_rows(rows)
    cv_rows = [r for r in labelled if not r["seed_group"]]
    seed_rows = [r for r in labelled if r["seed_group"]]
    folds = grouped_folds(cv_rows)
    gbm = gbm_predictor(backend=backend)

    results = {
        "n_rows": len(labelled), "n_cv_rows": len(cv_rows), "n_seed_rows": len(seed_rows),
        "n_groups": len({r["group"] for r in cv_rows}), "n_splits": N_SPLITS, "backend": backend,
        "class_counts": dict(Counter(r["label"] for r in labelled)),
        "gbm": cross_validate(cv_rows, gbm, folds),
        "baselines": {
            "majority": cross_validate(cv_rows, majority_predictor, folds),
            "role_only": cross_validate(cv_rows, role_only_predictor, folds),
        },
        "ablations": {name: cross_validate(cv_rows, gbm_predictor(feats, backend), folds)
                      for name, feats in ABLATIONS.items() if name != "all_features"},
        "ablations_lofo_recall": {name: recall_by_class(leave_one_fault_out(cv_rows, gbm_predictor(feats, backend)))
                                  for name, feats in ABLATIONS.items() if name != "all_features"},
        "seed_holdout": holdout(cv_rows, seed_rows, gbm) if seed_rows else None,
        "leave_one_intent_out": leave_one_intent_out(cv_rows, gbm),
        "leave_one_fault_out": leave_one_fault_out(cv_rows, gbm),
        "leave_one_fault_out_role_only": leave_one_fault_out(cv_rows, role_only_predictor),
    }
    lofo_recall = recall_by_class(results["leave_one_fault_out"])
    results["leave_one_fault_out_recall"] = lofo_recall
    if lofo_recall and min(lofo_recall.values()) < 1.0:
        margin = results["gbm"].get("mean_true_class_proba") or {}
        # ties on LOFO recall -> the class the model is least sure of in-distribution
        results["headline_weakest"] = min(lofo_recall, key=lambda c: (lofo_recall[c], margin.get(c, 1.0)))
        results["headline_weakest_basis"] = (
            "leave_one_fault_out recall (ties: lower in-distribution mean P(true class))")
    else:
        results["headline_weakest"] = results["gbm"]["weakest_class"]
        results["headline_weakest_basis"] = "in-distribution CV"
    if with_importance:
        results["permutation_importance"] = permutation_importance(cv_rows, folds)
    return results


# ---------------------------------------------------------------------
# report
# ---------------------------------------------------------------------
def _f(x: float) -> str:
    return f"{x:.3f}"


def render_report(res: dict, *, title: str = f"Failure classifier {DATASET_VERSION} — evaluation (CT-3.1.5; v2 retrained in CT-4.4.2)",
                  gnn: Optional[dict] = None) -> str:
    g = res["gbm"]
    L = [f"# {title}", "",
         "Generated by `python scripts/train_failure_classifier.py`. Do not edit by hand.", "",
         f"Dataset: {res['n_rows']} labelled blamed nodes; cross-validation on {res['n_cv_rows']} rows from "
         f"{res['n_groups']} base queries ({res['n_splits']}-fold StratifiedGroupKFold, grouped by base query); "
         f"{res['n_seed_rows']} rows in the 4 seed groups held out. Model: gradient boosting "
         f"(`{res['backend']}`, class-balanced).", "",
         "## Headline (grouped CV, pooled out-of-fold)", "",
         "| model | macro-F1 | accuracy | fold macro-F1 (min–max) |", "|---|---:|---:|---|"]

    def row(name, r):
        ff = r.get("fold_macro_f1") or [r["macro_f1"]]
        return f"| {name} | {_f(r['macro_f1'])} | {_f(r['accuracy'])} | {_f(min(ff))}–{_f(max(ff))} |"

    L.append(row("**GBM (all features)**", g))
    L.append(row("baseline: majority class", res["baselines"]["majority"]))
    L.append(row("baseline: node role only", res["baselines"]["role_only"]))
    if gnn:
        L.append(row("GNN (SGC, CT-3.1.6)", gnn))

    L += ["", "## Per class (GBM)", "",
          "| failure type | precision | recall | F1 | support | mean P(true class) |",
          "|---|---:|---:|---:|---:|---:|"]
    margin = g.get("mean_true_class_proba") or {}
    for c in FAILURE_TYPES:
        m = g["per_class"][c]
        L.append(f"| `{c}` | {_f(m['precision'])} | {_f(m['recall'])} | {_f(m['f1'])} | {m['support']} | "
                 f"{_f(margin[c]) if c in margin else '–'} |")
    L += ["", f"In-distribution weakest class: `{g['weakest_class']}` (lowest F1, ties broken by mean "
          "probability given to the true class).", "", "### Confusion matrix (rows = true, columns = predicted)", "",
          "| | " + " | ".join(f"`{c}`" for c in FAILURE_TYPES) + " |",
          "|---|" + "---:|" * len(FAILURE_TYPES)]
    for t in FAILURE_TYPES:
        L.append(f"| `{t}` | " + " | ".join(str(g["confusion"][t][p]) for p in FAILURE_TYPES) + " |")
    if g["errors"]:
        L += ["", "Misclassified (out-of-fold):", ""]
        L += [f"- `{e['scenario']}`: {e['true']} → {e['pred']}" for e in g["errors"][:15]]

    lofo_cols = [c for c in FAILURE_TYPES if c in res["leave_one_fault_out_recall"]]
    L += ["", "## Ablations (same folds)", "",
          "Grouped-CV macro-F1, plus pooled recall under leave-one-fault-out (next section) for the classes "
          "that have more than one fault mechanism.", "",
          "| features | macro-F1 | weakest class | its F1 | "
          + " | ".join(f"LOFO recall `{c}`" for c in lofo_cols) + " |",
          "|---|---:|---|---:|" + "---:|" * len(lofo_cols)]
    all_rec = res["leave_one_fault_out_recall"]
    L.append("| `all_features` | " + f"{_f(g['macro_f1'])} | `{g['weakest_class']}` | "
             f"{_f(g['per_class'][g['weakest_class']]['f1'])} | "
             + " | ".join(_f(all_rec[c]) for c in lofo_cols) + " |")
    for name, r in res["ablations"].items():
        w = r["weakest_class"]
        rec = res["ablations_lofo_recall"][name]
        L.append(f"| `{name}` | {_f(r['macro_f1'])} | `{w}` | {_f(r['per_class'][w]['f1'])} | "
                 + " | ".join(_f(rec.get(c, 0.0)) for c in lofo_cols) + " |")

    lf, lf_role = res["leave_one_fault_out"], res["leave_one_fault_out_role_only"]
    L += ["", "## Stress test: leave one fault mechanism out", "",
          "For each failure type produced by more than one hook, train without that hook and test on it: "
          "does the model recognise a new manifestation of a known failure type?", "",
          "| held-out mechanism (hook → label) | rows | GBM recall | GBM predicted | role-only recall |",
          "|---|---:|---:|---|---:|"]
    for key, r in lf.items():
        pred = ", ".join(f"{k} {v}" for k, v in sorted(r["predicted"].items(), key=lambda kv: -kv[1]))
        L.append(f"| `{key}` | {r['n']} | {_f(r['recall'])} | {pred} | {_f(lf_role[key]['recall'])} |")
    rec = res["leave_one_fault_out_recall"]
    L += ["", "Pooled recall per class over its held-out mechanisms: "
          + ", ".join(f"`{c}` {_f(v)}" for c, v in rec.items()) + "."]

    lo = res["leave_one_intent_out"]
    L += ["", "## Stress test: leave one intent out", "",
          "Train on three kinds of customer request, test on the fourth (scored over classes seen in "
          "training; rows of an unseen class can't be predicted and are listed, not scored).", "",
          "| held-out intent | scored rows | macro-F1 | accuracy | unseen classes (unscored rows) |",
          "|---|---:|---:|---:|---|"]
    for intent, r in lo.items():
        unseen = ", ".join(f"`{c}`" for c in r["classes_unseen_in_train"])
        unseen = f"{unseen} ({r['n_unscored']})" if unseen else "–"
        L.append(f"| {intent} | {r['n']} | {_f(r['macro_f1'])} | {_f(r['accuracy'])} | {unseen} |")

    L += ["", f"## Weakest class: `{res['headline_weakest']}`", "",
          f"Basis: {res['headline_weakest_basis']}. In-distribution (grouped CV) weakest: "
          f"`{g['weakest_class']}` (F1 {_f(g['per_class'][g['weakest_class']]['f1'])})."]

    sh = res.get("seed_holdout")
    if sh:
        L += ["", "## Seed holdout", "",
              f"Trained on every non-seed group, tested on the {sh['n']} runs of the 4 seed groups: "
              f"accuracy {_f(sh['accuracy'])}, macro-F1 {_f(sh['macro_f1'])}.", "",
              "| seed case | true | predicted |", "|---|---|---|"]
        L += [f"| `{k}` | `{v['true']}` | `{v['pred']}` |" for k, v in sorted(sh["seed_cases"].items())]

    if res.get("permutation_importance"):
        L += ["", "## Permutation importance (top features)", "",
              "| feature | mean accuracy drop |", "|---|---:|"]
        L += [f"| `{p['feature']}` | {p['mean_accuracy_drop']:.4f} |" for p in res["permutation_importance"]]
    L.append("")
    return "\n".join(L)


__all__ = ["ABLATIONS", "cross_validate", "evaluate", "grouped_folds", "per_class_metrics", "render_report",
           "role_only_predictor", "summary", "weakest_class"]
