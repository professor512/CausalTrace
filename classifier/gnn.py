"""
Small graph model for comparison — CausalTrace (CT-3.1.6, optional/stretch)

Model: SGC, Simplified Graph Convolution (Wu et al., "Simplifying Graph
Convolutional Networks", ICML 2019). A K-layer GCN with the non-linearities
removed collapses to a fixed propagation followed by a linear classifier:

    H = [X, Â X, Â² X]            Â = D^-1/2 (A + I) D^-1/2   (K = 2)
    y = softmax(H_v W)            logistic regression on the blamed node v

where X holds every node's CT-3.1.3 features for one run and A is the run's
execution DAG (the trace's edges, taken undirected). Each node's
representation thus mixes in its neighbours' evidence within two hops, which
is what a GNN adds over the per-node GBM: e.g. a truncated critic sitting
next to a perfectly healthy tool_caller.

Why SGC rather than a message-passing GCN with a deep-learning framework:
it is the standard small GNN baseline, it trains in milliseconds with no new
dependency (numpy + scikit-learn only; no torch in this project), and with
5-node chains a deeper or attention-based GNN has nothing more to aggregate.

    rows = graph_rows(build_dataset())          # needs every node, not the CSV
    res  = compare_with_gbm(rows_csv, rows)     # same folds as the GBM
"""
from __future__ import annotations

from typing import Iterable, Mapping, Optional

import numpy as np

from classifier.dataset import Dataset, classification_rows
from classifier.evaluate import (
    cross_validate,
    gbm_predictor,
    grouped_folds,
    leave_one_fault_out,
    recall_by_class,
)
from classifier.features import FEATURE_NAMES, to_matrix
from classifier.taxonomy import FAILURE_TYPES

K_HOPS = 2


def normalized_adjacency(n: int, edges: Iterable[tuple]) -> np.ndarray:
    A = np.eye(n)
    for i, j in edges:
        A[i, j] = A[j, i] = 1.0
    d = A.sum(axis=1)
    inv = 1.0 / np.sqrt(d)
    return A * inv[:, None] * inv[None, :]


def propagate(X: np.ndarray, A_hat: np.ndarray, k: int = K_HOPS) -> np.ndarray:
    """[X, ÂX, ..., Â^k X] with NaN ('does not apply') read as 0."""
    X = np.nan_to_num(X, nan=0.0)
    blocks, cur = [X], X
    for _ in range(k):
        cur = A_hat @ cur
        blocks.append(cur)
    return np.hstack(blocks)


def sgc_feature_names(k: int = K_HOPS) -> tuple:
    return tuple(f"h{hop}_{n}" for hop in range(k + 1) for n in FEATURE_NAMES)


def graph_rows(ds: Dataset, k: int = K_HOPS) -> dict:
    """scenario name -> SGC feature dict of its blamed, labelled node.

    v1 traces are sequential chains over the recorded nodes (Data Model §6:
    one `sequential` edge between consecutive nodes), so the edges are
    (i, i+1) in recorded order."""
    names = sgc_feature_names(k)
    out = {}
    for run in ds.runs:
        X = to_matrix([n["features"] for n in run.nodes])
        n = X.shape[0]
        H = propagate(X, normalized_adjacency(n, [(i, i + 1) for i in range(n - 1)]), k)
        for pos, node in enumerate(run.nodes):
            if node["agent_role"] == run.scenario.ground_truth_role and node["blame"] > 0:
                out[run.scenario.name] = dict(zip(names, map(float, H[pos])))
    return out


