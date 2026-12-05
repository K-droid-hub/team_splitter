"""イベント用のレギュレーションルーレット。discord に依存しない進行ロジック。

流れ:
- 試合ごとに、レギュレーション一覧の全部から 1 つを抽選する(完全ランダム)
- 重複ありの抽選なので、同じルールが続くこともある
"""

import dataclasses
import random

TOTAL_MATCHES = 6  # 勝敗に関わらず全 6 戦
MAP_NAME = "カイオーガ"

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
    results: list = dataclasses.field(default_factory=list)  # 各試合で出た番号

    @property
    def phase(self):
        return "spin" if len(self.results) < TOTAL_MATCHES else "done"

    def regulation(self, number):
        return self.regulations[number - 1]

    # 毎試合、一覧の全部から 1 つ引く。重複ありなので偏りはご愛嬌
    def spin(self, rng=random):
        if self.phase == "done":
            raise EventError(f"全{TOTAL_MATCHES}戦の抽選は終わっています。")
        number = rng.randint(1, len(self.regulations))
        self.results.append(number)
        return number

    def to_dict(self):
        return dataclasses.asdict(self)

    @classmethod
    def from_dict(cls, data):
        # 以前の版の保存データにある representatives・picked は読み捨てる
        return cls(
            regulations=[Regulation(**r) for r in data["regulations"]],
            results=list(data["results"]),
        )


def new_event(regulations):
    if not regulations:
        raise EventError("レギュレーションが 1 つもありません。")
    # 一覧と番号を一致させるため並びは変えない。後で一覧を直しても進行中の分は変わらないよう写す
    return EventState(regulations=[dataclasses.replace(r) for r in regulations])
