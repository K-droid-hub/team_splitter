"""レギュレーションごとに、使えるポケモンを割り出す。

- 一覧を書いたレギュレーション(ピンク縛り・ブリンクの禁止など)は、その一覧をそのまま使う
- 指定が無ければ、名前で決まるロールの条件(メガ縛り・サポ4編成・2タンク3メイジ)で絞る
- どちらも無いもの(技・持ち物・ビルドの縛り)は、ポケモンの制限なしとして何も出さない
"""

import re

from src.event_roulette import (
    DEFAULT_NOTES,
    DEFAULT_REGULATIONS,
    DRAFT_REGULATIONS,
    Regulation,
)
from src.pokemons import to_japanese_name

# 必中系禁止縛り(ブリンク持ちかつユナイト技以外必中)の禁止ポケモン(イベント主催の指定)。
# 技を括弧で添えたものは、その技を使うときだけ禁止
DEFAULT_BANNED_LISTS = {
    "必中系禁止縛り": [
        "Wigglytuff(ころがる)",
        "Machamp",
        "Dodrio",
        "Gengar",
        "Gyarados",
        "Mega Gyarados",
        "Snorlax",
        "Moltres",
        "Typhlosion",
        "Azumarill",
        "Umbreon",
        "Scizor",
        "Tyranitar(すなじごく)",
        "Ho-Oh",
        "Blaziken",
        "Sableye",
        "Empoleon",
        "Garchomp",
        "Lucario",
        "Mega Lucario",
        "Leafeon",
        "Mamoswine",
        "Palkia",
        "Darkrai(あくのはどう)",
        "Delphox(ニトロチャージ)",
        "Greninja(なみのり)",
        "Talonflame",
        "Tsareena",
        "Mimikyu",
        "Solgaleo",
        "Buzzwole",
        "Zeraora(ボルトチェンジ)",
        "Sirfetch'd",
        "Falinks",
        "Zacian",
        "Urshifu",
        "Quaquaval",
        "Pawmot(かみなりパンチ)",
        "Armarouge(ニトロチャージ)",
        "Ceruledge",
    ],
}

# 見た目がピンクのポケモン
DEFAULT_POKEMON_LISTS = {
    "ピンク縛り": [
        "Blissey",
        "Sylveon",
        "Wigglytuff",
        "Mew",
        "Clefable",
        "Slowbro",
        "Tinkaton",
        "Mr. Mime",
        "Mega Mewtwo X",
        "Mega Mewtwo Y",
        "Espeon",
        "Hoopa",
    ],
    # イーブイの進化系
    "ブイズパーティ": [
        "Vaporeon",
        "Jolteon",
        "Flareon",
        "Espeon",
        "Umbreon",
        "Leafeon",
        "Glaceon",
        "Sylveon",
    ],
    # unite-db の evolution で、進化が 1 回だけ・レベル 5 のもの(2026-12-05 時点)
    "レベル5進化のみ": [
        "Armarouge",
        "Ceruledge",
        "Dodrio",
        "Greedent",
        "Mega Mewtwo X",
        "Mega Mewtwo Y",
        "Raichu",
        "Rapidash",
        "Scizor",
        "Sirfetch'd",
        "Trevenant",
        "Urshifu",
        "Zoroark",
    ],
}

# (表示の見出し, 条件) の並び。チームの編成を表すものは見出しに体数も書く
ROLE_RULES = {
    "メガ縛り": [
        ("メガシンカ", lambda p: p.name.startswith("Mega ")),
    ],
    "サポ4編成": [
        ("サポート型(4体)", lambda p: p.role == "Supporter"),
    ],
    "バランス統一": [
        ("バランス型", lambda p: p.role == "All-Rounder"),
    ],
    "ロングメイジ縛り": [
        (
            "ロングメイジ = 特殊のアタック型",
            lambda p: p.role == "Attacker" and p.damage_type == "Special",
        ),
    ],
    "2タンク3メイジ": [
        ("タンク = ディフェンス型(2体)", lambda p: p.role == "Defender"),
        (
            "メイジ = 特殊のアタック型(3体)",
            lambda p: p.role == "Attacker" and p.damage_type == "Special",
        ),
    ],
}

BANNED_LABEL = "禁止ポケモン"

# 使えないポケモンをデータから決めるもの。(見出し, 条件)
BANNED_RULES = {
    "絶対アカン技縛り": (
        f"{BANNED_LABEL}(技の選び方が 1 通り)",
        lambda p: p.move_combos == 1,
    ),
}

# unite-db はメガシンカを別のポケモンとして載せる。ゲームで選ぶのは元のポケモンなので、
# 元が載っているメガ(リザードン・ギャラドス・ルカリオ)はロールの一覧から外す。
# 元が載っていないミュウツーは、X と Y でロールが違うので残す
def without_duplicate_megas(pokemons):
    names = {p.name for p in pokemons}
    return [
        p
        for p in pokemons
        if not (p.name.startswith("Mega ") and base_name(p.name) in names)
    ]


def base_name(mega_name):
    # "Mega Charizard X" -> "Charizard"、"Mega Lucario" -> "Lucario"
    parts = mega_name.split(" ")[1:]
    if len(parts) > 1 and parts[-1] in ("X", "Y"):
        parts = parts[:-1]
    return " ".join(parts)


# [(見出し, [日本語名, ...]), ...] を返す。ポケモンの制限が無いレギュレーションは空。
# 禁止の一覧は最後に BANNED_LABEL の見出しで足す
def pokemon_groups(regulation, pokemons):
    if regulation.pokemon:
        groups = [("使えるポケモン", [display_entry(n) for n in regulation.pokemon])]
    else:
        candidates = pokemons
        if regulation.name != "メガ縛り":
            candidates = without_duplicate_megas(pokemons)
        groups = [
            (label, [p.japanese_name for p in candidates if condition(p)])
            for label, condition in ROLE_RULES.get(regulation.name, [])
        ]
    if regulation.banned:
        groups.append((BANNED_LABEL, [display_entry(n) for n in regulation.banned]))
    elif regulation.name in BANNED_RULES:
        label, condition = BANNED_RULES[regulation.name]
        groups.append((label, [p.japanese_name for p in pokemons if condition(p)]))
    return groups


# 一覧の 1 件は「英語名」か「英語名(技)」。技を書いたものは、その技を使うときだけが対象
ENTRY_PATTERN = re.compile(r"^(?P<name>[^()]+?)(?:\((?P<move>[^()]+)\))?$")


def split_entry(entry):
    match = ENTRY_PATTERN.match(entry)
    if match is None:
        return entry, None
    return match.group("name"), match.group("move")


def display_entry(entry):
    name, move = split_entry(entry)
    japanese = to_japanese_name(name)
    return f"{japanese}({move})" if move else japanese


# コードに書いたレギュレーションの一覧を組み立てる
def load_regulations():
    return [
        Regulation(
            name,
            draft=name in DRAFT_REGULATIONS,
            pokemon=DEFAULT_POKEMON_LISTS.get(name),
            banned=DEFAULT_BANNED_LISTS.get(name),
            note=DEFAULT_NOTES.get(name, ""),
        )
        for name in DEFAULT_REGULATIONS
    ]
