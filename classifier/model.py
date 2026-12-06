"""
Baseline failure classifier — CausalTrace (CT-3.1.4)

    clf = FailureClassifier().fit(rows)          # rows: classifier.dataset rows
    clf.predict([features])[0].failure_type      # -> "stale_retrieval"
    clf = load_default_classifier()              # what the replay pipeline uses

Model: gradient-boosted decision trees on the CT-3.1.3 features.

  backend "hist_gb" (default)  scikit-learn HistGradientBoostingClassifier:
                               histogram-binned GBDT, the algorithm LightGBM
                               popularised, with native NaN handling (our
                               "feature does not apply" value). Pure wheel,
                               no native toolchain, already a dependency.
  backend "lightgbm"           lightgbm.LGBMClassifier with matching
                               hyper-parameters, if `lightgbm` is installed
                               (it is optional: not in requirements.txt).

Both use class_weight="balanced" (the classes are imbalanced: 401
hallucinated_tool_arg vs 39 stale_retrieval rows) and a fixed seed, so
training is deterministic.

The shipped ("default") model is trained on the committed dataset minus
the four seed groups (`default_training_rows`), so the Phase 1 seed cases
used in demos are always predicted out-of-sample. It is trained in memory
on first use (about a second) unless `scripts/train_failure_classifier.py`
has saved an artifact for the installed scikit-learn version; artifacts are
local build products (classifier/artifacts/ is git-ignored) because a
pickled model is code and is tied to one library version.
"""
from __future__ import annotations

import json
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Mapping, Optional, Sequence

import numpy as np

from classifier.dataset import DATASET_VERSION, DEFAULT_DATASET_PATH, classification_rows, load_rows
from classifier.features import FEATURE_NAMES, to_matrix
from classifier.taxonomy import FAILURE_TYPES

MODEL_VERSION = f"gbm-{DATASET_VERSION}"
BACKENDS = ("hist_gb", "lightgbm")
ARTIFACT_DIR = Path(__file__).resolve().parent / "artifacts"
DEFAULT_ARTIFACT_PATH = ARTIFACT_DIR / f"failure_classifier_{DATASET_VERSION}.joblib"

HIST_GB_PARAMS = dict(
    max_iter=200, learning_rate=0.1, max_leaf_nodes=15, min_samples_leaf=5,
    l2_regularization=0.0, class_weight="balanced", early_stopping=False, random_state=0,
)
LIGHTGBM_PARAMS = dict(
    n_estimators=200, learning_rate=0.1, num_leaves=15, min_child_samples=5,
    class_weight="balanced", random_state=0, deterministic=True, verbose=-1,
)


@dataclass(frozen=True)
class Prediction:
    failure_type: str
    confidence: float            # probability of failure_type
    probabilities: dict          # failure type -> probability (all 5, sums to 1)

    def to_dict(self) -> dict:
        return {"failure_type": self.failure_type, "confidence": self.confidence,
                "probabilities": self.probabilities}


def lightgbm_available() -> bool:
    try:
        import lightgbm  # noqa: F401
    except Exception:  # noqa: BLE001
        return False
    return True


def _make_estimator(backend: str, params: Optional[dict]):
    if backend == "hist_gb":
        from sklearn.ensemble import HistGradientBoostingClassifier

        return HistGradientBoostingClassifier(**{**HIST_GB_PARAMS, **(params or {})})
    if backend == "lightgbm":
        if not lightgbm_available():
            raise RuntimeError("backend 'lightgbm' needs `pip install lightgbm` (optional dependency)")
        from lightgbm import LGBMClassifier

        return LGBMClassifier(**{**LIGHTGBM_PARAMS, **(params or {})})
    raise ValueError(f"unknown backend {backend!r}; use one of {BACKENDS}")


