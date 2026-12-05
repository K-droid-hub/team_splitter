import pytest

from src.event_roulette import EventError, Regulation
from src.pokemons import FALLBACK_POKEMON_DATA, PokemonInfo
from src.regulation_pokemon import (
    BANNED_LABEL,
    DEFAULT_POKEMON_LISTS,
    describe_pokemon_rule,
    format_pokemon_names,
    parse_pokemon_names,
    pokemon_groups,
)

POKEMONS = [PokemonInfo(*row) for row in FALLBACK_POKEMON_DATA]


def groups_of(name, pokemon=None, banned=None):
    return pokemon_groups(Regulation(name, pokemon=pokemon, banned=banned), POKEMONS)


def test_mega_lists_only_mega_evolutions():
    [(label, names)] = groups_of("メガ縛り")
    assert "メガルカリオ" in names and "メガミュウツーY" in names
    assert "ルカリオ" not in names
    assert all(n.startswith("メガ") for n in names)


def test_support_four_lists_supporters():
    [(label, names)] = groups_of("サポ4編成")
    assert "4体" in label
    assert "ハピナス" in names and "ワタシラガ" in names
    assert "ピカチュウ" not in names


def test_two_tanks_three_mages_splits_into_two_groups():
    (tank_label, tanks), (mage_label, mages) = groups_of("2タンク3メイジ")
    assert "ディフェンス型" in tank_label and "カビゴン" in tanks
    # メイジは特殊のアタック型だけ。物理のアタック型やサポート型の特殊は入らない
    assert "ピカチュウ" in mages and "サーナイト" in mages
    assert "ジュナイパー" not in mages  # 物理のアタック型
    assert "ハピナス" not in mages  # 特殊のサポート型


def test_non_pokemon_rules_have_no_list():
    assert groups_of("移動速度アップ持ち物縛り") == []
    assert groups_of("3速度縛り") == []


def test_forbidden_moves_bans_single_move_set_pokemon():
    [(label, names)] = groups_of("絶対アカン技縛り")
    assert label.startswith(BANNED_LABEL)
    # サンダーは技の選び方が 1 通りなので使用不可、ゲンガーは選べるので使える
    assert "サンダー" in names
    assert "ゲンガー" not in names
    # 手で指定した禁止一覧があれば、そちらを使う
    assert groups_of("絶対アカン技縛り", banned=["Gengar"]) == [(BANNED_LABEL, ["ゲンガー"])]
    assert describe_pokemon_rule(Regulation("絶対アカン技縛り")) == "禁止はデータで自動"


def test_manual_list_wins_over_role_rule():
    assert groups_of("メガ縛り", ["Pikachu"]) == [("使えるポケモン", ["ピカチュウ"])]


def test_pink_default_is_all_known_pokemon():
    names = {p.name for p in POKEMONS}
    assert all(n in names for n in DEFAULT_POKEMON_LISTS["ピンク縛り"])


def test_describe_pokemon_rule():
    assert describe_pokemon_rule(Regulation("ピンク縛り", pokemon=["Mew"])) == "ポケモン 1 体を指定"
    assert describe_pokemon_rule(Regulation("メガ縛り")) == "ポケモンはロールで自動"
    assert describe_pokemon_rule(Regulation("3速度縛り")) is None


def test_parse_accepts_japanese_english_and_separators():
    text = "ハピナス、ニンフィア, pikachu\nミュウ・ハピナス  Mr. Mime"
    # 「Mr. Mime」は空白を含むので英語名では通らないが、日本語名なら通る
    with pytest.raises(EventError, match="Mr."):
        parse_pokemon_names(text)
    text = "ハピナス、ニンフィア, pikachu\nミュウ・ハピナス  バリヤード"
    assert parse_pokemon_names(text) == ["Blissey", "Sylveon", "Pikachu", "Mew", "Mr. Mime"]


def test_parse_rejects_unknown_and_accepts_extra_names():
    with pytest.raises(EventError, match="ナゾノクサ"):
        parse_pokemon_names("ハピナス、ナゾノクサ")
    assert parse_pokemon_names("Newmon", extra_names=["Newmon"]) == ["Newmon"]


def test_parse_empty_means_no_list():
    assert parse_pokemon_names("  ") == []


def test_format_round_trips_through_parse():
    names = DEFAULT_POKEMON_LISTS["ピンク縛り"]
    assert parse_pokemon_names(format_pokemon_names(names)) == names


def test_balance_lists_all_rounders():
    [(label, names)] = groups_of("バランス統一")
    assert label == "バランス型"
    assert "ルカリオ" in names and "カイリキー" in names
    assert "ピカチュウ" not in names


def test_new_rules_without_lists_show_nothing():
    assert groups_of("バースト火力なし縛り") == []
    assert groups_of("フリースタイル(推しポケモン)") == []
    assert groups_of("ブリンク持ちかつユナイト技以外必中禁止縛り(ADCも含む)") == []


def test_banned_list_is_added_last():
    groups = groups_of("バランス統一", banned=["Lucario"])
    assert groups[-1] == (BANNED_LABEL, ["ルカリオ"])
    assert groups_of("フリースタイル(推しポケモン)", banned=["Absol"]) == [
        (BANNED_LABEL, ["アブソル"])
    ]


def test_describe_includes_banned():
    regulation = Regulation("バランス統一", banned=["Absol", "Urshifu"])
    assert describe_pokemon_rule(regulation) == "ポケモンはロールで自動・禁止 2 体"
    assert describe_pokemon_rule(Regulation("x", banned=["Absol"])) == "禁止 1 体"


def test_role_lists_drop_megas_with_base_form():
    [(_, names)] = groups_of("バランス統一")
    # 元のポケモンが載っているメガは重ねて出さない
    assert "リザードン" in names and "メガリザードンX" not in names
    assert "ルカリオ" in names and "メガルカリオ" not in names
    # ミュウツーは元が載っていないので、バランス型の X だけ残る
    assert "メガミュウツーX" in names and "メガミュウツーY" not in names
    # メガ縛りでは全部出す
    [(_, megas)] = groups_of("メガ縛り")
    assert "メガリザードンX" in megas and "メガルカリオ" in megas
