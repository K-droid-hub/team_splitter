"""レギュレーションごとに、使えるポケモンを割り出す。

- 一覧を手で指定したレギュレーション(ピンク縛りなど)は、その一覧をそのまま使う
- 指定が無ければ、名前で決まるロールの条件(メガ縛り・サポ4編成・2タンク3メイジ)で絞る
- どちらも無いもの(技・持ち物・ビルドの縛り)は、ポケモンの制限なしとして何も出さない
"""

import re

from src.event_roulette import EventError
from src.pokemons import FALLBACK_POKEMONS, POKEMON_NAMES_JA, to_japanese_name

# 見た目がピンクのポケモンの初期案。Discord の「ポケモン指定」で直せる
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

# 名前の区切りとして受け付ける文字。スマホで打ちやすいよう、読点・カンマ・空白・中黒・改行を許す
SEPARATORS = re.compile(r"[、,，・/\s]+")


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
        groups = [("使えるポケモン", [to_japanese_name(n) for n in regulation.pokemon])]
    else:
        candidates = pokemons
        if regulation.name != "メガ縛り":
            candidates = without_duplicate_megas(pokemons)
        groups = [
            (label, [p.japanese_name for p in candidates if condition(p)])
            for label, condition in ROLE_RULES.get(regulation.name, [])
        ]
    if regulation.banned:
        groups.append((BANNED_LABEL, [to_japanese_name(n) for n in regulation.banned]))
    elif regulation.name in BANNED_RULES:
        label, condition = BANNED_RULES[regulation.name]
        groups.append((label, [p.japanese_name for p in pokemons if condition(p)]))
    return groups


# 編集画面に出す短い説明
def describe_pokemon_rule(regulation):
    parts = []
    if regulation.pokemon:
        parts.append(f"ポケモン {len(regulation.pokemon)} 体を指定")
    elif regulation.name in ROLE_RULES:
        parts.append("ポケモンはロールで自動")
    if regulation.banned:
        parts.append(f"禁止 {len(regulation.banned)} 体")
    elif regulation.name in BANNED_RULES:
        parts.append("禁止はデータで自動")
    return "・".join(parts) or None


def format_pokemon_names(names):
    return "、".join(to_japanese_name(n) for n in names)


# 入力された名前(日本語でも英語でも可)を unite-db の英語名に直す。
# 知らない名前があれば、どれかを示して断る
def parse_pokemon_names(text, extra_names=()):
    by_japanese = {ja: en for en, ja in POKEMON_NAMES_JA.items()}
    known = list(POKEMON_NAMES_JA) + list(FALLBACK_POKEMONS) + list(extra_names)
    by_english = {en.lower(): en for en in known}
    result = []
    unknown = []
    for token in SEPARATORS.split(text.strip()):
        if not token:
            continue
        name = by_japanese.get(token) or by_english.get(token.lower())
        if name is None:
            unknown.append(token)
        elif name not in result:
            result.append(name)
    if unknown:
        raise EventError(f"次のポケモンが見つかりません: {'、'.join(unknown)}")
    return result
