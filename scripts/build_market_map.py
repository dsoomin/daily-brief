"""Build market-map.html: sector-grouped market-cap treemaps for KOSPI, KOSDAQ, S&P 500, Nasdaq-100.

Box size = market cap, colour = daily change (red up / blue down, Korean convention), pastel tones.
Sources:
  - KOSPI / KOSDAQ: Naver Securities (m.stock.naver.com) market-cap ranking + industry groups
  - S&P 500 / Nasdaq-100: Yahoo Finance quotes via yfinance (market cap, % change);
    constituents + GICS sectors from Wikipedia (S&P 500) and Nasdaq.com (Nasdaq-100).
If a source fails, the last successful snapshot in data/market/*.json is reused.

Usage: python3 scripts/build_market_map.py            (live fetch; needs internet)
       python3 scripts/build_market_map.py --demo     (fake data, layout test only)
"""
import html
import io
import json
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

INDEXES = [  # key, title, number of stocks shown individually (rest -> 기타)
    ("kospi", "코스피 (KOSPI)", 100),
    ("kosdaq", "코스닥 (KOSDAQ)", 150),
    ("sp500", "S&P 500", 150),
    ("ndx", "나스닥100 (Nasdaq-100)", 120),
]

# ---- sector naming: GICS (English, Wikipedia) / Yahoo -> Korean
GICS_KO = {
    "Information Technology": "정보기술", "Technology": "정보기술",
    "Communication Services": "커뮤니케이션",
    "Consumer Discretionary": "경기소비재", "Consumer Cyclical": "경기소비재",
    "Consumer Staples": "필수소비재", "Consumer Defensive": "필수소비재",
    "Health Care": "헬스케어", "Healthcare": "헬스케어",
    "Financials": "금융", "Financial Services": "금융",
    "Industrials": "산업재", "Energy": "에너지",
    "Materials": "소재", "Basic Materials": "소재",
    "Utilities": "유틸리티", "Real Estate": "부동산",
}
# Naver industry (WICS-style, ~79 groups) -> broad sector, by keyword (first match wins)
NAVER_RULES = [
    ("반도체", "반도체"), ("디스플레이", "IT하드웨어"), ("전자장비", "IT하드웨어"), ("전자제품", "IT하드웨어"),
    ("핸드셋", "IT하드웨어"), ("컴퓨터", "IT하드웨어"), ("통신장비", "IT하드웨어"), ("사무용", "IT하드웨어"),
    ("소프트웨어", "소프트웨어·인터넷"), ("IT서비스", "소프트웨어·인터넷"), ("양방향", "소프트웨어·인터넷"),
    ("인터넷", "소프트웨어·인터넷"), ("게임", "미디어·엔터"), ("엔터테인먼트", "미디어·엔터"),
    ("방송", "미디어·엔터"), ("광고", "미디어·엔터"), ("출판", "미디어·엔터"), ("통신서비스", "통신"),
    ("무선통신", "통신"), ("다각화된통신", "통신"),
    ("제약", "헬스케어"), ("생물공학", "헬스케어"), ("생명과학", "헬스케어"), ("건강관리", "헬스케어"),
    ("의료", "헬스케어"),
    ("은행", "금융"), ("증권", "금융"), ("보험", "금융"), ("카드", "금융"), ("기타금융", "금융"),
    ("창업투자", "금융"), ("부동산", "금융"),
    ("자동차", "자동차"), ("타이어", "자동차"),
    ("조선", "조선·방산·기계"), ("우주항공", "조선·방산·기계"), ("국방", "조선·방산·기계"),
    ("기계", "조선·방산·기계"), ("전기장비", "전력·전기장비"), ("전기제품", "전력·전기장비"),
    ("전기유틸리티", "에너지·유틸리티"), ("가스유틸리티", "에너지·유틸리티"), ("석유", "에너지·유틸리티"),
    ("에너지", "에너지·유틸리티"),
    ("화학", "소재"), ("철강", "소재"), ("비철", "소재"), ("금속", "소재"), ("종이", "소재"),
    ("포장재", "소재"), ("건축자재", "소재"), ("건축제품", "소재"),
    ("건설", "건설·운송·상사"), ("항공", "건설·운송·상사"), ("해운", "건설·운송·상사"),
    ("운송", "건설·운송·상사"), ("도로", "건설·운송·상사"), ("상사", "건설·운송·상사"),
    ("무역", "건설·운송·상사"), ("복합기업", "건설·운송·상사"), ("상업서비스", "건설·운송·상사"),
    ("식품", "필수소비재"), ("음료", "필수소비재"), ("담배", "필수소비재"), ("가정용품", "필수소비재"),
    ("화장품", "필수소비재"), ("개인생활", "필수소비재"),
    ("백화점", "소비재·유통"), ("판매", "소비재·유통"), ("소매", "소비재·유통"), ("섬유", "소비재·유통"),
    ("의류", "소비재·유통"), ("호텔", "소비재·유통"), ("레저", "소비재·유통"), ("교육", "소비재·유통"),
    ("가구", "소비재·유통"), ("가정용기기", "소비재·유통"), ("다각화된소비자", "소비재·유통"),
    ("문구", "소비재·유통"), ("복합유틸리티", "에너지·유틸리티"), ("금융", "금융"),
]


