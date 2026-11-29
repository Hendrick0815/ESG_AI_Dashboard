"""敏感度檢查（不覆寫凍結版本）：估值資料（證交所 BWIBBU_d：本益比、股價淨值比、殖利率）原以資料日期 d 為可得日
（d 日收盤後形成訊號、d+1 開盤成交）。因證交所未公布確切發布時刻，本腳本採保守規則：可得日延後一個交易日（d+1 起才使用），
其餘設定與程式完全相同；輸出至 outputs/research/thesis_2026-10-20_v2_vallag1/（ROOT 依 run_research 定義）。
用法：python scripts/research/sens_valuation_lag.py"""
import json, sys
from pathlib import Path
HERE = Path(__file__).resolve().parent; ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(ROOT))
import numpy as np, pandas as pd
import run_research as rr  # noqa

_orig = rr.build_dataset
INFO = {}

def build_lag(cfg, out, test_yahoo=False):
    ds, px, elig, base = _orig(cfg, out, test_yahoo)
    f = ds.financials.copy()
    days = pd.DatetimeIndex(sorted(px["date"].unique()))
    a = pd.to_datetime(f["available_date"])
    pos = np.searchsorted(days.values, a.values, side="right")        # 下一個交易日
    nxt = pd.Series([days[p] if p < len(days) else pd.NaT for p in pos], index=f.index)
    INFO.update({"rows": int(len(f)), "cols": [c for c in f.columns if c not in ("ticker", "available_date")],
                 "example_before": str(a.iloc[0].date()), "example_after": str(nxt.iloc[0].date())})
    f["available_date"] = nxt
    ds.financials = f.dropna(subset=["available_date"])
    print("估值可得日延後一個交易日", INFO, flush=True)
    return ds, px, elig, base

rr.build_dataset = build_lag
cfg = json.loads((ROOT / "research_config.json").read_text(encoding="utf-8"))
cfg["run_id"] = cfg["run_id"] + "_vallag1"
cp = ROOT / "outputs" / "research" / "_vallag_config.json"
cp.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")
sys.argv = ["run_research.py", "--config", str(cp), "--skip-long"]
rr.main()
