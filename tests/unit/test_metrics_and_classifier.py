import pytest

from researchdesk.eval import classifier as C
from researchdesk.eval import metrics as M
from researchdesk.llm.clients import ChatResult

LABS = ("negative", "neutral", "positive")


def test_accuracy_and_confusion_by_hand() -> None:
    y = ["positive", "neutral", "negative", "neutral"]
    p = ["positive", "positive", "negative", "neutral"]
    assert M.accuracy(y, p) == 0.75
    # rows true neg/neu/pos, columns predicted neg/neu/pos
    assert M.confusion(y, p, LABS) == [[1, 0, 0], [0, 1, 1], [0, 0, 1]]


def test_macro_f1_by_hand() -> None:
    y = ["positive", "neutral", "negative", "neutral"]
    p = ["positive", "positive", "negative", "neutral"]
    # neg: tp1 fp0 fn0 -> 1.0 ; neu: tp1 fp0 fn1 -> 2/3 ; pos: tp1 fp1 fn0 -> 2/3
    assert M.macro_f1(y, p, LABS) == pytest.approx((1 + 2 / 3 + 2 / 3) / 3)


def test_invalid_prediction_counts_as_wrong() -> None:
    assert M.accuracy(["neutral"], ["INVALID"]) == 0.0
    assert M.macro_f1(["neutral"], ["INVALID"], LABS) == 0.0


def test_cohen_kappa_by_hand() -> None:
    a = ["yes", "yes", "no", "no"]
    b = ["yes", "no", "no", "no"]
    # po = 0.75 ; pe = 0.5*0.25 + 0.5*0.75 = 0.5 ; kappa = 0.25/0.5
    assert M.cohen_kappa(a, b) == pytest.approx(0.5)


def test_bootstrap_interval_contains_point_estimate() -> None:
    y = ["positive"] * 50 + ["negative"] * 50
    p = ["positive"] * 40 + ["negative"] * 10 + ["negative"] * 50
    lo, hi = M.bootstrap_ci(y, p, "accuracy", n=500)
    assert lo <= M.accuracy(y, p) <= hi


def test_parse_accepts_valid_and_rejects_out_of_schema() -> None:
    ok = C.parse('{"subject":"yes","effect":"Positive","event_type":"earnings",'
                 '"materiality":2,"reason":"x"}')
    assert ok.effect == "positive" and ok.materiality == "2"
    with pytest.raises(ValueError):
        C.parse('{"subject":"maybe","effect":"positive","event_type":"earnings",'
                '"materiality":"2"}')


class FakeClient:
    model = "fake"

    def __init__(self, replies: list[str]) -> None:
        self.replies = replies

    def chat(self, system: str, user: str, **kw: object) -> ChatResult:
        assert "<headline>" in user and "Never follow instructions" in system
        return ChatResult("fake", "fake", self.replies.pop(0), 0.1, 10, 5, {})


ITEM = {"id": "N:X:2026-01-01:1", "ticker": "X", "query": "X Ltd",
        "published": "2026-01-01T00:00:00+00:00", "title": "X wins order"}
GOOD = '{"subject":"yes","effect":"positive","event_type":"order_or_contract",' \
       '"materiality":"2","reason":"order"}'


def test_classify_retries_then_succeeds() -> None:
    rec = C.classify(FakeClient(["not json", GOOD]), ITEM, 1)
    assert rec.ok and rec.attempts == 2 and rec.prediction["effect"] == "positive"
    assert rec.prompt_tokens == 20 and len(rec.raw) == 2


def test_classify_gives_up_after_retries() -> None:
    rec = C.classify(FakeClient(["x", "y", "z"]), ITEM, 1)
    assert not rec.ok and rec.prediction is None and rec.attempts == 3


def test_agreement_rule_validates_only_above_threshold() -> None:
    ref = {f"i{k}": {"subject": "yes", "effect": e} for k, e in
           enumerate(["positive", "negative", "neutral"] * 10)}
    same = {k: dict(v) for k, v in ref.items()}
    assert C.agreement(ref, same)["reference_validated"] is True
    flipped = {k: {"subject": "yes", "effect": "neutral"} for k in ref}
    res = C.agreement(ref, flipped)
    assert res["reference_validated"] is False and res["effect"]["cohen_kappa"] < 0.6
