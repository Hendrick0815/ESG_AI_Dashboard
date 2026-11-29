"""表 3-3「入選股票中之後停止交易（含下市）的檔數」之核對版計數。

原計數（exchange.universe_summary）以研究價格表中各代號之最後日期判斷，會把「上櫃轉上市」之 .TWO 代號誤判為停止交易，
且 TEJ 於停止買賣期間保留零成交列（例如 1589 永冠-KY），會漏計。本腳本改以截點前 TEJ「最後一個有成交量之交易日」判斷，
並以 4 碼代號（公司）去重複：最後有成交日早於資料截點前 10 日者，視為之後停止交易（含下市）。僅使用截點前資料，為事後描述統計。
輸出：outputs/research/audit_p1/股票池停止交易計數.csv（各調倉日）
用法：python scripts/research/audit_stopped.py
"""
import glob, json
from pathlib import Path
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
CFG = json.loads((ROOT / "research_config.json").read_text(encoding="utf-8"))
cut = pd.Timestamp(CFG["data_cutoff"])
RUN = ROOT / "outputs" / "research" / CFG["run_id"]
fs = glob.glob(str(ROOT / "data" / "raw" / "tej" / "prices" / "tej_adj_*.csv.gz"))
px = pd.concat([pd.read_csv(f, dtype={"code": str}, usecols=["code", "date", "volume_k"]) for f in fs])
px["date"] = pd.to_datetime(px["date"])
px = px[(px["date"] <= cut) & (px["volume_k"] > 0)]
last = px.groupby("code")["date"].max()
uh = pd.read_csv(RUN / "universe_history.csv", parse_dates=["date"])
uh["code"] = uh["ticker"].str[:4]
rows = []
for d, g in uh.groupby("date"):
    codes = g["code"].drop_duplicates()
    stop = codes[codes.map(last) < cut - pd.Timedelta(days=10)]
    rows.append({"date": d.date(), "入選代號數": len(g), "入選公司數": len(codes), "之後停止交易公司數": len(stop),
                 "之後停止交易代號": "、".join(sorted(stop))})
out = pd.DataFrame(rows)
(ROOT / "outputs" / "research" / "audit_p1").mkdir(parents=True, exist_ok=True)
out.to_csv(ROOT / "outputs" / "research" / "audit_p1" / "股票池停止交易計數.csv", index=False, encoding="utf-8-sig")
print(out["之後停止交易公司數"].describe(), out["入選公司數"].describe(), sorted(set("、".join(out["之後停止交易代號"]).split("、")) - {""}))
