from researchdesk.eval.classifier import stability


def _rec(effect: str, reason: str) -> dict:
    return {"prediction": {"subject": "yes", "effect": effect, "event_type": "other",
                           "materiality": "1", "reason": reason}}


def test_reason_wording_does_not_break_stability() -> None:
    by = {("a", 1): _rec("neutral", "x"), ("a", 2): _rec("neutral", "different words"),
          ("b", 1): _rec("neutral", "y"), ("b", 2): _rec("positive", "y")}
    s = stability(by, ["a", "b"], [1, 2])
    assert s["all_labels"] == 0.5
    assert s["effect"] == 0.5
    assert s["subject"] == 1.0
