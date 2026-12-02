import random

import pytest

from src.event_roulette import (
    PICK_COUNT,
    TOTAL_MATCHES,
    EventError,
    EventState,
    Regulation,
    choose_representatives,
    new_event,
)

TEAMS = [[(1, "アリス"), (2, "ボブ")], [(3, "キャロル"), (4, "デイブ")]]
PRESENT = {1, 2, 3, 4}


def make_regulations(count):
    return [Regulation(f"ルール{i}", draft=(i == 0)) for i in range(count)]


def make_event(count=9, seed=0):
    return new_event(TEAMS, PRESENT, make_regulations(count), random.Random(seed))


def test_representatives_one_per_team_from_present_members():
    reps = choose_representatives(TEAMS, {2, 3}, random.Random(0))
    # VC にいる人だけから、各チーム 1 人ずつ選ぶこと
    assert [(r.team_index, r.user_id) for r in reps] == [(0, 2), (1, 3)]


def test_representatives_need_two_teams():
    with pytest.raises(EventError):
        choose_representatives([TEAMS[0]], PRESENT)


def test_representatives_fail_when_team_left_vc():
    with pytest.raises(EventError, match="チーム2"):
        choose_representatives(TEAMS, {1, 2})


def test_new_event_shuffles_without_losing_regulations():
    regulations = make_regulations(9)
    state = new_event(TEAMS, PRESENT, regulations, random.Random(1))
    # 中身はそのまま、番号との対応だけが入れ替わること
    assert sorted(r.name for r in state.regulations) == sorted(r.name for r in regulations)
    assert [r.name for r in state.regulations] != [r.name for r in regulations]
    # 元の一覧は書き換えないこと
    assert [r.name for r in regulations] == [f"ルール{i}" for i in range(9)]


def test_new_event_needs_regulations():
    with pytest.raises(EventError):
        new_event(TEAMS, PRESENT, [])


def test_picks_alternate_between_representatives():
    state = make_event()
    first, second = state.representatives
    assert state.current_picker() == first
    state.pick(first.user_id, 3)
    assert state.current_picker() == second
    # 番でない人は押せないこと
    with pytest.raises(EventError, match=second.name):
        state.pick(first.user_id, 4)
    # 選ばれた番号・無い番号は弾くこと
    with pytest.raises(EventError):
        state.pick(second.user_id, 3)
    with pytest.raises(EventError):
        state.pick(second.user_id, 10)
    state.pick(second.user_id, 4)
    assert state.picked == [3, 4]


def pick_all(state):
    number = 1
    while state.phase == "pick":
        state.pick(state.current_picker().user_id, number)
        number += 1


def test_pick_phase_ends_after_pick_count():
    state = make_event(9)
    pick_all(state)
    assert len(state.picked) == PICK_COUNT
    assert state.phase == "spin"
    with pytest.raises(EventError):
        state.pick(state.representatives[0].user_id, 9)


def test_small_list_uses_every_regulation():
    state = make_event(5)
    pick_all(state)
    assert sorted(state.picked) == [1, 2, 3, 4, 5]


def test_spin_requires_picks_then_draws_with_replacement():
    state = make_event(9)
    with pytest.raises(EventError):
        state.spin()
    pick_all(state)

    class AlwaysFirst:
        def choice(self, items):
            return items[0]

    # 重複ありなので、同じ番号が何度出てもよいこと
    for _ in range(TOTAL_MATCHES):
        assert state.spin(AlwaysFirst()) == state.picked[0]
    assert state.phase == "done"
    with pytest.raises(EventError):
        state.spin()


def test_spin_only_draws_picked_numbers():
    state = make_event(9)
    pick_all(state)
    rng = random.Random(5)
    for _ in range(TOTAL_MATCHES):
        assert state.spin(rng) in state.picked


def test_round_trip_dict():
    state = make_event()
    state.pick(state.current_picker().user_id, 2)
    restored = EventState.from_dict(state.to_dict())
    assert restored == state
    assert restored.regulations[0].pick_style in ("ブラインド", "ドラフトピック")
