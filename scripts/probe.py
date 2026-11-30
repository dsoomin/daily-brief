import json, requests
UA={"User-Agent":"Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 Chrome/124.0 Safari/537.36"}
def show(u, n=600):
    try:
        r=requests.get(u,headers=UA,timeout=20); print("==",u,r.status_code,len(r.text)); print(r.text[:n].replace("\n"," "))
    except Exception as e: print("==",u,"ERR",e)
r=requests.get("https://m.stock.naver.com/api/stocks/marketValue/KOSPI?page=1&pageSize=2",headers=UA).json()
print(json.dumps(r["stocks"][0],ensure_ascii=False)[:1500])
for u in ["https://m.stock.naver.com/api/stocks/industry?page=1&pageSize=5",
          "https://m.stock.naver.com/api/stocks/industry",
          "https://m.stock.naver.com/api/stock/005930/integration",
          "https://m.stock.naver.com/api/stock/005930/basic",
          "https://finance.naver.com/sise/sise_group.naver?type=upjong",
          "https://finance.naver.com/sise/sise_group_detail.naver?type=upjong&no=278",
          "https://api.nasdaq.com/api/quote/list-type/nasdaq100"]:
    show(u, 900)
import yfinance as yf
from yfinance import EquityQuery
q=EquityQuery("and",[EquityQuery("eq",["region","us"]),EquityQuery("gt",["intradaymarketcap",1e12])])
res=yf.screen(q,size=3,sortField="intradaymarketcap",sortAsc=False)
print(sorted(res["quotes"][0].keys()))
