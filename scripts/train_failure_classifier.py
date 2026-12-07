"""
CT-3.1.4 / 3.1.5 / 3.1.6 — train, evaluate and compare the failure classifier.

    1. Train the shipped GBM on the committed dataset minus the 4 seed groups
       and save it to classifier/artifacts/ (git-ignored; the replay pipeline
       retrains in memory if it is missing or was built by another
       scikit-learn version).
    2. Evaluate: grouped 5-fold CV per-class precision/recall/F1, baselines,
       feature ablations, leave-one-fault-out and leave-one-intent-out stress
       tests, seed holdout, permutation importance; name the weakest class.
    3. With --gnn (default on): regenerate every node of every run and
       compare the SGC graph model on the same folds.
    4. Write the markdown report.

No Postgres, no API key, ~40 s.

Usage (repo root, venv active):
    python scripts/train_failure_classifier.py
    python scripts/train_failure_classifier.py --no-gnn --no-importance     # faster
    python scripts/train_failure_classifier.py --backend lightgbm           # needs `pip install lightgbm`
    python scripts/train_failure_classifier.py --report /tmp/report.md --no-save
"""
import argparse
import os
import sys
import time
from pathlib import Path

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "agents"))

from classifier.dataset import DEFAULT_DATASET_PATH, build_dataset, load_rows  # noqa: E402
from classifier.evaluate import evaluate, render_report  # noqa: E402
from classifier.model import DEFAULT_ARTIFACT_PATH, BACKENDS, train_default_classifier  # noqa: E402

DEFAULT_REPORT = Path(ROOT) / "docs" / "results" / "failure_classifier_v2.md"  # v1 report kept as the Phase 3 record


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dataset", type=Path, default=DEFAULT_DATASET_PATH)
    ap.add_argument("--backend", choices=BACKENDS, default="hist_gb")
    ap.add_argument("--report", type=Path, default=DEFAULT_REPORT)
    ap.add_argument("--no-save", action="store_true", help="don't write the model artifact")
    ap.add_argument("--no-gnn", action="store_true", help="skip the CT-3.1.6 SGC comparison")
    ap.add_argument("--no-importance", action="store_true", help="skip permutation importance")
    args = ap.parse_args(argv)

    t0 = time.time()
    rows = load_rows(args.dataset)
    clf = train_default_classifier(args.dataset, backend=args.backend)
    print(f"trained {clf.version} on {clf.metadata['n_rows']} rows ({clf.metadata['n_groups']} groups; "
          f"seed groups held out)")
    if not args.no_save:
        print(f"saved   {clf.save(DEFAULT_ARTIFACT_PATH)}")

    res = evaluate(rows, with_importance=not args.no_importance, backend=args.backend)
    gnn_cmp = None
    if not args.no_gnn:
        from classifier.gnn import compare_with_gbm, graph_rows, render_comparison

        gnn_cmp = compare_with_gbm(rows, graph_rows(build_dataset()))
    report = render_report(res, gnn=gnn_cmp["gnn"] if gnn_cmp else None)
    if gnn_cmp:
        report = report.rstrip("\n") + "\n\n" + render_comparison(gnn_cmp)

    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(report, encoding="utf-8")
    g = res["gbm"]
    print(f"CV macro-F1 {g['macro_f1']:.3f}  accuracy {g['accuracy']:.3f}  "
          f"(role-only baseline {res['baselines']['role_only']['macro_f1']:.3f})")
    print(f"weakest class: {res['headline_weakest']} ({res['headline_weakest_basis']})")
    if gnn_cmp:
        print(f"SGC (GNN) CV macro-F1 {gnn_cmp['gnn']['macro_f1']:.3f}")
    print(f"report  {args.report}  ({time.time() - t0:.0f}s)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
