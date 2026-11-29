"""可執行超額報酬稽核表：表 4-9 訊號指標與正式回測口徑（T+1 開盤進出）之毛額／淨額超額報酬逐期對照。

資料：outputs/research/audit_p1/可執行超額報酬_逐期.csv、_摘要.json（audit_execution.py 產生）。
輸出：outputs/research/audit_p1/可執行超額報酬稽核表.docx／.pdf
用法：python scripts/research/build_exec_audit.py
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

ROOT = HERE.parents[1]
CFG = json.loads((ROOT / "research_config.json").read_text(encoding="utf-8"))
AUD = ROOT / "outputs" / "research" / "audit_p1"


def P(x, d=2):
    return "—" if pd.isna(x) else f"{x * 100:.{d}f}%".replace("-", "−")


def main():
    per = pd.read_csv(AUD / "可執行超額報酬_逐期.csv")
    s = json.loads((AUD / "可執行超額報酬_摘要.json").read_text(encoding="utf-8"))
    R = Report()
    sec = R.doc.sections[0]
    sec.orientation = WD_ORIENT.LANDSCAPE
    sec.page_width, sec.page_height = Cm(29.7), Cm(21.0)
    sec.left_margin = sec.right_margin = Cm(1.6)
    sec.top_margin = sec.bottom_margin = Cm(0.9)
    sec.footer_distance = Cm(0.4)
    report_lib.TEXT_W = Cm(26.5)
    R.h(3, "模型選股能力之可執行口徑核對（表 4-9）")
    R.p(f"研究版本 {CFG['run_id']}。以同一設定與程式重跑，取得正式回測之持股、日報酬與隔夜報酬（scripts/research/audit_execution.py）。"
        f"淨額與正式回測日報酬逐日比對之最大差異：單純 AI {s['與正式回測逐日最大差異']['單純 AI']:.1e}、AI+ESG {s['與正式回測逐日最大差異']['AI+ESG']:.1e}。",
        indent=False, size=10, after=2)
    R.caption("表 1　口徑定義與彙總（每期平均，Newey-West 標準誤）")
    rows = []
    for lbl, k, d in [("訊號：前 20 檔超額報酬（表 4-9）", "訊號口徑（表4-9）", "d 收盤 → d+10 個交易日收盤；模型分數前 20 檔等權減股票池平均；未扣成本"),
                      ("可執行：單純 AI 毛額超額", "單純AI毛額超額", "d+1 開盤換股 → 下一調倉日收盤；正式回測持股、權重漂移；減同時點之股票池等權；成本 0"),
                      ("可執行：單純 AI 淨額超額", "單純AI淨額超額", "同上，扣手續費（買賣各 0.1425%）與證交稅 0.3%；成本於成交日自淨值扣除、計入新持有期"),
                      ("可執行：AI+ESG 毛額超額", "AI+ESG毛額超額", "同單純 AI 毛額"), ("可執行：AI+ESG 淨額超額", "AI+ESG淨額超額", "同單純 AI 淨額")]:
        h = s[k]
        rows.append([lbl, d, P(h["平均"]), P(h["HAC標準誤"]), ('< 0.001' if h['p'] < 0.001 else f"{h['p']:.3f}"), f"{h['大於0比例']:.0%}", str(h["期數"])])
    R.table(["指標", "計算方式", "平均", "HAC 標準誤", "p", "大於 0 比例", "期數"], rows, [5.0, 12.0, 1.8, 2.0, 1.4, 2.0, 1.2], "llrrrrr", size=8)
    R.p(f"103／104 期：可執行口徑共 {s['調倉次數']} 期，其中最後一期為 {s['最後一期']}，未滿一個調倉週期但已實際持有，故計入；"
        f"訊號口徑需要 10 個交易日之未來報酬，最後一次調倉至資料截點不足 10 日，故為 {s['表4-9期數']} 期。"
        f"另，調倉採每 2 週固定日曆，遇連假時一期可能少於 10 個交易日，而訊號口徑固定以 10 個交易日計算，兩者之期間不完全相同。"
        f"單純 AI 每期平均成本 {P(s['單純AI每期平均成本'])}；不含最後一期時，淨額超額平均 {P(s['單純AI淨額超額（103期，不含最後一期）']['平均'])}（p = {s['單純AI淨額超額（103期，不含最後一期）']['p']:.3f}）。",
        indent=False, size=10, after=2)
    R.caption("表 2　逐期明細（單純 AI；報酬為該期累積報酬）")
    rows = [[r["調倉日"], r["成交日"], r["期末"], str(r["交易日數"]), P(r["股票池等權"]), P(r["單純AI毛額"]), P(r["單純AI成本"]),
             P(r["單純AI淨額"]), P(r["單純AI毛額超額"]), P(r["單純AI淨額超額"]), P(r["訊號口徑超額（表4-9）"])] for _, r in per.iterrows()]
    R.table(["調倉日", "成交日（開盤）", "期末（收盤）", "日數", "股票池等權", "毛額", "成本", "淨額", "毛額超額", "淨額超額", "訊號口徑超額"],
            rows, [2.4, 2.6, 2.4, 1.2, 2.4, 2.2, 1.8, 2.2, 2.4, 2.4, 2.6], "lllrrrrrrrr", size=7.5)
    R.note("註：毛額超額＝毛額－股票池等權；淨額超額＝淨額－股票池等權；訊號口徑超額即表 4-9 之逐期值（最後一期無法計算）。AI+ESG 之逐期值見可執行超額報酬_逐期.csv。")
    docx = AUD / "可執行超額報酬稽核表.docx"
    R.save(docx)
    soffice = shutil.which("soffice") or shutil.which("libreoffice")
    if soffice:
        subprocess.run([soffice, "--headless", "--convert-to", "pdf", "--outdir", str(AUD), str(docx)], capture_output=True)
    print("完成：", docx)


if __name__ == "__main__":
    main()
