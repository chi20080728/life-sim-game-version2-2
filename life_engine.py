"""
life_engine.py  —  理財人生模擬：核心遊戲引擎
================================================
這個檔案只負責「遊戲規則與計算」，完全不碰畫面。
之後不管介面做成 tkinter 或網頁，都是呼叫這裡的函式；
蒙地卡羅模擬也是直接呼叫這裡，不用開視窗就能自動跑幾百次。

金額單位：萬元（新台幣）

玩法流程（每年一回合，22 歲玩到 60 歲）：
    game = LifeGame()
    while not game.finished:
        info = game.begin_year()          # 1. 看新聞、指標、有沒有投資邀約
        d = Decisions(stock_pct=0.5, ...) # 2. 玩家做決策
        result = game.end_year(d)         # 3. 市場與事件結算
    print(game.ending)                    # 4. 結局

直接執行本檔案  (python life_engine.py)  會示範玩一局，
並用 5 種策略各跑 500 次，統計各種結局的機率。
"""

import random
from collections import Counter
from dataclasses import dataclass, field

# ======================================================================
# 一、可調整參數（想改難易度，直接改這一區就好）
# ======================================================================
START_AGE = 22
END_AGE = 60

TAX_RATE = 0.08             # 薪資所得稅與勞健保（簡化成一個比例）
LIVING_COST = 15.0          # 基本生活費 / 年（今天的物價）
RENT = 10.0                 # 租房 / 年（今天的物價）
BASE_HOUSE_PRICE = 650.0    # 一間小房子的價格（今天的物價）
DOWN_PAYMENT_RATE = 0.20    # 頭期款比例
BUY_FEE_RATE = 0.02         # 買房雜費
SELL_FEE_RATE = 0.03        # 賣房手續費
MORTGAGE_YEARS = 30         # 房貸年限
CREDIT_RATE = 0.08          # 現金不夠時，向銀行借的利率（卡債／信貸）
STUDENT_LOAN_RATE = 0.015   # 學貸利率
STUDENT_LOAN_PAYMENT = 3.0  # 學貸每年還款
KID_COST = 6.0              # 每個孩子每年的養育費（今天的物價）
STUDY_COST = 8.0            # 進修一年的花費
SAFE_WITHDRAW = 0.04        # 財富自由判定：資產每年可安全提領 4%
NORMAL_RETIRE_MULT = 9      # 普通退休：淨資產至少是每年退休開銷的 9 倍
RETIRE_EXTRA = 10.0         # 退休後多出來的休閒與醫療開銷 / 年（今天的物價）
NEWS_ACCURACY = 0.65        # 新聞說對景氣階段的機率（其餘是誤導）
SCAM_SUCCESS = 0.70         # 接受投資邀約後，真的是詐騙的機率
NOTHING_WEIGHT = 30         # 「平靜的一年」權重（越大事件越少）

# 四種景氣階段的參數
PHASES = {
    "boom": {
        "name": "景氣熱絡", "emoji": "🚀",
        "stock_mean": 0.14, "stock_vol": 0.15, "house_g": 0.08,
        "deposit": 0.015, "inflation": 0.025, "wage_adj": 0.02, "loan_rate": 0.026,
        "gdp": 4.5, "unemp": 3.3,
        "news": [
            "出口訂單創新高，企業喊缺人",
            "股市量價齊揚，投資人信心大增",
            "房市買氣火熱，預售屋一開賣就完銷",
        ],
    },
    "normal": {
        "name": "景氣平穩", "emoji": "🙂",
        "stock_mean": 0.07, "stock_vol": 0.14, "house_g": 0.03,
        "deposit": 0.0125, "inflation": 0.015, "wage_adj": 0.0, "loan_rate": 0.023,
        "gdp": 2.5, "unemp": 3.6,
        "news": [
            "經濟成長溫和，市場多空交錯",
            "央行維持利率不變，專家預期短期無大波動",
            "房市成交量持平，價格盤整",
        ],
    },
    "recession": {
        "name": "景氣衰退", "emoji": "📉",
        "stock_mean": -0.12, "stock_vol": 0.22, "house_g": -0.06,
        "deposit": 0.008, "inflation": 0.005, "wage_adj": -0.015, "loan_rate": 0.020,
        "gdp": -1.5, "unemp": 5.2,
        "news": [
            "多家企業宣布減班休息與裁員",
            "股市重挫，外資持續大幅賣超",
            "房市出現降價求售，成交量萎縮",
        ],
    },
    "inflation": {
        "name": "通膨高漲", "emoji": "🔥",
        "stock_mean": 0.02, "stock_vol": 0.18, "house_g": 0.05,
        "deposit": 0.025, "inflation": 0.055, "wage_adj": -0.005, "loan_rate": 0.030,
        "gdp": 1.5, "unemp": 4.0,
        "news": [
            "物價全面上漲，民生用品價格飆升",
            "央行為抑制通膨啟動升息",
            "原物料成本攀升，企業把成本轉嫁給消費者",
        ],
    },
}

# 景氣循環：下一年會變成哪個階段的機率
PHASE_TRANSITIONS = {
    "normal":    {"normal": 0.50, "boom": 0.25, "recession": 0.15, "inflation": 0.10},
    "boom":      {"boom": 0.45, "normal": 0.30, "inflation": 0.15, "recession": 0.10},
    "recession": {"recession": 0.30, "normal": 0.45, "boom": 0.15, "inflation": 0.10},
    "inflation": {"inflation": 0.30, "recession": 0.30, "normal": 0.35, "boom": 0.05},
}

# 每年出現投資詐騙邀約的機率（景氣好、人人想賺錢時最多）
OFFER_PROB = {"boom": 0.30, "normal": 0.12, "recession": 0.08, "inflation": 0.12}
OFFER_TEXTS = [
    "朋友神祕地說：「有個內線投資案，保證年報酬 20%，名額有限！」",
    "社群上有人私訊你：「老師帶單，跟著買穩賺不賠，先加我 LINE。」",
    "同事拉你加入一個高獲利投資群組：「這個月已經賺 30%，現在加入還來得及！」",
]


# ======================================================================
# 二、資料結構
# ======================================================================
@dataclass
class Background:
    """開局的隨機背景"""
    family: str         # 清寒 / 小康 / 富裕
    start_cash: float   # 起始存款
    student_loan: float  # 學貸
    start_salary: float  # 起薪（年）
    story: str


@dataclass
class Player:
    age: int = START_AGE
    cash: float = 0.0            # 存款（負數代表欠銀行的錢）
    stock: float = 0.0           # 股票市值
    owns_house: bool = False
    house_value: float = 0.0
    mortgage: float = 0.0        # 房貸餘額
    mortgage_rate: float = 0.0
    mortgage_payment: float = 0.0
    mortgage_years_left: int = 0
    student_loan: float = 0.0
    salary: float = 40.0         # 年薪
    health: float = 100.0
    happiness: float = 70.0
    skill: float = 30.0          # 職涯能力 0~100
    medical_ins: bool = False
    life_ins: bool = False
    married: bool = False
    spouse_income: float = 0.0
    kid_years: list = field(default_factory=list)  # 每個小孩還要養幾年
    scammed: bool = False
    scam_loss: float = 0.0
    never_marry: bool = False
    marry_asks: int = 0
    never_kid: bool = False
    kid_asks: int = 0
    spouse_years: int = 0
    has_car: bool = False
    car_years: int = 0
    abroad_done: bool = False
    city: str = "normal"          # normal / big / small
    startup: dict = None          # 創業中：{"years_left":.., "invest":..}
    startups_done: int = 0
    job_hunt: bool = False        # 剛被資遣，要決定下一步
    prev_salary: float = 0.0
    salary_recover: float = 0.0   # 被資遣後，薪水正在追回的目標
    job_risk_years: int = 0       # 跳槽後幾年內被裁員機率較高


