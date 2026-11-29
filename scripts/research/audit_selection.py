"""選股條件稽核：以凍結研究版本之設定重跑選股（不覆寫凍結版本），逐次調倉記錄三個投組的候選數、排除數與持股。

做法：與 run_research.py 相同的資料與 pipeline.run()，只在 backtest.score_strategies() 外層記錄：
  - 股票池檔數、有 AI 預測者、有 TESG 評等者
  - AI+ESG 排名前之排除條件（apply_esg_rules：爭議分數 > 3、EPS < 0）實際排除之檔數，以及資料中是否有這兩個欄位
  - 最後 20 檔持股，並與凍結版本之 holdings.csv 逐檔比對
輸出：outputs/research/audit_p1/選股條件稽核.csv、選股條件稽核_摘要.json
用法：python scripts/research/audit_selection.py
"""
import json
import sys
import time
from pathlib import Path

import pandas as pd

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(ROOT))
import run_research as rr  # noqa: E402
from src import backtest as bt, pipeline  # noqa: E402

OUT = ROOT / "outputs" / "research" / "audit_p1"
LOG = []


def main():
    cfg = json.loads((ROOT / "research_config.json").read_text(encoding="utf-8"))
    rr.apply_config(cfg)
    tmp = ROOT / "outputs" / "research" / "_audit_tmp"
    tmp.mkdir(parents=True, exist_ok=True)
    ds, px, elig, base = rr.build_dataset(cfg, tmp)

    orig_score, orig_rules = bt.score_strategies, bt.apply_esg_rules
    state = {}

    def rules(df):
        out = orig_rules(df)
        state["has_controversy"] = "controversy_score" in df.columns
        state["has_eps"] = "eps" in df.columns
        state.setdefault("calls", []).append((len(df), len(out)))   # 第 1 次：AI+ESG；第 2 次：規則式 ESG
        return out

    def score(snapshot, esg_weight, risk_filters=False, industry_weight=None):
        state.clear()
        sc = orig_score(snapshot, esg_weight, risk_filters, industry_weight)
        calls = state.get("calls", [])
        has_pred = "pred" in snapshot.columns and snapshot["pred"].notna().any()
        ae = calls[0] if has_pred and calls else (None, None)
        es = calls[-1] if calls else (None, None)
        LOG.append({"date": pd.Timestamp(snapshot["date"].iloc[0]) if "date" in snapshot.columns else pd.NaT,
                    "股票池檔數": len(snapshot),
                    "有AI預測": int(snapshot["pred"].notna().sum()) if "pred" in snapshot.columns else 0,
                    "有TESG評等": int(snapshot["esg_total"].notna().sum()) if "esg_total" in snapshot.columns else 0,
                    "資料含爭議分數欄位": state.get("has_controversy"), "資料含EPS欄位": state.get("has_eps"),
                    "AI+ESG排除前": ae[0], "AI+ESG排除後": ae[1], "規則式ESG排除前": es[0], "規則式ESG排除後": es[1],
                    "單純AI候選": len(sc.get(bt.STRATEGY_AI, [])), "AI+ESG候選": len(sc.get(bt.STRATEGY_AI_ESG, [])),
                    "規則式ESG候選": len(sc.get(bt.STRATEGY_ESG, []))})
        return sc

    bt.score_strategies = score
    bt.apply_esg_rules = rules
    pipeline.bt.score_strategies = score
    p = pipeline.Params(model_name=cfg["model"], top_n=cfg["top_n"], n_estimators=cfg["n_estimators"],
                        esg_weight=cfg["esg_weight"], weighting=cfg["weighting"], risk_control=cfg["risk_control"],
                        start=cfg["history_start"], end=cfg["data_cutoff"])
    t0 = time.time()
    res = pipeline.run(ds, p)
    print(f"重跑完成 {time.time() - t0:.0f}s", flush=True)

    log = pd.DataFrame(LOG)
    rb = pd.DatetimeIndex(res.rebalance_dates)
    log = log[log["date"].isin(rb)].drop_duplicates("date").reset_index(drop=True)
    log["AI+ESG排除數"] = log["AI+ESG排除前"] - log["AI+ESG排除後"]
    log["規則式ESG排除數"] = log["規則式ESG排除前"] - log["規則式ESG排除後"]
    log["單純AI排除數"] = 0                        # 單純 AI 不呼叫排除函式
    # 持股：與凍結版本逐檔比對
    frozen = pd.read_csv(ROOT / "outputs" / "research" / cfg["run_id"] / "holdings.csv", parse_dates=["date"])
    frozen["portfolio"] = frozen["portfolio"].replace({"單純 ESG": "規則式 ESG 篩選"})
    h = res.holdings[res.holdings["date"].isin(rb)].copy()
    h["portfolio"] = h["portfolio"].map(rr.LABEL).fillna(h["portfolio"])
    for port, col in [("單純 AI", "單純AI"), ("AI+ESG", "AI+ESG"), ("規則式 ESG 篩選", "規則式ESG")]:
        g = h[h["portfolio"] == port].groupby("date")["ticker"]
        log[col + "持股數"] = log["date"].map(g.size()).fillna(0).astype(int)
        log[col + "持股（20 檔）"] = log["date"].map(g.apply(lambda x: "、".join(sorted(t.split(".")[0] for t in x))))
    from build_timing_audit import span
    log["程式位置"] = ("候選與排名：" + span("src/backtest.py", "score_strategies") + "；排除條件：" + span("src/backtest.py", "apply_esg_rules")
                    + "；取前 20 檔：" + span("src/backtest.py", "pick_top") + "；權重：" + span("src/backtest.py", "make_weights"))
    key = lambda d: set(zip(d["date"], d["portfolio"], d["ticker"]))
    same = key(h) == key(frozen)
    log["date"] = log["date"].dt.date
    log.to_csv(OUT / "選股條件稽核.csv", index=False, encoding="utf-8-sig")
    summ = {"調倉次數": len(log), "資料含爭議分數欄位": bool(log["資料含爭議分數欄位"].any()),
            "資料含EPS欄位": bool(log["資料含EPS欄位"].any()), "AI+ESG排除總數": int(log["AI+ESG排除數"].sum()),
            "規則式ESG排除總數": int(log["規則式ESG排除數"].sum()), "單純AI排除總數": 0,
            "持股與凍結版本完全相同": bool(same), "凍結版本持股筆數": len(frozen), "重跑持股筆數": len(h)}
    (OUT / "選股條件稽核_摘要.json").write_text(json.dumps(summ, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(summ, ensure_ascii=False))


if __name__ == "__main__":
    main()
