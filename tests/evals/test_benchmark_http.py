import pytest

from evals.benchmark_http import _durations, _summarize


def test_to_reauth_done_includes_dispatch_and_excludes_response_preparation():
    marks = dict(received=1, search_start=1.125, reauth_start=1.25, reauth_done=1.5, ready=2)
    times = _durations(marks)
    assert times["to_reauth_done"] == 500
    assert times["reauth"] == 250
    assert times["to_response_start"] == 1000
    result = _summarize([times, _durations({**marks, "reauth_done": 1.75})])
    assert result["requests"] == 2
    assert result["over_500ms"] == 1
    assert result["ms"]["to_reauth_done"]["p95"] == 737.5
    with pytest.raises(RuntimeError, match="order"):
        _durations({**marks, "reauth_done": 1.125})
