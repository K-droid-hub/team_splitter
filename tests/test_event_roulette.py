import random

import pytest

from src.event_roulette import TOTAL_MATCHES, EventError, EventState, Regulation, new_event


def make_event(count=19):
    return new_event([Regulation(f"ルール{i}") for i in range(count)])


def test_new_event_needs_regulations():
    with pytest.raises(EventError):
        new_event([])


def test_spin_draws_from_whole_list_for_six_matches():
    state = make_event()
    rng = random.Random(3)
    for _ in range(TOTAL_MATCHES):
        assert 1 <= state.spin(rng) <= len(state.regulations)
    assert state.phase == "done"
    with pytest.raises(EventError):
        state.spin()


def test_round_trip_dict_ignores_old_fields():
    state = make_event()
    state.spin(random.Random(1))
    data = state.to_dict()
    assert EventState.from_dict(data) == state
    # 以前の版の保存データ(代表者・選んだ番号)が混じっていても読めること
    data.update(representatives=[], picked=[1, 2])
    assert EventState.from_dict(data) == state