def naver_sector(industry):
    if not industry:
        return "분류 없음"
    for kw, sec in NAVER_RULES:
        if kw in industry:
            return sec
    return "기타 업종"


# ---------------------------------------------------------------- fetchers
def jget(url):
    import requests
    r = requests.get(url, headers=UA, timeout=20)
    r.raise_for_status()
    return r.json()


def naver_industry_map():
    """itemCode -> Naver industry name, from m.stock.naver.com industry groups."""
    groups = jget("https://m.stock.naver.com/api/stocks/industry?page=1&pageSize=100").get("groups", [])
    out = {}
    for g in groups:
        for page in range(1, 10):
            d = jget(f"https://m.stock.naver.com/api/stocks/industry/{g['no']}?page={page}&pageSize=100")
            stocks = d.get("stocks", [])
            for x in stocks:
                out[x.get("itemCode")] = g["name"]
            if len(stocks) < 100:
                break
            time.sleep(0.15)
        time.sleep(0.15)
    names = sorted({g["name"] for g in groups})
    unmapped = [n for n in names if naver_sector(n) == "기타 업종"]
    print(f"naver industries: {len(groups)} groups, {len(out)} stocks mapped; unmapped names: {unmapped}")
    return out


_IND = None


def fetch_naver(market):
    global _IND
    if _IND is None:
        try:
            _IND = naver_industry_map()
        except Exception as e:  # noqa: BLE001
            print("naver industry map failed:", e)
            _IND = {}
    rows, seen = [], set()
    for page in range(1, 60):
        stocks = jget(f"https://m.stock.naver.com/api/stocks/marketValue/{market}?page={page}&pageSize=100").get("stocks", [])
        if not stocks:
            break
        for x in stocks:
            code = x.get("itemCode")
            if x.get("stockEndType") != "stock" or code in seen:
                continue
            seen.add(code)
            try:
                cap = float(str(x["marketValue"]).replace(",", "")) * 1e8  # 억원 -> 원
                chg = float(str(x["fluctuationsRatio"]).replace(",", ""))
            except (KeyError, ValueError):
                continue
            ind = _IND.get(code, "")
            rows.append({"name": x.get("stockName", ""), "label": x.get("stockName", ""), "cap": cap,
                         "chg": chg, "sector": naver_sector(ind), "industry": ind})
        time.sleep(0.25)
    if len(rows) < 200:
        raise RuntimeError(f"Naver returned only {len(rows)} rows")
    return rows


def sp500_list():
    import pandas as pd
    import requests
    r = requests.get("https://en.wikipedia.org/wiki/List_of_S%26P_500_companies", headers=UA, timeout=30)
    for t in pd.read_html(io.StringIO(r.text)):
        if "Symbol" in t.columns and "GICS Sector" in t.columns and len(t) > 400:
            return {str(s).strip().replace(".", "-"): str(sec) for s, sec in zip(t["Symbol"], t["GICS Sector"])}
    raise RuntimeError("S&P 500 table not found")


