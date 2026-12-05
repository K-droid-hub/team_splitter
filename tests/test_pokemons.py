import asyncio

import pytest

import src.pokemons as pokemons
from src.pokemons import (
    FALLBACK_POKEMONS,
    POKEMON_NAMES_JA,
    get_pokemons,
    pick_pokemons,
    to_japanese_name,
)


@pytest.fixture(autouse=True)
def clear_pokemon_cache():
    # モジュールレベルのキャッシュがテスト間で漏れないようにする
    pokemons._cached_names = None
    pokemons._cached_data = None
    yield
    pokemons._cached_names = None
    pokemons._cached_data = None


def test_pick_pokemons_returns_requested_count():
    names = ["A", "B", "C", "D", "E"]
    assert len(pick_pokemons(names, 3)) == 3


def test_pick_pokemons_has_no_duplicates():
    names = ["A", "B", "C", "D", "E"]
    picks = pick_pokemons(names, 5)
    assert len(picks) == len(set(picks))


def test_pick_pokemons_caps_at_population_size():
    # 母数より多い指定は母数に丸める
    names = ["A", "B", "C"]
    assert len(pick_pokemons(names, 5)) == 3


def test_to_japanese_name_translates_known_pokemon():
    assert to_japanese_name("Pikachu") == "ピカチュウ"
    # ユナイトの地域フォルムは実機名に合わせている
    assert to_japanese_name("Ninetales") == "アローラキュウコン"


def test_to_japanese_name_passes_through_unknown():
    # 対応表に無い新ポケモンは英語名のまま返す
    assert to_japanese_name("Brandnewmon") == "Brandnewmon"


def test_japanese_map_covers_fallback_pool():
    # フォールバックの全ポケモンに日本語名がある(取得失敗時も日本語表示できる)
    missing = [name for name in FALLBACK_POKEMONS if name not in POKEMON_NAMES_JA]
    assert missing == []


def test_get_pokemons_falls_back_on_fetch_error(monkeypatch):
    async def raise_error():
        raise RuntimeError("network down")

    monkeypatch.setattr(pokemons, "fetch_pokemons", raise_error)
    result = asyncio.run(get_pokemons())
    assert result == FALLBACK_POKEMONS


def test_get_pokemons_caches_fetched_list(monkeypatch):
    call_count = {"n": 0}

    async def fake_fetch():
        call_count["n"] += 1
        return ["Pikachu", "Snorlax"]

    monkeypatch.setattr(pokemons, "fetch_pokemons", fake_fetch)

    async def scenario():
        first = await get_pokemons()
        second = await get_pokemons()
        return first, second

    first, second = asyncio.run(scenario())
    assert first == ["Pikachu", "Snorlax"]
    assert second == ["Pikachu", "Snorlax"]
    assert call_count["n"] == 1  # 2 回目はキャッシュから返る


def test_get_pokemon_data_falls_back_with_roles(monkeypatch):
    async def raise_error():
        raise RuntimeError("network down")

    monkeypatch.setattr(pokemons, "fetch_pokemon_data", raise_error)
    data = asyncio.run(pokemons.get_pokemon_data())
    assert [p.name for p in data] == FALLBACK_POKEMONS
    by_name = {p.name: p for p in data}
    assert by_name["Blissey"].role == "Supporter"
    assert by_name["Pikachu"].damage_type == "Special"
    assert by_name["Pikachu"].japanese_name == "ピカチュウ"


def test_count_move_combos():
    two_by_two = {
        "skills": [
            {"ability": "Basic"},
            {"ability": "Move 1", "upgrades": [{}, {}]},
            {"ability": "Move 2", "upgrades": [{}, {}]},
        ]
    }
    fixed = {"skills": [{"ability": "Move 1", "upgrades": [{}]}, {"ability": "Move 2"}]}
    assert pokemons.count_move_combos(two_by_two) == 4
    assert pokemons.count_move_combos(fixed) == 1


def test_fallback_has_move_combos():
    by_name = {row[0]: row for row in pokemons.FALLBACK_POKEMON_DATA}
    assert by_name["Zapdos"][3] == 1
    assert by_name["Gengar"][3] == 4