class SGCClassifier:
    """StandardScaler + class-balanced multinomial logistic regression."""

    def __init__(self, C: float = 1.0, feature_names: Optional[tuple] = None):
        self.C = C
        self.feature_names = feature_names or sgc_feature_names()
        self.model = None

    def fit(self, rows: list) -> "SGCClassifier":
        from sklearn.linear_model import LogisticRegression
        from sklearn.pipeline import make_pipeline
        from sklearn.preprocessing import StandardScaler

        X = to_matrix([r["features"] for r in rows], self.feature_names)
        self.model = make_pipeline(
            StandardScaler(),
            LogisticRegression(C=self.C, class_weight="balanced", max_iter=5000),
        )
        self.model.fit(np.nan_to_num(X), [r["label"] for r in rows])
        return self

    def predict_proba(self, rows: list) -> np.ndarray:
        X = np.nan_to_num(to_matrix([r["features"] for r in rows], self.feature_names))
        raw = self.model.predict_proba(X)
        out = np.zeros((raw.shape[0], len(FAILURE_TYPES)))
        for j, c in enumerate(self.model.classes_):
            out[:, FAILURE_TYPES.index(str(c))] = raw[:, j]
        return out


def sgc_predictor(C: float = 1.0):
    def run(train, test):
        clf = SGCClassifier(C).fit(train)
        proba = clf.predict_proba(test)
        labels = [FAILURE_TYPES[int(np.argmax(p))] for p in proba]
        return labels, [float(p[FAILURE_TYPES.index(r["label"])]) for p, r in zip(proba, test)]
    return run


def with_graph_features(rows: Iterable[Mapping], graph: Mapping[str, dict]) -> list:
    """Copy of `rows` with features replaced by the SGC features of the same
    scenario (rows keep their order, so the CV folds are identical)."""
    out = []
    for r in rows:
        if r["scenario"] not in graph:
            raise KeyError(f"no graph features for scenario {r['scenario']!r}")
        out.append({**r, "features": graph[r["scenario"]]})
    return out


def compare_with_gbm(rows: Iterable[Mapping], graph: Mapping[str, dict]) -> dict:
    """GBM vs SGC on the same grouped folds and the same LOFO protocol."""
    labelled = [r for r in classification_rows(rows) if not r["seed_group"]]
    graph_labelled = with_graph_features(labelled, graph)
    folds = grouped_folds(labelled)
    gbm, sgc = gbm_predictor(), sgc_predictor()
    return {
        "gbm": cross_validate(labelled, gbm, folds),
        "gnn": cross_validate(graph_labelled, sgc, folds),
        "gbm_lofo_recall": recall_by_class(leave_one_fault_out(labelled, gbm)),
        "gnn_lofo_recall": recall_by_class(leave_one_fault_out(graph_labelled, sgc)),
        "gnn_lofo": leave_one_fault_out(graph_labelled, sgc),
        "k_hops": K_HOPS,
    }


def render_comparison(cmp: dict) -> str:
    def f(x):
        return f"{x:.3f}"

    g, n = cmp["gbm"], cmp["gnn"]
    classes = [c for c in FAILURE_TYPES if c in cmp["gbm_lofo_recall"]]
    L = ["## GNN comparison (CT-3.1.6)", "",
         f"SGC (K={cmp['k_hops']} hops over the execution DAG, class-balanced logistic regression) vs the GBM, "
         "same grouped folds.", "",
         "| model | CV macro-F1 | CV accuracy | weakest (CV) | "
         + " | ".join(f"LOFO recall `{c}`" for c in classes) + " |",
         "|---|---:|---:|---|" + "---:|" * len(classes)]
    for name, r, rec in (("GBM", g, cmp["gbm_lofo_recall"]), ("SGC (GNN)", n, cmp["gnn_lofo_recall"])):
        L.append(f"| {name} | {f(r['macro_f1'])} | {f(r['accuracy'])} | `{r['weakest_class']}` | "
                 + " | ".join(f(rec.get(c, 0.0)) for c in classes) + " |")
    L += ["", "| failure type | GBM F1 | SGC F1 |", "|---|---:|---:|"]
    for c in FAILURE_TYPES:
        L.append(f"| `{c}` | {f(g['per_class'][c]['f1'])} | {f(n['per_class'][c]['f1'])} |")
    L.append("")
    return "\n".join(L)


__all__ = ["SGCClassifier", "compare_with_gbm", "graph_rows", "normalized_adjacency", "propagate",
           "render_comparison", "sgc_predictor"]