def ndx_list():
    d = jget("https://api.nasdaq.com/api/quote/list-type/nasdaq100")
    return [x["symbol"].replace(".", "-") for x in d["data"]["data"]["rows"]]


def yahoo_quotes(tickers):
    """symbol -> {cap, chg, name, sector?} from Yahoo Finance (yfinance)."""
    import yfinance as yf

    want, out = set(tickers), {}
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
                              "name": x.get("shortName") or s, "sector": x.get("sector")}
            if len(quotes) < 250 or want <= set(out):
                break
            time.sleep(0.5)
    except Exception as e:  # noqa: BLE001
        print("screener failed:", e)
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


_SP = None


def fetch_us(kind):
    global _SP
    if _SP is None:
        _SP = sp500_list()
    tick = list(_SP) if kind == "sp500" else ndx_list()
    q = yahoo_quotes(tick)
    rows = []
    no_sector = []
    for s, v in q.items():
        sec = GICS_KO.get(_SP.get(s, "")) or GICS_KO.get(v.get("sector") or "")
        if not sec:
            no_sector.append(s)
        rows.append({"name": v["name"], "label": s, "cap": v["cap"], "chg": v["chg"], "sector": sec})
    if no_sector:  # look up the few non-S&P names (Nasdaq-100 only) on Yahoo
        import yfinance as yf
        for r in rows:
            if r["label"] in no_sector:
                try:
                    r["sector"] = GICS_KO.get(yf.Ticker(r["label"]).info.get("sector", ""), "분류 없음")
                except Exception:  # noqa: BLE001
                    r["sector"] = "분류 없음"
        print(f"{kind}: looked up sector for {len(no_sector)} tickers")
    if len(rows) < 0.9 * len(tick):
        raise RuntimeError(f"Yahoo returned {len(rows)}/{len(tick)} for {kind}")
    return rows


def demo(kind):
    random.seed(kind)
    secs = ["반도체", "IT하드웨어", "금융", "자동차", "헬스케어", "소재", "전력·전기장비", "필수소비재",
            "조선·방산·기계", "통신", "에너지·유틸리티"]
    n = {"kospi": 937, "kosdaq": 1837, "sp500": 503, "ndx": 101}[kind]
    return [{"name": f"{kind.upper()} 종목{i}", "label": f"종목{i}", "cap": 1e12 / (i + 1) ** 1.1,
             "chg": random.gauss(0, 2), "sector": random.choice(secs)} for i in range(n)]


def get(kind, use_demo):
    CACHE.mkdir(parents=True, exist_ok=True)
    f = CACHE / f"{kind}.json"
    try:
        if use_demo:
            rows = demo(kind)
        elif kind in ("kospi", "kosdaq"):
            rows = fetch_naver(kind.upper())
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
    """Pastel scale: light pink -> soft red for gains, light blue -> soft blue for losses."""
    if chg is None:
        return "#eceef1"
    if abs(chg) < 0.05:
        return "#f1f3f5"
    t = min(abs(chg) / 4.0, 1.0) ** 0.75
    lo, hi = ((253, 236, 236), (238, 128, 128)) if chg > 0 else ((234, 241, 252), (122, 163, 230))
    r, g, b = (round(lo[i] + (hi[i] - lo[i]) * t) for i in range(3))
    return f"rgb({r},{g},{b})"


def fmt_cap(cap, krw):
    if krw:
        jo = cap / 1e12
        return f"{jo:,.1f}조원" if jo >= 1 else f"{cap / 1e8:,.0f}억원"
    return f"${cap / 1e12:,.2f}T" if cap >= 1e12 else f"${cap / 1e9:,.1f}B"


def pct(v):
    return f"{v:.3f}%"


