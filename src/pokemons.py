import dataclasses
import random
import ssl

import aiohttp
import certifi

# ポケモンユナイト参戦ポケモンのライブデータ (unite-db.com が公開している JSON)
POKEMON_JSON_URL = "https://unite-db.com/pokemon.json"

# 取得タイムアウト (秒)。約 3MB あるので短すぎると初回取得に失敗する
FETCH_TIMEOUT_SECONDS = 20

# ライブ取得に失敗したときのフォールバック。unite-db.com のスナップショット(2026-12-03)。
# (display_name, ロール, ダメージの種類, 技の組み合わせの数)。イベントのレギュレーションで使う
FALLBACK_POKEMON_DATA = [
    ('Absol', 'Speedster', 'Physical', 4),
    ('Aegislash', 'All-Rounder', 'Physical', 4),
    ('Alcremie', 'Supporter', 'Special', 4),
    ('Armarouge', 'Attacker', 'Special', 4),
    ('Articuno', 'Defender', 'Special', 1),
    ('Azumarill', 'All-Rounder', 'Physical', 4),
    ('Blastoise', 'Defender', 'Special', 4),
    ('Blaziken', 'All-Rounder', 'Physical', 4),
    ('Blissey', 'Supporter', 'Special', 4),
    ('Buzzwole', 'All-Rounder', 'Physical', 4),
    ('Ceruledge', 'All-Rounder', 'Physical', 4),
    ('Chandelure', 'Attacker', 'Special', 4),
    ('Charizard', 'All-Rounder', 'Physical', 4),
    ('Mega Charizard X', 'All-Rounder', 'Physical', 1),
    ('Mega Charizard Y', 'All-Rounder', 'Physical', 1),
    ('Cinderace', 'Attacker', 'Physical', 4),
    ('Clefable', 'Supporter', 'Special', 4),
    ('Comfey', 'Supporter', 'Special', 4),
    ('Cramorant', 'Attacker', 'Special', 4),
    ('Crustle', 'Defender', 'Physical', 4),
    ('Darkrai', 'Speedster', 'Special', 4),
    ('Decidueye', 'Attacker', 'Physical', 4),
    ('Delphox', 'Attacker', 'Special', 4),
    ('Dhelmise', 'All-Rounder', 'Physical', 4),
    ('Dodrio', 'Speedster', 'Physical', 4),
    ('Dragapult', 'Attacker', 'Physical', 4),
    ('Dragonite', 'All-Rounder', 'Physical', 4),
    ('Duraludon', 'Attacker', 'Physical', 4),
    ('Eldegoss', 'Supporter', 'Special', 4),
    ('Empoleon', 'All-Rounder', 'Special', 4),
    ('Espeon', 'Attacker', 'Special', 4),
    ('Falinks', 'All-Rounder', 'Physical', 4),
    ('Feraligatr', 'All-Rounder', 'Physical', 1),
    ('Flareon', 'All-Rounder', 'Physical', 1),
    ('Garchomp', 'All-Rounder', 'Physical', 4),
    ('Gardevoir', 'Attacker', 'Special', 4),
    ('Gengar', 'Speedster', 'Special', 4),
    ('Glaceon', 'Attacker', 'Special', 4),
    ('Goodra', 'Defender', 'Special', 4),
    ('Greedent', 'Defender', 'Physical', 4),
    ('Greninja', 'Attacker', 'Physical', 4),
    ('Gyarados', 'All-Rounder', 'Physical', 4),
    ('Mega Gyarados', 'All-Rounder', 'Physical', 1),
    ('Ho-Oh', 'Defender', 'Physical', 4),
    ('Hoopa', 'Supporter', 'Special', 4),
    ('Inteleon', 'Attacker', 'Special', 4),
    ('Jolteon', 'Speedster', 'Special', 1),
    ('Lapras', 'Defender', 'Special', 4),
    ('Latias', 'Supporter', 'Special', 4),
    ('Latios', 'Attacker', 'Special', 4),
    ('Leafeon', 'Speedster', 'Physical', 4),
    ('Lucario', 'All-Rounder', 'Physical', 4),
    ('Mega Lucario', 'All-Rounder', 'Physical', 1),
    ('Machamp', 'All-Rounder', 'Physical', 4),
    ('Mamoswine', 'Defender', 'Physical', 4),
    ('Meganium', 'Supporter', 'Special', 1),
    ('Meowscarada', 'Speedster', 'Physical', 4),
    ('Meowth', 'Speedster', 'Physical', 4),
    ('Metagross', 'All-Rounder', 'Physical', 4),
    ('Mew', 'Attacker', 'Special', 4),
    ('Mega Mewtwo X', 'All-Rounder', 'Physical', 4),
    ('Mega Mewtwo Y', 'Attacker', 'Special', 4),
    ('Mimikyu', 'All-Rounder', 'Physical', 4),
    ('Miraidon', 'Attacker', 'Special', 4),
    ('Moltres', 'All-Rounder', 'Special', 1),
    ('Morpeko', 'Speedster', 'Physical', 1),
    ('Mr. Mime', 'Supporter', 'Special', 4),
    ('Ninetales', 'Attacker', 'Special', 4),
    ('Palkia', 'All-Rounder', 'Special', 1),
    ('Pawmot', 'All-Rounder', 'Physical', 4),
    ('Pikachu', 'Attacker', 'Special', 4),
    ('Psyduck', 'Supporter', 'Special', 4),
    ('Quaquaval', 'All-Rounder', 'Physical', 1),
    ('Raichu', 'Attacker', 'Special', 4),
    ('Rapidash', 'Speedster', 'Special', 4),
    ('Reshiram', 'Attacker', 'Special', 1),
    ('Sableye', 'Supporter', 'Physical', 4),
    ('Scizor', 'All-Rounder', 'Physical', 2),
    ('Scyther', 'All-Rounder', 'Physical', 2),
    ("Sirfetch'd", 'All-Rounder', 'Physical', 4),
    ('Skeledirge', 'Attacker', 'Special', 1),
    ('Slowbro', 'Defender', 'Special', 4),
    ('Snorlax', 'Defender', 'Physical', 4),
    ('Solgaleo', 'All-Rounder', 'Physical', 1),
    ('Suicune', 'All-Rounder', 'Special', 4),
    ('Sylveon', 'Attacker', 'Special', 4),
    ('Talonflame', 'Speedster', 'Physical', 4),
    ('Tinkaton', 'All-Rounder', 'Physical', 4),
    ('Toxtricity', 'Attacker', 'Special', 1),
    ('Trevenant', 'Defender', 'Physical', 4),
    ('Tsareena', 'All-Rounder', 'Physical', 4),
    ('Typhlosion', 'Attacker', 'Special', 1),
    ('Tyranitar', 'All-Rounder', 'Physical', 4),
    ('Umbreon', 'Defender', 'Physical', 4),
    ('Urshifu', 'All-Rounder', 'Physical', 4),
    ('Vaporeon', 'Defender', 'Special', 4),
    ('Venusaur', 'Attacker', 'Special', 4),
    ('Wigglytuff', 'Supporter', 'Special', 4),
    ('Yveltal', 'Attacker', 'Special', 1),
    ('Zacian', 'All-Rounder', 'Physical', 4),
    ('Zapdos', 'Attacker', 'Special', 1),
    ('Zeraora', 'Speedster', 'Physical', 4),
    ('Zoroark', 'Speedster', 'Physical', 4),
]

