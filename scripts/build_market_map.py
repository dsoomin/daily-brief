"""Build market-map.html: market-cap treemaps for KOSPI, KOSDAQ, S&P 500 and Nasdaq-100.

Box size = market cap, colour = daily change (red up / blue down, Korean convention).
Sources:
  - KOSPI / KOSDAQ: Naver Finance market-cap ranking (finance.naver.com/sise/sise_market_sum.naver)
  - S&P 500 / Nasdaq-100: Yahoo Finance quotes via yfinance (market cap, % change);
    constituent lists from Wikipedia.
If a source fails, the last successful snapshot in data/market/*.json is reused.

Usage: python3 scripts/build_market_map.py            (live fetch; needs internet)
       python3 scripts/build_market_map.py --demo     (fake data, layout test only)
"""
import html
import io
import json
import math
import random
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CACHE = ROOT / "data" / "market"
KST = timezone(timedelta(hours=9))
UA = {"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
                    "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"}

INDEXES = [
    # key, title, top-N shown individually
    ("kospi", "코스피 (KOSPI)", 100),
    ("kosdaq", "코스닥 (KOSDAQ)", 150),
    ("sp500", "S&P 500", 100),
    ("ndx", "나스닥100 (Nasdaq-100)", 120),
]


# ---------------------------------------------------------------- fetchers
def fetch_naver_mobile(market):
    """Fallback: Naver mobile stock API (m.stock.naver.com), same Naver Finance data."""
    import requests

    rows, seen = [], set()
    for page in range(1, 60):
        url = f"https://m.stock.naver.com/api/stocks/marketValue/{market}?page={page}&pageSize=100"
        r = requests.get(url, headers=UA, timeout=20)
        if page == 1:
            print("naver mobile", market, r.status_code, r.text[:300].replace("\n", " "))
        data = r.json()
        stocks = data.get("stocks", []) if isinstance(data, dict) else []
        if not stocks:
            break
        for x in stocks:
            if x.get("stockEndType") != "stock" or x.get("itemCode") in seen:
                continue
            seen.add(x.get("itemCode"))
            try:
                cap = float(str(x["marketValue"]).replace(",", "")) * 1e8  # 억원
                chg = float(str(x["fluctuationsRatio"]).replace(",", ""))
            except (KeyError, ValueError):
                continue
            rows.append({"name": x.get("stockName", ""), "label": x.get("stockName", ""), "cap": cap, "chg": chg})
        time.sleep(0.3)
    if len(rows) < 200:
        raise RuntimeError(f"Naver mobile returned only {len(rows)} rows")
    return rows


def fetch_naver(sosok):
    """All stocks of one Korean market from Naver's market-cap ranking. sosok 0=KOSPI 1=KOSDAQ."""
    import pandas as pd
    import requests

    rows, page = [], 1
    while page <= 60:
        url = f"https://finance.naver.com/sise/sise_market_sum.naver?sosok={sosok}&page={page}"
        r = requests.get(url, headers=UA, timeout=20)
        r.encoding = "euc-kr"
        if page == 1:
            print("naver pc", sosok, r.status_code, len(r.text), r.text[:200].replace("\n", " "))
        tables = [t for t in pd.read_html(io.StringIO(r.text), flavor="bs4") if "종목명" in t.columns]
        if not tables:
            break
        t = tables[0].dropna(subset=["종목명"])
        if t.empty:
            break
        for _, x in t.iterrows():
            try:
                cap = float(str(x["시가총액"]).replace(",", "")) * 1e8  # 억원 -> 원
                chg = float(str(x["등락률"]).replace("%", "").replace("+", "").strip())
            except ValueError:
                continue
            rows.append({"name": str(x["종목명"]), "label": str(x["종목명"]), "cap": cap, "chg": chg})
        page += 1
        time.sleep(0.3)
    if len(rows) < 200:
        raise RuntimeError(f"Naver returned only {len(rows)} rows")
    return rows


def wiki_tickers(url, col_options):
    import pandas as pd
    import requests

    r = requests.get(url, headers=UA, timeout=30)
    for t in pd.read_html(io.StringIO(r.text)):
        if not 90 <= len(t) <= 600:
            continue
        for col in t.columns:
            name = " ".join(map(str, col)) if isinstance(col, tuple) else str(col)
            if any(o.lower() in name.lower() for o in col_options):
                vals = [str(s).strip().replace(".", "-") for s in t[col]]
                if all(0 < len(v) <= 6 for v in vals[:20]):
                    return vals
    print("tables seen:", [(len(t), list(t.columns)[:4]) for t in pd.read_html(io.StringIO(r.text))][:12])
    raise RuntimeError(f"no ticker table at {url}")


