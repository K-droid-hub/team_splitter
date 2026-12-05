"""イベント用のレギュレーションルーレット。discord に依存しない進行ロジック。

流れ:
1. チーム分けの結果から、各チームの代表者を 1 人ずつ抽選する
2. レギュレーション一覧を番号に割り振る。番号と中身の対応は毎回シャッフルして伏せる
3. 代表者が交互に番号を選び、PICK_COUNT 個をルーレットに入れる
4. 試合ごとにルーレットを回す。重複ありの抽選なので、同じルールが続くこともある
"""

import dataclasses
import random

TOTAL_MATCHES = 6  # 勝敗に関わらず全 6 戦
PICK_COUNT = 8  # 代表者が選ぶ番号の数
MAP_NAME = "カイオーガ"
MAX_REGULATIONS = 20  # 番号ボタンを 4 行 × 5 個に収めるための上限
MAX_REGULATION_NAME = 40  # ボタンのラベルに番号と並べて収まる長さ

# 最初に登録しておくレギュレーション案。Discord から追加・削除・ドラフト指定ができる
DEFAULT_REGULATIONS = [
    "絶対アカン技縛り",
    "回復アップビルドのみ",
    "全員ゴールコントローラー縛り",
    "サポ4編成",
    "メガ縛り",
    "3速度縛り",
    "2タンク3メイジ",
    "ピンク縛り",
    "バースト火力なし縛り",
    "バランス統一",
    "ブリンク持ちかつユナイト技以外必中禁止縛り(ADCも含む)",
    "フリースタイル(推しポケモン)",
]

# 結果に出すルールの説明(ナビ)の初期案。名前で分かるものは出さず、
# 説明が要るもの・使える持ち物を示すものだけ書く。残りは Discord の「説明」で足せる
SPEED_ITEMS_NOTE = (
    "持ち物 3 つを、軽石・充電チャーム・学習装置・おまもりこばん・こだわりスカーフの 5 つから選ぶ"
)
DEFAULT_NOTES = {
    "絶対アカン技縛り": (
        "普段は絶対に使わない技の組み合わせで戦う(例: ゲンガーなら たたりめ & シャドーボール)。"
        "サンダーのように技の選び方が 1 通りしかないポケモンは使用不可"
    ),
    "3速度縛り": SPEED_ITEMS_NOTE,
    "回復アップビルドのみ": (
        "持ち物は、おおきなねっこ・たべのこし・かいがらのすず・きあいのハチマキから選ぶ"
    ),
}
MAX_NOTE_LENGTH = 300

# 最初の版で配った初期案。これに無い初期案は、既存のサーバーにも 1 度だけ追加する
FIRST_DEFAULTS = [
    "絶対アカン技縛り",
    "移動速度アップ持ち物縛り",
    "回復アップビルドのみ",
    "全員ゴールコントローラー縛り",
    "サポ4編成",
    "メガ縛り",
    "3速度縛り",
    "2タンク3メイジ",
    "ピンク縛り",
]

# 初期案から外した案。既存のサーバーからも 1 度だけ消す(手で足し直したものは消さない)
RETIRED_DEFAULTS = [
    "移動速度アップ持ち物縛り",  # 3速度縛りと同じルールなのでまとめた
]


class EventError(Exception):
    """操作を受け付けられないとき、そのまま本人に見せる文言を持って送出する"""


@dataclasses.dataclass
class Regulation:
    name: str
    draft: bool = False
    # 使えるポケモンを手で指定したときの英語名の並び。None ならロールの条件か制限なし
    pokemon: list = None
    # 使えないポケモンの英語名の並び。None ならロールの条件か禁止なし
    banned: list = None
    # 結果に出すルールの説明(ナビ)
    note: str = ""

    @property
    def pick_style(self):
        return "ドラフトピック" if self.draft else "ブラインド"


@dataclasses.dataclass
class Representative:
    team_index: int  # 0 始まり。表示は「チーム1」から
    user_id: int
    name: str


@dataclasses.dataclass
class EventState:
    representatives: list
    # 並び順がそのまま番号(1 始まり)。作成時にシャッフルして中身を伏せる
    regulations: list
    picked: list = dataclasses.field(default_factory=list)  # 選ばれた番号を選んだ順に
    results: list = dataclasses.field(default_factory=list)  # 各試合で出た番号

    @property
    def pick_target(self):
        # 一覧が PICK_COUNT より少ないときは全部を入れる
        return min(PICK_COUNT, len(self.regulations))

    @property
    def phase(self):
        if len(self.picked) < self.pick_target:
            return "pick"
        if len(self.results) < TOTAL_MATCHES:
            return "spin"
        return "done"

    def regulation(self, number):
        return self.regulations[number - 1]

    # 番号選びは代表者の順に 1 つずつ。2 チームなら交互になる
    def current_picker(self):
        if self.phase != "pick":
            return None
        return self.representatives[len(self.picked) % len(self.representatives)]

    def pick(self, user_id, number):
        picker = self.current_picker()
        if picker is None:
            raise EventError("番号選びは終わっています。")
        if user_id != picker.user_id:
            raise EventError(
                f"今はチーム{picker.team_index + 1}代表の {picker.name} さんの番です。"
            )
        if not 1 <= number <= len(self.regulations):
            raise EventError("その番号はありません。")
        if number in self.picked:
            raise EventError("その番号は選ばれています。")
        self.picked.append(number)
        return self.regulation(number)

    # 選ばれた番号から 1 つ引く。引いたものも戻す(重複あり)ので偏りはご愛嬌
    def spin(self, rng=random):
        if self.phase == "pick":
            raise EventError("先に代表者が番号を選び切ってください。")
        if self.phase == "done":
            raise EventError(f"全{TOTAL_MATCHES}戦の抽選は終わっています。")
        number = rng.choice(self.picked)
        self.results.append(number)
        return number

    def to_dict(self):
        return dataclasses.asdict(self)

    @classmethod
    def from_dict(cls, data):
        return cls(
            representatives=[Representative(**r) for r in data["representatives"]],
            regulations=[Regulation(**r) for r in data["regulations"]],
            picked=list(data["picked"]),
            results=list(data["results"]),
        )


# teams は [[(user_id, 表示名), ...], ...]。VC にいない人は代表者にしない
def choose_representatives(teams, present_user_ids, rng=random):
    if len(teams) < 2:
        raise EventError(
            "チームが 2 つ以上必要です。先に「チーム数で分ける」でチームを作ってください。"
        )
    representatives = []
    for index, team in enumerate(teams):
        candidates = [member for member in team if member[0] in present_user_ids]
        if not candidates:
            raise EventError(
                f"チーム{index + 1}のメンバーがボイスチャンネルにいません。"
                "チームを作り直してください。"
            )
        user_id, name = rng.choice(candidates)
        representatives.append(Representative(index, user_id, name))
    return representatives


def new_event(teams, present_user_ids, regulations, rng=random):
    if not regulations:
        raise EventError("レギュレーションが 1 つもありません。先に追加してください。")
    representatives = choose_representatives(teams, present_user_ids, rng)
    shuffled = [dataclasses.replace(r) for r in regulations]
    rng.shuffle(shuffled)
    return EventState(representatives=representatives, regulations=shuffled)
