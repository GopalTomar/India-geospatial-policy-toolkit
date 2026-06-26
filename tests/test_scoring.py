import config
from services import scoring, classifier


def _full(v):
    return {dim: [v] * config.QUESTIONS_PER_DIMENSION for dim in config.READINESS_DIMENSIONS}


def test_all_zero():
    comp, dims = scoring.score_assessment(_full(0))
    assert comp == 0.0
    assert all(s == 0.0 for s in dims.values())


def test_all_max():
    comp, dims = scoring.score_assessment(_full(config.MAX_SCORE_PER_QUESTION))
    assert comp == 100.0
    assert all(s == 100.0 for s in dims.values())


def test_half():
    comp, _ = scoring.score_assessment(_full(2))
    assert comp == 50.0


def test_tiers():
    assert classifier.classify_tier(0) == "Emerging"
    assert classifier.classify_tier(39.9) == "Emerging"
    assert classifier.classify_tier(40) == "Developing"
    assert classifier.classify_tier(69.9) == "Developing"
    assert classifier.classify_tier(70) == "Advanced"
    assert classifier.classify_tier(100) == "Advanced"