@dataclass
class Decisions:
    """玩家每年的決策"""
    stock_pct: float = 0.3      # 流動資產（存款＋股票）中，放股票的比例 0~1
    medical_ins: bool = False   # 今年要不要有醫療險
    life_ins: bool = False      # 今年要不要有壽險（意外失能理賠）
    buy_house: bool = False     # 買房
    sell_house: bool = False    # 賣房
    study: bool = False         # 進修
    leisure: int = 1            # 0 節儉  1 普通  2 享樂
    accept_offer: bool = False  # 接受投資邀約（只有出現邀約時才有效）
    choices: dict = field(default_factory=dict)  # 人生岔路的選擇，例如 {"marry": "yes"}；沒填就用預設


# ======================================================================
# 三、遊戲主體
# ======================================================================
class LifeGame:
    def __init__(self, seed=None):
        self.rng = random.Random(seed)
        self.phase = "normal"
        self.cpi = 1.0            # 物價指數（累積通膨）
        self.house_index = 1.0    # 房價指數
        self.round = 0
        self.year_open = False
        self.finished = False
        self.ending = None
        self.info = None
        self.offer = None
        self.history = []         # 每年一筆，給圖表用
        self.pending = []         # 今年要玩家做的人生岔路
        self.timeline = []        # 人生大事記 [(年齡, 文字)]
        self.stats = Counter()    # 給成就徽章用的統計

        self.background = self._make_background()
        b = self.background
        self.player = Player(cash=b.start_cash, student_loan=b.student_loan,
                             salary=b.start_salary)
        self.goals = self._make_goals()
        self._record_history()

    # ------------------------------------------------------------------
    # 開局背景
    # ------------------------------------------------------------------
    def _make_background(self):
        r = self.rng.random()
        if r < 0.30:
            family, cash, loan = "清寒", self.rng.uniform(1, 5), self.rng.uniform(30, 80)
            story = "你來自清寒家庭，靠學貸讀完大學，口袋裡沒什麼存款。"
        elif r < 0.80:
            family, cash, loan = "小康", self.rng.uniform(8, 25), self.rng.uniform(0, 40)
            story = "你來自小康家庭，家裡給了一點起步金，還有一些學貸要還。"
        else:
            family, cash, loan = "富裕", self.rng.uniform(40, 100), self.rng.uniform(0, 10)
            story = "你來自富裕家庭，起步比別人輕鬆，但人生的風險一樣會找上門。"
        salary = min(60.0, max(32.0, self.rng.gauss(42, 6)))
        return Background(family, round(cash, 1), round(loan, 1), round(salary, 1), story)

    # ------------------------------------------------------------------
    # 小工具
    # ------------------------------------------------------------------
    def net_worth(self):
        p = self.player
        return (p.cash + p.stock + (p.house_value - p.mortgage if p.owns_house else 0)
                - p.student_loan)

    def house_price(self):
        return BASE_HOUSE_PRICE * self.house_index

    def city_mult(self):
        return {"normal": 1.0, "big": 1.25, "small": 0.8}[self.player.city]

    def rent_now(self):
        family = 1.3 if self.player.married else 1.0    # 成家後租比較大的房子
        return RENT * self.cpi * (self.house_index ** 0.5) * self.city_mult() * family

    def living_cost_now(self):
        return LIVING_COST * self.cpi * self.city_mult()

    def house_need_cash(self):
        price = self.house_price()
        return price * (DOWN_PAYMENT_RATE + BUY_FEE_RATE)

    def can_afford_house(self, margin=1.0):
        p = self.player
        return (not p.owns_house) and (p.cash + p.stock) >= margin * self.house_need_cash()

    def estimated_mortgage_payment(self):
        """如果今年買房，每年大概要還多少房貸"""
        loan = self.house_price() * (1 - DOWN_PAYMENT_RATE)
        r = max(0.02, PHASES[self.phase]["loan_rate"])
        return loan * r / (1 - (1 + r) ** (-MORTGAGE_YEARS))

    def house_payment_ok(self, ratio=0.35):
        """房貸＋維護，會不會超過家庭稅後收入的 ratio"""
        p = self.player
        income = (p.salary + (p.spouse_income if p.married else 0.0)) * (1 - TAX_RATE)
        cost = self.estimated_mortgage_payment() + 0.01 * self.house_price()
        return cost <= ratio * income

    def medical_premium(self):
        return (1.5 + 0.12 * (self.player.age - START_AGE)) * self.cpi

    def life_premium(self):
        return (1.2 + 0.05 * (self.player.age - START_AGE)) * self.cpi

    @staticmethod
    def _clamp(x, lo=0.0, hi=100.0):
        return max(lo, min(hi, x))

    def _record_history(self):
        p = self.player
        self.history.append({
            "age": p.age,
            "cash": p.cash,
            "stock": p.stock,
            "house_equity": (p.house_value - p.mortgage) if p.owns_house else 0.0,
            "student_loan": p.student_loan,
            "net_worth": self.net_worth(),
            "health": p.health,
            "happiness": p.happiness,
            "skill": p.skill,
            "phase": self.phase,
        })

    # ------------------------------------------------------------------
    # 人生岔路、目標、劇情、成就
    # ------------------------------------------------------------------
    def _liquid(self):
        p = self.player
        return max(p.cash, 0.0) + p.stock

    def _take_liquid(self, amount):
        """從存款與股票按比例扣掉一筆錢，回傳實際扣掉多少"""
        p = self.player
        pos = self._liquid()
        if pos <= 0 or amount <= 0:
            return 0.0
        amount = min(amount, pos)
        from_cash = amount * max(p.cash, 0.0) / pos
        p.cash -= from_cash
        p.stock -= (amount - from_cash)
        return amount

    def _make_choices(self):
        """今年出現哪些要玩家自己決定的人生大事。每個選項是 (代號, 標題, 說明)"""
        p, rng, cpi = self.player, self.rng, self.cpi
        age = p.age
        liquid = self._liquid()
        busy = p.startup is not None
        forced = []
        if p.job_hunt:
            forced.append({
                "id": "job_hunt", "default": "low",
                "title": "🔎 被資遣之後，下一步怎麼走？",
                "desc": f"你被資遣了，原本年薪約 {max(p.prev_salary, p.salary):.0f} 萬。要決定怎麼重新站起來。",
                "options": [
                    ("low", "🧑‍🏭 先接低薪工作",
                     "馬上有收入，但薪水先打 8 折，之後會慢慢追回來；職涯能力小幅退步。"),
                    ("retrain", "📚 花錢進修轉職",
                     f"花約 {STUDY_COST * 2.5 * cpi:.0f} 萬、今年只靠打工過活。成功率約 75%，"
                     "成功薪水比以前高，失敗則比以前低。"),
                ]})
        cands = []
        if (not p.married and not p.never_marry and 25 <= age <= 40 and p.marry_asks < 3
                and rng.random() < 0.30):
            cands.append({
                "id": "marry", "default": "yes", "title": "💍 遇到了對的人",
                "desc": "你和另一半感情穩定，對方提到了結婚。結婚有喜宴開銷、雙薪收入，家庭開銷也會變大。",
                "options": [
                    ("yes", "💍 結婚", f"喜宴約 {25 * cpi:.0f} 萬；之後雙薪，但每年家庭開銷增加，幸福感提升。"),
                    ("wait", "⏳ 再等等", "先不決定，以後可能還會遇到。"),
                    ("never", "🧍 決定不婚", "享受單身的自由，之後不會再被問。"),
                ]})
        if (p.married and len(p.kid_years) < 2 and age <= 42 and not p.never_kid
                and p.kid_asks < 4 and rng.random() < 0.30):
            cands.append({
                "id": "kid", "default": "yes", "title": "👶 要不要有小孩？",
                "desc": "家裡多一個孩子，是甜蜜，也是長長的二十年負擔。",
                "options": [
                    ("yes", "👶 生！", f"生產約 {8 * cpi:.0f} 萬，之後 22 年每年養育費約 {KID_COST * cpi:.0f} 萬，幸福感會提升。"),
                    ("wait", "⏳ 再等等", "再多存點錢再說。"),
                    ("never", "🙅 決定不生", "之後不再被問，養育負擔也比較輕。"),
                ]})
        if 24 <= age <= 52 and not busy and not p.job_hunt and rng.random() < 0.10:
            cands.append({
                "id": "job_switch", "default": "stay", "title": "🧲 獵頭公司來挖角",
                "desc": "有家公司開出比現在高約 25% 的薪水，但聽說新公司比較不穩定。",
                "options": [
                    ("jump", "🚀 跳槽", "薪水 +25%，但接下來兩年被裁員的機率會變高。"),
                    ("stay", "🏢 留在原公司", "穩定，薪水小幅調高 3%。"),
                ]})
        if (27 <= age <= 48 and not busy and p.skill >= 30 and p.startups_done == 0
                and liquid >= 60 * cpi and rng.random() < 0.07):
            cands.append({
                "id": "startup", "default": "no", "title": "💡 要不要創業？",
                "desc": "你有個點子，朋友也想一起拚。創業要辭掉工作，三年內只領微薄薪水，成敗看運氣也看能力。",
                "options": [
                    ("yes", "🚀 辭職創業",
                     f"投入約 {min(0.5 * liquid, 200 * cpi):.0f} 萬；三年後可能暴富、打平或賠光。"),
                    ("no", "🏢 繼續上班", "穩穩領薪水。"),
                ]})
        if 25 <= age <= 55 and not p.has_car and liquid >= 70 * cpi and rng.random() < 0.12:
            cands.append({
                "id": "car", "default": "no", "title": "🚗 要不要買車？",
                "desc": "朋友都開始買車了，通勤和出遊都方便不少。",
                "options": [
                    ("yes", "🚗 買車", f"車款約 {60 * cpi:.0f} 萬，之後每年養車約 {6 * cpi:.0f} 萬，生活更方便、更開心。"),
                    ("no", "🚌 繼續搭大眾運輸", "省錢。"),
                ]})
        if 23 <= age <= 35 and not p.abroad_done and not busy and rng.random() < 0.06:
            cands.append({
                "id": "abroad", "default": "no", "title": "✈️ 出國進修的機會",
                "desc": "你拿到國外名校的入學許可。",
                "options": [
                    ("yes", "✈️ 出國念書",
                     f"費用約 {80 * cpi:.0f} 萬（加進學貸），今年幾乎沒收入；能力大幅提升，回來後薪水更高。"),
                    ("no", "🏢 留在國內工作", "不冒險。"),
                ]})
        if (26 <= age <= 50 and not p.owns_house and not busy and p.city == "normal"
                and rng.random() < 0.06):
            cands.append({
                "id": "relocate", "default": "stay", "title": "🧳 要不要換個城市生活？",
                "desc": "有人建議你換個地方，生活會很不一樣。",
                "options": [
                    ("big", "🌆 北上大都市", "薪水 +15%，但房租和生活費貴 25%。"),
                    ("small", "🌿 回到小城市", "薪水 -10%，但生活費便宜 20%，心情比較輕鬆。"),
                    ("stay", "📍 留在原地", "什麼都不變。"),
                ]})
        rng.shuffle(cands)
        return forced + cands[:2]

    def _apply_choice(self, cid, key, logs):
        p, rng, cpi = self.player, self.rng, self.cpi
        age = p.age

        def note(text):
            logs.append(text)
            self.timeline.append((age, text))

        if cid == "job_hunt":
            base = max(p.prev_salary, p.salary)
            p.job_hunt = False
            if key == "retrain":
                self.event_cost += STUDY_COST * 2.5 * cpi
                self.income_factor = min(self.income_factor, 0.2)
                p.skill = self._clamp(p.skill + 12)
                if rng.random() < 0.75:
                    p.salary = base * 1.05
                    note("📚 你花錢進修轉職，成功了！新工作的薪水比以前更高。")
                else:
                    p.salary = base * 0.85
                    p.salary_recover = base
                    self.event_happy -= 4
                    note("📚 你花錢進修轉職，但求職不順，最後只拿到比以前低的薪水。")
            else:
                p.salary = base * 0.8
                p.salary_recover = base
                p.skill = self._clamp(p.skill - 2)
                self.event_happy -= 2
                note("🧑‍🏭 你先接了一份低薪工作穩住生活，薪水打了 8 折，之後會慢慢追回來。")
        elif cid == "marry":
            if key == "yes":
                self.event_cost += 25 * cpi
                p.married = True
                p.spouse_years = 0
                p.spouse_income = max(10.0, rng.gauss(30, 8)) * cpi
                self.event_happy += 10
                self.stats["ever_married"] = 1
                note(f"💍 你結婚了！喜宴花了 {25 * cpi:.0f} 萬，之後是雙薪家庭。")
            elif key == "never":
                p.never_marry = True
                self.event_happy += 2
                note("🧍 你決定不婚，把人生留給自己。")
            else:
                p.marry_asks += 1
                logs.append("⏳ 婚事先擱著，再等等看。")
        elif cid == "kid":
            if key == "yes":
                self.event_cost += 8 * cpi
                p.kid_years.append(22)
                self.event_happy += 8
                self.stats["kids_total"] += 1
                note(f"👶 家裡添了一個孩子！生產花了 {8 * cpi:.0f} 萬，之後每年要負擔養育費。")
            elif key == "never":
                p.never_kid = True
                self.event_happy += 1
                note("🙅 你們決定不生小孩。")
            else:
                p.kid_asks += 1
                logs.append("⏳ 生小孩的事先擱著，再等等看。")
        elif cid == "job_switch":
            if key == "jump":
                p.salary *= 1.25
                p.job_risk_years = 2
                p.skill = self._clamp(p.skill + 2)
                p.health -= 1
                self.event_happy += 1
                self.stats["jumps"] += 1
                note("🚀 你跳槽到新公司，薪水 +25%，但接下來兩年要小心公司不穩。")
            else:
                p.salary *= 1.03
                self.event_happy += 1
                logs.append("🏢 你婉拒了挖角，留在原公司，薪水小幅調高 3%。")
        elif cid == "startup":
            if key == "yes":
                invest = self._take_liquid(min(0.5 * self._liquid(), 200 * cpi))
                p.startup = {"years_left": 3, "invest": invest}
                p.startups_done += 1
                self.income_factor = min(self.income_factor, 0.3)
                note(f"🚀 你辭職創業了！投入 {invest:.0f} 萬，接下來三年只領微薄的薪水。")
            else:
                logs.append("🏢 你決定繼續上班，沒有創業。")
        elif cid == "car":
            if key == "yes":
                self.event_cost += 60 * cpi
                p.has_car = True
                p.car_years = 10
                self.event_happy += 4
                note(f"🚗 你買了車，花了 {60 * cpi:.0f} 萬，之後每年要養車。")
            else:
                logs.append("🚌 你決定繼續搭大眾運輸。")
        elif cid == "abroad":
            if key == "yes":
                p.student_loan += 80 * cpi
                p.abroad_done = True
                self.income_factor = min(self.income_factor, 0.3)
                p.skill = self._clamp(p.skill + 18)
                p.salary *= 1.18
                self.event_happy += 6
                self.stats["abroad"] += 1
                note(f"✈️ 你出國進修了！花費 {80 * cpi:.0f} 萬（加進學貸），回來之後薪水更高。")
            else:
                logs.append("🏢 你婉拒了出國進修的機會。")
        elif cid == "relocate":
            if key == "big":
                p.city = "big"
                p.salary *= 1.15
                self.event_happy -= 1
                note("🌆 你搬到大都市打拚，薪水 +15%，房租和生活費也貴了 25%。")
            elif key == "small":
                p.city = "small"
                p.salary *= 0.9
                self.event_happy += 3
                note("🌿 你回到小城市生活，薪水少了一點，但生活費便宜、心情輕鬆。")
            else:
                logs.append("📍 你決定留在原本的城市。")

    # ---------------- 人生目標 ----------------
    def _make_goals(self):
        pool = [
            ("buy_house", "🏠 35 歲前買下自己的房子", 35, "by"),
            ("nw500", "💰 40 歲前淨資產達 500 萬", 40, "by"),
            ("skill70", "🧠 45 歲前職涯能力達 70", 45, "by"),
            ("health70", "❤️ 50 歲時健康仍有 70 以上", 50, "at"),
            ("insured30", "🛡️ 30 歲時同時有醫療險和壽險", 30, "at"),
            ("loan_free", "🎓 30 歲前還清學貸", 30, "by"),
            ("salary100", "💼 45 歲前年薪達 100 萬", 45, "by"),
            ("happy55", "😊 55 歲時幸福度 70 以上", 55, "at"),
            ("nw1000", "💎 50 歲前淨資產達 1000 萬", 50, "by"),
            ("stock100", "📈 35 歲前持有股票達 100 萬", 35, "by"),
        ]
        if self.background.student_loan <= 5:
            pool = [x for x in pool if x[0] != "loan_free"]
        chosen = self.rng.sample(pool, 3)
        return [{"id": i, "text": t, "deadline": dl, "mode": m, "status": "pending"}
                for i, t, dl, m in chosen]

    def _goal_ok(self, gid):
        p = self.player
        nw = self.net_worth()
        return {
            "buy_house": p.owns_house or self.stats["ever_bought"] > 0,
            "nw500": nw >= 500,
            "skill70": p.skill >= 70,
            "health70": p.health >= 70,
            "insured30": p.medical_ins and p.life_ins,
            "loan_free": p.student_loan <= 0.5,
            "salary100": p.salary >= 100,
            "happy55": p.happiness >= 70,
            "nw1000": nw >= 1000,
            "stock100": p.stock >= 100,
        }[gid]

    def _check_goals(self, logs):
        p = self.player
        for gl in self.goals:
            if gl["status"] != "pending":
                continue
            ok = self._goal_ok(gl["id"])
            if gl["mode"] == "by":
                if ok:
                    gl["status"] = "done"
                elif p.age > gl["deadline"]:
                    gl["status"] = "failed"
            else:
                if p.age == gl["deadline"]:
                    gl["status"] = "done" if ok else "failed"
                elif p.age > gl["deadline"]:
                    gl["status"] = "failed"
            if gl["status"] == "done":
                p.happiness = self._clamp(p.happiness + 6)
                logs.append(f"🎯 目標達成：{gl['text']}（幸福度 +6）")
                self.timeline.append((p.age, f"🎯 達成目標：{gl['text']}"))
            elif gl["status"] == "failed":
                p.happiness = self._clamp(p.happiness - 3)
                logs.append(f"😞 目標落空：{gl['text']}（幸福度 -3）")

    # ---------------- 階段劇情 ----------------
    def _stage_story(self):
        p = self.player
        age = p.age
        nw = self.net_worth()
        b = self.background
        home = "有了自己的房子" if p.owns_house else "還在租房子"
        fam = "已經成家" if p.married else "還是單身"
        kids = f"，家裡有 {len(p.kid_years)} 個孩子" if p.kid_years else ""
        health = "身體狀況很好" if p.health >= 80 else ("身體開始有些小毛病" if p.health >= 50 else "身體已經亮起紅燈")
        stories = {
            22: ("🎓 22 歲：畢業快樂", f"{b.story}口袋裡有 {p.cash:.0f} 萬存款，學貸 {p.student_loan:.0f} 萬，"
                 f"第一份工作的年薪是 {p.salary:.0f} 萬。人生這場長跑，現在開始計時。"),
            26: ("💼 26 歲：社群上的人生", f"同學開始談結婚、買房、換工作，社群上也有人炫耀投資報酬率。"
                 f"你的淨資產是 {nw:.0f} 萬。別人的人生不是你的人生，慢慢來。"),
            30: ("🎂 30 歲：三十而立", f"你{fam}{kids}，{home}，淨資產 {nw:.0f} 萬。"
                 "這個年紀，每個決定都開始有分量了。"),
            35: ("🌤️ 35 歲：職涯的中場", f"同事有人升了主管，也有人被裁員。你的年薪是 {p.salary:.0f} 萬，{health}。"
                 "要穩穩走，還是再拚一把？"),
            40: ("🌓 40 歲：中年的門口", f"你{fam}{kids}，{home}，{health}。"
                 f"淨資產 {nw:.0f} 萬。身體不再像二十幾歲那樣禁得起折騰了。"),
            45: ("🍂 45 歲：退休倒數十五年", f"淨資產 {nw:.0f} 萬。是時候想想，退休那天你希望過什麼樣的日子。"),
            50: ("🧭 50 歲：下半場開始", f"{health}。恢復的速度比以前慢，醫療和保險的重要性越來越明顯。"
                 f"你目前的淨資產是 {nw:.0f} 萬。"),
            55: ("🌇 55 歲：最後五年", f"退休已經近在眼前，淨資產 {nw:.0f} 萬。"
                 "現在的每個決定，都在決定你的退休生活。"),
            59: ("🎗️ 59 歲：最後一年", f"明年你就 60 歲了。淨資產 {nw:.0f} 萬，{health}。"
                 "這一年的決定，會寫進你的結局。"),
        }
        return stories.get(age)

    # ---------------- 成就徽章 ----------------
    def _achievements(self, key):
        p = self.player
        s = self.stats
        nw = self.net_worth()
        avg_stock = s["stock_pct_sum"] / max(1, s["rounds"])
        good = key in ("freedom", "normal")
        out = []

        def add(emoji, name, desc, cond):
            if cond:
                out.append({"emoji": emoji, "name": name, "desc": desc})

        add("🧘", "穩健投資人", "股票比例穩健、沒被詐騙，順利退休", good and 0.1 <= avg_stock <= 0.65 and not p.scammed)
        add("🎭", "踩過詐騙的人", "被騙過一次，學到寶貴的一課", p.scammed)
        add("🕵️", "詐騙剋星", "至少拒絕了 2 次投資邀約，一毛錢都沒被騙", s["offers_declined"] >= 2 and not p.scammed)
        add("🏠", "有殼蝸牛", "35 歲前買下房子", 0 < s["house_age"] <= 35)
        add("🚀", "創業成功", "創業賺到了第一桶金", s["startup_success"] > 0)
        add("🔥", "勇敢跌倒", "創業失敗了，但你試過了", s["startup_fail"] > 0)
        add("🧍", "單身貴族", "一生沒有結婚", s["ever_married"] == 0 and p.age >= END_AGE)
        add("👨‍👩‍👧", "兒孫滿堂", "養大了 2 個孩子", s["kids_total"] >= 2)
        add("🏥", "保險達人", "醫療險至少保了 20 年", s["med_years"] >= 20)
        add("🧠", "終身學習", "職涯能力達到 80", p.skill >= 80)
        add("🍀", "逆轉勝", "從清寒家庭出發，仍然安穩退休", self.background.family == "清寒" and good)
        add("🌪️", "活過風暴", "撐過 5 年以上的衰退期，依然安穩退休", s["recession_years"] >= 5 and good)
        add("😊", "幸福滿分", "結束時幸福度在 80 以上", p.happiness >= 80)
        add("💎", "千萬富翁", "淨資產超過 1000 萬", nw >= 1000)
        add("👑", "億萬富翁", "淨資產超過 1 億", nw >= 10000)
        add("🔄", "東山再起", "被資遣過，仍然撐到安穩退休", s["layoffs"] >= 1 and good)
        add("✈️", "見過世面", "出國進修過", s["abroad"] > 0)
        add("🏃", "跳槽高手", "跳槽 2 次以上", s["jumps"] >= 2)
        add("🎯", "目標達人", "完成了全部的人生目標", all(g["status"] == "done" for g in self.goals))
        add("🔥", "燃燒生命", "把健康燃燒殆盡", key == "early_death")
        return out

    # ------------------------------------------------------------------
    # 每年開始：產生新聞、指標、邀約（玩家做決策前看到的資訊）
    # ------------------------------------------------------------------
    def begin_year(self):
        if self.finished:
            raise RuntimeError("遊戲已經結束了")
        if self.year_open:
            return self.info
        # 景氣階段轉換（第一年固定從平穩開始）
        if self.round > 0:
            probs = PHASE_TRANSITIONS[self.phase]
            self.phase = self.rng.choices(list(probs), weights=list(probs.values()))[0]

        ph = PHASES[self.phase]
        # 新聞：有 NEWS_ACCURACY 的機率說對，否則是誤導
        news = []
        for _ in range(2):
            if self.rng.random() < NEWS_ACCURACY:
                key = self.phase
            else:
                key = self.rng.choice([k for k in PHASES if k != self.phase])
            headline = self.rng.choice(PHASES[key]["news"])
            if headline not in news:
                news.append(headline)
        # 經濟指標：帶雜訊
        indicators = {
            "gdp": round(ph["gdp"] + self.rng.gauss(0, 1.0), 1),
            "cpi": round(ph["inflation"] * 100 + self.rng.gauss(0, 0.7), 1),
            "unemployment": round(ph["unemp"] + self.rng.gauss(0, 0.3), 1),
        }
        # 投資詐騙邀約
        p = self.player
        self.offer = None
        if p.age >= 24 and self.rng.random() < OFFER_PROB[self.phase]:
            self.offer = self.rng.choice(OFFER_TEXTS)

        self.pending = self._make_choices()
        self.info = {
            "age": p.age,
            "round": self.round + 1,
            "news": news,
            "indicators": indicators,
            "offer": self.offer,
            "house_price": self.house_price(),
            "house_need_cash": self.house_need_cash(),
            "can_buy_house": self.can_afford_house(),
            "house_payment_est": self.estimated_mortgage_payment(),
            "rent": self.rent_now(),
            "living_cost": self.living_cost_now(),
            "medical_premium": self.medical_premium(),
            "life_premium": self.life_premium(),
            "study_cost": STUDY_COST * self.cpi,
            "choices": self.pending,
            "story": self._stage_story(),
            "goals": [dict(g) for g in self.goals],
        }
        self.year_open = True
        return self.info

    # ------------------------------------------------------------------
    # 事件
    # ------------------------------------------------------------------
    def _pay_medical(self, base_cost):
        """醫療費：有醫療險自付 20%。回傳 (總費用, 自付)"""
        total = base_cost * self.cpi
        paid = total * (0.2 if self.player.medical_ins else 1.0)
        self.event_cost += paid
        return total, paid

    def _medical_text(self, total, paid):
        if self.player.medical_ins:
            return f"醫療費 {total:.1f} 萬，醫療險幫你扛了大部分，自付 {paid:.1f} 萬"
        return f"醫療費 {total:.1f} 萬，沒有醫療險，全部自己出"

    def _event_pool(self):
        """回傳 [(事件名稱, 權重, 處理函式)]，權重會依景氣、年齡、狀態調整"""
        p, age, phase, cpi = self.player, self.player.age, self.phase, self.cpi
        pool = []

        def add(name, weight, fn):
            if weight > 0:
                pool.append((name, weight, fn))

        # ---- 健康類 ----
        def minor_illness():
            p.health -= 4
            t, paid = self._pay_medical(2)
            return "小病看醫生。" + self._medical_text(t, paid)

        def surgery():
            p.health -= 12
            t, paid = self._pay_medical(35)
            return "住院開刀。" + self._medical_text(t, paid)

        def serious_illness():
            p.health -= 25
            self.income_factor = min(self.income_factor, 0.5)
            t, paid = self._pay_medical(120)
            return "確診重大疾病，需要長期治療，工作也受影響。" + self._medical_text(t, paid)

        def accident():
            p.health -= 15
            self.income_factor = min(self.income_factor, 0.6)
            t, paid = self._pay_medical(50)
            text = "發生意外受傷，休養了好一陣子。" + self._medical_text(t, paid)
            if p.life_ins:
                payout = 80 * cpi
                self.event_income += payout
                text += f"；壽險意外理賠 {payout:.1f} 萬入帳"
            else:
                text += "；沒有壽險，沒有理賠"
            return text

        add("小病", 14, minor_illness)
        add("住院手術", 3 + 0.12 * max(0, age - 30), surgery)
        add("重大疾病", (0.5 + 0.12 * max(0, age - 35)) if age >= 30 else 0, serious_illness)  # 30 歲前很少發生
        add("意外受傷", 1.5, accident)

        # ---- 工作類 ----
        def promotion():
            p.salary *= 1.08
            self.event_happy += 5
            return "表現亮眼獲得升遷，薪水調高 8%！"

        def layoff():
            self.income_factor = min(self.income_factor, 0.5)
            self.event_happy -= 8
            p.job_hunt = True
            p.prev_salary = p.salary
            self.stats["layoffs"] += 1
            self.timeline.append((age, "📉 被公司資遣"))
            return "公司裁員，你被資遣了。今年只靠失業給付和打零工度日，明年要決定怎麼找下一份工作。"

        layoff_base = {"boom": 1, "normal": 3, "recession": 12, "inflation": 6}[phase]
        add("升遷加薪", 0 if p.startup else 3 + p.skill / 15 + (3 if phase == "boom" else 0), promotion)
        risk = 2.5 if p.job_risk_years > 0 else 1.0
        add("被裁員", 0 if (p.startup or p.job_hunt) else layoff_base * risk * max(0.3, 1.5 - p.skill / 100), layoff)

        # ---- 婚姻風險 ----
        def divorce():
            lost = self._take_liquid(0.3 * self._liquid())
            p.married = False
            p.spouse_income = 0.0
            p.spouse_years = 0
            p.marry_asks = 0
            self.event_happy -= 10
            self.stats["divorces"] += 1
            self.timeline.append((age, "💔 婚姻走到盡頭"))
            return f"婚姻走到盡頭，財產分割後少了 {lost:.0f} 萬，心情跌到谷底。"

        add("離婚", 0.7 if (p.married and p.spouse_years >= 2) else 0, divorce)

        # ---- 一般生活事件 ----
        def family_need():
            self.event_cost += 15 * cpi
            self.event_happy -= 3
            return f"家人急需用錢，你資助了 {15 * cpi:.1f} 萬。"

        def windfall():
            self.event_income += 10 * cpi
            self.event_happy += 3
            return f"意外收到一筆獎金／紅包，共 {10 * cpi:.1f} 萬。"

        def repair():
            c = max(8 * cpi, 0.015 * p.house_value)
            self.event_cost += c
            return f"房子需要修繕（漏水、換設備），花了 {c:.1f} 萬。"

        def rent_hike():
            self.event_cost += 3 * cpi
            self.event_happy -= 2
            return f"房東通知漲租，多花 {3 * cpi:.1f} 萬。"

        def reunion():
            self.event_cost += 1 * cpi
            self.event_happy += 3
            return "老朋友聚會，聊得很開心。"

        def elder_care():
            self.event_cost += 25 * cpi
            self.event_happy -= 6
            return f"長輩需要照護，開銷 {25 * cpi:.1f} 萬，心情也很沉重。"

        add("家人急用錢", 6 if self.background.family == "清寒" else 3, family_need)
        add("意外之財", 3, windfall)
        add("房屋修繕", 6 if p.owns_house else 0, repair)
        add("房東漲租", 5 if not p.owns_house else 0, rent_hike)
        add("朋友聚會", 4, reunion)
        add("長輩照護", 4 if age >= 45 else 0, elder_care)

        # ---- 景氣專屬事件 ----
        def boom_bonus():
            self.event_income += 6 * cpi
            self.event_happy += 2
            return f"公司業績好，發了豐厚年終，多拿 {6 * cpi:.1f} 萬。"

        def inflation_shock():
            self.event_cost += 6 * cpi
            self.event_happy -= 2
            return f"物價飆漲，日常開銷多了 {6 * cpi:.1f} 萬。"

        def panic():
            self.event_happy -= 3
            p.health -= 2
            return "新聞天天唱衰，壓力大到睡不好。"

        add("年終豐厚", 6 if phase == "boom" else 0, boom_bonus)
        add("物價飆漲", 8 if phase == "inflation" else 0, inflation_shock)
        add("市場恐慌", 6 if phase == "recession" else 0, panic)
        return pool

    def _draw_events(self):
        pool = self._event_pool()
        chosen = []
        for _ in range(2):
            items = pool + [("(平靜)", NOTHING_WEIGHT, None)]
            total = sum(w for _, w, _ in items)
            r = self.rng.uniform(0, total)
            acc = 0
            pick = items[-1]
            for item in items:
                acc += item[1]
                if r <= acc:
                    pick = item
                    break
            if pick[2] is None:
                continue
            chosen.append(pick)
            pool = [x for x in pool if x[0] != pick[0]]
        return chosen

    # ------------------------------------------------------------------
    # 每年結算：套用決策 → 事件 → 市場 → 收支 → 狀態更新 → 檢查結局
    # ------------------------------------------------------------------
    def end_year(self, d):
        if not self.year_open:
            raise RuntimeError("請先呼叫 begin_year()")
        p = self.player
        ph = PHASES[self.phase]
        rng = self.rng
        logs = []
        events_out = []
        age_before = p.age

        # 決策防呆
        d.stock_pct = self._clamp(d.stock_pct, 0.0, 1.0)
        d.leisure = int(self._clamp(d.leisure, 0, 2))

        self.event_cost = 0.0
        self.event_income = 0.0
        self.event_happy = 0.0
        self.income_factor = 1.0
        expenses = {}

        # --- 0. 人生岔路的選擇 ---
        for ch in self.pending:
            key = d.choices.get(ch["id"], ch["default"])
            if key not in [o[0] for o in ch["options"]]:
                key = ch["default"]
            self._apply_choice(ch["id"], key, logs)
        self.pending = []

        # --- 1. 保險 ---
        p.medical_ins = bool(d.medical_ins)
        p.life_ins = bool(d.life_ins)
        premiums = 0.0
        if p.medical_ins:
            premiums += self.medical_premium()
        if p.life_ins:
            premiums += self.life_premium()
        expenses["保險費"] = premiums

        # --- 2. 房子 ---
        sold_this_year = False
        if d.sell_house and p.owns_house:
            proceeds = p.house_value * (1 - SELL_FEE_RATE) - p.mortgage
            p.cash += proceeds
            logs.append(f"🏠 賣掉房子，扣掉房貸與手續費後拿回 {proceeds:.1f} 萬。")
            p.owns_house = False
            p.house_value = p.mortgage = p.mortgage_payment = 0.0
            p.mortgage_years_left = 0
            sold_this_year = True
        if d.buy_house and not p.owns_house and not sold_this_year:
            if self.can_afford_house():
                price = self.house_price()
                need = self.house_need_cash()
                use_cash = min(max(p.cash, 0.0), need)
                p.cash -= use_cash
                p.stock -= (need - use_cash)
                p.owns_house = True
                p.house_value = price
                p.mortgage = price * (1 - DOWN_PAYMENT_RATE)
                p.mortgage_rate = max(0.02, ph["loan_rate"])
                n = MORTGAGE_YEARS
                r = p.mortgage_rate
                p.mortgage_payment = p.mortgage * r / (1 - (1 + r) ** (-n))
                p.mortgage_years_left = n
                self.stats["ever_bought"] = 1
                if not self.stats["house_age"]:
                    self.stats["house_age"] = p.age
                    self.timeline.append((p.age, "🏠 買下人生的第一間房子"))
                logs.append(f"🏠 買下房子！總價 {price:.0f} 萬，房貸 {p.mortgage:.0f} 萬，"
                            f"利率 {r * 100:.1f}%，每年要還 {p.mortgage_payment:.1f} 萬。")
            else:
                logs.append("🏠 你想買房，但頭期款加雜費不夠，這次沒買成。")

        # --- 3. 進修 / 休閒 ---
        if d.study:
            gain = 6 * (1 - p.skill / 150)
            p.skill = self._clamp(p.skill + gain)
            p.health -= 1
            self.event_happy -= 3
            expenses["進修"] = STUDY_COST * self.cpi
            logs.append(f"📚 進修一年，職涯能力 +{gain:.1f}。")
        leisure_cost = [0.0, 3.0, 12.0][d.leisure] * self.cpi
        expenses["休閒娛樂"] = leisure_cost
        self.event_happy += [-3, 0, 4][d.leisure]
        if d.leisure == 0:
            p.health -= 3          # 完全不休息，過勞

        # --- 4. 投資邀約 ---
        if self.offer and d.accept_offer:
            liquid_pos = max(p.cash, 0.0) + p.stock
            invest = 0.5 * liquid_pos
            if invest > 1:
                from_cash = invest * max(p.cash, 0.0) / liquid_pos
                p.cash -= from_cash
                p.stock -= (invest - from_cash)
                if rng.random() < SCAM_SUCCESS:
                    p.scammed = True
                    p.scam_loss += invest
                    self.event_happy -= 12
                    logs.append(f"🎭 你投入 {invest:.1f} 萬……對方人間蒸發，這是一場詐騙！")
                else:
                    p.cash += invest * 1.10
                    logs.append(f"💰 你投入 {invest:.1f} 萬，這次竟然是真的，小賺 10%。運氣好而已。")
        elif self.offer:
            logs.append("🛡️ 你拒絕了那個「穩賺不賠」的投資邀約。")
            self.stats["offers_declined"] += 1

        # --- 5. 調整股票比例（年初配置） ---
        liquid = p.cash + p.stock
        if liquid > 0:
            p.stock = liquid * d.stock_pct
            p.cash = liquid - p.stock

        # --- 6. 事件 ---
        for name, _, fn in self._draw_events():
            text = fn()
            events_out.append((name, text))

        # --- 7. 市場結算 ---
        stock_ret = max(-0.6, rng.gauss(ph["stock_mean"], ph["stock_vol"]))
        p.stock *= (1 + stock_ret)
        if p.cash > 0:
            p.cash *= (1 + ph["deposit"])
        else:
            p.cash *= (1 + CREDIT_RATE)
        house_g = rng.gauss(ph["house_g"], 0.04)
        self.house_index *= (1 + house_g)
        if p.owns_house:
            p.house_value *= (1 + house_g)

        # --- 8. 收入與支出 ---
        if p.startup:
            self.income_factor = min(self.income_factor, 0.3)
        gross = p.salary * self.income_factor + (p.spouse_income if p.married else 0.0)
        net_income = gross * (1 - TAX_RATE) + self.event_income
        expenses["基本生活費"] = self.living_cost_now() + (8 * self.cpi if p.married else 0.0)
        if p.has_car:
            expenses["養車"] = 6 * self.cpi
        if p.owns_house:
            interest = p.mortgage * p.mortgage_rate
            principal = max(0.0, min(p.mortgage, p.mortgage_payment - interest))
            p.mortgage -= principal
            p.mortgage_years_left -= 1
            if p.mortgage < 0.01 or p.mortgage_years_left <= 0:
                p.mortgage = 0.0
                p.mortgage_payment = 0.0
            expenses["房貸還款"] = interest + principal
            expenses["房屋稅與維護"] = 0.01 * p.house_value
        else:
            expenses["房租"] = self.rent_now()
        expenses["子女養育"] = len(p.kid_years) * KID_COST * self.cpi
        p.student_loan *= (1 + STUDENT_LOAN_RATE)
        pay = min(p.student_loan, STUDENT_LOAN_PAYMENT)
        p.student_loan -= pay
        expenses["學貸還款"] = pay
        expenses["醫療與事件支出"] = self.event_cost
        total_expenses = sum(expenses.values())
        p.cash += net_income - total_expenses

        # --- 9. 現金不夠：先賣股票，再賣房，最後變成負債 ---
        if p.cash < 0 and p.stock > 0:
            sell = min(p.stock, -p.cash)
            p.stock -= sell
            p.cash += sell
            logs.append(f"⚠️ 現金不足，被迫賣出 {sell:.1f} 萬的股票。")
        if p.cash < -0.5 * p.salary and p.owns_house:
            proceeds = p.house_value * 0.92 - p.mortgage
            p.cash += proceeds
            logs.append("⚠️ 資金斷裂，只好低價急售房子還債。")
            p.owns_house = False
            p.house_value = p.mortgage = p.mortgage_payment = 0.0
            p.mortgage_years_left = 0
        if p.cash < 0:
            logs.append(f"⚠️ 你向銀行借了 {-p.cash:.1f} 萬，利率高達 {CREDIT_RATE * 100:.0f}%。")

        # --- 10. 狀態更新：健康、幸福、能力、薪水 ---
        # 健康：會慢慢自己恢復（年輕恢復得快），但年紀大了會自然衰退
        if p.age < 40:
            rec, decay = 0.15, 0
        elif p.age < 50:
            rec, decay = 0.15, 1
        else:
            rec, decay = 0.10, 2
        if p.health > 0:
            p.health += rec * (100 - p.health) - decay
        if p.happiness < 20:
            p.health -= 3          # 長期不快樂也傷身
        p.health = min(100.0, p.health)

        h = self.event_happy + 1.5 * len(p.kid_years) + (1 if p.has_car else 0)
        if p.married:
            h += 1
        if p.owns_house:
            h += 1
        if p.cash < 0:
            h -= 4
        elif p.cash + p.stock > total_expenses:
            h += 1
        p.happiness = self._clamp(p.happiness + h + (65 - p.happiness) * 0.05)

        p.skill = self._clamp(p.skill + 1 * (1 - p.skill / 100))
        growth = 0.8 * ph["inflation"] + 0.005 + ph["wage_adj"] + p.skill / 100 * 0.015
        p.salary *= (1 + growth)
        if p.married:
            p.spouse_income *= (1 + 0.02 + ph["wage_adj"])
        p.kid_years = [y - 1 for y in p.kid_years if y - 1 > 0]
        self.cpi *= (1 + ph["inflation"])

        # --- 人生狀態的年度更新 ---
        if p.married:
            p.spouse_years += 1
        if p.has_car:
            p.car_years -= 1
            if p.car_years <= 0:
                p.has_car = False
        if p.job_risk_years > 0:
            p.job_risk_years -= 1
        if p.salary_recover > 0:           # 被資遣後，薪水慢慢追回
            p.salary_recover *= (1 + growth)
            p.salary = min(p.salary_recover, p.salary * 1.10)
            if p.salary >= p.salary_recover - 0.01:
                p.salary_recover = 0.0
        if p.startup:
            p.startup["years_left"] -= 1
            if p.startup["years_left"] <= 0:
                inv = p.startup["invest"]
                roll = rng.random()
                p.skill = self._clamp(p.skill + 8)
                if roll < 0.15 + p.skill / 400:
                    payout = inv * rng.uniform(3, 7)
                    p.cash += payout
                    p.salary *= 1.4
                    p.happiness = self._clamp(p.happiness + 12)
                    self.stats["startup_success"] += 1
                    msg = f"🎉 創業成功！公司站穩了腳步，你拿回 {payout:.0f} 萬，成了小老闆。"
                elif roll < 0.15 + p.skill / 400 + 0.25:
                    p.cash += inv
                    p.salary *= 0.95
                    msg = f"😮‍💨 創業打平收場，你拿回投入的 {inv:.0f} 萬，帶著經驗回到職場。"
                else:
                    p.salary *= 0.9
                    p.happiness = self._clamp(p.happiness - 10)
                    self.stats["startup_fail"] += 1
                    msg = f"💥 創業失敗，投入的 {inv:.0f} 萬全賠光了，只好重回職場。"
                logs.append(msg)
                self.timeline.append((age_before, msg))
                p.startup = None
        self.stats["rounds"] += 1
        self.stats["stock_pct_sum"] += d.stock_pct
        if p.medical_ins:
            self.stats["med_years"] += 1
        if self.phase == "recession":
            self.stats["recession_years"] += 1

        # --- 11. 年齡 + 紀錄 + 結局 ---
        year_phase = self.phase
        p.age += 1
        self.round += 1
        self.year_open = False
        self._check_goals(logs)
        self._record_history()
        self._check_end()

        result = {
            "age": age_before,
            "phase": year_phase,
            "phase_name": PHASES[year_phase]["name"],
            "stock_return": stock_ret,
            "house_growth": house_g,
            "income": net_income,
            "expenses": expenses,
            "total_expenses": total_expenses,
            "events": events_out,
            "logs": logs,
            "net_worth": self.net_worth(),
            "finished": self.finished,
            "ending": self.ending,
        }
        return result

    # ------------------------------------------------------------------
    # 結局判定
    # ------------------------------------------------------------------
    def retire_expense(self):
        p = self.player
        base = (LIVING_COST * self.city_mult() + RETIRE_EXTRA) * self.cpi   # 生活費 + 休閒 + 醫療
        housing = 0.01 * p.house_value if p.owns_house else self.rent_now()
        return base + housing

    def _mood_text(self):
        h = self.player.happiness
        if h >= 70:
            return "回頭看這一生，你過得很滿足。"
        if h >= 40:
            return "人生還算平順，只是偶爾覺得少了點什麼。"
        return "雖然走到了終點，但這一路過得很辛苦。"

    def _check_end(self):
        p = self.player
        nw = self.net_worth()
        if p.health <= 0:
            self._set_ending("early_death")
        elif p.cash < -2.0 * p.salary:
            self._set_ending("scam" if p.scammed else "broke", early=True)
        elif p.age >= END_AGE:
            exp = self.retire_expense()
            liquid = max(p.cash, 0) + p.stock
            if SAFE_WITHDRAW * liquid >= exp:
                key = "freedom"
            elif nw >= NORMAL_RETIRE_MULT * exp:
                key = "normal"
            else:
                key = "broke"
            if p.scammed and key in ("normal", "broke") and p.scam_loss > 0.2 * max(nw, 1):
                key = "scam"
            self._set_ending(key)

    def _set_ending(self, key, early=False):
        p = self.player
        nw = self.net_worth()
        titles = {
            "freedom": ("🏖️", "財富自由"),
            "normal": ("🏡", "普通退休"),
            "broke": ("💸", "破產／背債退休"),
            "early_death": ("💀", "工作狂早逝"),
            "scam": ("🎭", "被詐騙，晚景淒涼"),
        }
        emoji, title = titles[key]
        if key == "freedom":
            desc = ("你的資產每年產生的收入，已經超過一年的生活開銷，不用再為錢工作了。"
                    + self._mood_text())
        elif key == "normal":
            desc = "資產夠用，退休後的日子平穩安定，不算富裕，但也不用擔心下個月。" + self._mood_text()
        elif key == "broke":
            desc = (f"{p.age} 歲時資金見底，退休金不夠用，還揹著債務。"
                    "也許該早點學會分散風險、買好保險。" if early or nw < 0 else
                    "存款和資產撐不起退休後的開銷，晚年得靠打零工或子女幫忙。" + self._mood_text())
        elif key == "early_death":
            desc = (f"你在 {p.age} 歲時健康歸零。帳戶裡有 {nw:.0f} 萬，但人已經不在了。"
                    "錢是拿來過日子的，不是拿來被留下的。")
        else:
            desc = (f"那次「穩賺不賠」的投資讓你一次賠掉 {p.scam_loss:.0f} 萬，"
                    "後來的日子一直沒有補回來。天下沒有白吃的午餐。")
        self.ending = {
            "id": key, "emoji": emoji, "title": title, "desc": desc,
            "age": p.age, "net_worth": nw, "health": p.health,
            "happiness": p.happiness, "skill": p.skill,
            "achievements": self._achievements(key),
            "goals": [dict(g) for g in self.goals],
            "timeline": list(self.timeline),
        }
        self.finished = True

    def get_state(self):
        p = self.player
        return {
            "age": p.age, "cash": p.cash, "stock": p.stock,
            "house_value": p.house_value if p.owns_house else 0.0,
            "mortgage": p.mortgage, "student_loan": p.student_loan,
            "salary": p.salary, "health": p.health, "happiness": p.happiness,
            "skill": p.skill, "medical_ins": p.medical_ins, "life_ins": p.life_ins,
            "married": p.married, "kids": len(p.kid_years),
            "net_worth": self.net_worth(),
        }


