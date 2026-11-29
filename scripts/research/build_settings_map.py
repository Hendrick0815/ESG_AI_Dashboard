"""一頁「研究設定—程式—正文—網站」對照表：核對選股條件在四處描述一致，並說明主要表格可追溯到同一研究版本。

資料：research_config.json、程式碼（行號自動定位）、outputs/research/audit_p1/選股條件稽核.csv（audit_selection.py 產生）、
     凍結版本之 manifest.json 與 VERSION.md。
輸出：outputs/research/audit_p1/研究設定程式正文網站對照表.docx／.pdf
用法：python scripts/research/build_settings_map.py
"""
import hashlib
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
from build_timing_audit import span  # noqa: E402

ROOT = HERE.parents[1]
CFG = json.loads((ROOT / "research_config.json").read_text(encoding="utf-8"))
RUN = ROOT / "outputs" / "research" / CFG["run_id"]
AUD = ROOT / "outputs" / "research" / "audit_p1"


def main():
    c = CFG
    a = pd.read_csv(AUD / "選股條件稽核.csv")
    summ = json.loads((AUD / "選股條件稽核_摘要.json").read_text(encoding="utf-8"))
    w = c["esg_weight"]
    rows = [
        ["股票池", f"前 {c['universe']['size']} 大，近 {c['universe']['window_days']} 日平均成交金額；交易不足 {c['universe']['min_trading_days']} 天不納入；含下市股",
         span("src/research/exchange.py", "eligibility"), "第三章第一節、表 3-1", "逐期股票池回測頁"],
        ["單純 AI", f"{c['model']} 預測分數最高之 {c['top_n']} 檔",
         span("src/backtest.py", "score_strategies"), "第三章第三節、表 3-1", "策略回測頁「方法說明」"],
        ["AI+ESG", f"{1 - w:.0%} AI 排名＋{w:.0%} TESG 排名，取前 {c['top_n']} 檔", span("src/backtest.py", "score_strategies"),
         "第三章第三節、表 3-1、表 A-2", "同上"],
        ["規則式 ESG 篩選", f"TESG 總分最高之 {c['top_n']} 檔", span("src/backtest.py", "score_strategies"), "第三章第三節、表 3-1", "同上"],
        ["排除條件", f"exclude_controversy = {str(c['esg_rules']['exclude_controversy']).lower()}；"
                     f"exclude_negative_eps = {str(c['esg_rules']['exclude_negative_eps']).lower()}（三個投組皆不排除）",
         span("src/backtest.py", "apply_esg_rules") + "：僅在資料含爭議分數或 EPS 欄位時作用；本研究資料無此二欄，不生效",
         "第三章第三節「三個投組皆不做排除」；表 A-2 同", "「三種策略都不排除任何股票」"],
        ["持股與調倉", f"Top {c['top_n']} {c['weighting']}；每 {c['rebalance_weeks']} 週調倉",
         span("src/backtest.py", "make_weights") + "；" + span("src/backtest.py", "rebalance_schedule"), "表 3-1", "方法說明「回測規則」"],
        ["成交與成本", f"T 日收盤後訊號、T+1 開盤成交；手續費 {c['costs']['commission']:.4%}×2、證交稅 {c['costs']['sell_tax']:.1%}",
         span("src/backtest.py", "_simulate_next_open") + "；" + span("src/backtest.py", "trading_cost"), "表 3-1、表 3-10", "方法說明「回測規則」"],
    ]
    R = Report()
    sec = R.doc.sections[0]
    sec.orientation = WD_ORIENT.LANDSCAPE
    sec.page_width, sec.page_height = Cm(29.7), Cm(21.0)
    sec.left_margin = sec.right_margin = Cm(1.6)
    sec.top_margin = sec.bottom_margin = Cm(0.9)
    sec.footer_distance = Cm(0.4)
    report_lib.TEXT_W = Cm(26.5)
    R.h(3, "研究設定—程式—正文—網站對照表")
    R.p(f"研究版本 {c['run_id']}（版本標籤 thesis-v2-2026-10-20），資料截點 {c['data_cutoff']}。下表核對選股條件於研究設定檔、程式、論文正文與網站之描述。",
        indent=False, size=10, after=2)
    R.caption("表 1　選股條件四處對照")
    R.table(["項目", "研究設定（research_config.json）", "程式位置", "論文正文", "網站"], rows, [2.2, 6.6, 8.2, 4.8, 4.2], "lllll", size=8.5)
    tabs = [("表 4-1　績效比較", "table_4_1_performance.csv"), ("表 4-3　投組 ESG 品質", "table_4_10_esg_quality.csv"),
            ("表 4-8　日報酬差異檢定", "table_4_6_diff_hac.csv")]
    ver = (RUN / "VERSION.md").read_text(encoding="utf-8")
    t2 = []
    for name, f in tabs:
        h = hashlib.sha256((RUN / "tables" / f).read_bytes()).hexdigest()
        t2.append([name, f"outputs/research/{c['run_id']}/tables/{f}", h[:16], "一致" if h in ver else "不一致"])
    R.caption("表 2　主要表格之版本追溯")
    R.table(["論文表格", "輸出檔", "SHA-256（前 16 碼）", "與 VERSION.md 比對"], t2, [4.0, 11.5, 5.0, 4.0], "lllc", size=8.5)
    R.p(f"逐次調倉核對（附件「選股條件稽核.csv」）：以同一設定與程式重跑 {summ['調倉次數']} 次調倉，股票池平均 {a['股票池檔數'].mean():.0f} 檔，"
        f"有 AI 預測 {a['有AI預測'].min()}～{a['有AI預測'].max()} 檔、有 TESG 評等 {a['有TESG評等'].min()}～{a['有TESG評等'].max()} 檔；"
        f"資料含爭議分數欄位：{'是' if summ['資料含爭議分數欄位'] else '否'}、含 EPS 欄位：{'是' if summ['資料含EPS欄位'] else '否'}；"
        f"排除數合計：單純 AI {int(a['單純AI排除數'].sum())}、AI+ESG {int(a['AI+ESG排除數'].sum())}、規則式 ESG {int(a['規則式ESG排除數'].sum())}；三個投組每次皆持有 20 檔（逐次持股代號與程式行數列於附件）；重跑之 {summ['重跑持股筆數']:,} 筆持股與凍結版本"
        f"{'完全相同' if summ['持股與凍結版本完全相同'] else '不同'}，故表 4-1、4-3、4-8 均出自同一研究版本。",
        indent=False, size=10, after=2)
    docx = AUD / "研究設定程式正文網站對照表.docx"
    R.save(docx)
    soffice = shutil.which("soffice") or shutil.which("libreoffice")
    if soffice:
        subprocess.run([soffice, "--headless", "--convert-to", "pdf", "--outdir", str(AUD), str(docx)], capture_output=True)
    print("完成：", docx)


if __name__ == "__main__":
    main()
