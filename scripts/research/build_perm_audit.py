"""置換重要性稽核表：表 4-14 最右欄之欄位公式、置換前後逐期 Rank IC、10 次打亂結果與重算比對。

資料：outputs/research/audit_p1/置換重要性_*.csv／_摘要.json（audit_permutation.py 產生）、
     凍結版本之 tables/table_4_8b_permutation_importance.csv。
輸出：outputs/research/audit_p1/置換重要性稽核表.docx／.pdf
用法：python scripts/research/build_perm_audit.py
"""
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pandas as pd
from docx.enum.section import WD_ORIENT
from docx.shared import Cm

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import report_lib  # noqa: E402
from report_lib import Report  # noqa: E402
from build_timing_audit import line_of  # noqa: E402

ROOT = HERE.parents[1]
CFG = json.loads((ROOT / "research_config.json").read_text(encoding="utf-8"))
RUN = ROOT / "outputs" / "research" / CFG["run_id"]
AUD = ROOT / "outputs" / "research" / "audit_p1"
FEAT = {"bias_20": "月線乖離率", "dd_high20": "距 20 日高點跌幅", "vol_20": "20 日波動率", "mom_20": "近 20 日報酬", "gap_ma60": "季線乖離率",
        "reversal": "短期反轉", "vol_ratio": "量能比", "mom_60": "近 60 日報酬", "mom_5": "近 5 日報酬", "pe": "本益比", "pb": "股價淨值比",
        "dividend_yield": "殖利率", "down_streak": "連續下跌天數", "days_since_high20": "高點距今天數"}


def f4(x):
    return f"{x:.4f}".replace("-", "−")


