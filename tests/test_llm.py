import clipper.llm as llm
from clipper.scoring import Candidate


def test_extract_json_with_noise():
    rows = llm.extract_json_array('<think>hmm</think>Sure! ```json\n[{"id": 0, "score": 8}]\n```')
    assert rows == [{"id": 0, "score": 8}]


def test_rerank_merges(monkeypatch):
    monkeypatch.setattr(llm, "_chat", lambda *a, **k: '[{"id": 1, "score": 9, "title": "Huge play", "reason": "clutch"}]')
    cands = [Candidate(0, 30, 0.5, text="hi"), Candidate(40, 70, 0.4, text="no way!")]
    assert llm.rerank(cands, "t", "groq")
    assert cands[1].llm_score == 9 and cands[1].title == "Huge play" and cands[0].llm_score is None


def test_rerank_failure_is_safe(monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("Set GROQ_API_KEY")
    monkeypatch.setattr(llm, "_chat", boom)
    cands = [Candidate(0, 30, 0.5)]
    assert llm.rerank(cands, "t", "groq") is False and cands[0].llm_score is None


def test_none_provider_makes_no_call(monkeypatch):
    monkeypatch.setattr(llm, "_chat", lambda *a, **k: (_ for _ in ()).throw(AssertionError("called")))
    assert llm.rerank([Candidate(0, 1, 0)], "t", "none") is False
