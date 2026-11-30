#!/usr/bin/env python3
"""整理港聞、中國、國際、財經各 5 則。由網頁上的「更新新聞」按鈕執行。"""

from __future__ import annotations

import html
import importlib.util
import json
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

TZ = ZoneInfo("Asia/Hong_Kong")
ROOT = Path(__file__).resolve().parent
PUBLISH = Path.home() / "Library/Application Support/AmyMorningNews"
OUTS = (PUBLISH / "index.html", ROOT / "index.html")

FEEDS = (
    ("港聞", "hk", "https://web-data.api.hk01.com/v2/feed/zone/1", ()),
    ("中國", "cn", "https://web-data.api.hk01.com/v2/feed/zone/5", ()),
    ("國際", "world", "https://web-data.api.hk01.com/v2/feed/zone/4", ()),
    ("財經", "money", "https://web-data.api.hk01.com/v2/feed/zone/14", ()),
)

TERMS: tuple[tuple[str, str], ...] = (
    ("香港金融管理局", "https://zh.wikipedia.org/wiki/香港金融管理局"),
    ("香港教育大學", "https://zh.wikipedia.org/wiki/香港教育大學"),
    ("粵港澳大灣區", "https://zh.wikipedia.org/wiki/粵港澳大灣區"),
    ("中國人民銀行", "https://zh.wikipedia.org/wiki/中國人民銀行"),
    ("中國空間站", "https://zh.wikipedia.org/wiki/中國空間站"),
    ("威爾斯親王醫院", "https://zh.wikipedia.org/wiki/威爾斯親王醫院"),
    ("恒生科技指數", "https://zh.wikipedia.org/wiki/恒生科技指數"),
    ("美國國務院", "https://zh.wikipedia.org/wiki/美國國務院"),
    ("醫務衞生局", "https://zh.wikipedia.org/wiki/醫務衛生局"),
    ("醫務衛生局", "https://zh.wikipedia.org/wiki/醫務衛生局"),
    ("韓國央行", "https://zh.wikipedia.org/wiki/韓國銀行"),
    ("韓國銀行", "https://zh.wikipedia.org/wiki/韓國銀行"),
    ("恒生指數", "https://zh.wikipedia.org/wiki/恒生指數"),
    ("人工智能", "https://zh.wikipedia.org/wiki/人工智能"),
    ("大灣區", "https://zh.wikipedia.org/wiki/粵港澳大灣區"),
    ("金管局", "https://zh.wikipedia.org/wiki/香港金融管理局"),
    ("人民銀行", "https://zh.wikipedia.org/wiki/中國人民銀行"),
    ("國務院", "https://zh.wikipedia.org/wiki/中華人民共和國國務院"),
    ("外交部", "https://zh.wikipedia.org/wiki/中華人民共和國外交部"),
    ("港交所", "https://zh.wikipedia.org/wiki/香港交易及結算所有限公司"),
    ("宏福苑", "https://zh.wikipedia.org/wiki/宏福苑"),
    ("李家超", "https://zh.wikipedia.org/wiki/李家超"),
    ("盧寵茂", "https://zh.wikipedia.org/wiki/盧寵茂"),
    ("陳茂波", "https://zh.wikipedia.org/wiki/陳茂波"),
    ("鄧炳強", "https://zh.wikipedia.org/wiki/鄧炳強"),
    ("習近平", "https://zh.wikipedia.org/wiki/習近平"),
    ("李強", "https://zh.wikipedia.org/wiki/李強"),
    ("王毅", "https://zh.wikipedia.org/wiki/王毅"),
    ("尹錫悅", "https://zh.wikipedia.org/wiki/尹錫悅"),
    ("金正恩", "https://zh.wikipedia.org/wiki/金正恩"),
    ("特朗普", "https://zh.wikipedia.org/wiki/唐納·川普"),
    ("港鐵", "https://zh.wikipedia.org/wiki/港鐵"),
    ("教大", "https://zh.wikipedia.org/wiki/香港教育大學"),
    ("瑞銀", "https://zh.wikipedia.org/wiki/瑞銀集團"),
    ("神舟", "https://zh.wikipedia.org/wiki/神舟飛船"),
    ("天宮", "https://zh.wikipedia.org/wiki/天宮空間站"),
    ("南沙", "https://zh.wikipedia.org/wiki/南沙區"),
)

WEEKDAYS = "一二三四五六日"
USER_AGENT = "AmyMorningNews/1.0 (personal morning brief)"
TERM_RE = re.compile("|".join(re.escape(name) for name, _ in sorted(TERMS, key=lambda item: len(item[0]), reverse=True)))
TERM_URL = dict(TERMS)


def fetch(url: str) -> bytes:
    req = Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json, text/html"})
    with urlopen(req, timeout=30) as response:
        return response.read()


def clean_text(raw: str) -> str:
    text = re.sub(r"<[^>]+>", "", raw or "")
    text = text.replace("\ufeff", "").replace("\ufffd", "")
    text = text.replace("\u3000", " ")
    text = re.split(r"編輯\s*[:：]", text, maxsplit=1)[0]
    text = re.sub(r"[ \t]+\n", "\n", text)
    text = re.sub(r"\n{2,}", "\n", text)
    return text.strip()


SPOKEN_SWAPS = (
    ("手機應用程式", "手機程式"),
    ("應用程式", "程式"),
    ("互動對話", "傾計"),
    ("特區政府", "政府"),
    ("透過", "用"),
    ("協助", "幫"),
    ("幫助", "幫"),
    ("本港", "香港"),
    ("目前", "而家"),
    ("現時", "而家"),
    ("將會", "會"),
    ("將於", "會在"),
    ("因此", "所以"),
    ("然而", "不過"),
    ("此外", "另外"),
    ("以及", "同埋"),
    ("進行", "做"),
    ("市民", "大家"),
    ("表示", "話"),
    ("指出", "話"),
    ("認為", "覺得"),
    ("預計", "估計"),
    ("預期", "估計"),
    ("顯著", "明顯"),
    ("一款", "一個"),
    ("研發", "做出"),
    ("研究結果顯示", "研究見到"),
    ("使用", "用"),
    ("內的", "裡面的"),
    ("用每日與", "每日同"),
    ("已聯同", "同"),
)


