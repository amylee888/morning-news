#!/usr/bin/env python3
"""在區網提供晨間新聞頁，並即時整理出門前要看的天氣。"""

import json
import re
import subprocess
import sys
import threading
import time
import urllib.parse
import urllib.request
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from zoneinfo import ZoneInfo

from zhdate import ZhDate

ROOT = Path(__file__).resolve().parent
PORT = 8787
INDEX = ROOT / "index.html"
ICON = ROOT / "favicon.svg"
HAND = ROOT / "fonts" / "ZhiMangXing-Regular.ttf"
TZ = ZoneInfo("Asia/Hong_Kong")
HKO = "https://data.weather.gov.hk/weatherAPI/opendata/weather.php?lang=tc&dataType="
CACHE: dict[str, object] = {"at": 0.0, "body": b""}
REFRESH_LOCK = threading.Lock()

ICONS = {
    50: "陽光充沛",
    51: "間有陽光",
    52: "短暫陽光",
    53: "間有陽光，有幾陣驟雨",
    54: "短暫陽光，有驟雨",
    60: "多雲",
    61: "密雲",
    62: "微雨",
    63: "有雨",
    64: "大雨",
    65: "雷暴",
    76: "大致多雲",
    77: "天色大致良好",
    80: "大風",
    81: "乾燥",
    82: "潮濕",
    83: "有霧",
    84: "薄霧",
    85: "煙霞",
    90: "炎熱",
    91: "暖",
    92: "清涼",
    93: "寒冷",
}
SOLAR_HOLIDAYS = {
    (1, 1): "元旦",
    (2, 14): "情人節",
    (3, 8): "國際婦女節",
    (5, 1): "勞動節",
    (7, 1): "香港特別行政區成立紀念日",
    (10, 1): "國慶日",
    (12, 24): "平安夜",
    (12, 25): "聖誕節",
    (12, 31): "公曆除夕",
}
LUNAR_HOLIDAYS = {
    (1, 1): "農曆新年",
    (1, 2): "農曆年初二",
    (1, 3): "農曆年初三",
    (1, 15): "元宵節",
    (4, 8): "佛誕",
    (5, 5): "端午節",
    (7, 7): "七夕",
    (7, 15): "中元節",
    (8, 15): "中秋節",
    (9, 9): "重陽節",
    (12, 8): "臘八節",
    (12, 23): "小年",
}
ZODIAC = "鼠牛虎兔龍蛇馬羊猴雞狗豬"
STEMS = "甲乙丙丁戊己庚辛壬癸"
BRANCHES = "子丑寅卯辰巳午未申酉戌亥"
MONTHS = ["正", "二", "三", "四", "五", "六", "七", "八", "九", "十", "十一", "十二"]


def hko(kind: str) -> dict:
    request = urllib.request.Request(HKO + kind, headers={"User-Agent": "AmyMorningNews/1.0"})
    with urllib.request.urlopen(request, timeout=12) as response:
        return json.loads(response.read().decode())


def lunar_day(number: int) -> str:
    digits = "十一二三四五六七八九"
    if number <= 10:
        return "初" + ("十" if number == 10 else digits[number])
    if number < 20:
        return "十" + digits[number - 10]
    if number == 20:
        return "二十"
    if number < 30:
        return "廿" + digits[number - 20]
    return "三十"


def calendar_today(now: datetime) -> dict[str, str]:
    lunar = ZhDate.from_datetime(now.replace(tzinfo=None))
    month = MONTHS[lunar.lunar_month - 1]
    if lunar.leap_month:
        month = "閏" + month
    holidays = []
    solar = SOLAR_HOLIDAYS.get((now.month, now.day))
    if solar:
        holidays.append(solar)
    lunar_name = LUNAR_HOLIDAYS.get((lunar.lunar_month, lunar.lunar_day))
    if lunar_name:
        holidays.append(lunar_name)
    last_day = 30 if ZhDate.validate(lunar.lunar_year, 12, 30, False) else 29
    if lunar.lunar_month == 12 and lunar.lunar_day == last_day and not lunar.leap_month:
        holidays.append("農曆除夕")
    weekdays = "一二三四五六日"
    return {
        "day": str(now.day),
        "solar": f"{now.year}年{now.month}月",
        "weekday": f"星期{weekdays[now.weekday()]}",
        "lunar": f"農曆{month}月{lunar_day(lunar.lunar_day)}",
        "zodiac": f"{ZODIAC[(lunar.lunar_year - 4) % 12]}年",
        "ganzhi": STEMS[(lunar.lunar_year - 4) % 10] + BRANCHES[(lunar.lunar_year - 4) % 12],
        "holiday": "、".join(holidays) if holidays else "今日沒有特別節日",
    }


