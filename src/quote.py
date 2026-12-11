"""1日1言(名言・格言・四字熟語)。

config/quotes.yaml の実在ストックから、その日のニュースの空気も見つつ1件を選ぶだけで、
その場でAIに新しく言葉を作らせることはしない(出典の正確性を保証するための設計)。
"""
from __future__ import annotations

import json
import os
import re
from pathlib import Path

import requests

API_URL = "https://api.anthropic.com/v1/messages"
HISTORY_DAYS = 30

SYSTEM = """あなたは「AIニュースピック」の「今日の一言」を選ぶ役割です。

渡されるのは、選べる候補のリスト(id・言葉・出典・意味)と、今日のニュースの見出し一覧です。
候補の中から、今日のニュースの空気や、何かに行き詰まって探している読者の背中を
少しでも押せそうかという観点で、最も合うものを1つだけ選んでください。

やってはいけないこと:
- 候補リストにない言葉を作ること・選ぶこと
- 複数選ぶこと

出力はJSONのみ。前置きやコードブロックは付けない:
{"id": "候補の中のid"}"""


def _call(candidates: list[dict], headlines: list[str], model: str) -> str:
    key = os.environ["ANTHROPIC_API_KEY"]
    candidate_text = "\n".join(
        f"- id={c['id']} 言葉:{c['text']} 出典:{c['source']} 意味:{c['meaning']}" for c in candidates
    )
    headline_text = "\n".join(f"- {h}" for h in headlines) or "(今日は特筆すべきニュースなし)"
    prompt = f"候補:\n{candidate_text}\n\n今日のニュース見出し:\n{headline_text}"
    r = requests.post(
        API_URL,
        headers={"x-api-key": key, "anthropic-version": "2023-06-01", "content-type": "application/json"},
        json={
            "model": model,
            "max_tokens": 200,
            "system": SYSTEM,
            "messages": [{"role": "user", "content": prompt}],
        },
        timeout=30,
    )
    r.raise_for_status()
    return "".join(b.get("text", "") for b in r.json()["content"] if b.get("type") == "text")


def _parse(text: str) -> dict:
    text = re.sub(r"```(?:json)?", "", text).strip()
    m = re.search(r"\{.*\}", text, re.S)
    return json.loads(m.group(0)) if m else {}


def _recent_ids(quotes_dir: Path, days: int) -> set[str]:
    ids = set()
    if not quotes_dir.exists():
        return ids
    for f in sorted(quotes_dir.glob("*.json"), reverse=True)[:days]:
        try:
            data = json.loads(f.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            continue
        if data.get("id"):
            ids.add(data["id"])
    return ids


def select(cfg: dict, today: str, headlines: list[str], quotes_dir: Path) -> dict | None:
    """当日分を選び、quotes_dir/{today}.json に保存して返す。失敗時はNoneを返し、例外は投げない。"""
    today_path = quotes_dir / f"{today}.json"
    if today_path.exists():
        try:
            return json.loads(today_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            pass  # 壊れていた場合だけ選び直す

    stock = [q for q in cfg.get("quotes", []) if q.get("text") and q.get("source")]
    if not stock:
        return None

    recent = _recent_ids(quotes_dir, HISTORY_DAYS)
    candidates = [q for q in stock if q["id"] not in recent] or stock  # 全件使用済みなら制限を外す

    try:
        raw = _call(candidates, headlines, cfg["ai"]["model"])
        picked_id = _parse(raw).get("id")
    except (requests.RequestException, json.JSONDecodeError, KeyError):
        return None

    match = next((q for q in candidates if q["id"] == picked_id), None)
    if not match:
        return None

    result = {**match, "date": today}
    quotes_dir.mkdir(parents=True, exist_ok=True)
    today_path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    return result
