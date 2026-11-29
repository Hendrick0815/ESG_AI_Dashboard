"""敏感度檢查（不覆寫凍結版本）：上櫃轉上市之股票在轉上市前同時有 .TWO（櫃買行情）與 .TW（Yahoo 以新代號回補之歷史）兩條序列。
本腳本在建立股票池前，同一日、同一代號若同時有 .TW 與 .TWO，刪除 .TW 列（該日實際於櫃買中心交易），其餘設定與程式完全相同，
輸出至 outputs/research/thesis_2026-10-20_v2_dedupcheck/。
用法：python scripts/research/sens_dedup_listing.py"""
import json, sys
from pathlib import Path
HERE = Path(__file__).resolve().parent; ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(ROOT))
import run_research as rr  # noqa
from src.research import exchange as ex  # noqa

_orig = ex.apply_tej_prices
LOG = {}

def apply_tej_dedup(px, tej):
    p, info = _orig(px, tej)
    code = p["ticker"].str[:4]
    has_two = p.assign(code=code)[p["ticker"].str.endswith(".TWO")][["date", "code"]].drop_duplicates()
    k = p.assign(code=code).merge(has_two.assign(_two=1), on=["date", "code"], how="left")
    drop = (k["_two"] == 1).values & p["ticker"].str.endswith(".TW").values
    LOG["dropped_rows"] = int(drop.sum()); LOG["tickers"] = sorted(p.loc[drop, "ticker"].unique().tolist())
    print("去重複：刪除 .TW 列", LOG, flush=True)
    return p.loc[~drop].copy(), info

ex.apply_tej_prices = apply_tej_dedup
rr.ex.apply_tej_prices = apply_tej_dedup
cfg = json.loads((ROOT / "research_config.json").read_text(encoding="utf-8"))
cfg["run_id"] = cfg["run_id"] + "_dedupcheck"
cp = ROOT / "outputs" / "research" / "_dedup_config.json"
cp.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")
sys.argv = ["run_research.py", "--config", str(cp)]
rr.main()
(ROOT / "outputs" / "research" / cfg["run_id"] / "dedup_log.json").write_text(json.dumps(LOG, ensure_ascii=False, indent=2), encoding="utf-8")
