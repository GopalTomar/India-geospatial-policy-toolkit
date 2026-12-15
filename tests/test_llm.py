"""WS-N: Groq polishing and Copilot with a fake client (tests never call Groq)."""
import dataclasses
import json
from types import SimpleNamespace

import httpx
import pytest
from groq import InternalServerError, RateLimitError

import config
from core.database import session_scope
from core.models import LlmCache, LlmCall, PolishedSection, UsageEvent
from services import assessments as A
from services import copilot, factcheck, llm, polish
from services import deliverables as D
from services import gaps as G
from services import policy_builder as P
from services import workflow as W
from services.authz import PermissionDenied
from tests.test_deliverables import AT
from tests.test_questionnaire_v2 import people  # noqa: F401


# ---------------------------------------------------------------------------
# Fakes
# ---------------------------------------------------------------------------
class FakeGroq:
    """Returns queued replies (str) or raises queued exceptions; records every request."""

    def __init__(self, replies):
        self.replies = list(replies)
        self.requests = []
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._create))

    def _create(self, **kw):
        self.requests.append(kw)
        r = self.replies.pop(0)
        if isinstance(r, Exception):
            raise r
        if callable(r):
            r = r(kw)
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=r))],
                               usage=SimpleNamespace(prompt_tokens=100, completion_tokens=50))


def _http_error(cls, code, retry_after=None):
    headers = {"retry-after": str(retry_after)} if retry_after is not None else {}
    resp = httpx.Response(code, headers=headers,
                          request=httpx.Request("POST", "https://example.org/v1"))
    return cls("error", response=resp, body=None)


@pytest.fixture
def ai_on(monkeypatch):
    base = config.get_settings()
    settings = dataclasses.replace(base, groq_api_key="test-key-not-real",
                                   llm_daily_request_budget=80, llm_per_user_daily=10,
                                   llm_rpm=8, llm_max_request_tokens=6000)
    monkeypatch.setattr(config, "get_settings", lambda: settings)
    sleeps = []

    def use(fake):
        llm.set_client_factory(lambda: fake, sleep=sleeps.append)
        return fake
    use.settings = settings
    use.sleeps = sleeps
    use.set = lambda **kw: monkeypatch.setattr(
        config, "get_settings", lambda: dataclasses.replace(settings, **kw))
    yield use
    llm.set_client_factory(None)


@pytest.fixture
def draft(people):  # noqa: F811
    aid = A.create_assessment(people["ana"], "TL")
    rep = people["rep"]
    A.save_answer(rep, aid, "1.1", "answered", "No agency or cell exists")
    A.save_answer(rep, aid, "1.6", "answered", "Informal or ad hoc")
    for g in G.current_gaps(rep, aid):
        if g.needs_decision:
            G.select_gap(rep, aid, g.code, g.row_key, True)
    return aid, people


def _section_with_provisions(aid):
    d = P.build(P.load_inputs(aid))
    return next(s for s in d.sections if P.polishable(s) and s.number >= 5)


def _polished_reply(sec, change=lambda t: t.replace("will", "shall in due course")):
    return json.dumps({"paragraphs": [change(p.text) for p in P.polishable(sec)]})


# ---------------------------------------------------------------------------
# Fact check
# ---------------------------------------------------------------------------
SRC = ("The State Government will designate Testland Remote Sensing Centre (fictional) "
       "(according to Testland RSAC page (fictional), dated 2 April 2026) as the nodal "
       "agency under National Geospatial Policy, 2022. [DATA REQUIRED: 1.1 – IT department "
       "– Order] Its answer was “Informal or ad hoc”.")


def test_factcheck_accepts_rewording():
    out = ("The State Government will, in due course, designate Testland Remote Sensing Centre "
           "(fictional) (according to Testland RSAC page (fictional), dated 2 April 2026) as "
           "its nodal agency under National Geospatial Policy, 2022. [DATA REQUIRED: 1.1 – IT "
           "department – Order] Its answer was “Informal or ad hoc”.")
    assert factcheck.check(out, SRC, locked_from=SRC) == []


