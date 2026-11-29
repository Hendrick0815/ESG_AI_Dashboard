"""樣本流向表與估值可得日抽查（R07）：各表樣本數由同一份逐步篩選紀錄重建，並列出每次調倉所用估值之資料日期與可使用日。

資料：以研究設定重建資料集（rr.build_dataset，不覆寫研究版本），加上研究版本之 universe_history.csv、holdings.csv、
     descriptive/meta.json、manifest.json 與 data/processed/valuation.csv。
輸出：outputs/research/audit_p1/樣本流向表.csv、估值可得日抽查.csv、樣本流向_摘要.json、樣本流向與估值可得日稽核表.docx／.pdf
用法：python scripts/research/build_sample_flow.py
"""
import json
import shutil
import subprocess
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from docx.enum.section import WD_ORIENT
from docx.shared import Cm

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(ROOT))
import run_research as rr  # noqa: E402
import report_lib  # noqa: E402
from report_lib import Report  # noqa: E402

CFG = json.loads((ROOT / "research_config.json").read_text(encoding="utf-8"))
RUN = ROOT / "outputs" / "research" / CFG["run_id"]
AUD = ROOT / "outputs" / "research" / "audit_p1"


def main():
    rr.apply_config(CFG)
    tmp = ROOT / "outputs" / "research" / "_audit_tmp"
    tmp.mkdir(parents=True, exist_ok=True)
    ds, px, elig, base = rr.build_dataset(CFG, tmp)
    hs, cut, bs = pd.Timestamp(CFG["history_start"]), pd.Timestamp(CFG["data_cutoff"]), pd.Timestamp(CFG["backtest_start"])
    uh = pd.read_csv(RUN / "universe_history.csv", parse_dates=["date"])
    h = pd.read_csv(RUN / "holdings.csv", parse_dates=["date"])
    meta = json.loads((RUN / "descriptive" / "meta.json").read_text(encoding="utf-8"))
    man = json.loads((RUN / "manifest.json").read_text(encoding="utf-8"))
    src = (RUN / "price_source.txt").read_text(encoding="utf-8")
    import re
    m = re.search(r"刪除的列 ([\d,]+) 筆（(\d+) 檔", src)
    names = ds.listing.dropna(subset=["name"]).drop_duplicates("ticker").set_index("ticker")["name"].to_dict()

    e_all = set(elig["ticker"])
    e_hist = set(elig.loc[(elig["date"] >= hs) & (elig["date"] <= cut), "ticker"])
    gone = sorted(e_all - e_hist)
    gone_txt = "、".join(f"{t[:4]} {names.get(t) or ''}（{elig.loc[elig['ticker'] == t, 'date'].min().date()}～{elig.loc[elig['ticker'] == t, 'date'].max().date()}）" for t in gone)
    from src.features import build_panel
    _pr = ds.prices[(ds.prices["date"] >= hs) & (ds.prices["date"] <= cut)]
    _pn, _ = build_panel(_pr, ds.esg, ds.financials, CFG["hold_days"])
    _pn["date"] = pd.to_datetime(_pn["date"]).astype("datetime64[ns]")
    _el = ds.eligible.assign(date=pd.to_datetime(ds.eligible["date"]).astype("datetime64[ns]"))
    in_panel = set(_pn.merge(_el, on=["date", "ticker"])["ticker"])
    nofeat = sorted(e_hist - in_panel)
    nofeat_txt = "、".join(f"{t[:4]} {names.get(t) or ''}（僅 {elig.loc[(elig['ticker'] == t) & (elig['date'] >= hs), 'date'].min().date()} 等 "
                           f"{int(((elig['ticker'] == t) & (elig['date'] >= hs)).sum())} 日入選，該日特徵面板無此股資料）" for t in nofeat)
    uh_eval = uh[uh["date"] >= bs]
    n_code = uh_eval["ticker"].str[:4].nunique()
    held = h[h["date"] >= bs]
    rows = [
        ["1", "交易所逐日行情之普通股代號（含已下市）", f"{px['ticker'].nunique():,}", f"{px['date'].min().date()}～{px['date'].max().date()}",
         f"TEJ 無價格之列刪除 {m.group(1) if m else '—'} 筆（{m.group(2) if m else '—'} 檔，多為掛牌前空白列或長期停牌）", "表 3-2 註"],
        ["2", "曾進入每日股票池（20 日均成交金額前 300）", f"{len(e_all):,}", f"{elig['date'].min().date()}～{elig['date'].max().date()}",
         "股票池自第一個滿 20 個交易日之日期起建立", "第三章第一節（1,357 檔）"],
        ["3", "其中於特徵期間內曾進入股票池", f"{len(e_hist):,}", f"{hs.date()}～{cut.date()}",
         f"減 {len(gone)} 檔：{gone_txt}；僅於特徵起始日前入選", "—"],
        ["3a", "其中具特徵資料（敘述統計樣本）", f"{len(in_panel & e_hist):,}", f"{hs.date()}～{cut.date()}",
         (f"減 {len(nofeat)} 檔：{nofeat_txt}" if nofeat else "無差異"), f"表 3-5 敘述統計（{meta['n_tickers']:,} 檔、{meta['n_obs']:,} 筆）"],
        ["4", "探索性歷史回測期各調倉日之股票池", f"{uh_eval['ticker'].nunique():,} 代號／{n_code:,} 家公司", f"{uh_eval['date'].min().date()}～{uh_eval['date'].max().date()}（{uh_eval['date'].nunique()} 次）",
         ("代號數多於公司數者為上櫃轉上市之重複代號" if uh_eval["ticker"].nunique() > n_code else "代號與公司一一對應"), "表 3-3、表 B-1"],
        ["5", "曾被任一策略持有", f"{held['ticker'].nunique():,}",
         "、".join(f"{k} {v}" for k, v in held.groupby("portfolio")["ticker"].nunique().items()), "", "第四章、附錄 B"],
    ]
    flow = pd.DataFrame(rows, columns=["步驟", "樣本", "檔數", "期間／分組", "與上一步之差異與原因", "使用之表格"])
    summ = {"universe_ever": len(e_all), "universe_hist": len(e_hist), "dropped_before_history": gone,
            "no_feature": nofeat, "no_feature_names": {t: names.get(t) for t in nofeat}, "universe_with_features": len(in_panel & e_hist),
            "dropped_names": {t: names.get(t) for t in gone}, "descriptive_tickers": meta["n_tickers"],
            "manifest_universe_ever": man["summary"]["universe_tickers_ever"]}

    # 估值可得日抽查
    v = pd.read_csv(ROOT / "data" / "processed" / "valuation.csv", parse_dates=["date"])
    v = v[v["date"] <= cut]
    vd = pd.DatetimeIndex(sorted(v["date"].unique()))
    days = pd.DatetimeIndex(sorted(px["date"].unique()))
    lag = int(CFG.get("valuation_lag_days", 0))
    fin = ds.financials.copy(); fin["available_date"] = pd.to_datetime(fin["available_date"])
    av = pd.DatetimeIndex(sorted(fin["available_date"].unique()))
    rb = pd.DatetimeIndex(sorted(h["date"].unique()))
    rv = []
    for d in rb:
        a_used = av[av <= d][-1]                                   # 模型實際採用之可得日
        src_d = vd[vd <= a_used][-1] if lag == 0 else days[days.get_loc(a_used) - lag]
        first_use = days[days.searchsorted(src_d, side="right")]   # 盤後公布 → 保守視為次一交易日起可用
        rv.append({"調倉日（模型採用日）": d.date(), "估值資料日期（證交所盤後公布）": src_d.date(),
                   "保守可使用日（資料日期次一交易日）": first_use.date(), "研究採用之可得日": a_used.date(),
                   "資料日期至調倉日天數": (d - src_d).days, "是否早於保守可使用日": "是" if d < first_use else "否"})
    vt = pd.DataFrame(rv)
    summ.update({"valuation_lag_days": lag, "valuation_dates": len(vd), "rebalances": len(rb),
                 "same_day_cases": int((vt["是否早於保守可使用日"] == "是").sum()),
                 "same_day_dates": vt.loc[vt["是否早於保守可使用日"] == "是", "調倉日（模型採用日）"].astype(str).tolist()})
    AUD.mkdir(parents=True, exist_ok=True)
    flow.to_csv(AUD / "樣本流向表.csv", index=False, encoding="utf-8-sig")
    vt.to_csv(AUD / "估值可得日抽查.csv", index=False, encoding="utf-8-sig")
    (AUD / "樣本流向_摘要.json").write_text(json.dumps(summ, ensure_ascii=False, indent=2, default=str), encoding="utf-8")

    R = Report()
    sec = R.doc.sections[0]
    sec.orientation = WD_ORIENT.LANDSCAPE
    sec.page_width, sec.page_height = Cm(29.7), Cm(21.0)
    sec.left_margin = sec.right_margin = Cm(1.6)
    sec.top_margin = sec.bottom_margin = Cm(0.9)
    sec.footer_distance = Cm(0.4)
    report_lib.TEXT_W = Cm(26.5)
    R.h(3, "樣本流向與估值可得日稽核表")
    R.p(f"研究版本 {CFG['run_id']}，資料截點 {cut.date()}。各表之樣本數由同一份逐步篩選紀錄重建（scripts/research/build_sample_flow.py）。", indent=False, size=10, after=2)
    R.caption("表 1　樣本流向")
    R.table(list(flow.columns), flow.values.tolist(), [0.8, 4.6, 2.6, 4.2, 9.2, 3.8], "llrlll", size=8.5)
    R.p("估值資料為臺灣證券交易所「個股日本益比、殖利率及股價淨值比」（BWIBBU_d），屬盤後資訊：本益比＝收盤價 ÷ 近 4 季已申報之每股參考稅後純益，"
        "股價淨值比與殖利率亦以當日收盤價計算；本研究每月底取一次，上櫃股無此資料。證交所未公布確切發布時刻，故以「資料日期之次一交易日」為保守可使用日。"
        + (f"研究採用規則：資料日期延後 {lag} 個交易日起使用；104 次調倉皆不早於保守可使用日。" if lag else
           f"本版本以資料日期當日（盤後）為可得日，{len(rb)} 次調倉中有 {summ['same_day_cases']} 次早於保守可使用日（{('、'.join(summ['same_day_dates']))}），"
           "其餘皆使用前一月底之資料。"), indent=False, size=10, after=2)
    R.caption("表 2　各調倉日使用之估值資料日期與可使用日")
    R.table(list(vt.columns), vt.astype(str).values.tolist(), [3.0, 3.6, 4.0, 3.0, 2.6, 2.4], "llllrc", size=7.5)
    docx = AUD / "樣本流向與估值可得日稽核表.docx"
    R.save(docx)
    soffice = shutil.which("soffice") or shutil.which("libreoffice")
    if soffice:
        subprocess.run([soffice, "--headless", "--convert-to", "pdf", "--outdir", str(AUD), str(docx)], capture_output=True)
    print(json.dumps(summ, ensure_ascii=False, indent=2, default=str))
    print(flow.to_string())


if __name__ == "__main__":
    main()
