import pytest

from securenexus.api.app import _DemoFakeLLM


def ask(question, *blocks):
    context = "\n".join(f'<doc id="{doc}" location="표">\n{body}\n</doc>' for doc, body in blocks)
    return _DemoFakeLLM().complete("", f"{context}\n\n질문:\n{question}").text


@pytest.mark.parametrize("question", [
    "지금 채팅은 최대 몇 글자까지 보낼 수 있나요?",
    "11월 1일 당시 채팅은 최대 몇 글자까지 보낼 수 있나요?",
    "채팅이 최대 100자에서 60자로 바뀐 것은 언제인가요?",
])
def test_timed_question_follows_search_order(question):
    answer = ask(question, ("first", "채팅 최대 글자 수 60자"), ("second", "지금 최대 몇 글자까지 당시 채팅은 100자"))
    assert answer.endswith("[doc:first]")


def test_other_questions_still_pick_the_closest_block():
    answer = ask("보관함 확장 비용 안내", ("first", "보관함 확장"), ("second", "보관함 확장 비용 안내"))
    assert answer.endswith("[doc:second]")


def test_timed_question_without_related_evidence_is_refused():
    assert ask("지금 급여 인상률은?", ("first", "채팅 최대 글자 수 60자")) == "INSUFFICIENT"
