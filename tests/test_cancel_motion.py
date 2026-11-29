import pytest

from cancel_motion import CancellationMotionWindow
from motion_analysis import HeadMotionSummary, MotionDataError


def move(t, n):
    return [t, 1, abs(n), 0, [0, 0, 0], [1 if n >= 0 else -1, 0, 0]]


def test_final_counter_selects_two_head_boundary_before_service_retract():
    s, w = HeadMotionSummary(), CancellationMotionWindow()
    w.add(s, 1, [move(1, 849.758)], 1)
    w.add(s, 2, [move(1, 804.918)], 1)
    w.add(s, 1, [move(2, -2)], 2)
    heads, comparison = w.select(s, 1654.676, 6)
    assert comparison['matches']
    assert [h['net_mm'] for h in heads] == [0, 849.758, 804.918, 0]
    assert s.result()[1]['net_mm'] == 847.758


def test_counter_arrives_after_mixed_print_and_retract_batch():
    s, w = HeadMotionSummary(), CancellationMotionWindow()
    w.add(s, 0, [move(1, 100), move(2, 1), move(3, -3), move(4, -2)], 2)
    heads, comparison = w.select(s, 98, 6)
    assert comparison['matches'] and heads[0]['net_mm'] == 98


def test_forward_motion_invalidates_earlier_matching_allocation():
    s, w = HeadMotionSummary(), CancellationMotionWindow()
    w.add(s, 0, [move(1, 100), move(2, -2)], 1)
    w.add(s, 1, [move(1, 1)], 2)
    assert not w.select(s, 100, 6)[1]['matches']


def test_old_retract_prefix_is_not_reused():
    s, w = HeadMotionSummary(), CancellationMotionWindow()
    w.add(s, 0, [move(1, 100), move(2, -2)], 1)
    assert not w.select(s, 100, 32)[1]['matches']


@pytest.mark.parametrize('total', [None, False, float('nan'), float('inf'), -1, 0])
def test_invalid_counter_cannot_authorize_boundary(total):
    with pytest.raises(MotionDataError):
        CancellationMotionWindow().select(HeadMotionSummary(), total, 0)


def test_positive_mismatch_is_not_scaled_to_counter():
    s, w = HeadMotionSummary(), CancellationMotionWindow()
    w.add(s, 0, [move(1, 102)], 1)
    assert not w.select(s, 100, 2)[1]['matches']


def test_retraction_buffer_is_bounded():
    s, w = HeadMotionSummary(), CancellationMotionWindow()
    w.add(s, 0, [move(0, 1000)], 1)
    w.add(s, 0, [move(t, -.1) for t in range(1, 301)], 2)
    assert len(w.retract_prefixes) == 256
    assert not w.select(s, 1000, 3)[1]['matches']
