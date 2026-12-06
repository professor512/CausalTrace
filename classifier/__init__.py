"""
Failure classifier — CausalTrace Layer 3 (CT-3.1).

The causal engine (Layer 2) says *which* node caused a failure. This package
says *what kind* of failure it was, from the causal engine's own output:

    taxonomy.py    the fixed failure-type taxonomy and its labelling rules (CT-3.1.1)
    scenarios.py   synthetic failure scenarios with known labels (CT-3.1.2)
    dataset.py     run + blame-score every scenario into labelled node rows (CT-3.1.2)
    features.py    per-node features from blame reports, never raw hooks (CT-3.1.3)
    model.py       gradient-boosting classifier, save/load, default model (CT-3.1.4)
    evaluate.py    grouped cross-validation, per-class metrics, ablations (CT-3.1.5)
    gnn.py         small graph model (SGC) for comparison (CT-3.1.6, stretch)
    tagging.py     tag blamed nodes of a BlameReport with a failure type (CT-3.1.7)
"""
