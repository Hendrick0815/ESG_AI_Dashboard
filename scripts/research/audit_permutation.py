"""置換重要性（permutation importance）稽核：以凍結研究版本之設定重算表 4-14 最右欄，並輸出逐期與逐次明細。

計算與 run_research.py main() 之 permutation 區塊完全相同（同一訓練截止日、同一評估窗、同一亂數種子與抽樣順序），
只多記錄：
  - 置換前逐期 Rank IC（每個評估日一筆）
  - 每個特徵 10 次打亂後之逐期 Rank IC 與每次平均 IC
  - 欄位公式：IC 變化 = 打亂後平均 Rank IC − 打亂前平均 Rank IC（論文表 4-14 採此方向）；
              run_research.py 原輸出之 ic_drop_mean = 打亂前 − 打亂後 = −(IC 變化)
並與凍結版本 tables/table_4_8b_permutation_importance.csv 逐列比對。
輸出：outputs/research/audit_p1/置換重要性_逐期RankIC.csv、置換重要性_逐次打亂.csv、置換重要性_彙總.csv、置換重要性_摘要.json
用法：python scripts/research/audit_permutation.py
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
os.environ["ESG_KEEP_PANEL"] = "1"
import run_research as rr  # noqa: E402
from src import pipeline  # noqa: E402
from src.models import Model  # noqa: E402

OUT = ROOT / "outputs" / "research" / "audit_p1"


def main():
    cfg = json.loads((ROOT / "research_config.json").read_text(encoding="utf-8"))
    rr.apply_config(cfg)
    tmp = ROOT / "outputs" / "research" / "_audit_tmp"
    tmp.mkdir(parents=True, exist_ok=True)
    ds, px, elig, base = rr.build_dataset(cfg, tmp)
    p = pipeline.Params(model_name=cfg["model"], top_n=cfg["top_n"], n_estimators=cfg["n_estimators"],
                        esg_weight=cfg["esg_weight"], weighting=cfg["weighting"], risk_control=cfg["risk_control"],
                        start=cfg["history_start"], end=cfg["data_cutoff"])
    t0 = time.time()
    res = pipeline.run(ds, p)
    print(f"重跑完成 {time.time() - t0:.0f}s", flush=True)

    # ---- 以下與 run_research.py 之 permutation 區塊相同，只多記錄明細
    rb = pd.DatetimeIndex(res.rebalance_dates)
    panel = res.panel
    days = pd.DatetimeIndex(sorted(panel["date"].unique()))
    known = [d for d in rb if panel.loc[panel["date"] == d, "fwd_ret"].notna().sum() > 50]
    evd = known[-12:]
    pos = days.get_loc(evd[0])
    train_end = days[pos - cfg["hold_days"]]
    feats = list(res.wf_features)
    samp = set(days[::cfg["train_sample_every_days"]])
    tr = panel[(panel["date"] <= train_end) & panel["date"].isin(samp)].dropna(subset=["fwd_ret"])
    med = tr[feats].median()
    mdl = Model(cfg["model"], cfg["n_estimators"]).fit(tr[feats].fillna(med), tr["fwd_ret"] - tr.groupby("date")["fwd_ret"].transform("mean"))
    V = panel[panel["date"].isin(evd)].dropna(subset=["fwd_ret"])
    X = V[feats].fillna(med)
    y = V["fwd_ret"] - V.groupby("date")["fwd_ret"].transform("mean")

    def ic_by_date(Xm):
        pr = pd.Series(mdl.predict(Xm), index=Xm.index)
        return pd.Series({d: pr[g.index].rank().corr(y[g.index].rank()) for d, g in V.groupby("date")})

    base = ic_by_date(X)
    base_ic = float(np.nanmean(base.values))
    rng = np.random.default_rng(cfg["random_seed"])
    per_date, per_rep, summ = [], [], []
    n_by_date = V.groupby("date").size()
    for d, v in base.items():
        per_date.append({"評估日": d.date(), "股票數": int(n_by_date[d]), "特徵": "（置換前）", "打亂次": 0, "Rank_IC": v})
    for f in feats:
        reps = []
        for k in range(10):
            Xp = X.copy()
            Xp[f] = X.groupby(V["date"])[f].transform(lambda s: s.sample(frac=1, random_state=int(rng.integers(1e9))).values)
            s = ic_by_date(Xp)
            m = float(np.nanmean(s.values))
            reps.append(m)
            per_rep.append({"特徵": f, "打亂次": k + 1, "打亂前平均IC": base_ic, "打亂後平均IC": m,
                            "IC變化（後−前）": m - base_ic})
            for d, v in s.items():
                per_date.append({"評估日": d.date(), "股票數": int(n_by_date[d]), "特徵": f, "打亂次": k + 1, "Rank_IC": v})
        reps = np.array(reps)
        chg = reps - base_ic
        summ.append({"特徵": f, "打亂前平均IC": base_ic, "打亂後平均IC（10次平均）": reps.mean(),
                     "IC變化（後−前）平均": chg.mean(), "IC變化標準差": chg.std(),
                     "IC變化>0次數": int((chg > 0).sum()), "IC變化<0次數": int((chg < 0).sum()),
                     "ic_drop_mean（原欄位＝前−後）": -chg.mean()})
    summ = pd.DataFrame(summ).sort_values("IC變化（後−前）平均")

    # ---- 與凍結版本比對
    frozen = pd.read_csv(ROOT / "outputs" / "research" / cfg["run_id"] / "tables" / "table_4_8b_permutation_importance.csv").set_index("feature")
    diff = (summ.set_index("特徵")["ic_drop_mean（原欄位＝前−後）"] - frozen["ic_drop_mean"]).abs()
    OUT.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(per_date).to_csv(OUT / "置換重要性_逐期RankIC.csv", index=False, encoding="utf-8-sig")
    pd.DataFrame(per_rep).to_csv(OUT / "置換重要性_逐次打亂.csv", index=False, encoding="utf-8-sig")
    summ.to_csv(OUT / "置換重要性_彙總.csv", index=False, encoding="utf-8-sig")
    info = {"訓練截止日": str(train_end.date()), "評估日": [str(d.date()) for d in evd], "評估筆數": int(len(V)),
            "打亂前平均RankIC": base_ic, "凍結版本base_ic": float(frozen["base_ic"].iloc[0]),
            "與凍結版本最大差異": float(diff.max()), "特徵數": len(feats),
            "公式": "Rank IC_t = Spearman(模型預測_t, 同日去均值後之未來 20 日報酬_t)；平均 IC = 12 期平均；"
                    "IC 變化 = 打亂後平均 IC − 打亂前平均 IC（打亂：同一評估日內隨機重排該特徵，10 次）",
            "程式位置": "scripts/research/run_research.py main() permutation 區塊（第 379–413 行）"}
    (OUT / "置換重要性_摘要.json").write_text(json.dumps(info, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(info, ensure_ascii=False, indent=2))
    print(summ.to_string())


if __name__ == "__main__":
    main()
