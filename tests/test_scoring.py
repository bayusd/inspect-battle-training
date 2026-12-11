"""Unit tests for the pure scoring function, using a recorded match shape."""

from battle_training_eval.task import score_match

# Recorded from a live scrimmage on 2026-12-11 (seed 42, 2-0 win).
RECORDED_WIN = {
    "id": "scr_056061dd67d3",
    "status": "done",
    "seed": 42,
    "watch_url": "https://battle.training/watch?match=scr_056061dd67d3",
    "games": [
        {"g": 1, "winner": 0, "score": [8238, 1768]},
        {"g": 2, "winner": 0, "score": [5700, 64]},
    ],
    "stats": [
        {"damageDealt": 932, "damageTaken": 667},
        {"damageDealt": 667, "damageTaken": 932},
    ],
}


def test_recorded_win_scores_high():
    score, explanation = score_match(RECORDED_WIN)
    assert 0.8 < score <= 1.0
    assert "2W 0D 0L" in explanation


def test_loss_scores_low():
    match = {
        "id": "x",
        "status": "done",
        "seed": 1,
        "games": [{"winner": 1}, {"winner": 1}],
        "stats": [{"damageDealt": 100}, {"damageDealt": 900}],
    }
    score, _ = score_match(match)
    assert score < 0.2


def test_draw_is_middle():
    match = {
        "id": "x",
        "status": "done",
        "seed": 1,
        "games": [{"winner": None}, {"winner": None}],
        "stats": [{"damageDealt": 500}, {"damageDealt": 500}],
    }
    score, _ = score_match(match)
    assert abs(score - 0.5) < 0.01


def test_incomplete_match_scores_zero():
    score, explanation = score_match({"id": "x", "status": "queued", "games": []})
    assert score == 0.0
    assert "did not complete" in explanation
