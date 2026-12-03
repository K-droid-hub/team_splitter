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
# (display_name, ロール, ダメージの種類)。ロールはイベントのレギュレーションで使う
FALLBACK_POKEMON_DATA = [
    ('Absol', 'Speedster', 'Physical'),
    ('Aegislash', 'All-Rounder', 'Physical'),
    ('Alcremie', 'Supporter', 'Special'),
    ('Armarouge', 'Attacker', 'Special'),
    ('Articuno', 'Defender', 'Special'),
    ('Azumarill', 'All-Rounder', 'Physical'),
    ('Blastoise', 'Defender', 'Special'),
    ('Blaziken', 'All-Rounder', 'Physical'),
    ('Blissey', 'Supporter', 'Special'),
    ('Buzzwole', 'All-Rounder', 'Physical'),
    ('Ceruledge', 'All-Rounder', 'Physical'),
    ('Chandelure', 'Attacker', 'Special'),
    ('Charizard', 'All-Rounder', 'Physical'),
    ('Mega Charizard X', 'All-Rounder', 'Physical'),
    ('Mega Charizard Y', 'All-Rounder', 'Physical'),
    ('Cinderace', 'Attacker', 'Physical'),
    ('Clefable', 'Supporter', 'Special'),
    ('Comfey', 'Supporter', 'Special'),
    ('Cramorant', 'Attacker', 'Special'),
    ('Crustle', 'Defender', 'Physical'),
    ('Darkrai', 'Speedster', 'Special'),
    ('Decidueye', 'Attacker', 'Physical'),
    ('Delphox', 'Attacker', 'Special'),
    ('Dhelmise', 'All-Rounder', 'Physical'),
    ('Dodrio', 'Speedster', 'Physical'),
    ('Dragapult', 'Attacker', 'Physical'),
    ('Dragonite', 'All-Rounder', 'Physical'),
    ('Duraludon', 'Attacker', 'Physical'),
    ('Eldegoss', 'Supporter', 'Special'),
    ('Empoleon', 'All-Rounder', 'Special'),
    ('Espeon', 'Attacker', 'Special'),
    ('Falinks', 'All-Rounder', 'Physical'),
    ('Feraligatr', 'All-Rounder', 'Physical'),
    ('Flareon', 'All-Rounder', 'Physical'),
    ('Garchomp', 'All-Rounder', 'Physical'),
    ('Gardevoir', 'Attacker', 'Special'),
    ('Gengar', 'Speedster', 'Special'),
    ('Glaceon', 'Attacker', 'Special'),
    ('Goodra', 'Defender', 'Special'),
    ('Greedent', 'Defender', 'Physical'),
    ('Greninja', 'Attacker', 'Physical'),
    ('Gyarados', 'All-Rounder', 'Physical'),
    ('Mega Gyarados', 'All-Rounder', 'Physical'),
    ('Ho-Oh', 'Defender', 'Physical'),
    ('Hoopa', 'Supporter', 'Special'),
    ('Inteleon', 'Attacker', 'Special'),
    ('Jolteon', 'Speedster', 'Special'),
    ('Lapras', 'Defender', 'Special'),
    ('Latias', 'Supporter', 'Special'),
    ('Latios', 'Attacker', 'Special'),
    ('Leafeon', 'Speedster', 'Physical'),
    ('Lucario', 'All-Rounder', 'Physical'),
    ('Mega Lucario', 'All-Rounder', 'Physical'),
    ('Machamp', 'All-Rounder', 'Physical'),
    ('Mamoswine', 'Defender', 'Physical'),
    ('Meganium', 'Supporter', 'Special'),
    ('Meowscarada', 'Speedster', 'Physical'),
    ('Meowth', 'Speedster', 'Physical'),
    ('Metagross', 'All-Rounder', 'Physical'),
    ('Mew', 'Attacker', 'Special'),
    ('Mega Mewtwo X', 'All-Rounder', 'Physical'),
    ('Mega Mewtwo Y', 'Attacker', 'Special'),
    ('Mimikyu', 'All-Rounder', 'Physical'),
    ('Miraidon', 'Attacker', 'Special'),
    ('Moltres', 'All-Rounder', 'Special'),
    ('Morpeko', 'Speedster', 'Physical'),
    ('Mr. Mime', 'Supporter', 'Special'),
    ('Ninetales', 'Attacker', 'Special'),
    ('Palkia', 'All-Rounder', 'Special'),
    ('Pawmot', 'All-Rounder', 'Physical'),
    ('Pikachu', 'Attacker', 'Special'),
    ('Psyduck', 'Supporter', 'Special'),
    ('Quaquaval', 'All-Rounder', 'Physical'),
    ('Raichu', 'Attacker', 'Special'),
    ('Rapidash', 'Speedster', 'Special'),
    ('Reshiram', 'Attacker', 'Special'),
    ('Sableye', 'Supporter', 'Physical'),
    ('Scizor', 'All-Rounder', 'Physical'),
    ('Scyther', 'All-Rounder', 'Physical'),
    ("Sirfetch'd", 'All-Rounder', 'Physical'),
    ('Skeledirge', 'Attacker', 'Special'),
    ('Slowbro', 'Defender', 'Special'),
    ('Snorlax', 'Defender', 'Physical'),
    ('Solgaleo', 'All-Rounder', 'Physical'),
    ('Suicune', 'All-Rounder', 'Special'),
    ('Sylveon', 'Attacker', 'Special'),
    ('Talonflame', 'Speedster', 'Physical'),
    ('Tinkaton', 'All-Rounder', 'Physical'),
    ('Toxtricity', 'Attacker', 'Special'),
    ('Trevenant', 'Defender', 'Physical'),
    ('Tsareena', 'All-Rounder', 'Physical'),
    ('Typhlosion', 'Attacker', 'Special'),
    ('Tyranitar', 'All-Rounder', 'Physical'),
    ('Umbreon', 'Defender', 'Physical'),
    ('Urshifu', 'All-Rounder', 'Physical'),
    ('Vaporeon', 'Defender', 'Special'),
    ('Venusaur', 'Attacker', 'Special'),
    ('Wigglytuff', 'Supporter', 'Special'),
    ('Yveltal', 'Attacker', 'Special'),
    ('Zacian', 'All-Rounder', 'Physical'),
    ('Zapdos', 'Attacker', 'Special'),
    ('Zeraora', 'Speedster', 'Physical'),
    ('Zoroark', 'Speedster', 'Physical'),
]

FALLBACK_POKEMONS = [name for name, _, _ in FALLBACK_POKEMON_DATA]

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

    @property
    def japanese_name(self):
        return to_japanese_name(self.name)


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
