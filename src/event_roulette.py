"""イベント用のレギュレーションルーレット。discord に依存しない進行ロジック。

流れ:
1. レギュレーション一覧に番号を振る。番号は「レギュレーション一覧」の表示と同じ
2. 番号を PICK_COUNT 個選び、ルーレットに入れる。押すのは各チームの代表者だが、
   誰が押すかはその場で決めてもらい、bot では管理しない
3. 試合ごとにルーレットを回す。重複ありの抽選なので、同じルールが続くこともある
"""

import dataclasses
import random

TOTAL_MATCHES = 6  # 勝敗に関わらず全 6 戦
PICK_COUNT = 8  # 代表者が選ぶ番号の数
MAP_NAME = "カイオーガ"
MAX_REGULATIONS = 20  # 番号ボタンを 4 行 × 5 個に収めるための上限

# レギュレーションの一覧。Discord からは編集できず、変えるときはここを直す
DEFAULT_REGULATIONS = [
    # 主催のルーレット画像の時計回りの順(番号もこの順)。全員ゴールコントローラー縛りは画像に無いので末尾
    "絶対アカン技縛り",
    "ドラフトピック",
    "移動速度アップ持ち物縛り",
    "回復アップビルドのみ",
    "3速度縛り",
    "サポ4編成",
    "フリースタイル",
    "2タンク3メイジ",
    "必中系禁止縛り",
    "ピンク縛り",
    "メガ縛り",
    "バースト火力なし縛り",
    "バランス統一",
    "レベル5進化のみ",
    "中央エースカイリキー縛り",
    "推しポケ縛り",
    "ロングメイジ縛り",
    "ブイズパーティ",
    "全員ゴールコントローラー縛り",
]

# ドラフトピックで行うレギュレーション。それ以外はブラインド
DRAFT_REGULATIONS = {"ドラフトピック"}

# 結果に出すルールの説明(ナビ)。名前で分かるものは出さず、
# 説明が要るもの・使える持ち物を示すものだけ書く
SPEED_ITEMS_NOTE = (
    "持ち物 3 つを、軽石・充電チャーム・学習装置・おまもりこばん・こだわりスカーフの 5 つから選ぶ"
)
DEFAULT_NOTES = {
    "絶対アカン技縛り": (
        "普段は絶対に使わない技の組み合わせで戦う(例: ゲンガーなら たたりめ & シャドーボール)。"
        "サンダーのように技の選び方が 1 通りしかないポケモンは使用不可"
    ),
    "移動速度アップ持ち物縛り": SPEED_ITEMS_NOTE,
    "回復アップビルドのみ": (
        "持ち物は、おおきなねっこ・たべのこし・かいがらのすず・きあいのハチマキから選ぶ"
    ),
}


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
class EventState:
    # 並び順がそのまま番号(1 始まり)。レギュレーション一覧と同じ並び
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

    def pick(self, number):
        if self.phase != "pick":
            raise EventError("番号選びは終わっています。")
        if not 1 <= number <= len(self.regulations):
            raise EventError("その番号はありません。")
        if number in self.picked:
            raise EventError("その番号は選ばれています。")
        self.picked.append(number)
        return self.regulation(number)

    # 選ばれた番号から 1 つ引く。引いたものも戻す(重複あり)ので偏りはご愛嬌
    def spin(self, rng=random):
        if self.phase == "pick":
            raise EventError(f"先に番号を {self.pick_target} つ選び切ってください。")
        if self.phase == "done":
            raise EventError(f"全{TOTAL_MATCHES}戦の抽選は終わっています。")
        number = rng.choice(self.picked)
        self.results.append(number)
        return number

    def to_dict(self):
        return dataclasses.asdict(self)

    @classmethod
    def from_dict(cls, data):
        # 代表者を抽選していた以前の版の保存データ(representatives)は読み捨てる
        return cls(
            regulations=[Regulation(**r) for r in data["regulations"]],
            picked=list(data["picked"]),
            results=list(data["results"]),
        )


def new_event(regulations):
    if not regulations:
        raise EventError("レギュレーションが 1 つもありません。")
    # 一覧と番号を一致させるため並びは変えない。後で一覧を直しても進行中の分は変わらないよう写す
    return EventState(regulations=[dataclasses.replace(r) for r in regulations])
