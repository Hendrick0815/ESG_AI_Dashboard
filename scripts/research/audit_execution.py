"""模型選股能力之可執行口徑核對（表 4-9 補充）：以正式回測之進出場時點（T 日收盤後訊號、T+1 開盤成交），
逐期計算單純 AI（及 AI+ESG）相對「同一股票池等權」之毛額與淨額超額報酬。

做法：以凍結研究版本之設定重跑 pipeline.run()（不覆寫凍結版本），攔截 backtest.simulate() 取得正式回測之
目標權重、日報酬與隔夜報酬，並記錄每個調倉日之股票池（約 300 檔）。之後以同一個 _simulate_next_open()：
  - 淨額：正式設定（手續費買賣各 0.1425%、賣出證交稅 0.3%）——與正式回測 strategy_returns 相同（逐日核對）
  - 毛額：同一組持股，成本設為 0
  - 比較基準：每個調倉日之股票池等權（同樣 T+1 開盤成交、持有期間權重漂移），成本設為 0
每一期＝調倉日 d_k 之次一交易日（開盤換股並扣成本）至下一調倉日 d_{k+1} 收盤；成本計入新持有期第一天。
最後一期自最後一次調倉之次一交易日至資料截點（未滿一個調倉週期）。
表 4-9 之「前 20 檔每期超額報酬」則是 d_k 收盤至 d_k+10 個交易日收盤之報酬、模型分數前 20 檔等權減股票池平均，
未扣成本；最後一次調倉至資料截點不足 10 個交易日，未來報酬無法計算，故少一期（103 期）。
輸出：outputs/research/audit_p1/可執行超額報酬_逐期.csv、可執行超額報酬_摘要.json
用法：python scripts/research/audit_execution.py
"""
import json
import os
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(ROOT))
import run_research as rr  # noqa: E402
from src import backtest as bt, config, pipeline  # noqa: E402
from src.research import stats as rs  # noqa: E402

OUT = ROOT / "outputs" / "research" / "audit_p1"