def _finish_line(text: str) -> str:
    line = text.strip("，,。 ；; ")
    if not line.endswith(("。", "！", "？")):
        line += "。"
    return line


def to_points(raw: str) -> list[str]:
    text = clean_text(raw)
    text = re.sub(r"^[^。\n]{0,18}(?:報道|報導)[，,]", "", text)
    text = re.sub(r"^據[^，。]{1,16}[，,]", "", text)
    for source, target in SPOKEN_SWAPS:
        text = text.replace(source, target)
    text = re.sub(r"\s+", "", text)
    pieces = re.findall(r"[^。！？]+[。！？]?", text)
    lines: list[str] = []
    for piece in pieces:
        piece = piece.strip("，, ")
        if len(piece) < 8:
            continue
        if len(piece) <= 110:
            lines.append(_finish_line(piece))
        else:
            bits = [bit for bit in re.split(r"[，,]", piece) if len(bit) >= 6] or [piece]
            buffer = ""
            for bit in bits:
                if buffer and len(buffer) + len(bit) > 90:
                    lines.append(_finish_line(buffer))
                    buffer = bit
                else:
                    buffer = f"{buffer}，{bit}" if buffer else bit
            if buffer:
                lines.append(_finish_line(buffer))
        if len(lines) >= 12:
            break
    return lines or ["詳情可以睇原文。"]


def article_body(article_id: int) -> str:
    try:
        payload = json.loads(fetch(f"https://web-data.api.hk01.com/v2/page/article/{article_id}").decode())
    except Exception:
        return ""
    chunks: list[str] = []
    for block in (payload.get("article") or {}).get("blocks") or []:
        if block.get("blockType") != "text":
            continue
        for row in block.get("htmlTokens") or []:
            tokens = row if isinstance(row, list) else [row]
            for token in tokens:
                if isinstance(token, dict) and token.get("content"):
                    chunks.append(str(token["content"]))
    return "\n".join(chunks)


def load_section(label: str, url: str, prefer: tuple[str, ...]) -> list[dict[str, object]]:
    payload = json.loads(fetch(url).decode())
    stories: list[dict[str, object]] = []
    seen: set[str] = set()
    for item in payload.get("items") or []:
        data = item.get("data") or {}
        title = clean_text(str(data.get("title") or ""))
        article_id = data.get("articleId")
        if not title or not article_id or title in seen or data.get("isSponsored"):
            continue
        seen.add(title)
        image = ((data.get("mainImage") or {}).get("cdnUrl") or "").strip()
        moment = ""
        if data.get("publishTime"):
            when = datetime.fromtimestamp(int(data["publishTime"]), TZ)
            moment = f"{when.month}月{when.day}日 {when.strftime('%H:%M')}"
        stories.append(
            {
                "id": int(article_id),
                "title": title,
                "link": (data.get("publishUrl") or data.get("canonicalUrl") or "").strip(),
                "teaser": clean_text(str(data.get("description") or "")),
                "when": moment,
                "image": image,
            }
        )
        if len(stories) == 8:
            break
    if prefer:
        def rank(story: dict[str, object]) -> int:
            blob = str(story["title"]) + str(story["teaser"])
            return 0 if any(word in blob for word in prefer) else 1

        stories.sort(key=rank)
    stories = stories[:5]
    if len(stories) < 5:
        raise RuntimeError(f"{label} 只取得 {len(stories)} 則")

    def fill(story: dict[str, object]) -> dict[str, object]:
        body = article_body(int(story["id"])) or str(story["teaser"])
        story["points"] = to_points(body)
        return story

    with ThreadPoolExecutor(max_workers=5) as pool:
        return list(pool.map(fill, stories))


def linkify(text: str) -> str:
    parts: list[str] = []
    last = 0
    for match in TERM_RE.finditer(text):
        parts.append(html.escape(text[last:match.start()]))
        name = match.group(0)
        url = html.escape(TERM_URL[name], quote=True)
        parts.append(
            f'<a class="term" href="{url}" target="_blank" rel="noopener">{html.escape(name)}</a>'
        )
        last = match.end()
    parts.append(html.escape(text[last:]))
    return "".join(parts)


def render_story(section: str, index: int, story: dict[str, object]) -> str:
    title = str(story["title"])
    points = story["points"]
    link = html.escape(str(story["link"]), quote=True)
    when = html.escape(str(story["when"]))
    story_id = f"{section}-{index}"
    title_say = html.escape(title, quote=True)
    image = str(story.get("image") or "")
    photo = ""
    if image:
        photo = f'<img class="photo" src="{html.escape(image, quote=True)}" alt="" onerror="this.remove()">'
    bullets = []
    for point in points:  # type: ignore[union-attr]
        say = html.escape(str(point), quote=True)
        bullets.append(
            f"""<li class="line">
              <button type="button" class="seg" data-story="{story_id}" data-say="{say}" aria-label="只播放這一段">這段</button>
              <p>{linkify(str(point))}</p>
            </li>"""
        )
    return f"""<article class="card">
        <div class="card-top">
          <span class="num">{index:02d}</span>
          <button type="button" class="seg title-seg" data-story="{story_id}" data-say="{title_say}">讀標題</button>
          <a class="origin" href="{link}" target="_blank" rel="noopener">原文</a>
        </div>
        <h3>{linkify(title)}</h3>
        {photo}
        <ul>
          {''.join(bullets)}
        </ul>
        <p class="src">香港01{f" · {when}" if when else ""}</p>
      </article>"""


def render(sections: list[tuple[str, list[dict[str, object]]]], now: datetime) -> str:
    date_line = f"{now.year}年{now.month}月{now.day}日　星期{WEEKDAYS[now.weekday()]}"
    updated = now.strftime("%H:%M")
    tabs = []
    blocks = []
    for label, key, stories in sections:
        tabs.append(f'<a href="#{key}">{html.escape(label)}</a>')
        articles = "".join(render_story(key, index, story) for index, story in enumerate(stories, start=1))
        blocks.append(
            f"""<section id="{key}">
        <div class="section-head"><h2>{html.escape(label)}</h2><span>5 則</span></div>
        {articles}
      </section>"""
        )
    template = TEMPLATE
    return (
        template.replace("@@DATE@@", html.escape(date_line))
        .replace("@@UPDATED@@", updated)
        .replace("@@TABS@@", "".join(tabs))
        .replace("@@BLOCKS@@", "".join(blocks))
        .replace("@@OUTING@@", outing_snapshot())
    )


