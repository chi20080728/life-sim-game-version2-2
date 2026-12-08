"""
app.py  —  理財人生模擬：網頁畫面（Streamlit）
畫面只負責「顯示」和「收集玩家決策」，所有規則與計算都在 life_engine.py。
"""
import numpy as np
import pandas as pd
import streamlit as st

from share_card import make_card
from life_engine import (LifeGame, Decisions, PHASES, STRATEGIES, simulate,
                         START_AGE, END_AGE)

st.set_page_config(page_title="理財人生模擬", page_icon="💰", layout="wide")

ENDING_NAMES = {
    "freedom": "🏖️ 財富自由",
    "normal": "🏡 普通退休",
    "broke": "💸 破產／背債退休",
    "early_death": "💀 工作狂早逝",
    "scam": "🎭 被詐騙",
}
LEISURE_LABELS = ["🥣 節儉（不花錢，但壓力大、傷身）", "🙂 普通", "🎉 享樂（開心，但很花錢）"]

st.markdown(
    """
    <style>
    .big-title {font-size: 2.2rem; font-weight: 800; margin-bottom: 0;}
    .sub-title {color: #888; margin-bottom: 1rem;}
    .news-card {background: #fff8e1; border-left: 6px solid #ffb300; padding: 0.6rem 1rem;
                border-radius: 8px; margin-bottom: 0.5rem; color: #333;}
    .offer-card {background: #fdecea; border-left: 6px solid #e53935; padding: 0.8rem 1rem;
                 border-radius: 8px; margin-bottom: 0.5rem; color: #333;}
    </style>
    """,
    unsafe_allow_html=True,
)


def wan(x):
    return f"{x:,.0f} 萬"


def new_game():
    st.session_state.game = LifeGame()
    st.session_state.last_result = None
    st.session_state.last_d = Decisions(stock_pct=0.3)


# ----------------------------------------------------------------------
# 畫面元件
# ----------------------------------------------------------------------
def show_status(g):
    p = g.player
    st.progress(min(1.0, (p.age - START_AGE) / (END_AGE - START_AGE)),
                text=f"🎂 {p.age} 歲（人生進度 {p.age - START_AGE}/{END_AGE - START_AGE} 年）")
    c1, c2, c3, c4, c5 = st.columns(5)
    c1.metric("💎 淨資產", wan(g.net_worth()))
    c2.metric("🏦 存款", wan(p.cash))
    c3.metric("📈 股票", wan(p.stock))
    if p.owns_house:
        c4.metric("🏠 房子淨值", wan(p.house_value - p.mortgage), f"房貸 {wan(p.mortgage)}",
                  delta_color="off")
    else:
        c4.metric("🏠 房子", "租屋中")
    c5.metric("💼 年薪", wan(p.salary))

    b1, b2, b3 = st.columns(3)
    b1.progress(int(max(0, min(100, p.health))) / 100, text=f"❤️ 健康 {p.health:.0f}")
    b2.progress(int(max(0, min(100, p.happiness))) / 100, text=f"😊 幸福度 {p.happiness:.0f}")
    b3.progress(int(max(0, min(100, p.skill))) / 100, text=f"🧠 職涯能力 {p.skill:.0f}")

    tags = []
    if p.student_loan > 0.5:
        tags.append(f"🎓 學貸 {wan(p.student_loan)}")
    if p.married:
        tags.append("💍 已婚")
    if p.kid_years:
        tags.append(f"👶 小孩 {len(p.kid_years)} 位")
    if p.medical_ins:
        tags.append("🏥 有醫療險")
    if p.life_ins:
        tags.append("🛡️ 有壽險")
    if tags:
        st.caption("　".join(tags))


def show_goals(goals):
    icon = {"pending": "⏳", "done": "✅", "failed": "❌"}
    with st.container(border=True):
        st.markdown("**🎯 我的人生目標**（每場遊戲隨機抽 3 個，達成會加幸福度）")
        cols = st.columns(len(goals))
        for c, gl in zip(cols, goals):
            c.markdown(f"{icon[gl['status']]} {gl['text']}")