# ======================================================================
# 四、示範策略 + 蒙地卡羅模擬（報告時的重點亮點）
# ======================================================================
def smart_choices(g, kid_buffer=60):
    """電腦策略的共同判斷：錢夠才生小孩，其餘用預設"""
    p = g.player
    ok = (p.cash + p.stock) >= kid_buffer * g.cpi and p.salary >= 40
    return {"kid": "yes" if ok else "wait"}


def strategy_conservative(g, info):
    p = g.player
    return Decisions(
        stock_pct=0.15, medical_ins=p.age >= 25, life_ins=False, leisure=1,
        study=(p.age % 6 == 0 and p.skill < 60),
        buy_house=(not p.owns_house and p.age >= 32 and g.can_afford_house(1.5)
                   and g.house_payment_ok(0.35)),
        choices=smart_choices(g, 80),
    )


def strategy_balanced(g, info):
    p = g.player
    return Decisions(
        stock_pct=max(0.2, 0.7 - (p.age - START_AGE) * 0.012),
        medical_ins=p.age >= 25, life_ins=p.age >= 27, leisure=1,
        study=(p.age in (24, 28, 32, 36) and p.skill < 70),
        buy_house=(not p.owns_house and p.age >= 30 and g.can_afford_house(1.3)
                   and g.house_payment_ok(0.40)),
        choices=smart_choices(g, 60),
    )