@pytest.mark.parametrize("bad, why", [
    (SRC.replace("2022", "2023"), "new number"),
    (SRC + " Funding of 50 crore is assured.", "new number"),
    (SRC + " See https://example.org/new.", "new URL"),
    (SRC.replace("April", "May"), "new date word"),
    (SRC + " This follows Section 4 of the IT Act.", "new legal"),
    (SRC + " The Survey of Testland will assist.", "new name"),
    (SRC.replace("[DATA REQUIRED: 1.1 – IT department – Order] ", ""), "locked"),
    (SRC.replace("“Informal or ad hoc”", "“informal”"), "locked"),
    (SRC.replace("(according to Testland RSAC page (fictional), dated 2 April 2026) ", ""),
     "locked"),
    (SRC + " The cell is hereby constituted.", "operative"),
])
def test_factcheck_rejects_new_facts(bad, why):
    problems = factcheck.check(bad, SRC, locked_from=SRC)
    assert any(why in p for p in problems), problems


# ---------------------------------------------------------------------------
# Polishing
# ---------------------------------------------------------------------------
def test_ai_off_full_output_from_templates(draft):
    aid, p = draft
    assert not llm.enabled()
    prop = polish.propose(p["rep"], aid, _section_with_provisions(aid).number)
    assert not prop.ok and prop.message == llm.MESSAGES["off"]
    pf = D.generate(p["ana"], aid, "preview", AT)
    assert len(pf.files) == 15
    assert not any(x.polished for x in W.live_package(aid).draft.paragraphs())


def test_good_polish_accepted_applied_and_invalidates(draft, ai_on):
    aid, p = draft
    rep = p["rep"]
    W.confirm(rep, aid, W.CONFIRM_TEXT, True)
    sec = _section_with_provisions(aid)
    fake = ai_on(FakeGroq([_polished_reply(sec)]))
    prop = polish.propose(rep, aid, sec.number)
    assert prop.ok, prop.problems
    req = fake.requests[0]
    assert req["model"] == "openai/gpt-oss-120b" and req["reasoning_effort"] == "low"
    assert req["include_reasoning"] is False and "reasoning_format" not in req
    assert req["response_format"] == {"type": "json_object"}
    polish.accept(rep, aid, prop)
    d = W.live_package(aid).draft
    sec2 = next(s for s in d.sections if s.number == sec.number)
    want = [x.text.replace("will", "shall in due course") for x in P.polishable(sec)]
    assert [x.text for x in P.polishable(sec2)] == want
    assert all(x.polished for x in P.polishable(sec2)) and any("shall in due" in w for w in want)
    assert not W.versions(rep, aid)[-1].valid          # wording changed → invalidated
    annex = D.annex(W.live_package(aid), [])
    rows = next(s for s in annex.sheets if s.name == "Paragraph sources").rows
    assert any("AI-polished" in r[5] for r in rows)
    # revert restores the template wording
    assert polish.revert(rep, aid, sec.number)
    assert not any(x.polished for x in W.live_package(aid).draft.paragraphs())
    with session_scope() as s:
        assert s.query(UsageEvent).filter_by(event="llm_polish").count() == 1


def test_bad_polish_rejected_logged_and_not_cached(draft, ai_on):
    aid, p = draft
    sec = _section_with_provisions(aid)
    ai_on(FakeGroq([_polished_reply(sec, lambda t: t + " Funding of 50 crore is assured.")]))
    prop = polish.propose(p["rep"], aid, sec.number)
    assert not prop.ok and prop.message == llm.MESSAGES["rejected"]
    assert any("new number" in x for x in prop.problems)
    with pytest.raises(ValueError):
        polish.accept(p["rep"], aid, dataclasses.replace(
            prop, polished=[x.text + " Funding of 50 crore." for x in P.polishable(sec)]))
    with session_scope() as s:
        statuses = [c.status for c in s.query(LlmCall).all()]
        assert statuses == ["ok", "rejected"]
        assert s.query(LlmCache).count() == 0
        assert s.query(PolishedSection).count() == 0
        ev = s.query(UsageEvent).filter_by(event="llm_polish").one()
        assert ev.meta == {"result": "rejected", "section": sec.number}