class FailureClassifier:
    def __init__(self, backend: str = "hist_gb", *, feature_names: Sequence[str] = FEATURE_NAMES,
                 params: Optional[dict] = None):
        self.backend = backend
        self.feature_names = tuple(feature_names)
        self.params = dict(params or {})
        self.estimator = None
        self.trained_classes: tuple = ()
        self.metadata: dict = {}

    # ---------------- training
    def fit(self, rows: Iterable[Mapping]) -> "FailureClassifier":
        rows = list(rows)
        return self.fit_features([r["features"] for r in rows], [r["label"] for r in rows],
                                 n_groups=len({r.get("group") for r in rows}))

    def fit_features(self, features: Sequence[Mapping], labels: Sequence[str], **meta) -> "FailureClassifier":
        bad = set(labels) - set(FAILURE_TYPES)
        if bad:
            raise ValueError(f"labels outside the taxonomy: {sorted(bad)}")
        if len(set(labels)) < 2:
            raise ValueError("need at least two classes to train")
        X = to_matrix(features, self.feature_names)
        # A column with no value at all in this training set (e.g. retriever-only
        # features when no retriever node is in it) breaks histogram binning;
        # give it a constant so the trees simply never split on it.
        X[:, np.all(np.isnan(X), axis=0)] = 0.0
        self.estimator = _make_estimator(self.backend, self.params)
        self.estimator.fit(X, np.asarray(labels))
        self.trained_classes = tuple(str(c) for c in self.estimator.classes_)
        self.metadata = {"model_version": MODEL_VERSION, "backend": self.backend,
                         "n_rows": len(labels), "class_counts": {c: list(labels).count(c) for c in FAILURE_TYPES},
                         **meta}
        return self

    # ---------------- inference
    def _check(self):
        if self.estimator is None:
            raise RuntimeError("classifier is not trained")

    def predict_proba(self, features: Sequence[Mapping]) -> np.ndarray:
        """(n, 5) probabilities in FAILURE_TYPES order; a class the model never
        saw in training gets probability 0."""
        self._check()
        if len(features) == 0:
            return np.zeros((0, len(FAILURE_TYPES)))
        raw = self.estimator.predict_proba(to_matrix(features, self.feature_names))
        out = np.zeros((raw.shape[0], len(FAILURE_TYPES)))
        for j, c in enumerate(self.trained_classes):
            out[:, FAILURE_TYPES.index(c)] = raw[:, j]
        return out

    def predict(self, features: Sequence[Mapping]) -> list[Prediction]:
        proba = self.predict_proba(features)
        preds = []
        for p in proba:
            k = int(np.argmax(p))
            preds.append(Prediction(
                failure_type=FAILURE_TYPES[k], confidence=float(p[k]),
                probabilities={ft: float(v) for ft, v in zip(FAILURE_TYPES, p)},
            ))
        return preds

    def predict_labels(self, features: Sequence[Mapping]) -> list[str]:
        return [p.failure_type for p in self.predict(features)]

    def feature_importance(self) -> Optional[dict]:
        imp = getattr(self.estimator, "feature_importances_", None)
        if imp is None:
            return None
        return dict(zip(self.feature_names, map(float, imp)))

    @property
    def version(self) -> str:
        return f"{MODEL_VERSION}:{self.backend}"

    # ---------------- persistence
    def save(self, path: Path = DEFAULT_ARTIFACT_PATH) -> Path:
        import joblib
        import sklearn

        self._check()
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        meta = {**self.metadata, "sklearn_version": sklearn.__version__,
                "feature_names": list(self.feature_names), "trained_classes": list(self.trained_classes)}
        joblib.dump({"estimator": self.estimator, "backend": self.backend, "params": self.params,
                     "metadata": meta}, path)
        path.with_suffix(".json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
        return path

    @classmethod
    def load(cls, path: Path = DEFAULT_ARTIFACT_PATH) -> "FailureClassifier":
        """Load a model saved by `save()`. Only load files you produced
        yourself: a joblib file can run code when unpickled."""
        import joblib
        import sklearn

        blob = joblib.load(Path(path))
        meta = blob["metadata"]
        if meta.get("sklearn_version") != sklearn.__version__:
            raise ValueError(f"artifact built with scikit-learn {meta.get('sklearn_version')}, "
                             f"installed {sklearn.__version__}; retrain")
        clf = cls(blob["backend"], feature_names=meta["feature_names"], params=blob["params"])
        clf.estimator = blob["estimator"]
        clf.trained_classes = tuple(meta["trained_classes"])
        clf.metadata = meta
        return clf


# ---------------------------------------------------------------------
# the shipped model
# ---------------------------------------------------------------------
def default_training_rows(rows: Iterable[Mapping]) -> list[dict]:
    """Classifier rows minus every seed group (see module docstring)."""
    return [r for r in classification_rows(rows) if not r["seed_group"]]


def train_default_classifier(dataset_path: Path = DEFAULT_DATASET_PATH, backend: str = "hist_gb"):
    rows = default_training_rows(load_rows(dataset_path))
    clf = FailureClassifier(backend).fit(rows)
    clf.metadata["dataset"] = Path(dataset_path).name
    clf.metadata["held_out"] = "seed groups"
    return clf


_DEFAULT: Optional[FailureClassifier] = None
_LOCK = threading.Lock()


def load_default_classifier(*, refresh: bool = False) -> FailureClassifier:
    """The model the replay pipeline tags nodes with. Uses the saved artifact
    when it matches the installed scikit-learn and the current feature set;
    otherwise trains from the committed dataset. Cached per process."""
    global _DEFAULT
    with _LOCK:
        if _DEFAULT is not None and not refresh:
            return _DEFAULT
        clf = None
        if DEFAULT_ARTIFACT_PATH.exists():
            try:
                clf = FailureClassifier.load(DEFAULT_ARTIFACT_PATH)
                if clf.feature_names != FEATURE_NAMES:
                    clf = None
            except Exception:  # noqa: BLE001 - stale/incompatible artifact: retrain
                clf = None
        _DEFAULT = clf or train_default_classifier()
        return _DEFAULT


__all__ = [
    "BACKENDS", "DEFAULT_ARTIFACT_PATH", "FailureClassifier", "MODEL_VERSION", "Prediction",
    "default_training_rows", "lightgbm_available", "load_default_classifier", "train_default_classifier",
]