FALLBACK_POKEMONS = [row[0] for row in FALLBACK_POKEMON_DATA]

# 英語 display_name -> 日本語名。unite-db は日本語を持たないため対応表を静的に持つ。
# Ninetales・Rapidash はユナイトでは地域フォルム(アローラ・ガラル)なので実機名に合わせる
POKEMON_NAMES_JA = {
    'Absol': 'アブソル',
    'Aegislash': 'ギルガルド',
    'Alcremie': 'マホイップ',
    'Armarouge': 'グレンアルマ',
    'Articuno': 'フリーザー',
    'Azumarill': 'マリルリ',
    'Blastoise': 'カメックス',
    'Blaziken': 'バシャーモ',
    'Blissey': 'ハピナス',
    'Buzzwole': 'マッシブーン',
    'Ceruledge': 'ソウブレイズ',
    'Chandelure': 'シャンデラ',
    'Charizard': 'リザードン',
    'Mega Charizard X': 'メガリザードンX',
    'Mega Charizard Y': 'メガリザードンY',
    'Cinderace': 'エースバーン',
    'Clefable': 'ピクシー',
    'Comfey': 'キュワワー',
    'Cramorant': 'ウッウ',
    'Crustle': 'イワパレス',
    'Darkrai': 'ダークライ',
    'Decidueye': 'ジュナイパー',
    'Delphox': 'マフォクシー',
    'Dhelmise': 'ダダリン',
    'Dodrio': 'ドードリオ',
    'Dragapult': 'ドラパルト',
    'Dragonite': 'カイリュー',
    'Duraludon': 'ジュラルドン',
    'Eldegoss': 'ワタシラガ',
    'Empoleon': 'エンペルト',
    'Espeon': 'エーフィ',
    'Falinks': 'タイレーツ',
    'Feraligatr': 'オーダイル',
    'Garchomp': 'ガブリアス',
    'Gardevoir': 'サーナイト',
    'Gengar': 'ゲンガー',
    'Glaceon': 'グレイシア',
    'Goodra': 'ヌメルゴン',
    'Greedent': 'ヨクバリス',
    'Greninja': 'ゲッコウガ',
    'Gyarados': 'ギャラドス',
    'Mega Gyarados': 'メガギャラドス',
    'Ho-Oh': 'ホウオウ',
    'Hoopa': 'フーパ',
    'Inteleon': 'インテレオン',
    'Lapras': 'ラプラス',
    'Latias': 'ラティアス',
    'Latios': 'ラティオス',
    'Leafeon': 'リーフィア',
    'Lucario': 'ルカリオ',
    'Mega Lucario': 'メガルカリオ',
    'Machamp': 'カイリキー',
    'Mamoswine': 'マンムー',
    'Meganium': 'メガニウム',
    'Meowscarada': 'マスカーニャ',
    'Meowth': 'ニャース',
    'Metagross': 'メタグロス',
    'Mew': 'ミュウ',
    'Mega Mewtwo X': 'メガミュウツーX',
    'Mega Mewtwo Y': 'メガミュウツーY',
    'Mimikyu': 'ミミッキュ',
    'Miraidon': 'ミライドン',
    'Moltres': 'ファイヤー',
    'Mr. Mime': 'バリヤード',
    'Ninetales': 'アローラキュウコン',
    'Palkia': 'パルキア',
    'Pawmot': 'パーモット',
    'Pikachu': 'ピカチュウ',
    'Psyduck': 'コダック',
    'Quaquaval': 'ウェーニバル',
    'Raichu': 'ライチュウ',
    'Rapidash': 'ガラルギャロップ',
    'Sableye': 'ヤミラミ',
    'Scizor': 'ハッサム',
    'Scyther': 'ストライク',
    "Sirfetch'd": 'ネギガナイト',
    'Skeledirge': 'ラウドボーン',
    'Slowbro': 'ヤドラン',
    'Snorlax': 'カビゴン',
    'Suicune': 'スイクン',
    'Sylveon': 'ニンフィア',
    'Talonflame': 'ファイアロー',
    'Tinkaton': 'デカヌチャン',
    'Trevenant': 'オーロット',
    'Tsareena': 'アマージョ',
    'Typhlosion': 'バクフーン',
    'Tyranitar': 'バンギラス',
    'Umbreon': 'ブラッキー',
    'Urshifu': 'ウーラオス',
    'Vaporeon': 'シャワーズ',
    'Venusaur': 'フシギバナ',
    'Wigglytuff': 'プクリン',
    'Yveltal': 'イベルタル',
    'Zacian': 'ザシアン',
    'Zapdos': 'サンダー',
    'Zeraora': 'ゼラオラ',
    'Zoroark': 'ゾロアーク',
    'Flareon': 'ブースター',
    'Jolteon': 'サンダース',
    'Morpeko': 'モルペコ',
    'Reshiram': 'レシラム',
    'Solgaleo': 'ソルガレオ',
    'Toxtricity': 'ストリンダー',
}