def yahoo_quotes(tickers):
    """symbol -> {cap, chg, name} from Yahoo Finance (yfinance)."""
    import yfinance as yf

    want, out = set(tickers), {}
    # 1) fast path: Yahoo screener, 250 quotes per call, sorted by market cap
    try:
        from yfinance import EquityQuery
        q = EquityQuery("and", [EquityQuery("eq", ["region", "us"]),
                                EquityQuery("gt", ["intradaymarketcap", 1e9])])
        for off in range(0, 6000, 250):
            res = yf.screen(q, offset=off, size=250, sortField="intradaymarketcap", sortAsc=False)
            quotes = res.get("quotes", []) if isinstance(res, dict) else []
            for x in quotes:
                s = x.get("symbol")
                if s in want and x.get("marketCap") and x.get("regularMarketChangePercent") is not None:
                    out[s] = {"cap": float(x["marketCap"]), "chg": float(x["regularMarketChangePercent"]),
                              "name": x.get("shortName") or s}
            if len(quotes) < 250 or want <= set(out):
                break
            time.sleep(0.5)
    except Exception as e:  # noqa: BLE001
        print("screener failed:", e)
    # 2) fill gaps one by one
    missing = [s for s in tickers if s not in out]
    print(f"screener got {len(out)}/{len(want)}; fetching {len(missing)} individually")
    from concurrent.futures import ThreadPoolExecutor

    def one(s):
        try:
            fi = yf.Ticker(s).fast_info
            cap, last, prev = fi["marketCap"], fi["lastPrice"], fi["previousClose"]
            if cap and last and prev:
                return s, {"cap": float(cap), "chg": (last / prev - 1) * 100, "name": s}
        except Exception:  # noqa: BLE001
            pass
        return s, None

    with ThreadPoolExecutor(8) as ex:
        for s, v in ex.map(one, missing):
            if v:
                out[s] = v
    return out


def fetch_us(kind):
    if kind == "sp500":
        tick = wiki_tickers("https://en.wikipedia.org/wiki/List_of_S%26P_500_companies", ["Symbol"])
    else:
        try:
            tick = wiki_tickers("https://en.wikipedia.org/wiki/List_of_Nasdaq-100_companies", ["Ticker", "Symbol"])
        except Exception as e:  # noqa: BLE001
            print("NDX wiki list page failed:", e)
            import requests
            r = requests.get("https://api.nasdaq.com/api/quote/list-type/nasdaq100", headers=UA, timeout=30)
            print("nasdaq api", r.status_code, r.text[:200])
            tick = [x["symbol"].replace(".", "-") for x in r.json()["data"]["data"]["rows"]]
    q = yahoo_quotes(tick)
    rows = [{"name": v["name"], "label": s, "cap": v["cap"], "chg": v["chg"]} for s, v in q.items()]
    if len(rows) < 0.9 * len(tick):
        raise RuntimeError(f"Yahoo returned {len(rows)}/{len(tick)} for {kind}")
    return rows


def demo(kind):
    random.seed(kind)
    n = {"kospi": 900, "kosdaq": 1700, "sp500": 503, "ndx": 101}[kind]
    return [{"name": f"{kind.upper()} 종목{i}", "label": f"종목{i}", "cap": 1e12 / (i + 1) ** 1.1,
             "chg": random.gauss(0, 2)} for i in range(n)]


def get(kind, use_demo):
    CACHE.mkdir(parents=True, exist_ok=True)
    f = CACHE / f"{kind}.json"
    try:
        if use_demo:
            rows = demo(kind)
        elif kind in ("kospi", "kosdaq"):
            try:
                rows = fetch_naver(0 if kind == "kospi" else 1)
            except Exception as e:  # noqa: BLE001
                print(f"{kind} pc page failed ({e}); trying mobile API")
                rows = fetch_naver_mobile("KOSPI" if kind == "kospi" else "KOSDAQ")
        else:
            rows = fetch_us(kind)
        snap = {"asof": datetime.now(KST).strftime("%Y-%m-%d %H:%M"), "rows": rows, "stale": False}
        if not use_demo:
            f.write_text(json.dumps(snap, ensure_ascii=False), encoding="utf-8")
        print(f"{kind}: {len(rows)} stocks")
        return snap
    except Exception as e:  # noqa: BLE001
        print(f"{kind} FAILED: {e}")
        if f.exists():
            snap = json.loads(f.read_text(encoding="utf-8"))
            snap["stale"] = True
            return snap
        return None


