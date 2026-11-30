"""Rebuild index.html: today's brief at the top + archive list of all briefs.

Usage: python3 scripts/build_index.py
Reads latest.json (date/title/summary/url) and briefs/*.html.
"""
import html
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BRIEFS = ROOT / "briefs"
WEEKDAYS = "월화수목금토일"


def label(stem):
    from datetime import date
    y, m, d = map(int, stem.split("-"))
    return f"{y}.{m:02d}.{d:02d} ({WEEKDAYS[date(y, m, d).weekday()]})"


def main():
    latest = json.loads((ROOT / "latest.json").read_text(encoding="utf-8"))
    files = sorted(
        (p for p in BRIEFS.glob("*.html") if re.fullmatch(r"\d{4}-\d{2}-\d{2}", p.stem)),
        reverse=True,
    )
    items = "\n".join(
        f'<li><a href="briefs/{p.name}">{label(p.stem)}</a></li>' for p in files
    )
    page = f"""<!DOCTYPE html>
<html lang="ko"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Daily Brief</title>
<style>
body{{font-family:-apple-system,'Apple SD Gothic Neo','Malgun Gothic',sans-serif;max-width:680px;margin:0 auto;padding:24px 18px;color:#1f2328;line-height:1.65;font-size:14px}}
h1{{font-size:20px;margin:0 0 4px}} .sub{{color:#656d76;font-size:13px;margin-bottom:22px}}
.today{{display:block;background:#f6f8fa;border-left:4px solid #0969da;border-radius:6px;padding:16px 18px;text-decoration:none;color:inherit;margin-bottom:28px}}
.today b{{font-size:15px}} .go{{display:inline-block;margin-top:10px;color:#0969da;font-weight:600}}
.mapl{{display:block;border:1px solid #d0d7de;border-radius:6px;padding:10px 14px;margin:-14px 0 28px;color:#0969da;text-decoration:none;font-weight:600}}
h2{{font-size:15px;border-bottom:2px solid #d0d7de;padding-bottom:4px}}
ul{{list-style:none;padding:0}} li{{padding:8px 0;border-bottom:1px solid #eaeef2}} a{{color:#0969da}}
</style></head><body>
<h1>📊 Daily Brief</h1>
<div class="sub">매일 아침 7:30 · 거시경제 · 금융시장 · 기업·산업 핵심 뉴스</div>
<a class="today" href="briefs/{html.escape(latest['date'])}.html">
<b>{html.escape(latest['title'])}</b><br>{html.escape(latest['summary'])}<br>
<span class="go">오늘 브리핑 읽기 →</span></a>
<a class="mapl" href="market-map.html">[Stock Mkt Treemap] KOSPI · KOSDAQ · S&amp;P 500 · Nasdaq-100 →</a>
<h2>지난 브리핑</h2>
<ul>
{items}
</ul>
</body></html>
"""
    (ROOT / "index.html").write_text(page, encoding="utf-8")
    print(f"index.html rebuilt with {len(files)} briefs")


if __name__ == "__main__":
    main()