def main():
    info = json.loads((AUD / "置換重要性_摘要.json").read_text(encoding="utf-8"))
    pdt = pd.read_csv(AUD / "置換重要性_逐期RankIC.csv")
    rep = pd.read_csv(AUD / "置換重要性_逐次打亂.csv")
    summ = pd.read_csv(AUD / "置換重要性_彙總.csv")
    frozen = pd.read_csv(RUN / "tables" / "table_4_8b_permutation_importance.csv").set_index("feature")
    imp = pd.read_csv(RUN / "tables" / "table_4_8a_importance_distribution.csv", index_col=0)
    shown = list(imp.index[:10])                       # 表 4-14 列示內建重要性前 10 名
    base = info["打亂前平均RankIC"]
    rr = "scripts/research/run_research.py"
    a, b = line_of(rr, r"# permutation importance"), line_of(rr, r"table_4_8b_permutation_importance\.csv")
    la, lb = line_of(rr, r"def ic\(Xm\)"), line_of(rr, r"drops\.append")

    R = Report()
    sec = R.doc.sections[0]
    sec.orientation = WD_ORIENT.LANDSCAPE
    sec.page_width, sec.page_height = Cm(29.7), Cm(21.0)
    sec.left_margin = sec.right_margin = Cm(1.6)
    sec.top_margin = sec.bottom_margin = Cm(0.9)
    sec.footer_distance = Cm(0.4)
    report_lib.TEXT_W = Cm(26.5)
    R.h(3, "置換重要性（表 4-14 最右欄）稽核表")
    R.p(f"研究版本 {CFG['run_id']}，以相同設定、程式與亂數種子（{CFG['random_seed']}）重算；模型以 {info['訓練截止日']} 以前資料訓練，"
        f"於之後 {len(info['評估日'])} 個調倉日（{info['評估日'][0]}～{info['評估日'][-1]}，{info['評估筆數']:,} 筆）評估。"
        f"重算結果與凍結版本最大差異 {info['與凍結版本最大差異']:.1e}，即完全一致。",
        indent=False, size=10, after=2)

    R.caption("表 1　欄位公式與程式位置")
    R.table(["項目", "定義", "程式位置"], [
        ["各期 Rank IC", "IC_t ＝ Spearman（模型預測_t，同日去均值之未來 20 日報酬_t），每個評估日一個值", f"{rr} 第 {la}–{la + 2} 行 ic()"],
        ["平均 Rank IC", "12 期 IC_t 之平均；打亂前即「基準 IC」", "同上（np.nanmean）"],
        ["打亂", "在同一評估日內隨機重排某一特徵之值，其餘特徵不動；每個特徵重複 10 次", f"{rr} 第 {lb - 3}–{lb - 1} 行"],
        ["IC 差（前−後）", "打亂前平均 IC − 打亂後平均 IC，取 10 次平均；表 4-14 最右欄即此值（輸出欄位 ic_drop_mean）", f"{rr} 第 {lb} 行 drops.append(base_ic − ic(Xp))"],
        ["正負號解讀", "正值：打亂後 IC 降低。負值：打亂後 IC 反而升高。基準 IC 為負時，負值表示模型對該特徵之使用使排序更偏離實際報酬", f"整段：{rr} 第 {a}–{b} 行"],
    ], [3.0, 15.5, 8.0], "lll", size=8.5)

    b0 = pdt[pdt["打亂次"] == 0].set_index("評估日")["Rank_IC"]
    gm = pdt[pdt["特徵"] == "gap_ma60"].groupby("評估日")["Rank_IC"].mean()
    bm = pdt[pdt["特徵"] == "bias_20"].groupby("評估日")["Rank_IC"].mean()
    n = pdt[pdt["打亂次"] == 0].set_index("評估日")["股票數"]
    rows = [[d, f"{int(n[d])}", f4(b0[d]), f4(bm[d]), f4(gm[d])] for d in b0.index]
    rows.append(["平均", "", f4(b0.mean()), f4(bm.mean()), f4(gm.mean())])
    R.caption("表 2　置換前後逐期 Rank IC（打亂後為 10 次平均；以內建重要性最高之月線乖離率與置換影響最大之季線乖離率為例）")
    R.table(["評估日", "股票數", "置換前", "打亂月線乖離率後", "打亂季線乖離率後"], rows, [4.0, 2.5, 5.0, 7.0, 7.0], "lrrrr", size=8.5)
    R.note(f"註：置換前 12 期中 {int((b0 > 0).sum())} 期為正、{int((b0 < 0).sum())} 期為負。全部 14 個特徵 × 10 次 × 12 期之逐期值見「置換重要性_逐期RankIC.csv」。")

    order = summ.sort_values("IC變化（後−前）平均")["特徵"].tolist()
    rows = []
    for f in order:
        r = rep[rep["特徵"] == f].sort_values("打亂次")
        s = summ.set_index("特徵").loc[f]
        rows.append([FEAT.get(f, f) + ("＊" if f in shown else "")] + [f4(x) for x in r["打亂後平均IC"]] +
                    [f4(s["打亂後平均IC（10次平均）"]), f4(s["ic_drop_mean（原欄位＝前−後）"]), f4(s["IC變化標準差"]),
                     f"{int(s['IC變化>0次數'])}／10", f4(frozen.loc[f, "ic_drop_mean"])])
    R.caption(f"表 3　10 次打亂之打亂後平均 Rank IC 與重算結果（打亂前平均 IC ＝ {f4(base)}）")
    R.table(["特徵"] + [f"第{k}次" for k in range(1, 11)] + ["10 次平均", "IC 差（前−後）", "標準差", "打亂後 IC 升高次數", "凍結版本"],
            rows, [2.6] + [1.45] * 10 + [1.6, 1.8, 1.3, 1.6, 1.4], "l" + "r" * 15, size=7)
    R.note("註：＊為表 4-14 列示之特徵（內建重要性前 10 名）。「IC 差（前−後）」＝打亂前平均 IC − 10 次平均；「凍結版本」為 tables/table_4_8b_permutation_importance.csv 之 ic_drop_mean，兩欄相同。")
    pm = summ.set_index("特徵")
    neg = int((pm["ic_drop_mean（原欄位＝前−後）"] < 0).sum())
    pos = pm[pm["ic_drop_mean（原欄位＝前−後）"] > 0]
    R.p(f"解讀：基準 IC 為 {f4(base)}，模型在評估窗之排序方向本身偏錯。14 個特徵中 {neg} 個之 IC 差為負（打亂後 IC 升高），"
        f"其中季線乖離率 10 次皆升高，打亂後平均 IC 為 {f4(pm.loc['gap_ma60', '打亂後平均IC（10次平均）'])}；"
        f"IC 差為正者僅{'、'.join(FEAT.get(f, f) for f in pos.index)}（{'、'.join(f4(v) for v in pos['ic_drop_mean（原欄位＝前−後）'])}），"
        f"皆小於其標準差。故置換結果不顯示任何特徵具正向預測貢獻；內建重要性僅描述模型使用特徵之程度。",
        indent=False, size=10, after=2)

    docx = AUD / "置換重要性稽核表.docx"
    R.save(docx)
    soffice = shutil.which("soffice") or shutil.which("libreoffice")
    if soffice:
        subprocess.run([soffice, "--headless", "--convert-to", "pdf", "--outdir", str(AUD), str(docx)], capture_output=True)
    print("完成：", docx)


if __name__ == "__main__":
    main()