def treemap(rows, top_n, krw):
    import squarify

    rows = sorted(rows, key=lambda r: r["cap"], reverse=True)
    total = sum(r["cap"] for r in rows)
    shown, rest = rows[:top_n], rows[top_n:]
    groups = {}
    for r in shown:
        groups.setdefault(r.get("sector") or "분류 없음", []).append(r)
    order = sorted(groups.items(), key=lambda kv: sum(x["cap"] for x in kv[1]), reverse=True)
    if rest:
        order.append(("__rest__", rest))
    gcaps = [sum(x["cap"] for x in g) for _, g in order]

    W = H = 100.0
    out = []
    grects = squarify.squarify(squarify.normalize_sizes(gcaps, W, H), 0, 0, W, H)
    for (sec, items), gr, gcap in zip(order, grects, gcaps):
        x0, y0, gw, gh = gr["x"], gr["y"], gr["dx"], gr["dy"]
        if sec == "__rest__":
            frac = gcap / total
            tip = f"기타 {len(items)}종목 (상위 {top_n}위 밖) · 시가총액 합계 {fmt_cap(gcap, krw)} · 비중 {frac * 100:.1f}%"
            out.append(f'<div class="b rest" data-t="{html.escape(tip)}" style="left:{pct(x0)};top:{pct(y0)};'
                       f'width:{pct(gw)};height:{pct(gh)}"><span class="n">기타 ({len(items):,}종목)</span></div>')
            continue
        gchg = sum(x["cap"] * x["chg"] for x in items) / gcap
        head = 4.2 if (gh >= 9 and gw >= 9) else 0.0
        gtip = f"{sec} · {len(items)}종목 · 비중 {gcap / total * 100:.1f}% · 시총가중 등락 {gchg:+.2f}%"
        out.append(f'<div class="g" data-t="{html.escape(gtip)}" style="left:{pct(x0)};top:{pct(y0)};'
                   f'width:{pct(gw)};height:{pct(gh)}">' +
                   (f'<span class="gh" style="height:{head / gh * 100:.2f}%">{html.escape(sec)} '
                    f'<em>{gchg:+.1f}%</em></span>' if head else "") + "</div>")
        ix, iy, iw, ih = x0 + 0.25, y0 + head + 0.15, gw - 0.5, gh - head - 0.4
        if iw <= 0 or ih <= 0:
            continue
        caps = [x["cap"] for x in items]
        for r, rc in zip(items, squarify.squarify(squarify.normalize_sizes(caps, iw, ih), ix, iy, iw, ih)):
            frac = r["cap"] / total
            w, h = rc["dx"], rc["dy"]
            fs = min(w * 0.17, h * 0.36, 3.4)  # in cqw (container width units)
            ind = f" · {r['industry']}" if r.get("industry") else ""
            tip = (f"{r['name']} ({sec}{ind}) · 시가총액 {fmt_cap(r['cap'], krw)} · 비중 {frac * 100:.2f}% · "
                   f"{r['chg']:+.2f}%")
            inner = ""
            if fs >= 1.5:
                inner = f'<span class="n">{html.escape(r["label"])}</span>'
                if fs >= 1.9 and h >= fs * 2.3:
                    inner += f'<span class="c">{r["chg"]:+.2f}%</span>'
            out.append(f'<div class="b" data-t="{html.escape(tip)}" style="left:{pct(rc["x"])};top:{pct(rc["y"])};'
                       f'width:{pct(w)};height:{pct(h)};background:{colour(r["chg"])};'
                       f'font-size:clamp(7px,{fs:.2f}cqw,22px)">{inner}</div>')
    top10 = sum(r["cap"] for r in rows[:10]) / total * 100
    return "\n".join(out), len(rows), top10


