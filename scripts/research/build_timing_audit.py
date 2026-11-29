"""P1-2 繳交用：一頁「資料可得時點與成交時點稽核表」（含對應程式位置與修正後基準表）。

輸出：outputs/research/audit_p1/資料與交易時點稽核表.docx／.pdf，以及同名 .csv（程式位置的行號自動定位）。
用法：python scripts/research/build_timing_audit.py
"""
import re
import shutil
import subprocess
import sys
import json
from pathlib import Path

import pandas as pd
from docx.enum.section import WD_ORIENT
from docx.shared import Cm

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path(__file__).resolve().parent))
from report_lib import Report  # noqa: E402

CFG = json.loads((ROOT / "research_config.json").read_text(encoding="utf-8"))
RUN = ROOT / "outputs" / "research" / CFG["run_id"]
BASE = ROOT / "outputs" / "research" / CFG.get("baseline_run_id", "thesis_2026-10-20")
VAL_LAG = int(CFG.get("valuation_lag_days", 0))
OUT = ROOT / "outputs" / "research" / "audit_p1"
AUD_VAL = OUT / "估值可得日抽查.csv"


def span(path, func):
    """回傳「path func()（第 a–b 行）」：a 為 def 行，b 為下一個頂層定義的前一行（去掉尾端空行）。"""
    lines = (ROOT / path).read_text(encoding="utf-8").splitlines()
    a = next(i for i, l in enumerate(lines) if re.match(rf"def {func}\b", l))
    b = next((i for i in range(a + 1, len(lines)) if re.match(r"(def |class |[A-Za-z_][A-Za-z_0-9]* *=)", lines[i])), len(lines))
    while b > a and not lines[b - 1].strip():
        b -= 1
    return f"{path} {func}()（第 {a + 1}–{b} 行）"


def line_of(path, pattern):
    lines = (ROOT / path).read_text(encoding="utf-8").splitlines()
    return next(i + 1 for i, l in enumerate(lines) if re.search(pattern, l))


def timing_chain():
    """每次調倉之資料日期、可使用日、訊號日、T+1 成交日與報酬起算日。"""
    hold = pd.read_csv(RUN / "holdings.csv", usecols=["date", "portfolio"])
    rb = sorted(pd.to_datetime(hold["date"].unique()))
    tr = pd.read_csv(RUN / "trades.csv")
    tr = tr[tr["portfolio"] == "單純 AI"]
    exe = sorted(pd.to_datetime(tr["date"].unique()))
    val = pd.read_csv(AUD_VAL, encoding="utf-8-sig") if AUD_VAL.exists() else None
    tes = []
    for f in sorted((ROOT / "data" / "raw" / "tej").glob("tesg*.csv")):
        for enc in ("utf-8-sig", "cp950"):
            try:
                tes.append(pd.read_csv(f, usecols=["TESG評等公告日"], encoding=enc)); break
            except UnicodeDecodeError:
                continue
    ann = sorted(pd.to_datetime(pd.concat(tes)["TESG評等公告日"], errors="coerce").dropna().unique()) if tes else []
    D = lambda x: pd.Timestamp(x).strftime("%Y-%m-%d") if pd.notna(x) else "—"
    rows = []
    for i, t in enumerate(rb):
        e = next((x for x in exe if x > t), None)
        nxt = rb[i + 1] if i + 1 < len(rb) else pd.Timestamp(CFG["data_cutoff"])
        vd = vu = None
        if val is not None:
            v = val[pd.to_datetime(val.iloc[:, 0]) == t]
            if len(v):
                vd, vu = v.iloc[0, 1], v.iloc[0, 3]
        a = max((x for x in ann if x <= t), default=None)
        rows.append([i + 1, D(t), D(t), D(vd) if vd else "—", D(vu) if vu else "—", D(a), D(e),
                     f"{D(e)} 開盤", f"{D(e)} 開盤 → {D(nxt)} 收盤"])
    return pd.DataFrame(rows, columns=["期", "訊號日 T", "股價資料日期", "估值資料日期", "估值可使用日", "最近 TESG 公告日",
                                       "T+1 成交日", "報酬起算", "持有期間"])