def strategy_aggressive(g, info):
    p = g.player
    return Decisions(
        stock_pct=0.9, medical_ins=False, life_ins=False, leisure=2,
        buy_house=(not p.owns_house and p.age >= 26 and g.can_afford_house(1.0)
                   and g.house_payment_ok(0.55)),
        accept_offer=True,
        choices={"startup": "yes", "job_switch": "jump", "car": "yes", "relocate": "big"},
    )


def strategy_workaholic(g, info):
    p = g.player
    return Decisions(
        stock_pct=0.6, medical_ins=False, life_ins=False, leisure=0,
        study=(p.skill < 90),
        choices={"job_switch": "jump"},
    )


def strategy_single(g, info):
    """單身自由型：不婚不生、愛出國進修，其餘跟均衡型一樣"""
    d = strategy_balanced(g, info)
    d.choices = {"marry": "never", "kid": "never", "abroad": "yes", "car": "yes"}
    return d


def strategy_random(g, info):
    r = g.rng
    return Decisions(
        stock_pct=r.random(), medical_ins=r.random() < 0.5, life_ins=r.random() < 0.5,
        buy_house=r.random() < 0.2, sell_house=r.random() < 0.03,
        study=r.random() < 0.2, leisure=r.choice([0, 1, 2]),
        accept_offer=r.random() < 0.5,
    )