def outing_snapshot() -> str:
    try:
        spec = importlib.util.spec_from_file_location("amy_serve", ROOT / "serve.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return json.dumps(module.outing(), ensure_ascii=False)
    except Exception as error:
        return json.dumps({"error": str(error)}, ensure_ascii=False)


TEMPLATE = r"""<!DOCTYPE html>
<html lang="zh-Hant">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
  <meta name="theme-color" content="#f6f3ec">
  <meta name="apple-mobile-web-app-capable" content="yes">
  <meta name="apple-mobile-web-app-title" content="早晨">
  <link rel="icon" href="favicon.svg" type="image/svg+xml">
  <link rel="apple-touch-icon" href="favicon.svg">
  <title>@@DATE@@</title>
  <style>
    @font-face {
      font-family: "Hand";
      src: url("/hand.ttf") format("truetype");
      font-display: swap;
    }
    :root {
      --bg: #f6f3ec;
      --title: #2c2c2c;
      --ink: #3f3d39;
      --muted: #8d877c;
      --line: #e4ddd2;
      --card: #fffcf8;
      --mark: #2c2c2c;
      --seal: #9c3b32;
      --serif: "Microsoft JhengHei", "微軟正黑體", "PingFang TC", sans-serif;
    }
    * { box-sizing: border-box; }
    body {
      margin: 0;
      background: var(--bg);
      color: var(--ink);
      font-family: "Microsoft JhengHei", "微軟正黑體", "PingFang TC", sans-serif;
      font-size: 14px;
      line-height: 1.7;
      font-weight: 400;
    }
    .board, .sticky, main { max-width: 680px; margin: 0 auto; }
    .board { padding: max(22px, env(safe-area-inset-top)) 20px 4px; }
    .topbar {
      display: flex;
      align-items: center;
      gap: 8px;
    }
    .tools {
      display: flex;
      flex-direction: column;
      align-items: flex-end;
      gap: 2px;
      flex: none;
    }
    .brand {
      display: flex;
      align-items: center;
      gap: 8px;
      flex: 1 1 auto;
      min-width: 0;
      margin: 0;
      padding: 0;
      text-align: left;
    }
    h1, h2, h3 {
      text-wrap: pretty;
      line-break: strict;
      color: var(--title);
      font-family: var(--serif);
      font-weight: 500;
    }
    h1 {
      margin: 0;
      flex: none;
      font-size: 20px;
      line-height: 1.4;
      letter-spacing: 0.12em;
    }
    .strip { display: grid; gap: 10px; margin-top: 14px; padding-top: 12px; border-top: 1px solid var(--line); }
    .date-line { display: grid; grid-template-columns: minmax(0, 1fr) minmax(168px, 46%); align-items: center; gap: 12px; }
    .sky-line { display: grid; grid-template-columns: 1fr; align-items: start; gap: 12px; }
    .when { display: flex; align-items: center; gap: 12px; min-width: 0; margin: 0; }
    .cal {
      width: 86px;
      height: 108px;
      flex: none;
      display: flex;
      flex-direction: column;
      background: #fff;
      border: 1px solid #5c342c;
      box-shadow: inset 0 0 0 3px #fff, inset 0 0 0 4px #9c3b32;
      color: #1c1c1c;
    }
    .cal-band {
      height: 24px;
      background: #9c3b32;
      color: #f8efd4;
      text-align: center;
      font-family: var(--serif);
      font-size: 12px;
      letter-spacing: 0.14em;
      line-height: 24px;
    }
    .cal.holiday .big-day { color: #9c3b32; }
    .date-copy { display: grid; gap: 2px; min-width: 0; }
    .clock-card { display: flex; align-items: stretch; margin: 0; min-width: 0; }
    .daily-quote {
      margin: 4px 0 0;
      padding: 14px 18px 16px;
      text-align: center;
      background: #fffdf8;
      border: 1px solid #6e5b4c;
      box-shadow: inset 0 0 0 3px #fffdf8, inset 0 0 0 4px #c4a574;
    }
    .quote-kicker {
      display: block;
      color: var(--muted);
      font-size: 11px;
      letter-spacing: 0.2em;
    }
    .quote-line {
      display: block;
      margin-top: 3px;
      color: var(--title);
      font-size: 13px;
      line-height: 1.55;
    }
    .quote-who {
      display: block;
      margin-top: 2px;
      color: var(--seal);
      font-size: 11px;
      letter-spacing: 0.08em;
    }
    .quote-who:empty { display: none; }
    .quote-note {
      display: block;
      max-width: 28em;
      margin: 4px auto 0;
      color: var(--ink);
      font-size: 12px;
      line-height: 1.6;
    }
    .sky-card { display: flex; align-items: center; gap: 6px; margin: 0; min-width: 0; width: 100%; }
    .sky-copy { display: grid; gap: 2px; min-width: 0; }
    .big-day {
      flex: 1;
      display: flex;
      align-items: center;
      justify-content: center;
      color: #1e7a45;
      font-family: var(--serif);
      font-size: 56px;
      font-weight: 700;
      line-height: 1;
    }
    .solar, .lunar, .holiday, .clock-label, .sky-note { margin: 0; }
    .solar { font-family: var(--serif); font-size: 15px; font-weight: 500; color: var(--title); }
    .lunar, .holiday, .clock-label, .sky-note, .source-note { color: var(--ink); font-size: 14px; }
    .holiday.on { color: var(--seal); }
    .flipclock { display: flex; align-items: stretch; gap: 4px; width: 100%; }
    .digit {
      flex: 1 1 0;
      width: auto;
      min-width: 0;
      height: 108px;
      position: relative;
      color: #f7f4ee;
      font-family: var(--serif);
      font-size: 60px;
      font-weight: 700;
      background: #2c2c2c;
      border-radius: 2px;
      overflow: hidden;
    }
    .digit .top, .digit .bottom { position: absolute; left: 0; right: 0; height: 50%; overflow: hidden; }
    .digit .top { top: 0; }
    .digit .bottom { bottom: 0; }
    .digit .top span, .digit .bottom span {
      position: absolute; left: 0; width: 100%; height: 108px; line-height: 108px; text-align: center;
    }
    .digit .bottom span { top: -54px; }
    .digit::after {
      content: ""; position: absolute; left: 0; right: 0; top: 53px; height: 1px; background: var(--bg);
    }
    .digit.going { animation: flap .35s ease-in; }
    @keyframes flap {
      0% { transform: rotateX(0); }
      45% { transform: rotateX(-18deg); }
      100% { transform: rotateX(0); }
    }
    .colon { color: var(--seal); font-size: 32px; font-weight: 400; line-height: 1; align-self: center; }
    .player { display: flex; gap: 0; margin: 0; align-items: center; }
    #rate { width: 72px; accent-color: var(--seal); }
    #voiceKind { border: 0; background: transparent; font: inherit; font-size: 12px; color: var(--title); }
    .wicon { position: relative; width: 128px; height: 88px; flex: none; }
    .wicon svg { width: 100%; height: 100%; display: block; }
    .temp {
      position: absolute;
      left: 54%;
      bottom: 10px;
      margin: 0;
      color: #3a3834;
      font-family: var(--serif);
      font-size: 16px;
      font-weight: 700;
      line-height: 1;
      letter-spacing: 0.02em;
      text-shadow: 0 0 4px #fff, 0 0 6px #fff;
    }
    .greet {
      display: block;
      flex: 1 1 0;
      min-width: 0;
      margin: 0;
      overflow: hidden;
      white-space: nowrap;
      color: #5a4636;
      font-family: "Bradley Hand", "Marker Felt", cursive;
      font-size: 22px;
      font-weight: 400;
      letter-spacing: 0.02em;
      line-height: 1.2;
      transform: rotate(-2deg);
    }
    #refresh {
      flex: none;
      margin: 0;
      padding: 0;
      border: 0;
      background: transparent;
      color: var(--seal);
      font: inherit;
      font-size: 12px;
      letter-spacing: 0.16em;
      cursor: pointer;
    }
    #refresh:disabled { color: var(--muted); cursor: default; }
    .sticky {
      position: sticky;
      top: 0;
      z-index: 5;
      padding: 8px 20px 8px;
      background: rgba(246, 243, 236, 0.92);
      backdrop-filter: blur(10px);
    }
    .player { display: flex; gap: 0; margin: 0; align-items: center; }
    .iconbtn {
      width: 22px;
      height: 22px;
      display: inline-flex;
      align-items: center;
      justify-content: center;
      gap: 3px;
      border: 0;
      border-radius: 0;
      background: transparent;
      color: #8d8880;
      padding: 0;
      font: inherit;
      font-size: 11px;
      letter-spacing: 0.04em;
      box-shadow: none;
      cursor: pointer;
    }
    .iconbtn:active { color: var(--title); }
    .iconbtn svg { width: 13px; height: 13px; display: block; flex: none; }
    .iconbtn.on { color: var(--title); }
    .iconbtn.wide { width: auto; height: 22px; padding: 0 2px; }
    .tabs { display: flex; gap: 8px; }
    .tabs a {
      flex: 1;
      text-align: center;
      text-decoration: none;
      color: var(--title);
      background: var(--card);
      border: 1px solid #d9d0c4;
      border-radius: 2px;
      padding: 7px 0;
      font-size: 13px;
      letter-spacing: 0.14em;
    }
    main { padding: 4px 20px max(28px, env(safe-area-inset-bottom)); }
    section { scroll-margin-top: 56px; margin-top: 4px; }
    .section-head {
      display: flex;
      justify-content: space-between;
      align-items: baseline;
      margin: 28px 0 0;
      border-bottom: 1px solid var(--line);
      padding-bottom: 6px;
    }
    .section-head h2 { margin: 0; font-size: 13px; letter-spacing: 0.28em; font-weight: 500; }
    .section-head span { color: var(--muted); font-size: 11px; letter-spacing: 0.08em; }
    .card {
      background: transparent;
      border: 0;
      border-bottom: 1px solid var(--line);
      border-radius: 0;
      padding: 14px 0 12px;
      margin: 0;
    }
    .card-top { display: flex; align-items: center; gap: 8px; }
    .num {
      color: var(--seal);
      font-family: var(--serif);
      font-size: 11px;
      font-weight: 500;
      letter-spacing: 0.08em;
    }
    .origin, .seg, .term { font-weight: 400; }
    .origin {
      margin-left: auto;
      color: var(--muted);
      font-size: 11px;
      text-decoration: none;
      letter-spacing: 0.08em;
      border-bottom: 1px solid var(--line);
    }
    .seg {
      border: 0;
      background: transparent;
      color: var(--muted);
      border-radius: 0;
      font: inherit;
      font-size: 11px;
      letter-spacing: 0.08em;
      padding: 0;
      text-decoration: underline;
      text-underline-offset: 3px;
    }
    .seg.on, .line.on { background: #efeae1; }
    .card h3 { margin: 8px 0 6px; font-size: 16px; font-weight: 700; line-height: 1.55; letter-spacing: 0.02em; }
    .photo {
      display: block;
      width: 100%;
      height: auto;
      border-radius: 2px;
      margin: 6px 0 8px;
      background: #efeae1;
    }
    ul { list-style: none; margin: 0; padding: 0; }
    .line {
      display: grid;
      grid-template-columns: auto 1fr;
      gap: 8px;
      align-items: start;
      margin: 4px 0;
    }
    .line p { margin: 0; font-size: 13.5px; line-height: 1.75; color: var(--ink); }
    .term { color: var(--title); text-underline-offset: 2px; }
    .src { margin: 6px 0 0; color: var(--muted); font-size: 10px; letter-spacing: 0.04em; }
    footer { margin: 20px 0; color: var(--muted); font-size: 10px; letter-spacing: 0.06em; line-height: 1.6; }
    @media (max-width: 640px) {
      .wicon { width: 64px; height: 44px; }
      .temp { left: 54%; bottom: 1px; font-size: 11px; }
      #refresh { letter-spacing: 0.04em; font-size: 11px; }
      .date-line {
        grid-template-columns: minmax(0, 1fr) minmax(132px, 42%);
        align-items: center;
        gap: 8px;
      }
      .when { flex-direction: row; align-items: center; gap: 8px; }
      .cal { width: 64px; height: 78px; }
      .cal-band { height: 18px; font-size: 10px; line-height: 18px; letter-spacing: 0.08em; }
      .big-day { font-size: 32px; }
      .solar { font-size: 13px; }
      .lunar, .holiday { font-size: 12px; }
      .flipclock { display: flex; width: 100%; max-width: none; gap: 3px; }
      .colon { position: static; transform: none; font-size: 16px; z-index: auto; }
      .digit { flex: 1 1 0; width: auto; height: 48px; font-size: 26px; }
      .digit .top span, .digit .bottom span { height: 48px; line-height: 48px; }
      .digit .bottom span { top: -24px; }
      .digit::after { top: 23px; }
      .daily-quote { padding: 10px 12px 12px; }
    }
    @media (min-width: 720px) {
      h1 { font-size: 22px; }
      .card h3 { font-size: 17px; }
      .line p { font-size: 14px; }
    }
  </style>
</head>
<body>
  <header class="board">
    <div class="topbar">
      <div class="brand">
        <div class="sky-card" aria-label="今日天氣">
          <div class="wicon" id="wicon"><span class="temp" id="temp">--°</span></div>
          <span class="greet" id="greet">Happy every day :)</span>
        </div>
      </div>
      <div class="tools">
        <button type="button" id="refresh">更新新聞</button>
        <div class="player">
          <button type="button" class="iconbtn" id="playAll" aria-label="連續播放" title="連續播放">
            <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M8 5v14l11-7z" fill="currentColor"/></svg>
          </button>
          <button type="button" class="iconbtn" id="stop" aria-label="暫停" title="暫停">
            <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M7 5h3.2v14H7zM13.8 5H17v14h-3.2z" fill="currentColor"/></svg>
          </button>
          <button type="button" class="iconbtn on" id="loop" aria-label="循環" aria-pressed="true" title="循環">
            <svg viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"><path d="M17 7H8a4 4 0 0 0-4 4v1"/><path d="M7 17h9a4 4 0 0 0 4-4v-1"/><path d="M14 4l3 3-3 3M10 20l-3-3 3-3"/></svg>
          </button>
          <button type="button" class="iconbtn wide" id="rateBtn" aria-label="語速 正常" title="語速">
            <span id="rateLabel">正常</span>
          </button>
          <button type="button" class="iconbtn" id="voiceBtn" aria-label="聲線 女聲" title="聲線 女聲">
            <svg viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round"><path d="M12 4a3 3 0 0 1 3 3v5a3 3 0 0 1-6 0V7a3 3 0 0 1 3-3z"/><path d="M6 11a6 6 0 0 0 12 0M12 17v3"/></svg>
          </button>
        </div>
      </div>
    </div>
    <div class="strip">
      <div class="date-line">
        <p class="when" aria-label="今日日期">
          <span class="cal" id="calMark">
            <span class="cal-band" id="calHead">黃曆</span>
            <span class="big-day" id="solarDay">--</span>
          </span>
          <span class="date-copy">
            <span class="solar" id="solarText">日期讀取中</span>
            <span class="lunar" id="lunarText"></span>
            <span class="holiday" id="holidayText"></span>
          </span>
        </p>
        <div class="clock-card" aria-label="現在時間">
          <div class="flipclock" id="flipclock">
            <div class="digit" data-place="h0"><span class="top"><span>-</span></span><span class="bottom"><span>-</span></span></div>
            <div class="digit" data-place="h1"><span class="top"><span>-</span></span><span class="bottom"><span>-</span></span></div>
            <div class="colon">:</div>
            <div class="digit" data-place="m0"><span class="top"><span>-</span></span><span class="bottom"><span>-</span></span></div>
            <div class="digit" data-place="m1"><span class="top"><span>-</span></span><span class="bottom"><span>-</span></span></div>
          </div>
        </div>
      </div>
      <p class="daily-quote" id="dailyQuote">
        <span class="quote-kicker" id="quoteKind">隨機一則</span>
        <span class="quote-line" id="quoteLine"></span>
        <span class="quote-who" id="quoteWho"></span>
        <span class="quote-note" id="quoteNote"></span>
      </p>
    </div>
  </header>
  <div class="sticky">
    <nav class="tabs">@@TABS@@</nav>
  </div>
  <main>
    @@BLOCKS@@
    <footer>按「更新新聞」整理最新內容。港聞、中國、國際、財經各 5 則。帶底線的詞可打開相關資料。內容取自香港01。</footer>
  </main>
  <script>
    const baked = @@OUTING@@;
    function hkParts() {
      const fmt = new Intl.DateTimeFormat("en-GB", {
        timeZone: "Asia/Hong_Kong",
        hour: "2-digit",
        minute: "2-digit",
        hourCycle: "h23"
      });
      return Object.fromEntries(fmt.formatToParts(new Date()).map((part) => [part.type, part.value]));
    }
    function paintDigit(place, value, animate) {
      const card = document.querySelector('.digit[data-place="' + place + '"]');
      const top = card.querySelector(".top span");
      const bottom = card.querySelector(".bottom span");
      if (top.textContent === value) return;
      top.textContent = bottom.textContent = value;
      if (animate && top.textContent !== "-") {
        card.classList.remove("going");
        void card.offsetWidth;
        card.classList.add("going");
      }
    }
    function tick() {
      const parts = hkParts();
      const text = parts.hour + parts.minute;
      ["h0", "h1", "m0", "m1"].forEach((place, index) => paintDigit(place, text[index], true));
    }
    tick();
    setInterval(tick, 1000);

    const pieces = [
      { type: "古語", line: "己所不欲，勿施於人。", who: "孔子", note: "自己不想要的事，不要加在別人身上。" },
      { type: "古語", line: "千里之行，始於足下。", who: "老子", note: "再遠的路，也是從腳下第一步開始。" },
      { type: "古語", line: "溫故而知新。", who: "孔子", note: "把舊的再看一遍，會看出新的意思。" },
      { type: "古語", line: "知人者智，自知者明。", who: "老子", note: "了解別人是聰明，了解自己才是明白。" },
      { type: "名句", line: "天生我材必有用。", who: "李白", note: "每個人都有自己的用處。" },
      { type: "名句", line: "會當凌絕頂，一覽眾山小。", who: "杜甫", note: "站到高處，才看得更遠。" },
      { type: "名句", line: "行到水窮處，坐看雲起時。", who: "王維", note: "路走到盡頭，停一停，也會看見新的開始。" },
      { type: "名句", line: "路漫漫其修遠兮，吾將上下而求索。", who: "屈原", note: "路還很長，會一直找下去。" },
      { type: "名人語錄", line: "海納百川，有容乃大。", who: "林則徐", note: "心胸能容不同的人和事，才會變得寬大。" },
      { type: "名人語錄", line: "天下為公。", who: "孫中山", note: "天下是大家的，不是某一個人的。" },
      { type: "名人語錄", line: "非淡泊無以明志。", who: "諸葛亮", note: "不把名利看得太重，志向才會清楚。" },
      { type: "名人語錄", line: "靜以修身，儉以養德。", who: "諸葛亮", note: "安靜能修養自己，節儉能保住品德。" },
      { type: "笑話", line: "老師問：什麼東西越洗越髒？", who: "", note: "同學說：水。" },
      { type: "笑話", line: "小明問：為什麼時鐘一直在走？", who: "", note: "爸爸說：因為它不想遲到。" },
      { type: "笑話", line: "病人說：我一說話就頭痛。", who: "", note: "醫生說：那你先休息。病人說：可是你在問我問題。" },
      { type: "新知識", line: "香港時間比格林尼治時間快 8 小時。", who: "", note: "所以這裡的午夜，倫敦還是下午。" },
      { type: "新知識", line: "章魚有三顆心臟。", who: "", note: "兩顆負責把血送到鰓，一顆負責送到身體其他地方。" },
      { type: "新知識", line: "香蕉長在大型草本植物上，不是樹上。", who: "", note: "看起來像樹，其實是草。" },
      { type: "新知識", line: "蜜蜂跳舞，是在告訴同伴花的方向和距離。", who: "", note: "圈子的角度，對的是太陽的方向。" },
      { type: "全球熱話", live: "world", note: "今日國際新聞裡的一則。" },
      { type: "網上熱話", live: "hk", note: "今日港聞裡的一則。" }
    ];
    function headline(sectionId) {
      const titles = Array.from(document.querySelectorAll("#" + sectionId + " h3"));
      if (!titles.length) return "";
      const node = titles[Math.floor(Math.random() * titles.length)];
      return node.textContent.replace(/\s+/g, " ").trim();
    }
    function showQuote() {
      const types = ["古語", "名句", "名人語錄", "笑話", "新知識", "全球熱話", "網上熱話"];
      let type = types[Math.floor(Math.random() * types.length)];
      const last = sessionStorage.getItem("dailyKind");
      if (types.length > 1 && type === last) type = types[(types.indexOf(type) + 1) % types.length];
      sessionStorage.setItem("dailyKind", type);
      const pool = pieces.filter((item) => item.type === type);
      let item = pool[Math.floor(Math.random() * pool.length)];
      let line = item.line || "";
      let who = item.who || "";
      if (item.live) {
        line = headline(item.live);
        who = "";
        if (!line) {
          item = pieces.find((entry) => entry.type === "古語");
          line = item.line;
          who = item.who;
          type = item.type;
        }
      }
      document.getElementById("quoteKind").textContent = type;
      document.getElementById("quoteLine").textContent = line;
      document.getElementById("quoteWho").textContent = who;
      document.getElementById("quoteNote").textContent = item.note;
    }
    showQuote();

    function showOuting(info) {
      if (!info || info.error) return;
      document.getElementById("solarDay").textContent = info.day;
      document.getElementById("calHead").textContent = (info.lunar || "").replace("農曆", "");
      document.getElementById("solarText").textContent = info.solar + " " + info.weekday;
      document.getElementById("lunarText").textContent = info.lunar + " · " + info.zodiac;
      const holiday = document.getElementById("holidayText");
      holiday.textContent = info.holiday;
      const isHoliday = info.weekday === "星期六" || info.weekday === "星期日" || (Boolean(info.holiday) && info.holiday !== "今日沒有特別節日");
      holiday.classList.toggle("on", Boolean(info.holiday) && info.holiday !== "今日沒有特別節日");
      document.getElementById("calMark").classList.toggle("holiday", isHoliday);
      document.getElementById("temp").textContent = info.temp + "°";
      const iconBox = document.getElementById("wicon");
      const temp = document.getElementById("temp");
      iconBox.innerHTML = skyDrawing(info.icon);
      iconBox.appendChild(temp);
    }

    function skyDrawing(icon) {
      const sun = icon === 50 || icon === 51 || icon === 77 || icon === 81 || icon === 90 || icon === 91;
      const peek = icon === 52 || icon === 53 || icon === 54;
      const rain = icon === 53 || icon === 54 || icon === 62 || icon === 63 || icon === 64 || icon === 65 || icon === 82;
      const heavy = icon === 64 || icon === 65;
      const cloud = peek || icon === 51 || (icon >= 60 && icon <= 65) || icon === 76 || icon === 82;
      const bolt = icon === 65;
      const wind = icon === 80 || icon === 92 || icon === 93;
      const fog = icon === 83 || icon === 84 || icon === 85;
      const defs = `
        <defs>
          <filter id="wash" x="-40%" y="-40%" width="180%" height="180%">
            <feTurbulence type="fractalNoise" baseFrequency="0.012 0.02" numOctaves="2" seed="6" result="grain"/>
            <feDisplacementMap in="SourceGraphic" in2="grain" scale="8"/>
            <feGaussianBlur stdDeviation="0.8"/>
          </filter>
          <radialGradient id="sunglow" cx="34%" cy="32%" r="70%">
            <stop offset="0" stop-color="#fff7df"/>
            <stop offset="0.38" stop-color="#f8c56a"/>
            <stop offset="0.78" stop-color="#f09a62"/>
            <stop offset="1" stop-color="#e07a8a" stop-opacity="0.15"/>
          </radialGradient>
        </defs>`;
      const face = (cx, cy, s) => `
        <g>
          <ellipse cx="${cx - 11 * s}" cy="${cy + 4 * s}" rx="${5 * s}" ry="${3 * s}" fill="#f3a0a6" opacity="0.9"/>
          <ellipse cx="${cx + 11 * s}" cy="${cy + 4 * s}" rx="${5 * s}" ry="${3 * s}" fill="#f3a0a6" opacity="0.9"/>
          <circle cx="${cx - 6 * s}" cy="${cy - 1 * s}" r="${2.1 * s}" fill="#c45b4e"/>
          <circle cx="${cx + 6 * s}" cy="${cy - 1 * s}" r="${2.1 * s}" fill="#c45b4e"/>
          <path d="M${cx - 5 * s} ${cy + 6 * s} q ${5 * s} ${5 * s} ${10 * s} 0" fill="none" stroke="#c45b4e" stroke-width="${1.7 * s}" stroke-linecap="round"/>
        </g>`;
      const rays = (cx, cy, r) => {
        let marks = "";
        for (let i = 0; i < 8; i += 1) {
          const angle = (Math.PI / 4) * i;
          const x = cx + Math.cos(angle) * (r + 14);
          const y = cy + Math.sin(angle) * (r + 12);
          marks += `<ellipse cx="${x.toFixed(1)}" cy="${y.toFixed(1)}" rx="8" ry="3.4" fill="#f6c98a" opacity="0.7" transform="rotate(${(i * 45).toFixed(0)} ${x.toFixed(1)} ${y.toFixed(1)})"/>`;
        }
        return `<g filter="url(#wash)">${marks}</g>`;
      };
      const sunWash = (cx, cy, r, withRays) => `
        ${withRays ? rays(cx, cy, r) : ""}
        <g filter="url(#wash)">
          <circle cx="${cx + r * 0.12}" cy="${cy + r * 0.16}" r="${r * 1.05}" fill="#f4b7b0" opacity="0.35"/>
          <circle cx="${cx}" cy="${cy}" r="${r}" fill="url(#sunglow)"/>
          <circle cx="${cx - r * 0.22}" cy="${cy - r * 0.24}" r="${r * 0.36}" fill="#fff6dc" opacity="0.8"/>
        </g>
        ${face(cx, cy, r / 34)}`;
      const cloudWash = (cx, cy, s) => `
        <g filter="url(#wash)">
          <ellipse cx="${cx + 6 * s}" cy="${cy + 16 * s}" rx="${62 * s}" ry="${28 * s}" fill="#a9c6dc" opacity="0.38"/>
          <ellipse cx="${cx - 34 * s}" cy="${cy + 2 * s}" rx="${28 * s}" ry="${24 * s}" fill="#e7f2f8"/>
          <ellipse cx="${cx - 4 * s}" cy="${cy - 16 * s}" rx="${34 * s}" ry="${28 * s}" fill="#fff"/>
          <ellipse cx="${cx + 32 * s}" cy="${cy - 2 * s}" rx="${30 * s}" ry="${24 * s}" fill="#d7e8f3"/>
          <ellipse cx="${cx + 8 * s}" cy="${cy + 8 * s}" rx="${48 * s}" ry="${22 * s}" fill="#f7fbfe"/>
          <ellipse cx="${cx + 22 * s}" cy="${cy + 2 * s}" rx="${12 * s}" ry="${7 * s}" fill="#f6b7c0" opacity="0.7"/>
        </g>`;
      const drop = (x, y, s) => `
        <g filter="url(#wash)">
          <path d="M${x} ${y - 8 * s} c ${4 * s} ${6 * s} ${5 * s} ${10 * s} 0 ${14 * s} c ${-5 * s} ${-4 * s} ${-4 * s} ${-8 * s} 0 ${-14 * s}z" fill="#7eb6d8" opacity="0.78"/>
          <ellipse cx="${x - 1.4 * s}" cy="${y - 1 * s}" rx="${1.3 * s}" ry="${2 * s}" fill="#fff" opacity="0.75"/>
        </g>`;
      const rainWash = heavy
        ? [0, 1, 2, 3, 4].map((n) => drop(48 + n * 28, 112 + (n % 2) * 8, 1)).join("")
        : [0, 1, 2].map((n) => drop(70 + n * 32, 114 + n * 3, 0.9)).join("");
      const boltWash = `<g filter="url(#wash)"><path d="M126 70l-14 22h9l-16 28 26-32h-11z" fill="#f0b15a" opacity="0.85"/></g>`;
      const windWash = `<g filter="url(#wash)" fill="none" stroke="#8fb4cc" stroke-width="8" stroke-linecap="round" opacity="0.7"><path d="M24 48c40-18 78-4 112 10"/><path d="M16 78c52-12 86 8 132-6"/><path d="M36 108c40 12 74 0 100-14"/></g>`;
      const fogWash = `<g filter="url(#wash)">${[40, 64, 88, 112].map((y, n) => `<ellipse cx="${108 + (n % 2) * 10}" cy="${y}" rx="${78 - n * 6}" ry="10" fill="#d5e0ea" opacity="0.55"/>`).join("")}</g>`;
      let body = "";
      if (fog) body = fogWash;
      else if (wind && !cloud && !sun) body = cloudWash(150, 46, 0.55) + windWash;
      else {
        if (sun && !cloud) body += sunWash(108, 74, 46, true);
        if (peek || (sun && cloud)) body += sunWash(64, 62, 36, false);
        if (cloud) body += cloudWash(128, 78, 1);
        if (rain) body += rainWash;
        if (bolt) body += boltWash;
        if (wind) body += windWash;
        if (!body) body = cloudWash(110, 74, 1.05);
      }
      return `<svg viewBox="0 0 220 150" aria-hidden="true">${defs}${body}</svg>`;
    }

    const greetings = ["Happy every day :)", "Lucky every day :)", "Healthy every day :)", "Prosper every day :)", "Full of love :)", "Peace every day :)", "Beautiful every day :)", "Love every day :)"];
    const greetEl = document.getElementById("greet");
    function fitGreet() {
      if (!greetEl || greetEl.clientWidth < 8) return;
      let low = 10;
      let high = 22;
      let best = 10;
      for (let step = 0; step < 8; step += 1) {
        const size = (low + high) / 2;
        greetEl.style.fontSize = size + "px";
        if (greetEl.scrollWidth <= greetEl.clientWidth + 1) {
          best = size;
          low = size;
        } else {
          high = size;
        }
      }
      let size = Math.round(best * 2) / 2;
      greetEl.style.fontSize = size + "px";
      while (size > 8 && greetEl.scrollWidth > greetEl.clientWidth + 1) {
        size -= 0.5;
        greetEl.style.fontSize = size + "px";
      }
    }
    greetEl.textContent = greetings[Math.floor(Math.random() * greetings.length)];
    fitGreet();
    requestAnimationFrame(fitGreet);
    window.addEventListener("resize", fitGreet);

    showOuting(baked);
    fetch("/outing.json").then((response) => response.json()).then(showOuting).catch(() => {});

    const refreshBtn = document.getElementById("refresh");
    const onHomeMac = location.hostname === "localhost" || location.hostname === "127.0.0.1" || location.hostname.endsWith(".local") || /^\d{1,3}(\.\d{1,3}){3}$/.test(location.hostname);
    if (!onHomeMac) refreshBtn.remove();
    else refreshBtn.addEventListener("click", async () => {
      const button = document.getElementById("refresh");
      button.disabled = true;
      button.textContent = "更新中";
      try {
        const response = await fetch("/refresh", { method: "POST" });
        if (!response.ok) throw new Error("fail");
        location.reload();
      } catch (error) {
        button.disabled = false;
        button.textContent = "再試一次";
      }
    });

    const buttons = Array.from(document.querySelectorAll(".seg"));
    const playAll = document.getElementById("playAll");
    const stopBtn = document.getElementById("stop");
    const loopBtn = document.getElementById("loop");
    let loopOn = true;
    let speedIndex = 1;
    let voiceKind = "female";
    const speeds = [0.8, 1, 1.2];
    const speedNames = ["慢", "正常", "快"];
    let cursor = 0;
    let mode = "idle";
    let keepAlive = 0;

    function chosenVoice() {
      const kind = voiceKind;
      const voices = speechSynthesis.getVoices();
      const chinese = voices.filter((voice) => /zh|yue/i.test(voice.lang));
      const pool = chinese.length ? chinese : voices;
      const male = /eddy|rocko|reed|aaron|daniel|fred|grandpa|albert|bruce|ralph|男/i;
      const female = /sinji|sin-ji|ting|meijia|sandy|shelley|flo|grandma|kathy|samantha|善怡|女/i;
      const wanted = kind === "male" ? male : female;
      return pool.find((voice) => wanted.test(voice.name))
        || pool.find((voice) => (kind === "male" ? male : female).test(voice.name) || (kind === "female" && !male.test(voice.name)))
        || pool[0]
        || null;
    }
    function prepare(utterance) {
      const voice = chosenVoice();
      if (voice) {
        utterance.voice = voice;
        utterance.lang = voice.lang;
      } else {
        utterance.lang = "zh-HK";
      }
      utterance.rate = speeds[speedIndex];
    }
    loopBtn.addEventListener("click", () => {
      loopOn = !loopOn;
      loopBtn.classList.toggle("on", loopOn);
      loopBtn.setAttribute("aria-pressed", loopOn ? "true" : "false");
    });
    document.getElementById("rateBtn").addEventListener("click", () => {
      speedIndex = (speedIndex + 1) % speeds.length;
      document.getElementById("rateLabel").textContent = speedNames[speedIndex];
      document.getElementById("rateBtn").setAttribute("aria-label", "語速 " + speedNames[speedIndex]);
    });
    document.getElementById("voiceBtn").addEventListener("click", () => {
      voiceKind = voiceKind === "female" ? "male" : "female";
      const label = voiceKind === "female" ? "聲線 女聲" : "聲線 男聲";
      const button = document.getElementById("voiceBtn");
      button.setAttribute("aria-label", label);
      button.title = label;
    });

    function clearOn() {
      buttons.forEach((button) => {
        button.classList.remove("on");
        button.closest(".line")?.classList.remove("on");
      });
    }

    function stop() {
      mode = "idle";
      clearOn();
      window.clearInterval(keepAlive);
      if (window.speechSynthesis) speechSynthesis.cancel();
    }

    function sayBridge(text, done) {
      const utterance = new SpeechSynthesisUtterance(text);
      prepare(utterance);
      utterance.onend = done;
      speechSynthesis.speak(utterance);
    }

    function goNext(current, nextIndex) {
      const sameStory = current.dataset.story && current.dataset.story === buttons[nextIndex].dataset.story;
      if (sameStory) {
        speak(nextIndex, true);
        return;
      }
      clearOn();
      sayBridge("下一則新聞", () => {
        if (mode === "all") speak(nextIndex, true);
      });
    }

    function speak(index, chained) {
      if (!window.speechSynthesis) {
        playAll.setAttribute("aria-label", "此瀏覽器不能朗讀");
        return;
      }
      if (!chained) speechSynthesis.cancel();
      cursor = index;
      clearOn();
      const button = buttons[index];
      button.classList.add("on");
      button.closest(".line")?.classList.add("on");
      button.scrollIntoView({ block: "center", behavior: "smooth" });
      const utterance = new SpeechSynthesisUtterance(button.dataset.say || "");
      prepare(utterance);
      utterance.onend = () => {
        if (mode !== "all") {
          stop();
          return;
        }
        const next = index + 1;
        if (next < buttons.length) goNext(button, next);
        else if (loopOn) goNext(button, 0);
        else stop();
      };
      speechSynthesis.speak(utterance);
      window.clearInterval(keepAlive);
      keepAlive = window.setInterval(() => {
        if (speechSynthesis.speaking && !speechSynthesis.paused) speechSynthesis.resume();
      }, 8000);
    }

    playAll.addEventListener("click", () => {
      mode = "all";
      speak(0);
    });
    stopBtn.addEventListener("click", stop);
    buttons.forEach((button, index) => {
      button.addEventListener("click", () => {
        mode = "one";
        speak(index);
      });
    });
    if (window.speechSynthesis) speechSynthesis.onvoiceschanged = () => chosenVoice();
  </script>
</body>
</html>
"""


def main() -> int:
    now = datetime.now(TZ)
    sections = []
    for label, key, url, prefer in FEEDS:
        sections.append((label, key, load_section(label, url, prefer)))
    page = render(sections, now)
    written: list[str] = []
    for path in OUTS:
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(page, encoding="utf-8")
            written.append(str(path))
        except OSError as error:
            if path == OUTS[0]:
                raise
            print(f"略過 {path}：{error}", file=sys.stderr)
    print(f"已更新 {'、'.join(written)}（{now.strftime('%Y-%m-%d %H:%M')}）")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as error:
        print(f"更新失敗：{error}", file=sys.stderr)
        raise SystemExit(1)
