"""scripts/phase4_demo.py (CT-4.6.2): the numbers it cites come from the
generated metrics file, and the demo prepares, rehearses and checks Screen 3
against the same in-process fake stack as the Phase 3 demo test."""
import json

import pytest

from drilldown import build_drilldown
from scripts import phase4_demo
from tests.test_drilldown import _scenario
from tests.test_phase3_demo import make_stack


def test_numbers_come_from_the_generated_metrics_file():
    h = phase4_demo.headline()
    assert all(v is not None for v in h.values()), h
    assert h["ref_top1"] == "100.0% (469/469)"
    assert h["ref_false_alarm"] == "0.0% (0/201)"
    assert h["log_heuristic"] == "52.5% (246/469)"
    assert h["llm_top1"] == "92.1% (35/38)"
    assert h["organic"] == "100.0% (5/5)"
    assert h["classifier"] == "100.0% (496/496)"
    assert h["v2_refinement"] == "11 misses fixed, 0 broken (p = 0.00098)"
    assert "the reverse: 0 (p = 1.5e-67)" in h["vs_baseline"]


def test_a_reshaped_metrics_file_is_reported_not_guessed(tmp_path, monkeypatch, capsys):
    f = tmp_path / "m.md"
    f.write_text("## 1. Attribution\n| Top-1: primary root cause is a true root | 99.0% (99/100; x) |\n")
    monkeypatch.setattr(phase4_demo, "METRICS", f)
    assert phase4_demo.main(["--numbers"]) == 1
    out = capsys.readouterr().out
    assert "99.0% (99/100)" in out and "(not in the metrics file)" in out


@pytest.fixture
def fake_stack(monkeypatch):
    server, base, log = make_stack(seed_multi=True)
    trace, run, batch = _scenario("injected-stale-retrieval-1")
    real_request = phase4_demo.request
    status = {"value": "real"}

    def request(method, url, *a, **k):
        if "/agents/" in url:
            d = build_drilldown(trace, run, batch, url.rsplit("/", 1)[1])
            if status["value"] == "unreplayed":
                d = build_drilldown(trace, run, None, "retriever")

            return 200, "application/json", json.dumps(d)
        return real_request(method, url, *a, **k)

    monkeypatch.setattr(phase4_demo, "request", request)
    yield base, log, status
    server.shutdown()


def test_full_demo_with_rehearsal_checks_screen_3(fake_stack, capsys):
    base, log, _ = fake_stack
    assert phase4_demo.main(["--dashboard-url", base, "--rehearse"]) == 0
    out = capsys.readouterr().out
    assert "rehearsal: live step + Screen 3" in out and "All 7 prepared runs match" in out
    assert "NUMBERS TO CITE" in out and "92.1% (35/38)" in out
    assert "Why it failed (Screen 3, drill-down)" in out and "Does it work?" in out
    assert "finds the root cause in 100.0% of failures" in out
    assert log[-1] == ("create", "injected-stale-retrieval-1")  # the hero stays un-replayed


def test_a_broken_screen_3_fails_the_rehearsal(fake_stack, capsys):
    base, _, status = fake_stack
    status["value"] = "unreplayed"
    assert phase4_demo.main(["--dashboard-url", base, "--rehearse"]) == 1
    err = capsys.readouterr().err
    assert "Screen 3 status 'not_replayed', expected 'blamed'" in err and "Screen 3 has no mechanism" in err
