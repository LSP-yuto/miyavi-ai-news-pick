"""data/items/*.json から静的サイト(site/)を生成する。"""
from __future__ import annotations

import json
import shutil
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, select_autoescape

ROOT = Path(__file__).resolve().parent.parent
WEEK = "月火水木金土日"
JST = timezone(timedelta(hours=9))


def _label(d: str) -> str:
    y, m, dd = map(int, d.split("-"))
    return f"{m}月{dd}日({WEEK[date(y, m, dd).weekday()]})"


def _load_days(items_dir: Path) -> list[dict]:
    days = []
    for f in sorted(items_dir.glob("*.json"), reverse=True):
        items = json.loads(f.read_text(encoding="utf-8"))
        if items:
            items.sort(key=lambda x: x.get("importance", 0), reverse=True)
            days.append({"date": f.stem, "label": _label(f.stem), "items": items})
    return days


def _pick_quiet_message(messages: list[str], today: str) -> str:
    """何もなかった日のMiyavi紹介文を、日付で順番に回す(連日同じにならないよう決定的に選ぶ)。"""
    if not messages:
        return ""
    y, m, dd = map(int, today.split("-"))
    return messages[date(y, m, dd).toordinal() % len(messages)]


def _load_quote(quotes_dir: Path, today: str) -> dict | None:
    f = quotes_dir / f"{today}.json"
    if not f.exists():
        return None
    try:
        data = json.loads(f.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return None
    if not data.get("text") or not data.get("source") or not data.get("meaning"):
        return None  # 本文・出典・意味のいずれかが欠けていたら表示しない
    return data


def build(cfg: dict, items_dir: Path | None = None, out_dir: Path | None = None,
          quotes_dir: Path | None = None) -> None:
    items_dir = items_dir or ROOT / "data" / "items"
    quotes_dir = quotes_dir or ROOT / "data" / "quotes"
    out = out_dir or ROOT / "site"
    if out.exists():
        shutil.rmtree(out)
    (out / "archive").mkdir(parents=True)

    env = Environment(loader=FileSystemLoader(ROOT / "templates"), autoescape=select_autoescape(["html"]))
    tpl = env.get_template("page.html")
    site = cfg["site"]
    glossary = sorted(cfg.get("glossary", []), key=lambda g: g["term"])
    days = _load_days(items_dir)

    today_str = datetime.now(JST).strftime("%Y-%m-%d")
    quiet_today = not days or days[0]["date"] != today_str
    quote = _load_quote(quotes_dir, today_str)
    quiet_message = _pick_quiet_message(site.get("quiet_day_messages", []), today_str) if quiet_today else ""

    top = days[: site["top_days"]]
    if not quiet_today:
        n = top[0]["items"].__len__()
        hero_title, hero_text = top[0]["label"], f"今朝のピックは{n}件です。{site['description']}"
    elif days:
        # 今日は基準を満たすニュースが無かった日。見出しは「今日」の日付のまま進めて、
        # 自動実行が止まっていないことを示す(下に直近の有効なピックは引き続き表示する)
        hero_title = _label(today_str)
        hero_text = "今日はAI業界で、基準を満たす新しい動きがありませんでした。"
    else:
        hero_title, hero_text = site["title"], site["description"]
    (out / "index.html").write_text(tpl.render(
        mode="top", site=site, root="", page_title=site["title"], glossary=glossary,
        hero_title=hero_title, hero_text=hero_text, days=top, quiet_today=quiet_today,
        quote=quote, quiet_message=quiet_message), encoding="utf-8")

    for d in days:
        (out / "archive" / f"{d['date']}.html").write_text(tpl.render(
            mode="day", site=site, root="../", page_title=f"{d['label']}のピック | {site['title']}", glossary=glossary,
            hero_title=d["label"], hero_text=f"この日のピックは{len(d['items'])}件です。", days=[d]),
            encoding="utf-8")

    (out / "archive" / "index.html").write_text(tpl.render(
        mode="archive_index", site=site, root="../", page_title=f"過去のピック | {site['title']}",
        dates=[{"file": f"{d['date']}.html", "label": d["label"], "count": len(d["items"])} for d in days]),
        encoding="utf-8")
    (out / ".nojekyll").write_text("")
    print(f"[build] {len(days)}日分のページを生成しました → {out}")
