"""Convert a simple text brief (*.txt) into a styled brief page (briefs/<date>.html).

Format (one directive per line):
  TITLE: ...            page title
  SUB: ...              subtitle line
  SUM: ...              summary box
  SNAP:                 then rows "지표|수준|전일대비|기준·출처" until a blank line
  NOTE: ...             small note
  ## ...                section heading
  ### ...               item headline
  WHY: ...              "왜 중요한가" line
  SRC: ...              source line
  - ...                 list item (calendar)
  anything else         paragraph text (joined to current item)
Inline links: [text](url)
Usage: python3 scripts/brief_from_text.py src.txt briefs/YYYY-MM-DD.html
"""
import html
import re
import sys

CSS = """body{font-family:-apple-system,'Apple SD Gothic Neo','Malgun Gothic',Arial,sans-serif;font-size:14px;line-height:1.7;color:#1f2933;max-width:680px;margin:0 auto;padding:18px 16px}
h1{font-size:19px;margin:6px 0 4px} h2{font-size:16px;border-bottom:2px solid #2f5d8a;padding-bottom:4px;margin-top:30px}
.sub{color:#6b7280;font-size:12px;margin:0 0 18px} .back{font-size:12px}
.sum{border-left:4px solid #2f5d8a;background:#f6f8fa;padding:12px 14px;border-radius:4px;margin-bottom:22px}
table{border-collapse:collapse;width:100%;font-size:13px} th{background:#2f5d8a;color:#fff;padding:6px;text-align:left}
td{padding:6px;border-bottom:1px solid #e5e7eb} td.n{text-align:right;white-space:nowrap} td.s{font-size:11px}
.up{color:#c0392b}.dn{color:#1d6fb8} .why{color:#2f5d8a;font-weight:600} .src{font-size:12px;color:#4b5563}
a{color:#2f5d8a} .item{margin:14px 0} .deal{display:block;margin:6px 0 4px;background:#fff8e6;border-left:3px solid #d4a017;padding:6px 10px;font-size:12px;color:#5b4a1a} .deal ul{margin:4px 0 0;padding-left:18px;font-size:12px} .deal li{margin:1px 0;line-height:1.55} .note{font-size:11px;color:#6b7280} footer{font-size:11px;color:#9ca3af;margin-top:28px;border-top:1px solid #e5e7eb;padding-top:8px}"""

LINK = re.compile(r"\[([^\]]+)\]\((https?://[^)\s]+)\)")


def inline(text):
    out, pos = [], 0
    for m in LINK.finditer(text):
        out.append(html.escape(text[pos:m.start()]))
        out.append(f'<a href="{html.escape(m.group(2))}">{html.escape(m.group(1))}</a>')
        pos = m.end()
    out.append(html.escape(text[pos:]))
    return "".join(out)


def cls(change):
    c = change.strip()
    if c.startswith("+"):
        return " up"
    if c.startswith(("-", "−")):
        return " dn"
    return ""


def convert(src):
    title, parts, item, in_snap, in_list = "", [], None, False, False

    def flush():
        nonlocal item
        if item:
            h, body, why, srcl, deal = item
            s = f"<div class=\"item\"><b>{inline(h)}</b><br>\n{inline(' '.join(body))}"
            if why:
                s += f'<br>\n<span class="why">[🗝️ Key Point]</span> {inline(why)}'
            if deal:
                lis = "".join(f"<li>{inline(x.strip())}</li>" for x in deal.split(" · ") if x.strip())
                s += f'\n<div class="deal"><b>[💡 Deal &amp; Valuation Notes]</b><ul>{lis}</ul></div>'
            if srcl:
                s += f'{"" if deal else "<br>"}\n<span class="src">출처: {inline(srcl)}</span>'
            parts.append(s + "</div>")
        item = None

    def close_list():
        nonlocal in_list
        if in_list:
            parts.append("</ul>")
            in_list = False

    for raw in src.splitlines():
        line = raw.strip()
        if in_snap:
            if not line:
                parts.append("</table>")
                in_snap = False
                continue
            c = [x.strip() for x in line.split("|")]
            c += [""] * (4 - len(c))
            parts.append(f'<tr><td>{inline(c[0])}</td><td class="n">{inline(c[1])}</td>'
                         f'<td class="n{cls(c[2])}">{inline(c[2])}</td><td class="s">{inline(c[3])}</td></tr>')
            continue
        if not line:
            continue
        if line.startswith("TITLE:"):
            title = line[6:].strip()
            parts.append(f"<h1>{inline(title)}</h1>")
        elif line.startswith("SUB:"):
            parts.append(f'<p class="sub">{inline(line[4:].strip())}</p>')
        elif line.startswith("SUM:"):
            parts.append(f'<div class="sum"><b>오늘의 한 줄 요약</b><br>\n{inline(line[4:].strip())}</div>')
        elif line == "SNAP:":
            parts.append('<h2>📊 시장 스냅샷</h2>\n<p class="src"><a href="../market-map.html">[Stock Mkt Treemap] KOSPI · KOSDAQ · S&amp;P 500 · Nasdaq-100 →</a></p>\n<table>\n<tr><th>지표</th><th style="text-align:right">수준</th>'
                         '<th style="text-align:right">전일 대비</th><th>기준·출처</th></tr>')
            in_snap = True
        elif line.startswith("NOTE:"):
            flush(); close_list()
            parts.append(f'<p class="note">{inline(line[5:].strip())}</p>')
        elif line.startswith("### "):
            flush(); close_list()
            item = [line[4:], [], "", "", ""]
        elif line.startswith("## "):
            flush(); close_list()
            parts.append(f"<h2>{inline(line[3:])}</h2>")
        elif line.startswith("WHY:") and item:
            item[2] = line[4:].strip()
        elif line.startswith("DEAL:") and item:
            item[4] = line[5:].strip()
        elif line.startswith("SRC:") and item:
            item[3] = line[4:].strip()
        elif line.startswith("- "):
            flush()
            if not in_list:
                parts.append("<ul>")
                in_list = True
            parts.append(f"<li>{inline(line[2:])}</li>")
        elif item:
            item[1].append(line)
        else:
            parts.append(f"<p>{inline(line)}</p>")
    if in_snap:
        parts.append("</table>")
    flush(); close_list()
    body = "\n".join(parts)
    return f"""<!DOCTYPE html>
<html lang="ko"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{html.escape(title)}</title>
<style>
{CSS}
</style></head><body>
<a class="back" href="../index.html">← 전체 브리핑 목록</a>
{body}
<footer>매일 오전 7:30(KST) 자동 생성 · 공개 보도를 요약·재구성한 참고 자료이며 투자 조언이 아닙니다.</footer>
</body></html>
"""


if __name__ == "__main__":
    with open(sys.argv[1], encoding="utf-8") as f:
        page = convert(f.read())
    with open(sys.argv[2], "w", encoding="utf-8") as f:
        f.write(page)
    print(f"wrote {sys.argv[2]}")