# ---------------------------------------------------------------- rendering
def colour(chg):
    t = min(abs(chg) / 3.0, 1.0) ** 0.8
    base = (88, 93, 102)
    tgt = (214, 48, 49) if chg > 0 else (35, 99, 214)
    if abs(chg) < 0.05:
        t = 0
    r, g, b = (round(base[i] + (tgt[i] - base[i]) * t) for i in range(3))
    return f"rgb({r},{g},{b})"


def fmt_cap(cap, krw):
    if krw:
        jo = cap / 1e12
        return f"{jo:,.1f}조원" if jo >= 1 else f"{cap / 1e8:,.0f}억원"
    return f"${cap / 1e12:,.2f}T" if cap >= 1e12 else f"${cap / 1e9:,.1f}B"


def treemap(rows, top_n, krw):
    import squarify

    rows = sorted(rows, key=lambda r: r["cap"], reverse=True)
    total = sum(r["cap"] for r in rows)
    shown, rest = rows[:top_n], rows[top_n:]
    if rest:
        rc = sum(r["cap"] for r in rest)
        shown = shown + [{"name": f"기타 {len(rest)}종목", "label": f"기타 {len(rest)}종목",
                          "cap": rc, "chg": None}]
    W, H = 100.0, 75.0
    vals = squarify.normalize_sizes([r["cap"] for r in shown], W, H)
    rects = squarify.squarify(vals, 0, 0, W, H)
    boxes = []
    for r, rc in zip(shown, rects):
        frac = r["cap"] / total
        bg = "#c9ccd1" if r["chg"] is None else colour(r["chg"])
        fg = "#333" if r["chg"] is None else "#fff"
        chg_txt = "" if r["chg"] is None else f"{r['chg']:+.2f}%"
        tip = f"{r['name']} · 시가총액 {fmt_cap(r['cap'], krw)} · 비중 {frac * 100:.1f}%" + (
            f" · {chg_txt}" if chg_txt else "")
        fs = max(7.0, min(20.0, math.sqrt(frac) * 85))
        inner = ""
        if frac >= 0.0035 or r["chg"] is None:
            inner = f'<span class="n">{html.escape(r["label"])}</span>'
            if frac >= 0.008 and chg_txt:
                inner += f'<span class="c">{chg_txt}</span>'
        boxes.append(
            f'<div class="b" title="{html.escape(tip)}" style="left:{rc["x"] / W * 100:.3f}%;'
            f'top:{rc["y"] / H * 100:.3f}%;width:{rc["dx"] / W * 100:.3f}%;height:{rc["dy"] / H * 100:.3f}%;'
            f'background:{bg};color:{fg};font-size:{fs:.1f}px" data-t="{html.escape(tip)}">{inner}</div>')
    top10 = sum(r["cap"] for r in rows[:10]) / total * 100
    return "\n".join(boxes), len(rows), top10


SRC = {
    "kospi": '[네이버증권 시가총액 순위](https://m.stock.naver.com/domestic/marketValue/KOSPI)',
    "kosdaq": '[네이버증권 시가총액 순위](https://m.stock.naver.com/domestic/marketValue/KOSDAQ)',
    "sp500": '시세·시가총액 [야후파이낸스](https://finance.yahoo.com/) · 구성종목 '
             '[Wikipedia](https://en.wikipedia.org/wiki/List_of_S%26P_500_companies)',
    "ndx": '시세·시가총액 [야후파이낸스](https://finance.yahoo.com/) · 구성종목 '
           '[Nasdaq.com](https://www.nasdaq.com/solutions/global-indexes/nasdaq-100/companies)',
}


def md_links(s):
    import re
    return re.sub(r"\[([^\]]+)\]\(([^)]+)\)", r'<a href="\2">\1</a>', s)