SRC = {
    "kospi": '[네이버증권 시가총액 순위·업종](https://m.stock.naver.com/domestic/marketValue/KOSPI)',
    "kosdaq": '[네이버증권 시가총액 순위·업종](https://m.stock.naver.com/domestic/marketValue/KOSDAQ)',
    "sp500": '시세·시가총액 [야후파이낸스](https://finance.yahoo.com/) · 구성종목·GICS 섹터 '
             '[Wikipedia](https://en.wikipedia.org/wiki/List_of_S%26P_500_companies)',
    "ndx": '시세·시가총액·섹터 [야후파이낸스](https://finance.yahoo.com/) · 구성종목 '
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
            f'<h2>{title}</h2>\n<p class="meta">{shown} · 업종별 묶음 · 상위 10종목 비중 {top10:.1f}% · '
            f'수집 {snap["asof"]} KST{stale}</p>\n<div class="map">\n{boxes}\n</div>\n'
            f'<p class="info">칸을 누르면 여기에 종목·업종 정보가 표시됩니다.</p>\n'
            f'<p class="src">출처: {md_links(SRC[key])}</p>')
    now = datetime.now(KST).strftime("%Y-%m-%d %H:%M")
    legend = "".join(f'<i style="background:{colour(v)}"></i>' for v in (-4, -2, -0.5, 0, 0.5, 2, 4))
    page = f"""<!DOCTYPE html>
<html lang="ko"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Stock Mkt Treemap · Daily Brief</title>
<style>
body{{font-family:-apple-system,'Apple SD Gothic Neo','Malgun Gothic',Arial,sans-serif;font-size:14px;line-height:1.6;color:#1f2933;max-width:760px;margin:0 auto;padding:18px 16px}}
h1{{font-size:19px;margin:6px 0 4px}} h2{{font-size:16px;border-bottom:2px solid #2f5d8a;padding-bottom:4px;margin:28px 0 6px}}
.back,.sub,.src,.meta{{font-size:12px;color:#6b7280}} .meta{{margin:0 0 6px}} a{{color:#2f5d8a}}
.map{{position:relative;width:100%;aspect-ratio:1/1;container-type:inline-size;background:#fff}}
.g{{position:absolute;box-sizing:border-box;border:1.5px solid #fff;background:#e6e9ee;border-radius:2px}}
.gh{{position:absolute;left:0;right:0;top:0;display:flex;align-items:center;gap:4px;padding:0 5px;
font-size:clamp(9px,2.1cqw,13px);font-weight:700;color:#374151;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}}
.gh em{{font-style:normal;font-weight:500;color:#6b7280}}
.b{{position:absolute;box-sizing:border-box;border:1px solid rgba(255,255,255,.9);overflow:hidden;display:flex;flex-direction:column;
align-items:center;justify-content:center;text-align:center;line-height:1.15;padding:1px;color:#1f2933;cursor:pointer}}
.b .n{{font-weight:600;white-space:nowrap;max-width:100%;overflow:hidden;text-overflow:ellipsis}}
.b .c{{font-size:.86em;color:#374151}}
.b.rest{{background:#eceef1;color:#6b7280;font-size:10px;border:1.5px solid #fff}} .b.rest .n{{font-weight:500}}
.b.sel{{outline:2px solid #111;z-index:3}}
.info{{font-size:12px;background:#f6f8fa;border-radius:4px;padding:4px 8px;margin:6px 0 2px;min-height:18px}}
.legend{{display:flex;align-items:center;gap:3px;font-size:11px;color:#6b7280;margin:10px 0 0}}
.legend i{{display:inline-block;width:22px;height:12px;border-radius:2px;border:1px solid #e5e7eb}}
.note{{font-size:11px;color:#6b7280}} footer{{font-size:11px;color:#9ca3af;margin-top:28px;border-top:1px solid #e5e7eb;padding-top:8px}}
</style></head><body>
<a class="back" href="index.html">← 전체 브리핑 목록</a>
<h1>🗺️ Stock Mkt Treemap</h1>
<p class="sub">칸 크기 = 시가총액 · 색 = 전일 대비 등락률 · 업종별로 묶음 · 칸을 누르면 상세 정보 · 갱신 {now} KST</p>
<div class="legend">-4% {legend} +4%</div>
{"".join(sections)}
<p class="note">※ 이 지도는 '시가총액' 기준입니다. 실제 지수 비중은 지수마다 계산법이 달라(유동주식·비중 상한 등) 차이가 날 수 있습니다.
한국 업종은 네이버증권 업종 분류를 큰 묶음으로 합친 것이고, 미국은 GICS 섹터 기준입니다.
매일 오전 6:35·오후 4:20(KST)에 갱신되며, 미국 지도는 직전 미국 거래일 종가, 한국 지도는 갱신 시점(장 마감 후엔 당일 종가) 기준입니다.</p>
<footer>매일 자동 갱신 · 투자 조언이 아닙니다</footer>
<script>
document.querySelectorAll('.map').forEach(function(m){{
  var info=m.nextElementSibling;
  m.addEventListener('click',function(e){{
    var b=e.target.closest('.b,.g'); if(!b) return;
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