def outing() -> dict:
    now = datetime.now(TZ)
    current = hko("rhrread")
    forecast = hko("flw")
    try:
        warnings = hko("warnsum")
    except Exception:
        warnings = {}
    temp = next(item["value"] for item in current["temperature"]["data"] if item["place"] == "香港天文台")
    humidity = current["humidity"]["data"][0]["value"]
    icon = int(current.get("icon", [60])[0])
    weather = ICONS.get(icon, "多雲")
    uv_data = (current.get("uvindex") or {}).get("data") or []
    uv = uv_data[0]["desc"] if uv_data else "而家沒有數據"
    rains = [item.get("max") or 0 for item in current.get("rainfall", {}).get("data", [])]
    max_rain = max(rains) if rains else 0
    desc = forecast.get("forecastDesc") or ""
    sentences = [part for part in re.split(r"[。]", desc) if part]
    wind = next((part + "。" for part in sentences if "風" in part), "風向暫時沒有數據。")
    sky_line = "。".join(part for part in sentences if "風" not in part)
    if sky_line:
        sky_line += "。"
    mentions_rain = any(word in desc or word in weather for word in ("雨", "驟雨", "雷暴"))
    if max_rain >= 10 or any(word in weather for word in ("大雨", "雷暴")):
        rain = "而家有雨，出門一定要帶遮。"
        umbrella = True
    elif max_rain > 0 or "微雨" in weather:
        rain = "而家有微雨，帶遮再出門。"
        umbrella = True
    elif mentions_rain:
        rain = "而家未見落雨，不過今日可能有微雨，帶把遮比較穩陣。"
        umbrella = True
    else:
        rain = "今日看來不用帶遮。"
        umbrella = False
    warning_names = [item.get("name") for item in warnings.values() if isinstance(item, dict) and item.get("name")]
    warning = "、".join(warning_names) if warning_names else "沒有天氣警告"
    if temp >= 28:
        wear = "天氣熱，穿薄衫，記得飲水。"
    elif temp >= 23:
        wear = "天氣暖，薄衫或薄外套就可以。"
    elif temp >= 18:
        wear = "有少少涼，加件薄外套。"
    else:
        wear = "天氣涼，穿暖一點再出門。"
    if isinstance(uv, str) and uv in ("高", "甚高", "極高"):
        wear += "紫外線強，塗防曬。"
    if umbrella:
        wear += "記得帶遮。"
    payload = calendar_today(now)
    payload.update(
        {
            "temp": temp,
            "weather": weather,
            "icon": icon,
            "humidity": humidity,
            "uv": uv,
            "rain": rain,
            "warning": warning,
            "wind": wind,
            "sky": sky_line,
            "outlook": forecast.get("outlook") or "",
            "tip": wear,
            "updated": now.strftime("%H:%M"),
        }
    )
    return payload


class Handler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        self._handle(write_body=True)

    def do_HEAD(self) -> None:
        self._handle(write_body=False)

    def do_POST(self) -> None:
        path = urllib.parse.unquote(urllib.parse.urlparse(self.path).path)
        if path == "/refresh":
            self._refresh()
            return
        self.send_response(302)
        self.send_header("Location", "/")
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()

    def _refresh(self) -> None:
        if not REFRESH_LOCK.acquire(blocking=False):
            self._bytes(b'{"ok":false}', "application/json; charset=utf-8", True, 409)
            return
        try:
            subprocess.run(
                [sys.executable, str(ROOT / "update_news.py")],
                check=True,
                timeout=120,
                cwd=str(ROOT),
            )
            CACHE["at"] = 0.0
            self._bytes(b'{"ok":true}', "application/json; charset=utf-8", True)
        except Exception as error:
            message = json.dumps({"ok": False, "error": str(error)}, ensure_ascii=False).encode()
            self._bytes(message, "application/json; charset=utf-8", True, 500)
        finally:
            REFRESH_LOCK.release()

    def _handle(self, write_body: bool) -> None:
        path = urllib.parse.unquote(urllib.parse.urlparse(self.path).path)
        if path == "/outing.json":
            self._outing(write_body)
            return
        if path in ("/favicon.ico", "/favicon.svg", "/apple-touch-icon.png", "/apple-touch-icon-precomposed.png"):
            self._send(ICON, "image/svg+xml", write_body)
            return
        if path == "/hand.ttf":
            self._send(HAND, "font/ttf", write_body)
            return
        if path in ("/", "/index.html"):
            self._send(INDEX, "text/html; charset=utf-8", write_body)
            return
        self.send_response(302)
        self.send_header("Location", "/")
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()

    def _outing(self, write_body: bool) -> None:
        now = time.time()
        if now - float(CACHE["at"]) > 600 or not CACHE["body"]:
            try:
                CACHE["body"] = json.dumps(outing(), ensure_ascii=False).encode()
                CACHE["at"] = now
            except Exception as error:
                if not CACHE["body"]:
                    message = json.dumps({"error": str(error)}, ensure_ascii=False).encode()
                    self._bytes(message, "application/json; charset=utf-8", write_body)
                    return
        self._bytes(CACHE["body"], "application/json; charset=utf-8", write_body)  # type: ignore[arg-type]

    def _send(self, file_path: Path, content_type: str, write_body: bool) -> None:
        if not file_path.is_file():
            self.send_error(404, "File not found")
            return
        self._bytes(file_path.read_bytes(), content_type, write_body)

    def _bytes(self, data: bytes, content_type: str, write_body: bool, status: int = 200) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        if write_body:
            self.wfile.write(data)


def main() -> None:
    ThreadingHTTPServer(("0.0.0.0", PORT), Handler).serve_forever()


if __name__ == "__main__":
    main()