def show_last_result(res):
    if not res:
        return
    with st.container(border=True):
        ph = PHASES[res["phase"]]
        st.subheader(f"📜 {res['age']} 歲那一年的結算")
        st.write(f"**真實景氣：{ph['emoji']} {res['phase_name']}**　｜　"
                 f"股票 {res['stock_return'] * 100:+.1f}%　｜　房價 {res['house_growth'] * 100:+.1f}%")
        if res["events"]:
            for name, text in res["events"]:
                st.write(f"• **{name}**：{text}")
        else:
            st.write("• 這一年平平靜靜，沒有特別的事。")
        for line in res["logs"]:
            st.write(line)
        with st.expander("💵 這一年的收支明細"):
            rows = [{"項目": "稅後收入", "金額（萬）": round(res["income"], 1)}]
            rows += [{"項目": k, "金額（萬）": -round(v, 1)}
                     for k, v in res["expenses"].items() if v > 0.05]
            st.dataframe(pd.DataFrame(rows), hide_index=True, use_container_width=True)


def show_charts(g):
    df = pd.DataFrame(g.history).set_index("age")
    t1, t2 = st.tabs(["💰 資產變化", "❤️ 健康與幸福"])
    with t1:
        st.line_chart(df[["net_worth", "cash", "stock", "house_equity"]].rename(columns={
            "net_worth": "淨資產", "cash": "存款", "stock": "股票", "house_equity": "房子淨值"}))
    with t2:
        st.line_chart(df[["health", "happiness", "skill"]].rename(columns={
            "health": "健康", "happiness": "幸福度", "skill": "職涯能力"}))


def show_ending(g):
    e = g.ending
    box = {"freedom": st.success, "normal": st.info}.get(e["id"], st.error)
    box(f"## {e['emoji']} 結局：{e['title']}\n\n{e['desc']}")
    if e["id"] == "freedom":
        st.balloons()
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("結束年齡", f"{e['age']} 歲")
    c2.metric("最終淨資產", wan(e["net_worth"]))
    c3.metric("健康", f"{max(0, e['health']):.0f}")
    c4.metric("幸福度", f"{e['happiness']:.0f}")
    if e["achievements"]:
        st.subheader("🏅 解鎖的成就徽章")
        cols = st.columns(min(4, len(e["achievements"])))
        for i, a in enumerate(e["achievements"]):
            with cols[i % len(cols)].container(border=True):
                st.markdown(f"### {a['emoji']}\n**{a['name']}**\n\n{a['desc']}")
    st.subheader("🎯 人生目標結果")
    for gl in e["goals"]:
        st.write(("✅ " if gl["status"] == "done" else "❌ ") + gl["text"])
    if e["timeline"]:
        st.subheader("📖 你的人生大事記")
        for age, text in e["timeline"]:
            st.write(f"**{age} 歲**　{text}")

    # ---- 分享用的人生成績單 ----
    st.subheader("📸 我的人生成績單（可儲存、分享）")
    png, font_ok = make_card(e, g.background)
    c_img, c_txt = st.columns([1, 1])
    with c_img:
        st.image(png, width=420)
    with c_txt:
        st.download_button("⬇️ 下載成績單圖片", png, file_name="life_card.png",
                           mime="image/png", type="primary")
        st.caption("手機：長按圖片就能儲存；電腦：按上面的下載按鈕。"
                   "存好之後，就能貼到 Instagram 限動、LINE 或 Threads 分享。")
        share_text = (f"我在《理財人生模擬》走完了 22 到 60 歲的人生，結局是「{e['title']}」！"
                      f"最終淨資產 {e['net_worth']:,.0f} 萬，解鎖 {len(e['achievements'])} 個成就。"
                      "你也來挑戰看看，你會走到哪一種結局？ #理財人生模擬 #財金系")
        st.markdown("**📝 分享文案**（按右上角的複製鈕）")
        st.code(share_text, language=None)
        if not font_ok:
            st.warning("圖片的中文字型沒有載入，文字可能顯示成方框。請確認 GitHub 儲存庫有 packages.txt。")
    show_charts(g)
    if st.button("🔄 再玩一次", type="primary"):
        new_game()
        st.rerun()