STRATEGIES = {
    "保守型": strategy_conservative,
    "均衡型": strategy_balanced,
    "積極型": strategy_aggressive,
    "工作狂": strategy_workaholic,
    "單身自由型": strategy_single,
    "亂選型": strategy_random,
}


def play_full_game(strategy, seed=None):
    """讓電腦用某個策略自動玩完一局，回傳遊戲物件"""
    g = LifeGame(seed)
    while not g.finished:
        info = g.begin_year()
        g.end_year(strategy(g, info))
    return g


def simulate(strategy, n=500, seed=0):
    """蒙地卡羅：同一個策略跑 n 次，回傳各結局次數與每局淨資產"""
    counts = Counter()
    net_worths = []
    for i in range(n):
        g = play_full_game(strategy, seed=seed + i)
        counts[g.ending["id"]] += 1
        net_worths.append(g.ending["net_worth"])
    return counts, net_worths


if __name__ == "__main__":
    # --- 示範一：用「均衡型」玩一局，印出每年的重點 ---
    g = LifeGame(seed=7)
    b = g.background
    print(f"【開局背景】{b.story}")
    print(f"起始存款 {b.start_cash} 萬｜學貸 {b.student_loan} 萬｜起薪 {b.start_salary} 萬/年\n")
    while not g.finished:
        info = g.begin_year()
        res = g.end_year(strategy_balanced(g, info))
        evs = "、".join(n for n, _ in res["events"]) or "平靜"
        print(f"{res['age']}歲 {PHASES[res['phase']]['emoji']}{res['phase_name']} "
              f"股票 {res['stock_return'] * 100:+.0f}%｜事件：{evs}｜淨資產 {res['net_worth']:.0f} 萬")
    e = g.ending
    print(f"\n{e['emoji']} 結局：{e['title']}（{e['age']} 歲，淨資產 {e['net_worth']:.0f} 萬）")
    print(e["desc"])

    # --- 示範二：蒙地卡羅，各策略各跑 500 次 ---
    print("\n【蒙地卡羅模擬：各策略跑 500 次的結局機率】")
    names = {"freedom": "財富自由", "normal": "普通退休", "broke": "破產背債",
             "early_death": "早逝", "scam": "被詐騙"}
    for label, strat in STRATEGIES.items():
        counts, nws = simulate(strat, 500)
        parts = "  ".join(f"{names[k]} {counts[k] / 5:.0f}%" for k in names)
        nws.sort()
        print(f"{label}｜{parts}｜淨資產中位數 {nws[len(nws) // 2]:.0f} 萬")
