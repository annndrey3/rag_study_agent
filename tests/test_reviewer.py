"""Тесты рецензента (парсинг вердикта и логика приёмки) без реальных сетевых вызовов."""

from core.academic.reviewer import _parse_verdict, review_part, review_work


class FakeGateway:
    """Заглушка LLM-шлюза: возвращает заранее заданный ответ."""
    def __init__(self, reply: str):
        self.reply = reply
        self.calls = 0

    def chat(self, prompt, system=None, tier="review", **kwargs):
        self.calls += 1
        return self.reply


def test_parse_valid_json_with_noise():
    v = _parse_verdict('бла {"ok": false, "score": "55", "issues": ["мало SQL"], '
                       '"fix_instruction": "додай запити"} хвіст')
    assert v["ok"] is False
    assert v["score"] == 55
    assert v["issues"] == ["мало SQL"]
    assert "запити" in v["fix_instruction"]


def test_parse_invalid_is_fail_open():
    v = _parse_verdict("це зовсім не json")
    assert v["ok"] is True
    assert v["score"] is None


def test_empty_text_needs_rework():
    v = review_part(FakeGateway('{"ok":true,"score":90}'), part="Вступ", text="   ", topic="X")
    assert v["ok"] is False


def test_score_below_threshold_fails():
    gw = FakeGateway('{"ok": true, "score": 60, "issues": [], "fix_instruction": "поглибити"}')
    v = review_part(gw, part="Розділ 1", text="Якийсь текст", topic="X", min_score=70)
    assert v["ok"] is False  # 60 < 70 -> ok сбрасывается несмотря на флаг модели


def test_score_above_threshold_passes():
    gw = FakeGateway('{"ok": true, "score": 85, "issues": [], "fix_instruction": ""}')
    v = review_part(gw, part="Розділ 1", text="Текст", topic="X", min_score=70)
    assert v["ok"] is True


def test_review_work_aggregates_parts():
    gw = FakeGateway('{"ok": true, "score": 90}')
    doc = {
        "meta": {"topic": "T"}, "intro": "вступ", "conclusions": "висновки",
        "sections": [{"number": "1", "title": "Р1", "subsections": [], "body": "тіло"}],
    }
    rep = review_work(gw, doc, min_score=70)
    assert rep["ok"] is True
    assert rep["needs_rework"] == []
    assert {p["part"] for p in rep["parts"]} == {"Вступ", "1 Р1", "Висновки"}