def main():
    cfg = json.loads((ROOT / "research_config.json").read_text(encoding="utf-8"))
    rr.apply_config(cfg)
    tmp = ROOT / "outputs" / "research" / "_audit_tmp"
    tmp.mkdir(parents=True, exist_ok=True)
    ds, px, elig, base = rr.build_dataset(cfg, tmp)

    cap, uni = {}, {}
    orig_sim, orig_score = bt.simulate, bt.score_strategies

    def sim(targets, ret_wide, risk=None, open_ret=None):
        cap.setdefault("calls", []).append((targets, risk))
        cap["ret_wide"], cap["open_ret"] = ret_wide, open_ret
        return orig_sim(targets, ret_wide, risk, open_ret=open_ret)

    def score(snapshot, esg_weight, risk_filters=False, industry_weight=None):
        uni[pd.Timestamp(snapshot["date"].iloc[0])] = list(snapshot["ticker"])
        return orig_score(snapshot, esg_weight, risk_filters, industry_weight)

    bt.simulate, bt.score_strategies = sim, score
    p = pipeline.Params(model_name=cfg["model"], top_n=cfg["top_n"], n_estimators=cfg["n_estimators"],
                        esg_weight=cfg["esg_weight"], weighting=cfg["weighting"], risk_control=cfg["risk_control"],
                        start=cfg["history_start"], end=cfg["data_cutoff"])
    t0 = time.time()
    res = pipeline.run(ds, p)
    bt.simulate, bt.score_strategies = orig_sim, orig_score
    print(f"重跑完成 {time.time() - t0:.0f}s", flush=True)

    ret_wide, open_ret = cap["ret_wide"], cap["open_ret"]
    names = [s for s in bt.STRATEGIES if res.returns["portfolio"].eq(s).any()]
    tg = dict(zip(names, [c[0] for c in cap["calls"]]))
    sched = sorted(tg[bt.STRATEGY_AI])
    ev_start = pd.Timestamp(cfg["backtest_start"])
    # 股票池等權目標
    uni_t = {d: pd.Series(1.0 / len(uni[d]), index=uni[d]) for d in sched if d in uni}

    def run(targets, cost_on):
        c0, t0_, s0 = config.COMMISSION, config.SELL_TAX, getattr(config, "SLIPPAGE", 0.0)
        if not cost_on:
            config.COMMISSION = config.SELL_TAX = config.SLIPPAGE = 0.0
        try:
            out = bt._simulate_next_open(targets, ret_wide, open_ret, None)
        finally:
            config.COMMISSION, config.SELL_TAX, config.SLIPPAGE = c0, t0_, s0
        return out.set_index("date")

    sims = {"單純AI_淨額": run(tg[bt.STRATEGY_AI], True), "單純AI_毛額": run(tg[bt.STRATEGY_AI], False),
            "AI+ESG_淨額": run(tg[bt.STRATEGY_AI_ESG], True), "AI+ESG_毛額": run(tg[bt.STRATEGY_AI_ESG], False),
            "股票池等權": run(uni_t, False)}
    # 與正式回測逐日核對
    off = res.returns.pivot_table(index="date", columns="portfolio", values="ret")
    chk = {}
    for s, k in [(bt.STRATEGY_AI, "單純AI_淨額"), (bt.STRATEGY_AI_ESG, "AI+ESG_淨額")]:
        a = sims[k]["ret"]; b = off[s].reindex(a.index)
        chk[s] = float((a - b).abs().max())

    days = ret_wide.index
    last = days[days <= pd.Timestamp(cfg["data_cutoff"])][-1]
    # 只取探索性歷史回測期之調倉（與報告之 104 次相同）
    trd = res.trades if hasattr(res, "trades") else None
    rb = pd.DatetimeIndex(res.rebalance_dates)
    rb = rb[rb >= pd.Timestamp(cfg["backtest_start"])] if len(rb[rb >= pd.Timestamp(cfg["backtest_start"])]) else rb
    rows = []
    for k, d in enumerate(rb):
        i0 = days.get_loc(d) + 1
        if i0 >= len(days) or days[i0] > last:
            continue
        end = rb[k + 1] if k + 1 < len(rb) else last
        win = days[(days >= days[i0]) & (days <= end)]
        r = {n: float((1 + s["ret"].reindex(win).fillna(0)).prod() - 1) for n, s in sims.items()}
        cost = float(sims["單純AI_淨額"]["cost"].reindex(win).fillna(0).sum())
        cost_e = float(sims["AI+ESG_淨額"]["cost"].reindex(win).fillna(0).sum())
        rows.append({"調倉日": d.date(), "成交日": days[i0].date(), "期末": end.date(), "交易日數": len(win),
                     "完整週期": k + 1 < len(rb),
                     "股票池等權": r["股票池等權"],
                     "單純AI毛額": r["單純AI_毛額"], "單純AI淨額": r["單純AI_淨額"], "單純AI成本": cost,
                     "單純AI毛額超額": r["單純AI_毛額"] - r["股票池等權"], "單純AI淨額超額": r["單純AI_淨額"] - r["股票池等權"],
                     "AI+ESG毛額超額": r["AI+ESG_毛額"] - r["股票池等權"], "AI+ESG淨額超額": r["AI+ESG_淨額"] - r["股票池等權"],
                     "AI+ESG成本": cost_e})
    per = pd.DataFrame(rows)
    # 表 4-9 原口徑（訊號）：逐期重算以便對照
    ev = res.evaluation.dropna(subset=["pred", "fwd_ret"])
    sig = {}
    for d, g in ev.groupby("date"):
        if len(g) > cfg["top_n"]:
            sig[pd.Timestamp(d).date()] = g.nlargest(cfg["top_n"], "pred")["fwd_ret"].mean() - g["fwd_ret"].mean()
    per["訊號口徑超額（表4-9）"] = per["調倉日"].map(sig)

    def H(col, sub=None):
        x = per[col] if sub is None else per.loc[sub, col]
        h = rs.hac_mean(x.dropna())
        return {"平均": h["est"], "HAC標準誤": h["se"], "p": h["p"], "大於0比例": float((x.dropna() > 0).mean()), "期數": int(x.notna().sum())}

    summ = {
        "調倉次數": int(len(per)), "完整週期": int(per["完整週期"].sum()),
        "最後一期": f"{per['成交日'].iloc[-1]}～{per['期末'].iloc[-1]}（{int(per['交易日數'].iloc[-1])} 個交易日）",
        "表4-9期數": int(per["訊號口徑超額（表4-9）"].notna().sum()),
        "與正式回測逐日最大差異": chk,
        "訊號口徑（表4-9）": H("訊號口徑超額（表4-9）"),
        "單純AI毛額超額": H("單純AI毛額超額"), "單純AI淨額超額": H("單純AI淨額超額"),
        "AI+ESG毛額超額": H("AI+ESG毛額超額"), "AI+ESG淨額超額": H("AI+ESG淨額超額"),
        "單純AI每期平均成本": float(per["單純AI成本"].mean()),
        "單純AI淨額超額（103期，不含最後一期）": H("單純AI淨額超額", per["完整週期"]),
    }
    OUT.mkdir(parents=True, exist_ok=True)
    per.to_csv(OUT / "可執行超額報酬_逐期.csv", index=False, encoding="utf-8-sig")
    (OUT / "可執行超額報酬_摘要.json").write_text(json.dumps(summ, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    print(json.dumps(summ, ensure_ascii=False, indent=2, default=str))


if __name__ == "__main__":
    main()
