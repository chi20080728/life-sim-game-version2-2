"""
share_card.py  —  把遊戲結局畫成一張可以儲存、分享的「人生成績單」圖片（1080 x 1350，適合 Instagram）

用法：
    png_bytes, font_ok = make_card(ending, background)
圖片裡的中文需要 CJK 字型；雲端部署時，在儲存庫放一個 packages.txt（內容 fonts-noto-cjk）即可。
"""
import io
import re

from PIL import Image, ImageDraw, ImageFont

W, H = 1080, 1350

_REG = [
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/noto-cjk/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/google-noto-cjk/NotoSansCJK-Regular.ttc",
    "C:/Windows/Fonts/msjh.ttc",
    "/System/Library/Fonts/PingFang.ttc",
    "/System/Library/Fonts/STHeiti Medium.ttc",
]
_BOLD = [p.replace("Regular", "Bold") for p in _REG[:4]] + _REG[4:]

# 結局配色：(背景上, 背景下, 主色)
THEMES = {
    "freedom": ((255, 243, 205), (255, 196, 96), (191, 110, 0)),
    "normal": ((220, 238, 255), (150, 200, 245), (22, 93, 160)),
    "broke": ((236, 236, 240), (186, 190, 204), (90, 96, 120)),
    "early_death": ((225, 215, 240), (140, 120, 185), (80, 55, 130)),
    "scam": ((255, 224, 224), (240, 150, 150), (170, 40, 40)),
}

_font_cache = {}
_font_ok = {"ok": False}


def _font(size, bold=False):
    key = (size, bold)
    if key in _font_cache:
        return _font_cache[key]
    font = None
    for path in (_BOLD if bold else _REG):
        for idx in (3, 0):   # Noto CJK 的 ttc 裡，第 3 個是繁體中文
            try:
                font = ImageFont.truetype(path, size, index=idx)
                _font_ok["ok"] = True
                break
            except Exception:
                continue
        if font:
            break
    if font is None:
        try:
            font = ImageFont.load_default(size)
        except Exception:
            font = ImageFont.load_default()
    _font_cache[key] = font
    return font


_EMOJI = re.compile("[\U00010000-\U0010ffff\u2600-\u27bf\u2b00-\u2bff\ufe0f\u200d]")


def _clean(text):
    """圖片裡沒辦法畫彩色 emoji，先拿掉"""
    return _EMOJI.sub("", text).strip()


def _wrap(draw, text, font, max_width):
    lines, cur = [], ""
    for ch in text:
        if draw.textlength(cur + ch, font=font) <= max_width:
            cur += ch
        else:
            lines.append(cur)
            cur = ch
    if cur:
        lines.append(cur)
    return lines


def _gradient(top, bottom):
    img = Image.new("RGB", (W, H), top)
    px = img.load()
    for y in range(H):
        t = y / (H - 1)
        c = tuple(int(top[i] + (bottom[i] - top[i]) * t) for i in range(3))
        for x in range(W):
            px[x, y] = c
    return img


def make_card(e, background=None):
    """e = LifeGame.ending；background = LifeGame.background（可省略）。回傳 (PNG bytes, 有沒有中文字型)"""
    top, bottom, accent = THEMES.get(e["id"], THEMES["normal"])
    ink = (40, 40, 48)
    muted = (110, 110, 122)
    img = _gradient(top, bottom)
    d = ImageDraw.Draw(img)

    # 頂部標題
    d.text((W // 2, 82), "理財人生模擬", font=_font(40, True), fill=accent, anchor="mm")
    d.text((W // 2, 132), "我的人生成績單", font=_font(30), fill=muted, anchor="mm")

    # 白色主卡片
    d.rounded_rectangle((60, 180, W - 60, H - 90), radius=48, fill=(255, 255, 255))

    # 結局標題
    d.text((W // 2, 275), "我的結局是", font=_font(32), fill=muted, anchor="mm")
    title = _clean(e["title"])
    tf = _font(104, True)
    while d.textlength(title, font=tf) > W - 200 and tf.size > 50:
        tf = _font(tf.size - 6, True)
    d.text((W // 2, 370), title, font=tf, fill=accent, anchor="mm")
    nw = f"{e['net_worth']:,.0f}"
    d.text((W // 2, 468), f"{e['age']} 歲　·　最終淨資產 {nw} 萬", font=_font(40, True),
           fill=ink, anchor="mm")

    # 開局背景
    if background is not None:
        d.text((W // 2, 530),
               f"開局：{background.family}家庭　起薪 {background.start_salary:.0f} 萬／年　學貸 {background.student_loan:.0f} 萬",
               font=_font(28), fill=muted, anchor="mm")

    # 三條數值
    y = 600
    stats = [("健康", e["health"]), ("幸福度", e["happiness"]), ("職涯能力", e["skill"])]
    for label, val in stats:
        v = max(0, min(100, val))
        d.text((120, y), label, font=_font(32, True), fill=ink, anchor="lm")
        d.rounded_rectangle((330, y - 18, 900, y + 18), radius=18, fill=(232, 232, 238))
        if v > 0:
            d.rounded_rectangle((330, y - 18, 330 + int(570 * v / 100), y + 18), radius=18, fill=accent)
        d.text((960, y), f"{v:.0f}", font=_font(32, True), fill=ink, anchor="rm")
        y += 66

    # 分隔線
    d.line((120, 820, W - 120, 820), fill=(225, 225, 232), width=3)

    # 成就徽章
    d.text((120, 862), "解鎖成就", font=_font(32, True), fill=ink, anchor="lm")
    ach = [a["name"] for a in e.get("achievements", [])][:8]
    x, py = 120, 915
    if not ach:
        d.text((120, py + 22), "這次沒有解鎖成就，再玩一次試試看", font=_font(28), fill=muted, anchor="lm")
    for name in ach:
        f = _font(28, True)
        w = int(d.textlength(name, font=f)) + 44
        if x + w > W - 120:
            x, py = 120, py + 66
        d.rounded_rectangle((x, py, x + w, py + 52), radius=26, fill=accent)
        d.text((x + w // 2, py + 26), name, font=f, fill=(255, 255, 255), anchor="mm")
        x += w + 16
    end_y = py + 52 if ach else py + 44

    # 人生目標 + 大事記
    goals = e.get("goals", [])
    done = sum(1 for g in goals if g["status"] == "done")
    gy = max(end_y + 46, 1040)
    d.text((120, gy), f"人生目標　{done} / {len(goals)} 達成", font=_font(32, True), fill=ink, anchor="lm")
    items = [(a, _clean(t)) for a, t in e.get("timeline", []) if _clean(t)]
    pick = items[:2] + (items[-1:] if len(items) > 2 else [])   # 最多 3 行：前兩件 + 最後一件
    ty = gy + 56
    lf = _font(26)
    for age, text in pick[:3]:
        line = f"{age} 歲　{text}"
        while d.textlength(line, font=lf) > W - 240 and len(line) > 8:
            line = line[:-2] + "…"
        d.text((120, ty), line, font=lf, fill=muted, anchor="lm")
        ty += 42

    # 頁尾
    d.text((W // 2, H - 52), "理財人生模擬　｜　財務金融學系 Python 作業", font=_font(26),
           fill=(80, 80, 92), anchor="mm")

    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue(), _font_ok["ok"]