def show_decision_form(g, info):
    p = g.player
    last = st.session_state.last_d
    left, right = st.columns([1, 1])

    with left:
        st.subheader("📰 今年的市場消息")
        st.caption("新聞和指標都可能不準，要自己判斷。")
        for n in info["news"]:
            st.markdown(f"<div class='news-card'>📰 {n}</div>", unsafe_allow_html=True)
        ind = info["indicators"]
        i1, i2, i3 = st.columns(3)
        i1.metric("GDP 成長率", f"{ind['gdp']}%")
        i2.metric("物價上漲率", f"{ind['cpi']}%")
        i3.metric("失業率", f"{ind['unemployment']}%")
        if info["offer"]:
            st.markdown(f"<div class='offer-card'>🤝 <b>投資邀約：</b>{info['offer']}</div>",
                        unsafe_allow_html=True)

    with right:
        st.subheader("🧭 你今年的決定")
        with st.form(f"decide_{g.round}"):
            choice_vals = {}
            if info["choices"]:
                st.markdown("#### 🎲 人生岔路（今年要你自己決定）")
                for ch in info["choices"]:
                    keys = [o[0] for o in ch["options"]]
                    labels = {o[0]: (f"{o[1]}｜{o[2]}" if o[2] else o[1]) for o in ch["options"]}
                    st.markdown(f"**{ch['title']}**")
                    st.caption(ch["desc"])
                    choice_vals[ch["id"]] = st.radio(
                        ch["title"], keys, index=keys.index(ch["default"]),
                        format_func=lambda k, lab=labels: lab[k],
                        key=f"ch_{g.round}_{ch['id']}", label_visibility="collapsed")
                st.divider()
            stock_pct = st.slider("📈 股票占流動資產的比例", 0, 100, int(last.stock_pct * 100), 5,
                                  format="%d%%", help="流動資產 = 存款 + 股票。剩下的放存款。")
            leisure = st.radio("🎈 生活方式", [0, 1, 2], index=1,
                               format_func=lambda x: LEISURE_LABELS[x])
            study = st.checkbox(f"📚 進修（花 {info['study_cost']:.1f} 萬，提升職涯能力，但會累）")
            medical = st.checkbox(f"🏥 醫療險（年費約 {info['medical_premium']:.1f} 萬，看病自付 20%）",
                                  value=p.medical_ins)
            life = st.checkbox(f"🛡️ 壽險／意外險（年費約 {info['life_premium']:.1f} 萬）",
                               value=p.life_ins)
            buy = sell = accept = False
            if p.owns_house:
                sell = st.checkbox("🏠 賣掉房子（手續費 3%）")
            else:
                buy = st.checkbox(
                    f"🏠 買房（總價 {info['house_price']:.0f} 萬，要準備 {info['house_need_cash']:.0f} 萬現金，"
                    f"之後每年約還 {info['house_payment_est']:.0f} 萬）")
            if info["offer"]:
                accept = st.checkbox("🤝 接受那個投資邀約（會投入一半的流動資產）")
            submitted = st.form_submit_button("✅ 結算這一年", type="primary",
                                              use_container_width=True)
    if submitted:
        d = Decisions(stock_pct=stock_pct / 100, medical_ins=medical, life_ins=life,
                      buy_house=buy, sell_house=sell, study=study, leisure=leisure,
                      accept_offer=accept, choices=choice_vals)
        st.session_state.last_result = g.end_year(d)
        st.session_state.last_d = d
        st.rerun()


# ----------------------------------------------------------------------
# 分頁一：玩遊戲
# ----------------------------------------------------------------------
def play_tab():
    if "game" not in st.session_state:
        st.markdown("### 從大學畢業那天開始，一路走到 60 歲退休。")
        st.write("每一年你要決定：錢放哪裡、要不要買保險、要不要買房、要不要進修、要怎麼生活。"
                 "市場會漲跌，人生會出事，也會有人來騙你。你的選擇，決定你會走到哪一種結局。")
        if st.button("🚀 開始我的人生", type="primary"):
            new_game()
            st.rerun()
        return

    g = st.session_state.game
    with st.expander("📖 遊戲規則（第一次玩請先看）"):
        st.markdown(
            "- 金額單位是**萬元**，一回合是一年，從 22 歲玩到 60 歲。\n"
            "- 景氣會在**景氣熱絡、平穩、衰退、通膨**之間輪替，影響股價、房價、利率與薪水。"
            "你只看得到帶雜訊的新聞和指標，結算後才知道真相。\n"
            "- 結婚、生小孩、跳槽、創業、買車、出國進修、換城市，都是**你自己決定**的人生岔路，每個選擇有好有壞。\n"
            "- 被資遣之後，你要選擇先接低薪工作，還是花錢進修轉職。\n"
            "- 每場遊戲會抽 3 個人生目標，結局時會解鎖**成就徽章**，還有一份人生大事記。\n"
            "- 健康歸零會**早逝**，欠債太多會**破產**，被騙會**晚景淒涼**。\n"
            "- 60 歲時，資產每年能提領 4% 付生活費就是**財富自由**；資產夠用是**普通退休**。\n"
            "- 想賺大錢要承擔風險，想活得好也要花錢，這就是取捨。")

    b = g.background
    st.caption(f"🎲 開局背景：{b.story}（起薪 {b.start_salary} 萬／年，起始存款 {b.start_cash} 萬，"
               f"學貸 {b.student_loan} 萬）")

    show_status(g)
    show_goals(g.goals)
    st.divider()
    show_last_result(st.session_state.last_result)

    if g.finished:
        show_ending(g)
        return
    info = g.begin_year()
    if info["story"]:
        st.info(f"**{info['story'][0]}**\n\n{info['story'][1]}")
    show_decision_form(g, info)
    if len(g.history) > 1:
        st.divider()
        show_charts(g)


