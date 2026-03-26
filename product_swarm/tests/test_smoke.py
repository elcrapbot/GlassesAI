from app.utils.text import extract_model_fragments, overlap_score


def test_text_helpers() -> None:
    assert extract_model_fragments("Widget ABC-1234 bundle")[0] == "ABC-1234"
    assert overlap_score("alpha beta", "beta gamma") > 0.0