def test_malformed_reply_rejected(draft, ai_on):
    aid, p = draft
    sec = _section_with_provisions(aid)
    ai_on(FakeGroq(['{"paragraphs": ["only one"]}' if len(P.polishable(sec)) > 1
                    else '{"text": "x"}']))
    prop = polish.propose(p["rep"], aid, sec.number)
    assert not prop.ok and "expected list" in prop.problems[0]


def test_cache_hit_costs_nothing(draft, ai_on):
    aid, p = draft
    sec = _section_with_provisions(aid)
    fake = ai_on(FakeGroq([_polished_reply(sec)]))
    assert polish.propose(p["rep"], aid, sec.number).ok
    assert polish.propose(p["rep"], aid, sec.number).ok
    assert len(fake.requests) == 1
    with session_scope() as s:
        rows = s.query(LlmCall).all()
        assert [(c.status, c.counted) for c in rows] == [("ok", True), ("cache_hit", False)]


def test_stale_polish_falls_back_to_template(draft, ai_on):
    aid, p = draft
    rep = p["rep"]
    sec = _section_with_provisions(aid)
    ai_on(FakeGroq([_polished_reply(sec)]))
    polish.accept(rep, aid, polish.propose(rep, aid, sec.number))
    assert any(x.polished for x in W.live_package(aid).draft.paragraphs())
    A.save_answer(rep, aid, "1.1", "answered",
                  "An existing department informally performs nodal functions",
                  text="Testland Mapping Centre (fictional)")
    after = next(s for s in W.live_package(aid).draft.sections if s.number == sec.number)
    template_now = polish._template_section(aid, sec.number)
    assert P.section_source_hash(template_now) != P.section_source_hash(sec)
    assert not any(x.polished for x in after.paragraphs)   # template changed → template text
    assert [x.text for x in P.polishable(after)] == [x.text for x in P.polishable(template_now)]


# ---------------------------------------------------------------------------
# Budget, throttle, token cap, retries
# ---------------------------------------------------------------------------
def test_budget_zero_disables_with_message(draft, ai_on):
    aid, p = draft
    fake = ai_on(FakeGroq([]))
    ai_on.set(llm_daily_request_budget=0)
    sec = _section_with_provisions(aid)
    prop = polish.propose(p["rep"], aid, sec.number)
    assert prop.message == "AI polishing unavailable today — template text used"
    assert fake.requests == [] and polish.availability(p["rep"]) == "budget_global"


def test_per_user_cap_and_rpm(draft, ai_on):
    aid, p = draft
    sec = _section_with_provisions(aid)
    ai_on(FakeGroq([_polished_reply(sec)]))
    ai_on.set(llm_per_user_daily=1)
    assert polish.propose(p["rep"], aid, sec.number).ok
    assert polish.availability(p["rep"]) == "budget_user"
    assert polish.availability(p["ana"]) is None
    ai_on.set(llm_rpm=1)
    assert polish.availability(p["ana"]) == "rpm"


def test_token_cap(draft, ai_on):
    aid, p = draft
    fake = ai_on(FakeGroq([]))
    ai_on.set(llm_max_request_tokens=1600)
    prop = polish.propose(p["rep"], aid, _section_with_provisions(aid).number)
    assert "too long" in prop.message and fake.requests == []


def test_retries_honour_retry_after_then_succeed(draft, ai_on):
    aid, p = draft
    sec = _section_with_provisions(aid)
    fake = ai_on(FakeGroq([_http_error(RateLimitError, 429, retry_after=3),
                           _http_error(InternalServerError, 503),
                           _polished_reply(sec)]))
    assert polish.propose(p["rep"], aid, sec.number).ok
    assert len(fake.requests) == 3 and ai_on.sleeps == [3.0, 4.0]
    with session_scope() as s:
        assert [c.status for c in s.query(LlmCall).order_by(LlmCall.id)] == \
            ["http_429", "http_503", "ok"]
        assert all(c.counted for c in s.query(LlmCall))