# ----------------------------------------------------------------------
# 分頁二：蒙地卡羅模擬
# ----------------------------------------------------------------------
@st.cache_data(show_spinner=False)
def run_sim(strategy_name, n):
    counts, nws = simulate(STRATEGIES[strategy_name], n)
    return dict(counts), nws


def sim_tab():
    st.markdown("### 📊 蒙地卡羅模擬")
    st.write("同一套策略，在不同的運氣下跑很多次，看看結局的機率分布。"
             "這就是財金裡常說的：**不要只看一次的結果，要看整個分布。**")
    c1, c2 = st.columns(2)
    name = c1.selectbox("選一種策略", list(STRATEGIES.keys()), index=1)
    n = c2.slider("模擬次數", 100, 1000, 300, 100)
    desc = {
        "保守型": "股票只放 15%、有醫療險、32 歲後才買房，錢夠了才生小孩。",
        "均衡型": "股票比例隨年齡下降、有醫療險和壽險、30 歲後看能力買房，錢夠了才生小孩。",
        "積極型": "股票放 90%、不買保險、愛享樂、早早買房、什麼投資邀約都接，也敢創業、跳槽。",
        "工作狂": "完全不休息、一直進修、不買保險、有人挖角就跳槽。",
        "單身自由型": "不婚不生、有機會就出國進修和買車，其餘跟均衡型一樣。",
        "亂選型": "每個決定都隨機亂選，當作對照組。",
    }
    st.caption(desc[name])

    if st.button("▶ 開始模擬", type="primary"):
        with st.spinner("電腦正在平行宇宙裡玩人生……"):
            counts, nws = run_sim(name, n)
        total = sum(counts.values())
        probs = pd.DataFrame({
            "結局": [ENDING_NAMES[k] for k in ENDING_NAMES],
            "機率（%）": [round(counts.get(k, 0) / total * 100, 1) for k in ENDING_NAMES],
        }).set_index("結局")
        st.subheader("各種結局的機率")
        st.bar_chart(probs)

        arr = np.array(nws)
        m1, m2, m3 = st.columns(3)
        m1.metric("淨資產中位數", wan(np.median(arr)))
        m2.metric("最慘的 10%（P10）", wan(np.percentile(arr, 10)))
        m3.metric("最好的 10%（P90）", wan(np.percentile(arr, 90)))
        lo, hi = np.percentile(arr, 1), np.percentile(arr, 99)
        hist, edges = np.histogram(np.clip(arr, lo, hi), bins=20)
        dist = pd.DataFrame({"局數": hist},
                            index=[f"{int(edges[i])}" for i in range(len(hist))])
        st.subheader("最終淨資產的分布（萬元）")
        st.bar_chart(dist)

    st.divider()
    if st.button("🆚 五種策略一起比較（約 30 秒）"):
        rows = []
        with st.spinner("五種策略各跑 300 次……"):
            for s in STRATEGIES:
                counts, nws = run_sim(s, 300)
                row = {"策略": s}
                for k, label in ENDING_NAMES.items():
                    row[label] = round(counts.get(k, 0) / 300 * 100, 1)
                row["淨資產中位數（萬）"] = round(float(np.median(nws)))
                rows.append(row)
        st.dataframe(pd.DataFrame(rows).set_index("策略"), use_container_width=True)
        st.caption("數字是各結局的機率（%）。")


# ----------------------------------------------------------------------
# 主畫面
# ----------------------------------------------------------------------
st.markdown("<div class='big-title'>💰 理財人生模擬</div>", unsafe_allow_html=True)
st.markdown("<div class='sub-title'>從 22 歲到 60 歲，你的每一個理財決定都會改變結局</div>",
            unsafe_allow_html=True)

with st.sidebar:
    st.header("🎮 選單")
    if st.button("🔄 重新開始一局"):
        new_game()
        st.rerun()
    st.caption("財務金融學系 Python 作業")

tab_play, tab_sim = st.tabs(["🎮 玩遊戲", "📊 蒙地卡羅模擬"])
with tab_play:
    play_tab()
with tab_sim:
    sim_tab()
