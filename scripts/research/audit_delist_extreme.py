"""附錄 B 稽核檔（依研究版本之持股重算）：下市／停止交易股票、持有期間停牌與零成交、極端持有期報酬。

資料：研究版本之 holdings.csv、holding_period_returns.csv、universe_history.csv；TEJ 除權息調整與未調整日股價
     （data/raw/tej/prices/）；下市股票之靜態欄位（名稱、狀態、終止日、類別、原因）沿用 audit_p1/下市股票稽核.csv。
輸出（覆寫）：outputs/research/audit_p1/下市股票稽核.csv、停牌與零成交稽核.csv、極端報酬查核.csv
用法：python scripts/research/audit_delist_extreme.py
"""
import glob
import json
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
CFG = json.loads((ROOT / "research_config.json").read_text(encoding="utf-8"))
import sys
RUN = ROOT / "outputs" / "research" / (sys.argv[1] if len(sys.argv) > 1 else CFG["run_id"])
AUD = Path(sys.argv[2]) if len(sys.argv) > 2 else ROOT / "outputs" / "research" / "audit_p1"
cut, bs = pd.Timestamp(CFG["data_cutoff"]), pd.Timestamp(CFG["backtest_start"])


def tej(kind):
    fs = glob.glob(str(ROOT / "data" / "raw" / "tej" / "prices" / f"tej_{kind}_*.csv.gz"))
    t = pd.concat([pd.read_csv(f, dtype={"code": str}) for f in fs])
    t["date"] = pd.to_datetime(t["date"])
    return t[t["date"] <= cut]


def main():
    adj, una = tej("adj"), tej("unadj")
    days = pd.DatetimeIndex(sorted(adj["date"].unique()))
    h = pd.read_csv(RUN / "holdings.csv", parse_dates=["date"])
    h = h[h["date"] >= bs]
    hp = pd.read_csv(RUN / "holding_period_returns.csv", parse_dates=["date"])
    uh = pd.read_csv(RUN / "universe_history.csv", parse_dates=["date"])
    uh = uh[uh["date"] >= bs]
    rb = pd.DatetimeIndex(sorted(h["date"].unique()))
    nxt = {d: (rb[i + 1] if i + 1 < len(rb) else None) for i, d in enumerate(rb)}
    ex1 = lambda d: days[days.searchsorted(d, side="right")] if d is not None and days.searchsorted(d, side="right") < len(days) else None
    need = set(pd.read_csv(RUN / "holdings.csv", dtype={"ticker": str})["ticker"].str[:4])
    A = {c: g.set_index("date") for c, g in adj[adj["code"].isin(need)].groupby("code")}
    U = {c: g.set_index("date") for c, g in una[una["code"].isin(need)].groupby("code")}
    name = adj.drop_duplicates("code", keep="last").set_index("code")["name"]

    def window(code, d):
        s, e = ex1(d), ex1(nxt[d]) if nxt[d] is not None else None
        return s, (e if e is not None else days[-1])

    # 停牌與零成交
    rows = []
    for _, r in h.iterrows():
        c = r["ticker"][:4]
        s, e = window(c, r["date"])
        if s is None:
            continue
        w = days[(days >= s) & (days < e)] if nxt[r["date"]] is not None else days[(days >= s) & (days <= e)]
        sub = A.get(c)
        if sub is None:
            continue
        sw = sub.reindex(w)
        miss, zero = int(sw["close"].isna().sum()), int((sw["volume_k"].fillna(0) == 0).sum())
        if miss or zero:
            rows.append({"調倉日": r["date"].date(), "投組": r["portfolio"].replace("單純 ESG", "規則式 ESG 篩選"), "代號": c, "名稱": name.get(c),
                         "持有交易日": len(w), "TEJ缺價日": miss, "零成交日": zero, "處理方式": "停牌日 TEJ 沿用前一日價格（報酬 0）"})
    sp = pd.DataFrame(rows).drop_duplicates()
    sp.to_csv(AUD / "停牌與零成交稽核.csv", index=False, encoding="utf-8-sig")

    # 極端報酬：絕對值前 10、跌幅前 5（不與前 10 重複）
    hp["code"] = hp["ticker"].str[:4]
    hp = hp[hp["date"] >= bs]
    top = hp.reindex(hp["period_ret"].abs().sort_values(ascending=False).index).head(10).assign(類別="絕對值前10")
    low = hp[~hp.index.isin(top.index)].nsmallest(5, "period_ret").assign(類別="跌幅前5")
    xr = []
    for _, r in pd.concat([top, low]).iterrows():
        c = r["code"]; s, e = window(c, r["date"])
        a, u = A[c], U[c]
        tr = a.at[e, "open"] / a.at[s, "open"] - 1 if (s in a.index and e in a.index) else np.nan
        ur = u.at[e, "open"] / u.at[s, "open"] - 1 if (s in u.index and e in u.index) else np.nan
        w = days[(days >= s) & (days <= e)]
        ratio = (a["close"] / u["close"]).reindex(w)
        adjd = [str(d.date()) for d, v in ratio.pct_change().abs().items() if pd.notna(v) and v > 1e-4]
        xr.append({"類別": r["類別"], "date": r["date"].date(), "end": (nxt[r["date"]] or days[-1]).date(), "code": c, "name": name.get(c),
                   "portfolio": r["portfolio"], "period_ret": r["period_ret"], "tej_ret": tr, "未調整價格報酬": ur,
                   "除權息或股本調整日": "、".join(adjd) if adjd else "無", "no_trade_days": int((a["volume_k"].reindex(w).fillna(0) == 0).sum())})
    pd.DataFrame(xr).to_csv(AUD / "極端報酬查核.csv", index=False, encoding="utf-8-sig")

    # 下市／停止交易股票：動態欄位依本版本重算
    dl = pd.read_csv(AUD / "下市股票稽核.csv", dtype=str).fillna("")
    uh["code"] = uh["ticker"].str[:4]; h["code"] = h["ticker"].str[:4]
    for i, r in dl.iterrows():
        c = r["代號"]; u_ = uh[uh["code"] == c]; hh = h[h["code"] == c]
        dl.at[i, "首次入選股票池"] = str(u_["date"].min().date()) if len(u_) else ""
        dl.at[i, "最後入選股票池"] = str(u_["date"].max().date()) if len(u_) else ""
        dl.at[i, "入選調倉次數"] = str(int(u_["date"].nunique()))
        dl.at[i, "曾被持有次數"] = str(int(len(hh)))
        dl.at[i, "持有策略"] = "、".join(sorted(hh["portfolio"].unique())) if len(hh) else ""
        dl.at[i, "最後持有調倉日"] = str(hh["date"].max().date()) if len(hh) else ""
        last = pd.Timestamp(r["最後交易日（TEJ）"])
        held = any((d <= last) and (nxt[d] is None or ex1(nxt[d]) > last) for d in hh["date"].unique())
        dl.at[i, "停止交易時是否持有"] = "是" if held else "否"
    dl.to_csv(AUD / "下市股票稽核.csv", index=False, encoding="utf-8-sig")
    print(dl[["代號", "名稱", "入選調倉次數", "曾被持有次數", "持有策略", "停止交易時是否持有"]].to_string())
    print("停牌筆數", len(sp), "極端", len(xr))


if __name__ == "__main__":
    main()