# 一度取得したリストはプロセス存続中キャッシュする。再起動で再取得
_cached_names = None
_cached_data = None


@dataclasses.dataclass(frozen=True)
class PokemonInfo:
    name: str  # unite-db の display_name(英語)
    role: str  # Attacker / All-Rounder / Speedster / Defender / Supporter
    damage_type: str  # Physical / Special
    # わざ 1・わざ 2 の選び方の組み合わせ数。1 なら技の選び方が 1 通りしかない。0 は不明
    move_combos: int = 0

    @property
    def japanese_name(self):
        return to_japanese_name(self.name)


# わざ 1・わざ 2 それぞれの進化先(upgrades)の数を掛け合わせる。進化先が無い枠は 1 通りと数える
def count_move_combos(pokemon):
    combos = 1
    for skill in pokemon.get("skills", []):
        if skill.get("ability") in ("Move 1", "Move 2"):
            combos *= max(len(skill.get("upgrades") or []), 1)
    return combos


async def fetch_pokemon_data():
    # ライブ JSON を取得し PokemonInfo のリストを返す。失敗は握りつぶさず送出する
    ssl_context = ssl.create_default_context(cafile=certifi.where())
    timeout = aiohttp.ClientTimeout(total=FETCH_TIMEOUT_SECONDS)
    async with aiohttp.ClientSession(timeout=timeout) as session:
        async with session.get(POKEMON_JSON_URL, ssl=ssl_context) as response:
            response.raise_for_status()
            data = await response.json()
    infos = [
        PokemonInfo(
            pokemon["display_name"],
            pokemon.get("tags", {}).get("role", ""),
            pokemon.get("damage_type", ""),
            count_move_combos(pokemon),
        )
        for pokemon in data
    ]
    if not infos:
        raise ValueError("ポケモンリストが空です")
    return infos