def main():
    use_demo = "--demo" in sys.argv
    sections = []
    for key, title, top_n in INDEXES:
        snap = get(key, use_demo)
        krw = key in ("kospi", "kosdaq")
        if not snap:
            sections.append(f"<h2>{title}</h2><p class='meta'>데이터를 불러오지 못했습니다.</p>")
            continue
        boxes, n, top10 = treemap(snap["rows"], top_n, krw)
        stale = " · ⚠️ 최신 수집 실패로 이전 데이터 표시" if snap.get("stale") else ""
        shown = f"상위 {top_n}종목 + 기타" if n > top_n else f"전 종목 {n}개"
        sections.append(
            f'<h2>{title}</h2>\n<p class="meta">{shown} · 상위 10종목 비중 {top10:.1f}% · '
            f'수집 {snap["asof"]} KST{stale}</p>\n<div class="map">\n{boxes}\n</div>\n<p class="info">칸을 누르면 여기에 종목 정보가 표시됩니다.</p>\n'
            f'<p class="src">출처: {md_links(SRC[key])}</p>')
    now = datetime.now(KST).strftime("%Y-%m-%d %H:%M")
    page = f"""<!DOCTYPE html>
<html lang="ko"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>시장 지도 · Daily Brief</title>
<style>
body{{font-family:-apple-system,'Apple SD Gothic Neo','Malgun Gothic',Arial,sans-serif;font-size:14px;line-height:1.6;color:#1f2933;max-width:680px;margin:0 auto;padding:18px 16px}}
h1{{font-size:19px;margin:6px 0 4px}} h2{{font-size:16px;border-bottom:2px solid #2f5d8a;padding-bottom:4px;margin:28px 0 6px}}
.back,.sub,.src,.meta{{font-size:12px;color:#6b7280}} .meta{{margin:0 0 6px}} a{{color:#2f5d8a}}
.map{{position:relative;width:100%;aspect-ratio:4/3;background:#fff;border-radius:4px;overflow:hidden}}
.b{{position:absolute;box-sizing:border-box;border:1px solid #fff;overflow:hidden;display:flex;flex-direction:column;
align-items:center;justify-content:center;text-align:center;line-height:1.15;padding:1px}}
.b .n{{font-weight:600;white-space:nowrap;max-width:100%;overflow:hidden;text-overflow:ellipsis}} .b .c{{font-size:.85em;opacity:.95}}
.legend{{display:flex;align-items:center;gap:6px;font-size:11px;color:#6b7280;margin:10px 0 0}}
.legend i{{display:inline-block;width:26px;height:12px;border-radius:2px}}
.info{{font-size:12px;background:#f6f8fa;border-radius:4px;padding:4px 8px;margin:6px 0 2px;min-height:18px}} .b.sel{{outline:2px solid #111;z-index:2}}
.note{{font-size:11px;color:#6b7280}} footer{{font-size:11px;color:#9ca3af;margin-top:28px;border-top:1px solid #e5e7eb;padding-top:8px}}
</style></head><body>
<a class="back" href="index.html">← 전체 브리핑 목록</a>
<h1>🗺️ 시장 지도</h1>
<p class="sub">칸 크기 = 시가총액 · 색 = 전일 대비 등락률 · 칸을 누르거나 마우스를 올리면 상세 정보 · 갱신 {now} KST</p>
<div class="legend">-3% <i style="background:{colour(-3)}"></i><i style="background:{colour(-1.5)}"></i><i style="background:{colour(0)}"></i><i style="background:{colour(1.5)}"></i><i style="background:{colour(3)}"></i> +3%</div>
{"".join(sections)}
<p class="note">※ 시가총액 기준 지도라 유동주식 비율을 반영하는 실제 지수 편입 비중과는 다를 수 있습니다. 매일 오전 6:35·오후 4:20(KST)에 갱신됩니다. 미국 지도는 직전 미국 거래일 종가, 한국 지도는 갱신 시점(장 마감 후엔 당일 종가) 기준이며 주말·휴장일엔 직전 거래일 기준입니다.</p>
<footer>매일 아침 자동 갱신 · 투자 조언이 아닙니다</footer>
<script>
document.querySelectorAll('.map').forEach(function(m){{
  var info=m.nextElementSibling;
  m.addEventListener('click',function(e){{
    var b=e.target.closest('.b'); if(!b) return;
    m.querySelectorAll('.sel').forEach(function(x){{x.classList.remove('sel')}});
    b.classList.add('sel'); info.textContent=b.getAttribute('data-t');
  }});
}});
</script>
</body></html>
"""
    (ROOT / "market-map.html").write_text(page, encoding="utf-8")
    print("market-map.html written")


if __name__ == "__main__":
    main()