def main():
    timing = [
        ["股價、成交量（技術面）", "T 日收盤", "T 日收盤後", "只用 T 日（含）以前之收盤價與成交量",
         span("src/features.py", "add_technical")],
        ["估值（本益比、淨值比、殖利率）", "資料日期之次一交易日" if VAL_LAG else "證交所盤後公布",
         "可使用日 ≤ T" if VAL_LAG else "資料日 ≤ T",
         ("證交所盤後公布、未載明發布時刻，保守延後 1 個交易日；as-of 合併，只取可使用日 ≤ T 之最新一筆" if VAL_LAG
          else "as-of 合併，只取 T 日以前最新一筆"),
         span("src/features.py", "asof_merge") + (f"；scripts/research/run_research.py 第 {line_of('scripts/research/run_research.py', r'valuation_lag_days')} 行起" if VAL_LAG else "")],
        ["ESG（TEJ TESG）", "評等公告日", "公告日 ≤ T", "以「TESG評等公告日」為可用日，as-of 合併",
         span("src/features.py", "asof_merge") + "；src/loaders/tej.py"],
        ["模型訓練樣本", "樣本日之 10 日後", "樣本日 ≤ T−10", "訓練樣本之未來 10 日報酬於 T 日收盤前已實現",
         span("src/models.py", "walk_forward") + f"，cutoff 第 {line_of('src/models.py', r'cutoff = ')} 行"],
        ["調倉訊號日（T）", "—", "T 日收盤後", "每 2 週固定星期，遇休市順延；算出分數與目標權重",
         span("src/backtest.py", "rebalance_schedule")],
        ["成交（T+1）", "—", "T+1 日開盤", "以 TEJ 除權息調整後開盤價換股，並於開盤扣手續費、證交稅",
         span("src/backtest.py", "_simulate_next_open")],
        ["報酬起算", "—", "T+1 日開盤", "舊持股：T 收盤→T+1 開盤；新持股：T+1 開盤→收盤；其後收盤對收盤",
         span("src/backtest.py", "overnight_returns")],
        ["股價來源", "TEJ 盤後", "—", "TEJ 除權息調整後開盤價、收盤價取代混合來源",
         span("src/research/exchange.py", "apply_tej_prices")],
        ["比較基準（ETF、指數）", "當日收盤", "—", "收盤對收盤日報酬（還原收盤價）",
         span("src/backtest.py", "benchmark_returns")],
    ]
    head = ["項目", "資料可得時點", "使用時點", "規則", "程式位置"]
    pd.DataFrame(timing, columns=head).to_csv(OUT / "資料與交易時點稽核表.csv", index=False, encoding="utf-8-sig")

    # 表 2：原始基準（混合價格、收盤成交）取自原始基準版本；對照與本研究取自本版 table_4_11d／table_4_1
    t41 = pd.read_csv(RUN / "tables" / "table_4_1_performance.csv").set_index("投組")
    t0 = pd.read_csv(BASE / "tables" / "table_4_1_performance.csv").set_index("投組")
    t11 = pd.read_csv(RUN / "tables" / "table_4_11d_execution_timing.csv")
    close = t11[t11["成交時點"].str.contains("收盤")].set_index("投組")
    P = lambda x: f"{x * 100:.1f}%"
    bench, cmp_rows = [], []
    for s_ in ["單純 AI", "AI+ESG", "規則式 ESG 篩選"]:
        x = t41.loc[s_]
        bench.append([s_, P(t0.loc[s_, "年化報酬"]), P(close.loc[s_, "年化報酬"]), P(x["年化報酬"]), f"{x['Sharpe']:.2f}", P(x["最大回撤"])])
        cmp_rows.append([s_, t0.loc[s_, "年化報酬"], close.loc[s_, "年化報酬"], x["年化報酬"], x["Sharpe"], x["最大回撤"]])
    pd.DataFrame(cmp_rows, columns=["投組", f"原始基準（{BASE.name}）：混合價格、收盤成交", f"{CFG['run_id']} 持股、收盤成交（對照）",
                                    f"{CFG['run_id']}：TEJ 價格、T+1 開盤成交", "Sharpe", "最大回撤"]
                 ).to_csv(OUT / "成交時點修正前後比較.csv", index=False, encoding="utf-8-sig")
    for b in ["0050", "00850", "00878", "加權指數"]:
        if b in t41.index:
            x = t41.loc[b]
            bench.append([b, P(x["年化報酬"]), P(x["年化報酬"]), P(x["年化報酬"]), f"{x['Sharpe']:.2f}", P(x["最大回撤"])])

    # 表 3：逐期時點紀錄（每次調倉一列）
    chain = timing_chain()
    chain.to_csv(OUT / "資料與交易時點_逐期.csv", index=False, encoding="utf-8-sig")

    R = Report()
    sec = R.doc.sections[0]
    sec.orientation = WD_ORIENT.LANDSCAPE
    sec.page_width, sec.page_height = Cm(29.7), Cm(21.0)
    sec.left_margin = sec.right_margin = Cm(1.6)
    sec.top_margin = sec.bottom_margin = Cm(0.8)
    sec.footer_distance = Cm(0.4)
    import report_lib
    report_lib.TEXT_W = Cm(26.5)
    R.h(3, "資料可得時點與成交時點稽核表")
    R.p(f"時點規則：調倉日 T 收盤後以當時已可取得之資料形成訊號，T+1 日開盤成交，報酬自 T+1 開盤起算。"
        f"研究版本 {CFG['run_id']}，資料截點 {CFG['data_cutoff']}；表 2 並列原始基準（混合價格來源、T 日收盤成交）供比較。"
        "表 2 之策略為 Top 20 等權、每 2 週調倉，已扣手續費（買賣各 0.1425%）與證交稅 0.3%、滑價 0；比較基準不受成交時點影響。"
        "資料來源：TEJ、臺灣證券交易所、證券櫃檯買賣中心、Yahoo Finance、FinMind；本研究整理。",
        indent=False, size=10.5, after=2)
    R.caption("表 1　資料與交易時點稽核")
    R.table(head, timing, [3.9, 2.5, 2.2, 8.6, 8.6], "lccll", size=8.5)
    R.caption("表 2　基準表（探索性歷史回測期 2022-11-01～2026-10-20 年化報酬）")
    R.table(["投組", "原始基準：混合價格、收盤成交", "對照：同一持股、收盤成交", "本研究：TEJ、T+1 開盤成交", "Sharpe（本研究）", "最大回撤（本研究）"],
            bench, [3.0, 4.6, 4.4, 4.6, 2.6, 2.8], "lrrrrr", size=8.5)
    R.caption("表 3　逐期時點紀錄（每次調倉一列；三個投組同一時點；訊號於 T 日收盤後形成）")
    R.table(list(chain.columns), chain.astype(str).values.tolist(), [1.0, 2.6, 2.6, 2.7, 2.7, 2.8, 2.6, 3.0, 4.6], "ccccccccc", size=7.5)
    R.note("註：股價與成交量資料日期即訊號日 T（T 日收盤後計算特徵）；估值資料日期為 T 日可用之最新一筆，可使用日＝資料日期之次一交易日；"
           "TESG 公告日為 T 日以前最近一次評等公告日（各公司依自身公告日 as-of 合併）；成交日取自正式回測交易紀錄（trades.csv）；"
           "報酬起算：新持股自 T+1 開盤起算，舊持股承受 T 收盤至 T+1 開盤之隔夜報酬。完整資料另見「資料與交易時點_逐期.csv」。")
    docx = OUT / "資料與交易時點稽核表.docx"
    R.save(docx)
    soffice = shutil.which("soffice") or shutil.which("libreoffice")
    if soffice:
        subprocess.run([soffice, "--headless", "--convert-to", "pdf", "--outdir", str(OUT), str(docx)], capture_output=True)
    print("完成：", docx)


if __name__ == "__main__":
    main()