async def fetch_pokemons():
    # ランダムピック用。display_name のリストを返す
    return [info.name for info in await fetch_pokemon_data()]


async def get_pokemons():
    # キャッシュ優先。未取得ならライブ取得を試み、失敗時はフォールバックを返す
    global _cached_names
    if _cached_names is not None:
        return _cached_names
    try:
        _cached_names = await fetch_pokemons()
    except Exception as e:
        # 取得失敗を握りつぶさずログに残し、機能は固定リストで継続する
        print(f"⚠️ ポケモンリストのライブ取得に失敗: {e}")
        _cached_names = list(FALLBACK_POKEMONS)
    return _cached_names


async def get_pokemon_data():
    # ロール付きのリスト。get_pokemons と同じく、失敗時はスナップショットで続ける
    global _cached_data
    if _cached_data is not None:
        return _cached_data
    try:
        _cached_data = await fetch_pokemon_data()
    except Exception as e:
        print(f"⚠️ ポケモンデータのライブ取得に失敗: {e}")
        _cached_data = [PokemonInfo(*row) for row in FALLBACK_POKEMON_DATA]
    return _cached_data


def pick_pokemons(names, count):
    # 重複なしで count 体を抽選する。母数より多い指定は母数に丸める
    return random.sample(names, min(count, len(names)))


def to_japanese_name(name):
    # 対応表にあれば日本語名、なければ(新ポケモン等)英語名のまま返す
    return POKEMON_NAMES_JA.get(name, name)
