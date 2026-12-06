"""
Tag a blame report with failure types — CausalTrace (CT-3.1.7)

    report = score_trace(trace, corrector, test_case)     # Layer 2: WHICH node
    tags   = tag_report(report, trace)                    # Layer 3: WHAT KIND
    report.node("retriever").predicted_failure_type       # -> "stale_retrieval"
    report.failure_type                                   # primary root cause's type

Only *blamed* nodes (blame > 0) are classified: the causal engine has shown
by replay that correcting them fixes the run, and the classifier was trained
on exactly such nodes. Unblamed nodes keep `predicted_failure_type = None`,
as do all nodes of runs that did not fail or that no correction fixed
(`not_failed`, `unattributed`, `inconclusive`): there is no causally
established faulty node to describe.

Each tag is also returned as a `NodeClassification` carrying the exact
feature vector used (`features_snapshot`) and the model version, which is
what `api.db.replay_store` persists to `classification_results`, so a stored
tag can always be traced to its replay batch and reproduced.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Optional

from classifier.features import node_features, snapshot
from classifier.model import FailureClassifier, load_default_classifier


@dataclass(frozen=True)
class NodeClassification:
    node_id: str
    agent_role: str
    predicted_failure_type: str
    confidence: float
    probabilities: dict
    features_snapshot: dict
    model_version: str

    def to_dict(self) -> dict:
        return {k: getattr(self, k) for k in self.__dataclass_fields__}


def _trace_dict(trace: Any) -> dict:
    return trace.to_dict() if hasattr(trace, "to_dict") and not isinstance(trace, dict) else dict(trace)


def classify_report(report, trace, classifier: Optional[FailureClassifier] = None) -> list[NodeClassification]:
    """Predict a failure type for every blamed node. Pure: does not modify `report`."""
    report_dict = report.to_dict() if hasattr(report, "to_dict") else report
    rows = [r for r in node_features(_trace_dict(trace), report_dict) if r["blame"] > 0]
    if not rows:
        return []
    clf = classifier or load_default_classifier()
    preds = clf.predict([r["features"] for r in rows])
    return [
        NodeClassification(
            node_id=r["node_id"], agent_role=r["agent_role"], predicted_failure_type=p.failure_type,
            confidence=p.confidence, probabilities=p.probabilities,
            features_snapshot=snapshot(r["features"]), model_version=clf.version,
        )
        for r, p in zip(rows, preds)
    ]


def tag_report(report, trace, classifier: Optional[FailureClassifier] = None) -> list[NodeClassification]:
    """Classify the blamed nodes and write the tags onto `report` (a
    BlameReport) in place: NodeBlame.predicted_failure_type / _confidence /
    _probabilities, report.classifier and report.classifications."""
    tags = classify_report(report, trace, classifier)
    by_node = {t.node_id: t for t in tags}
    for n in report.nodes:
        t = by_node.get(n.node_id)
        n.predicted_failure_type = t.predicted_failure_type if t else None
        n.failure_type_confidence = t.confidence if t else None
        n.failure_type_probabilities = t.probabilities if t else None
    report.classifications = tags
    report.classifier = tags[0].model_version if tags else (classifier or load_default_classifier()).version
    return tags


__all__ = ["NodeClassification", "classify_report", "tag_report"]
