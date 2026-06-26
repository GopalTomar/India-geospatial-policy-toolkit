from core import framework_content
from services import compliance


def test_none_in_place():
    res = compliance.evaluate({})
    assert res["score"] == 0.0
    assert len(res["gaps"]) == len(framework_content.LEGAL_COMPONENTS)


def test_all_in_place():
    checks = {name: True for name, _ in framework_content.LEGAL_COMPONENTS}
    res = compliance.evaluate(checks)
    assert res["score"] == 100.0
    assert res["gaps"] == []
