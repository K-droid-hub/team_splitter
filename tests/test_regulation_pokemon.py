from src.event_roulette import DEFAULT_REGULATIONS, MAX_REGULATIONS, Regulation
from src.pokemons import FALLBACK_POKEMON_DATA, PokemonInfo
from src.regulation_pokemon import (
    BANNED_LABEL,
    DEFAULT_BANNED_LISTS,
    DEFAULT_POKEMON_LISTS,
    display_entry,
    load_regulations,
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
    assert groups_of("回復アップビルドのみ") == []
    assert groups_of("3速度縛り") == []


def test_forbidden_moves_bans_single_move_set_pokemon():
    [(label, names)] = groups_of("絶対アカン技縛り")
    assert label.startswith(BANNED_LABEL)
    # サンダーは技の選び方が 1 通りなので使用不可、ゲンガーは選べるので使える
    assert "サンダー" in names
    assert "ゲンガー" not in names
    # 手で指定した禁止一覧があれば、そちらを使う
    assert groups_of("絶対アカン技縛り", banned=["Gengar"]) == [(BANNED_LABEL, ["ゲンガー"])]


def test_manual_list_wins_over_role_rule():
    assert groups_of("メガ縛り", ["Pikachu"]) == [("使えるポケモン", ["ピカチュウ"])]


def test_pink_default_is_all_known_pokemon():
    names = {p.name for p in POKEMONS}
    assert all(n in names for n in DEFAULT_POKEMON_LISTS["ピンク縛り"])







def test_balance_lists_all_rounders():
    [(label, names)] = groups_of("バランス統一")
    assert label == "バランス型"
    assert "ルカリオ" in names and "カイリキー" in names
    assert "ピカチュウ" not in names


def test_new_rules_without_lists_show_nothing():
    assert groups_of("バースト火力なし縛り") == []
    assert groups_of("フリースタイル") == []
    assert groups_of("必中系禁止縛り") == []


def test_banned_list_is_added_last():
    groups = groups_of("バランス統一", banned=["Lucario"])
    assert groups[-1] == (BANNED_LABEL, ["ルカリオ"])
    assert groups_of("フリースタイル", banned=["Absol"]) == [
        (BANNED_LABEL, ["アブソル"])
    ]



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


def test_load_regulations_matches_code():
    regulations = load_regulations()
    assert [r.name for r in regulations] == DEFAULT_REGULATIONS
    assert len(regulations) <= MAX_REGULATIONS
    by_name = {r.name: r for r in regulations}
    assert by_name["ピンク縛り"].pokemon == DEFAULT_POKEMON_LISTS["ピンク縛り"]
    assert "こだわりスカーフ" in by_name["移動速度アップ持ち物縛り"].note
    assert by_name["3速度縛り"].note == ""
    assert by_name["メガ縛り"].note == ""
    # ドラフトピックで行うのは「ドラフトピック」だけ
    assert [r.name for r in regulations if r.draft] == ["ドラフトピック"]


def test_blink_ban_list_shows_moves_in_parentheses():
    name = "必中系禁止縛り"
    [(label, names)] = groups_of(name, banned=DEFAULT_BANNED_LISTS[name])
    assert label == BANNED_LABEL
    assert len(names) == 40
    assert "プクリン(ころがる)" in names and "バンギラス(すなじごく)" in names
    assert "ゲンガー" in names and "メガルカリオ" in names
    # 技の指定がないものは名前だけ
    assert display_entry("Gengar") == "ゲンガー"


def test_all_listed_pokemon_have_japanese_names():
    # 一覧に書いた英語名が日本語にできる(=名前の書き間違いがない)こと
    from src.pokemons import POKEMON_NAMES_JA
    from src.regulation_pokemon import split_entry

    lists = list(DEFAULT_POKEMON_LISTS.values()) + list(DEFAULT_BANNED_LISTS.values())
    for entries in lists:
        for entry in entries:
            assert split_entry(entry)[0] in POKEMON_NAMES_JA, entry


def test_eevee_party_and_level_five_lists():
    regulations = {r.name: r for r in load_regulations()}
    eevee = pokemon_groups(regulations["ブイズパーティ"], POKEMONS)
    assert eevee == [
        ("使えるポケモン", ["シャワーズ", "サンダース", "ブースター", "エーフィ", "ブラッキー", "リーフィア", "グレイシア", "ニンフィア"])
    ]
    [(_, level_five)] = pokemon_groups(regulations["レベル5進化のみ"], POKEMONS)
    assert len(level_five) == 13 and "ハッサム" in level_five and "カイリキー" not in level_five


def test_long_mage_lists_special_attackers():
    [(label, names)] = groups_of("ロングメイジ縛り")
    assert "特殊のアタック型" in label
    assert "ピカチュウ" in names and "ジュナイパー" not in names