def test_retries_exhausted_keeps_template(draft, ai_on):
    aid, p = draft
    fake = ai_on(FakeGroq([_http_error(RateLimitError, 429, retry_after=1)] * 3))
    prop = polish.propose(p["rep"], aid, _section_with_provisions(aid).number)
    assert not prop.ok and prop.message == llm.MESSAGES["error"]
    assert len(fake.requests) == 3


def test_llm_calls_store_no_text(draft, ai_on):
    aid, p = draft
    sec = _section_with_provisions(aid)
    ai_on(FakeGroq([_polished_reply(sec, lambda t: t + " Funding of 50 crore.")]))
    polish.propose(p["rep"], aid, sec.number)
    cols = {c.name for c in LlmCall.__table__.columns}
    assert not cols & {"prompt", "output", "text", "answer", "messages"}
    with session_scope() as s:
        for c in s.query(LlmCall):
            assert "crore" not in (c.reason or "") or "new number" in c.reason
            assert sec.paragraphs[0].text[:30] not in (c.reason or "")


def test_polish_permissions(draft, ai_on):
    aid, p = draft
    ai_on(FakeGroq([]))
    for who in ("rev", "view"):
        with pytest.raises(PermissionDenied):
            polish.propose(p[who], aid, 5)


# ---------------------------------------------------------------------------
# Copilot
# ---------------------------------------------------------------------------
def test_copilot_no_passage_is_exact_phrase(people, ai_on, monkeypatch):  # noqa: F811
    fake = ai_on(FakeGroq([]))
    monkeypatch.setattr(copilot.rag, "retrieve", lambda q: [])
    r = copilot.ask(people["ana"], "zzqx unrelated")
    assert r["answer"] == "Data not available in the framework." and fake.requests == []


HITS = [{"section": "Institutional framework", "score": 0.4,
         "text": "A State geospatial nodal agency coordinates data sharing across departments."},
        {"section": "Standards", "score": 0.3,
         "text": "Metadata should follow the national metadata standard."}]


@pytest.mark.parametrize("reply, mode", [
    ("A nodal agency coordinates data sharing across departments [P1].", "ai"),
    ("Data not available in the framework.", "ai"),
    ("A nodal agency coordinates data sharing.", "excerpts"),              # no citation
    ("A nodal agency coordinates data sharing [P7].", "excerpts"),         # bad id
    ("The agency was set up in 2019 [P1].", "excerpts"),                   # new number
    ("The Survey of India runs the agency [P1].", "excerpts"),             # new name
])
def test_copilot_answers_only_from_cited_passages(people, ai_on, monkeypatch,  # noqa: F811
                                                  reply, mode):
    ai_on(FakeGroq([reply]))
    monkeypatch.setattr(copilot.rag, "retrieve", lambda q: [dict(h) for h in HITS])
    r = copilot.ask(people["ana"], "Who coordinates data sharing?")
    assert r["mode"] == mode
    if mode == "excerpts":
        assert r["answer"].startswith("Based strictly on the framework material: [P1]")
        assert "rejected" in r["notice"]
    else:
        assert r["answer"] == reply
    with session_scope() as s:
        ev = s.query(UsageEvent).filter_by(event="copilot_query").all()[-1]
        assert set(ev.meta) == {"hits", "mode"}


def test_copilot_ai_off_shows_excerpts(people, monkeypatch):  # noqa: F811
    monkeypatch.setattr(copilot.rag, "retrieve", lambda q: [dict(h) for h in HITS])
    r = copilot.ask(people["ana"], "Who coordinates data sharing?")
    assert r["mode"] == "excerpts" and r["notice"] is None
