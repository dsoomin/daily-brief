import requests, io
UA={"User-Agent":"Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 Chrome/124.0 Safari/537.36"}
for u in ["https://www.ishares.com/us/products/239726/ishares-core-sp-500-etf/1467271812596.ajax?fileType=csv&fileName=IVV_holdings&dataType=fund",
          "https://www.ssga.com/us/en/intermediary/library-content/products/fund-data/etfs/us/holdings-daily-us-en-spy.xlsx"]:
    try:
        r=requests.get(u,headers=UA,timeout=30); print("==",u,r.status_code,len(r.content),r.headers.get("content-type"))
        if "csv" in u: print(r.text[:1500])
        else:
            import pandas as pd; df=pd.read_excel(io.BytesIO(r.content),skiprows=4); print(df.head(8).to_string()); print(len(df))
    except Exception as e: print("ERR",u,e)
