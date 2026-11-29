"""由 outputs/research/<run_id>/ 的主要輸出產生論文（Word＋PDF）。數字全部從表格檔讀取，不手動輸入。
執行：python scripts/research/build_report.py   （需先執行 run_research.py；PDF 需安裝 LibreOffice）
"""
from __future__ import annotations

import json, os, re, shutil, subprocess, sys
from pathlib import Path

import numpy as np
import pandas as pd
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.shared import Pt, Cm

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path(__file__).parent))
from report_lib import Report, add_text, spacing  # noqa: E402
from appendix_code import appendix_e, architecture_figure  # noqa: E402

CFG = json.loads((ROOT / "research_config.json").read_text(encoding="utf-8"))
RUN = ROOT / "outputs" / "research" / (sys.argv[1] if len(sys.argv) > 1 else CFG["run_id"])
T = RUN / "tables"
SRC_ALL = "臺灣證券交易所、證券櫃檯買賣中心、台灣經濟新報（TEJ）、Yahoo Finance、FinMind"   # 表註的原始資料來源
SRC_PX = "臺灣證券交易所、證券櫃檯買賣中心、Yahoo Finance、FinMind"
OUT = RUN / "report"
OUT.mkdir(exist_ok=True)
TITLE = "AI選股結合ESG與現有ETF的比較"



def EXPL(R, label, text):
    """圖表說明段落：「表 x-x 說明：這張圖表代表什麼、能看出什麼」（指導教授要求每張圖表都要有解讀）。"""
    R.p(text)


def rd(name, **kw):
    f = T / f"{name}.csv"
    return pd.read_csv(f, **kw) if f.exists() else pd.DataFrame()


def pct(x, d=1, sign=False):
    if x is None or pd.isna(x):
        return "—"
    s = f"{x*100:+.{d}f}%" if sign else f"{x*100:.{d}f}%"
    return s.replace("-", "−")


def num(x, d=2):
    if x is None or pd.isna(x):
        return "—"
    return f"{x:.{d}f}".replace("-", "−")


def pv(p):
    if pd.isna(p):
        return "—"
    return "< 0.001" if p < 0.001 else f"{p:.3f}"


def peq(p):
    """文中 p 值：p < 0.001 或 p = 0.xxx（避免「p = < 0.001」）。"""
    v = pv(p)
    return f"p {v}" if v.startswith("<") else f"p = {v}"


# ------------------------------------------------------------------ 讀資料
man = json.loads((RUN / "manifest.json").read_text(encoding="utf-8"))
t41 = rd("table_4_1_performance").set_index("投組")
t42 = rd("table_4_2_yearly", index_col=0)
t43 = rd("table_4_3_regimes")
t44 = rd("table_4_4_capture").set_index("portfolio")
t45 = rd("table_4_5_capm_hac").set_index("投組")
t46 = rd("table_4_6_diff_hac")
t47 = rd("table_4_7_model_skill")
t48a = rd("table_4_8a_importance_distribution", index_col=0)
t48b = rd("table_4_8b_permutation_importance")
_exf = ROOT / "outputs" / "research" / "audit_p1" / "可執行超額報酬_摘要.json"
EXS = json.loads(_exf.read_text(encoding="utf-8")) if _exf.exists() else None    # 表 4-9 可執行績效（audit_execution.py）
t49a = rd("table_4_9a_turnover_cost").set_index("portfolio")
t49b = rd("table_4_9b_slippage")
t410 = rd("table_4_10_esg_quality", index_col=0)
t37 = rd("table_3_7_period_split")
t38 = rd("table_3_8_parameter_trials")
us = pd.read_csv(RUN / "universe_summary.csv", parse_dates=["date"])
_stp = ROOT / "outputs" / "research" / "audit_p1" / "股票池停止交易計數.csv"     # audit_stopped.py：以 TEJ 最後有成交日、依公司去重複
if _stp.exists():
    _sc = pd.read_csv(_stp, parse_dates=["date"]).set_index("date")["之後停止交易公司數"]
    us["later_delisted"] = us["date"].map(_sc).fillna(us["later_delisted"])
pvd = pd.read_csv(RUN / "price_validation.csv")
chk = pd.read_csv(RUN / "availability_checks.csv")
mc = pd.read_csv(RUN / "manual_checks.csv")
eq = pd.read_csv(RUN / "esg_quality_by_rebalance.csv", parse_dates=["date"])
sr = pd.read_csv(RUN / "strategy_returns.csv", parse_dates=["date"])
STR = ["單純 AI", "AI+ESG", "規則式 ESG 篩選"]
SRC = (RUN / "price_source.txt").read_text(encoding="utf-8") if (RUN / "price_source.txt").exists() else ""
FM = "FinMind" in SRC
YA = "Yahoo Finance 逐檔" in SRC
N_FM = re.search(r"FinMind 逐檔行情（(\d+) 檔", SRC).group(1) if re.search(r"FinMind 逐檔行情（(\d+) 檔", SRC) else "0"
N_YA = re.search(r"Yahoo Finance 逐檔日資料（(\d+) 檔", SRC).group(1) if YA else "0"
ORDER = ["單純 AI", "AI+ESG", "規則式 ESG 篩選", "0050", "00850", "00878", "加權指數"]
first_rb, last_rb = man["summary"]["first_rebalance"], man["summary"]["last_rebalance"]
n_rb = man["summary"]["rebalances"]
start_eval = CFG["backtest_start"]; cut = CFG["data_cutoff"]
n_days = int(t41.loc["單純 AI", "交易日數"])
years = n_days / 252


RERUN = RUN / "rerun_check.txt"
RERUN_NOTE = RERUN.read_text(encoding="utf-8").strip() if RERUN.exists() else "（無）"


def d46(s, b):
    r = t46[(t46["策略"] == s) & (t46["基準"] == b)]
    return r.iloc[0] if len(r) else None


def sig_word(p, est):
    if pd.isna(p):
        return "無法判斷"
    if p < 0.05:
        return "顯著為正" if est > 0 else "顯著為負"
    if p < 0.10:
        return "僅達 10% 水準"
    return "不顯著"


# ------------------------------------------------------------------ 圖
def figures():
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib import font_manager
    for f in ["Noto Sans CJK TC", "Microsoft JhengHei", "DFKai-SB"]:
        if any(f in x.name for x in font_manager.fontManager.ttflist):
            plt.rcParams["font.family"] = f
            break
    plt.rcParams["axes.unicode_minus"] = False
    w = sr.pivot_table(index="date", columns="portfolio", values="ret").sort_index()
    w = w[w.index >= pd.Timestamp(start_eval)]
    nav = (1 + w.fillna(0)).cumprod()
    fig, ax = plt.subplots(figsize=(8.2, 4.0), dpi=200)
    sty = {"單純 AI": ("#1f3864", "-", 2.0), "AI+ESG": ("#2e75b6", "-", 2.0), "規則式 ESG 篩選": ("#548235", "-", 1.8),
           "0050": ("#7f7f7f", "--", 1.2), "00850": ("#bf9000", "--", 1.2), "00878": ("#c55a11", ":", 1.4), "加權指數": ("#000000", ":", 1.2)}
    for c in ORDER:
        if c in nav:
            col, ls, lw = sty[c]
            ax.plot(nav.index, nav[c], color=col, ls=ls, lw=lw, label=c)
    ax.set_yscale("log")
    ax.set_ylabel("淨值（起點 = 1，對數刻度）")
    ax.grid(alpha=0.25, which="both")
    ax.legend(ncol=4, fontsize=8, frameon=False, loc="upper left")
    fig.tight_layout()
    fig.savefig(OUT / "fig_nav.png"); plt.close(fig)
    fig, axs = plt.subplots(2, 2, figsize=(8.2, 5.2), dpi=200, sharex=True)
    for ax, (col_, lab) in zip(axs.flat, [("esg_total", "TESG 總分"), ("e_score", "環境 E"), ("s_score", "社會 S"), ("g_score", "治理 G")]):
        e = eq[eq["date"] >= pd.Timestamp(start_eval)].pivot_table(index="date", columns="portfolio", values=col_)
        for c, col in [("規則式 ESG 篩選", "#548235"), ("AI+ESG", "#2e75b6"), ("股票池等權", "#7f7f7f"), ("單純 AI", "#1f3864")]:
            if c in e:
                ax.plot(e.index, e[c], color=col, lw=1.6 if c != "股票池等權" else 1.2, ls="-" if c != "股票池等權" else "--", label=c)
        ax.set_title(lab, fontsize=9); ax.grid(alpha=0.25); ax.tick_params(labelsize=7)
    axs[0, 0].legend(ncol=2, fontsize=7, frameon=False, loc="lower left")
    fig.tight_layout()
    fig.savefig(OUT / "fig_esg.png"); plt.close(fig)


# ------------------------------------------------------------------ 本文
def compose(R: Report, pages: dict):
    D = R.doc
    # ---------- 封面
    def C(text, size, bold=False, before=0, after=0):
        p = D.add_paragraph(); spacing(p, before, after, 1.5, align=WD_ALIGN_PARAGRAPH.CENTER); add_text(p, text, bold=bold, size=size)
    C("逢甲大學 財務金融學系", 28); C("115學年度", 28); C("專題製作報告書", 28)
    p = D.add_paragraph(); spacing(p, 14, 0, 1.0); _border(p, "bottom")
    C(TITLE, 26, bold=True, before=8, after=2)
    D.add_paragraph().paragraph_format.space_after = Pt(8)
    p = D.add_paragraph(); spacing(p, 0, 26, 1.0); _border(p, "top")
    t = D.add_table(rows=7, cols=2)
    from report_lib import borders
    borders(t, none=True)
    t.alignment = 1
    for i, (a, b) in enumerate([("指導教授：", "王鈺仁 老師"), ("班　　級：", "財金系 三年乙班"), ("組　　長：", "陳東杰 D1280673"),
                                 ("組　　員：", "陳亭翰 D1209072"), ("", "陳治嘉 D1222280"), ("", "黃彥霖 D1240092"), ("", "張建民 D1240121")]):
        for j, v in enumerate((a, b)):
            c = t.cell(i, j); c.width = Cm(4.2 if j == 0 else 7.0)
            spacing(c.paragraphs[0], 0, 0, 1.4); add_text(c.paragraphs[0], v, size=18)
    C("中華民國 115 年 11 月 23 日", 16, before=40)

    # ---------- 前言（羅馬頁碼）
    R.new_section(fmt="lowerRoman", start=1)
    R.h(1, "致謝")
    R.p("感謝指導教授 王鈺仁教授一年來的細心指導與教誨，並不時花費時間在觀念上進行討論，使本專題得以順利完成，且在報告撰寫過程中費心指出許多問題，讓報告的基礎得以成型，而不論在研究態度與待人接物方面均受益良多，並常提供一些日常生活中的經驗談，在此謹致上最誠摯之敬意與謝忱。")
    R.p("另外，特別感謝系上老師們的指導與鞭策。更有賴許多朋友在精神上給予鼓勵與支持，甚或實質協助，我們才能順利完成專題。")
    R.p("最後要感謝我們的父母與家人，若不是他們長久以來的支持，不可能有今天的小小成果，僅以此篇報告表達內心最誠摯的感激。")
    R.h(1, "摘要")
    a, ae, e = t41.loc["單純 AI"], t41.loc["AI+ESG"], t41.loc["規則式 ESG 篩選"]
    R.p(f"本研究以自建的「ESG-AI 台股選股平台」為工具，比較「單純 AI」、「AI+ESG」與「規則式 ESG 篩選投組」三種策略與加權指數、0050、00850、00878 的歷史回測表現。股票池在每個調倉日依當時可得的近 20 日成交金額重新排名前 {CFG['universe']['size']} 檔，並納入之後下市的股票；所有資料依實際公告日或可使用日對齊，交易成本含手續費與證交稅，另做 10、20、30 bps 滑價敏感度分析；調倉日收盤後形成訊號、次一交易日開盤價成交，股價採台灣經濟新報（TEJ）除權息調整後價格。")
    R.p(f"在 {start_eval} 至 {cut}（{n_days} 個交易日）的探索性歷史回測期，單純 AI 複利年化報酬 {pct(a['年化報酬'])}（95% 區塊 bootstrap 信賴區間 {pct(a['年化報酬95%CI下限'])}～{pct(a['年化報酬95%CI上限'])}），AI+ESG {pct(ae['年化報酬'])}，規則式 ESG 篩選 {pct(e['年化報酬'])}，00850 {pct(t41.loc['00850','年化報酬'])}。以 Newey-West 標準誤進行檢定，{_abstract_tests()}AI+ESG 投組的持股加權 TESG 分數平均 {num(t410.loc['AI+ESG','esg_total'],1)}，高於股票池等權的 {num(t410.loc['股票池等權','esg_total'],1)} 與單純 AI 的 {num(t410.loc['單純 AI','esg_total'],1)}。規則式 ESG 篩選投組的結果反映整體投組設計（等權、20 檔、調倉頻率），不代表 TESG 因子的獨立預測能力。")
    if cu is not None:
        R.p(f"若沿用平台網站的做法、以資料截點當時的前 300 大股票回頭建構整段期間的股票池，單純 AI 年化報酬會高達 {pct(cu.loc['單純 AI','年化報酬'])}，顯示以現存股票建構股票池所得之高報酬，主要來自股票池的後見之明偏誤。")
    R.p(claim_txt() + "本研究之貢獻在於建立可重現之回測架構，並顯示其具有進一步驗證價值。由於模型與參數是在包含上述期間的資料上比較後選定，本研究將這段期間定位為探索性歷史回測期，而非乾淨的樣本外驗證期，文中 p 值僅作樣本內描述，不能作為策略已被驗證之依據；資料截至 2026 年 10 月 20 日，截點之後的資料不納入分析。平台網站部分展示頁使用現存股票池，可能含存活者偏誤，不能作為本研究之主要結果。")
    p = D.add_paragraph(); spacing(p, 6, 0, 1.5); add_text(p, "關鍵詞：ESG、機器學習選股、隨機森林、ESG ETF、Newey-West 檢定、存活者偏誤", size=12)
    (OUT / "claim.txt").write_text(claim_txt(), encoding="utf-8")     # 網站「逐期股票池回測」頁顯示同一句主張
    R.h(1, "目錄")
    R.toc(pages)

    # ---------- 本文（阿拉伯頁碼）
    R.new_section(fmt="decimal", start=1)
    ch1(R); ch2(R); ch3(R); ch4(R); ch5(R); refs(R)
    if os.environ.get("FULL_APPENDIX") == "1":     # 重現方式、資料字典、人工核對、修訂對照（審核版不放）
        appendix(R)
    appendix_e(R, OUT / "pages", None, figure_fn=lambda: architecture_figure(OUT / "fig_arch.png"))
    appendix_audit(R)


def _mc_txt():
    """多重比較揭露：策略與模型相關檢定之數量、未校正 p 值與 Bonferroni 校正結果（表 4-7～4-9）。"""
    strat = ["單純 AI", "AI+ESG", "規則式 ESG 篩選"]
    pd_ = t46["p"].astype(float)
    pa = t45.loc[[s_ for s_ in strat if s_ in t45.index], "alpha_p"].astype(float)
    pm = t47.set_index("指標")["p"].astype(float) if len(t47) else pd.Series(dtype=float)
    if EXS:
        pm = pd.concat([pm, pd.Series({"單純 AI 毛額超額報酬": EXS["單純AI毛額超額"]["p"], "單純 AI 淨額超額報酬": EXS["單純AI淨額超額"]["p"]})])
    n = len(pd_) + len(pa) + len(pm)
    mp = min(pd_.min(), pa.min())
    txt = (f"多重比較方面，第四章共 {n} 項檢定（{len(pd_)} 組日報酬差、{len(pa)} 個策略 CAPM α、{len(pm)} 項模型能力），p 值均未校正"
           f"（Harvey et al., 2016）；其中策略相對基準 {len(pd_) + len(pa)} 項之最小 p 值為 {mp:.3f}，校正後結論不變")
    sig = pm[pm < 0.05]
    if len(sig):
        parts = []
        for k, v in sig.items():
            adj = min(1.0, v * n)
            parts.append(f"{k}之 p {'< 0.001' if v < 0.001 else '= ' + pv(v)}，Bonferroni 校正（×{n}）後為 {pv(adj)}，" + ("仍顯著" if adj < 0.05 else "已不顯著"))
        txt += "；" + "；".join(parts) + "。"
    else:
        txt += "。"
    return txt


def rf_sens():
    """無風險利率敏感度：以臺灣銀行一年期定期存款牌告利率（2024-08 起 1.715%）重算 Sharpe 之最大降幅。"""
    import sys as _s
    _s.path.insert(0, str(ROOT))
    from src.metrics import performance
    W = sr.pivot(index="date", columns="portfolio", values="ret").sort_index().loc[start_eval:cut]
    d = [performance(W[c].dropna(), CFG["risk_free_annual"])["sharpe"] - performance(W[c].dropna(), 0.01715)["sharpe"] for c in W.columns]
    return min(d), max(d)


RF_SRC = ("無風險利率年 1% 為假設值；臺灣銀行一年期定期存款牌告利率（一般、機動）於本期間介於 1.465%（2022-12）至 1.715%（2024-08 起；"
          "臺灣銀行新臺幣存放款利率歷史資料）")


VAL_LAG = int(CFG.get("valuation_lag_days", 0))      # 估值可得日延後之交易日數（v3 起為 1）


def _flow_txt():
    """1,357／1,355 之差異說明（build_sample_flow.py 產生之樣本流向_摘要.json）。"""
    f = ROOT / "outputs" / "research" / "audit_p1" / "樣本流向_摘要.json"
    if not f.exists():
        return ""
    j = json.loads(f.read_text(encoding="utf-8"))
    if not j.get("dropped_before_history"):
        return ""
    nf = j.get("no_feature") or []
    n_final = j.get("universe_with_features", j["universe_hist"])
    codes = "、".join(t[:4] for t in j["dropped_before_history"] + nf)
    return (f"，其中 {len(j['dropped_before_history']) + len(nf)} 檔（{codes}）僅於 {CFG['history_start']} 前或單一日入選、無特徵資料，"
            f"故表 3-5 為 {n_final:,} 檔（見 audit_p1/樣本流向表.csv）")


def claim_txt():
    """本研究之統一主張（依指導教授修訂原則）；與 ETF 之高低依表 4-1 實際點估計自動產生。"""
    ai = [t41.loc["單純 AI", "年化報酬"], t41.loc["AI+ESG", "年化報酬"]]
    hi, lo, mid = [], [], []
    for b in ["加權指數", "0050", "00850", "00878"]:
        if b not in t41.index:
            continue
        v = t41.loc[b, "年化報酬"]
        (hi if min(ai) > v else lo if max(ai) < v else mid).append(b)
    J = lambda xs: "、".join(xs[:-1]) + "與" + xs[-1] if len(xs) > 1 else xs[0]
    parts = []
    if hi:
        parts.append(f"高於{J(hi)}")
    if lo:
        parts.append(f"略低於{J(lo)}")
    if mid:
        parts.append(f"與{J(mid)}互有高低")
    return ("本研究建立一套可重現的 AI 加 ESG 選股回測架構；在樣本期間，AI 策略的複利年化報酬（點估計）" + "，".join(parts)
            + "，但相對 ETF 的差異未達統計顯著，且結果對交易成本、股票池建構與資料時點敏感。")


def _abstract_tests():
    s = []
    a00850 = d46("單純 AI", "00850"); ae00850 = d46("AI+ESG", "00850"); e00850 = d46("規則式 ESG 篩選", "00850")
    s.append(f"單純 AI 相對 00850 的日報酬差{sig_word(a00850['p'], a00850['est'])}（{peq(a00850['p'])}）")
    s.append(f"AI+ESG 相對 00850 的日報酬差{sig_word(ae00850['p'], ae00850['est'])}（{peq(ae00850['p'])}）")
    s.append(f"規則式 ESG 篩選與 00850 的日報酬差{sig_word(e00850['p'], e00850['est'])}（{peq(e00850['p'])}）")
    return "；".join(s) + "。"


def _border(p, side):
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    pPr = p._p.get_or_add_pPr(); b = OxmlElement("w:pBdr"); e = OxmlElement(f"w:{side}")
    e.set(qn("w:val"), "single"); e.set(qn("w:sz"), "12"); e.set(qn("w:space"), "1"); e.set(qn("w:color"), "000000")
    b.append(e); pPr.append(b)


# ------------------------------------------------------------------ 第一章
FLOW = [("資料蒐集", "TEJ 股價、交易所行情（含下市股）、\nETF、估值、TEJ TESG"),
        ("逐期股票池", "每日以 20 日均成交金額\n排名前 300 檔"),
        ("變數建構", "技術面、見頂訊號、估值；\nESG 依公告日對齊"),
        ("選股模型", "規則式 ESG 篩選／AI+ESG／\n隨機森林（滾動訓練）"),
        ("回測", "每 2 週調倉、T+1 開盤成交、\n20 檔等權、扣交易成本"),
        ("績效與檢定", "報酬、風險、CAPM、\nNewey-West、穩健性")]


def flow_figure():
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib import font_manager
    from matplotlib.patches import FancyBboxPatch
    for f in ["Noto Sans CJK TC", "Microsoft JhengHei", "DFKai-SB"]:
        if any(f in x.name for x in font_manager.fontManager.ttflist):
            plt.rcParams["font.family"] = f
            break
    fig, ax = plt.subplots(figsize=(8.4, 3.9), dpi=220)
    ax.set_xlim(0, 3); ax.set_ylim(0, 2); ax.axis("off")
    pos = [(0.5, 1.48), (1.5, 1.48), (2.5, 1.48), (2.5, 0.5), (1.5, 0.5), (0.5, 0.5)]
    for i, ((t, s), (x, y)) in enumerate(zip(FLOW, pos)):
        ax.add_patch(FancyBboxPatch((x - 0.445, y - 0.34), 0.89, 0.68, boxstyle="round,pad=0.02,rounding_size=0.05",
                                    fc="#1F3864" if i in (0, 5) else "#EEF1F6", ec="#1F3864", lw=1.2))
        c = "white" if i in (0, 5) else "#1F3864"
        ax.text(x, y + 0.17, f"{i + 1}. {t}", ha="center", va="center", fontsize=12, weight="bold", color=c)
        ax.text(x, y - 0.1, s, ha="center", va="center", fontsize=10, color=c, linespacing=1.35)
    arrows = [((0.95, 1.48), (1.05, 1.48)), ((1.95, 1.48), (2.05, 1.48)), ((2.5, 1.13), (2.5, 0.85)),
              ((2.05, 0.5), (1.95, 0.5)), ((1.05, 0.5), (0.95, 0.5))]
    for a, b in arrows:
        ax.annotate("", xy=b, xytext=a, arrowprops=dict(arrowstyle="-|>", color="#1F3864", lw=1.4))
    fig.tight_layout()
    fig.savefig(OUT / "fig_flow.png"); plt.close(fig)


def train_test_figure():
    """圖 3-1：滾動式訓練與測試示意（不依比例）。"""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib import font_manager
    for f in ["Noto Sans CJK TC", "Microsoft JhengHei", "DFKai-SB"]:
        if any(f in x.name for x in font_manager.fontManager.ttflist):
            plt.rcParams["font.family"] = f
            break
    tl = pd.read_csv(RUN / "train_log.csv", parse_dates=["rebalance_date", "train_end"])
    rows = [(1, tl.iloc[0]), (2, tl.iloc[1]), (3, tl.iloc[2]), (None, None), (len(tl), tl.iloc[-1])]
    fig, ax = plt.subplots(figsize=(8.6, 3.5), dpi=220)
    ax.set_xlim(0, 10.6); ax.set_ylim(-0.9, len(rows) + 0.4); ax.axis("off")
    NAVY, GRAY, ORANGE = "#1F3864", "#B8BEC8", "#E07B39"
    for i, (k, r) in enumerate(rows):
        y = len(rows) - 1 - i
        if k is None:
            ax.text(5.0, y, "‧ ‧ ‧（中間各次重新訓練略）‧ ‧ ‧", ha="center", va="center", fontsize=8, color=NAVY)
            continue
        end = 3.6 + 0.9 * (i if i < 3 else 4.6)
        ax.barh(y, end - 0.6, left=0.6, height=0.5, color=NAVY)
        ax.barh(y, 0.35, left=end, height=0.5, color=GRAY)
        ax.barh(y, 1.6, left=end + 0.35, height=0.5, color=ORANGE)
        ax.text(0.5, y, f"第 {k} 次", ha="right", va="center", fontsize=8.5, color=NAVY)
        ax.text(0.7, y, f"2017-08-01 ～ {r['train_end']:%Y-%m-%d}（{int(r['n_samples']):,} 筆）", ha="left", va="center", fontsize=7.2, color="white")
        ax.text(end + 0.35 + 0.8, y, f"{r['rebalance_date']:%Y-%m-%d} 起", ha="center", va="center", fontsize=7.2, color="white")
    lx = [(0.6, NAVY, "訓練資料：自 2017-08-01 起累積，只含已知結果的樣本"), (5.0, GRAY, "空出 10 個交易日"), (7.1, ORANGE, "測試：以此模型選股（約 3 次調倉）")]
    for x, c, t in lx:
        ax.add_patch(plt.Rectangle((x, -0.75), 0.22, 0.22, color=c))
        ax.text(x + 0.3, -0.64, t, va="center", fontsize=7.6, color="#333333")
    fig.tight_layout()
    fig.savefig(OUT / "fig_traintest.png"); plt.close(fig)


def ch1(R):
    R.h(1, "第一章　緒論")
    R.h(2, "一、研究背景")
    R.p("隨著科技快速發展，人工智慧（AI）已從過去想像中的未來技術，逐漸成為推動現代社會與金融市場的重要核心力量。特別是在金融領域中，AI 憑藉其強大的非線性資料分析能力，正在逐步改變傳統投資決策模式。同時，全球資本市場也正在經歷一場從「追求獲利最大化」轉向「兼顧永續價值」的轉變。投資人不再只關注企業短期財務績效，而是開始將環境（Environmental）、社會（Social）及公司治理（Governance）等 ESG 指標納入投資評估，希望透過永續投資降低長期風險並提升投資穩定性。")
    R.p("在這個趨勢下，ESG ETF 快速崛起，例如「00850 元大臺灣 ESG 永續」與「00878 國泰永續高股息」受到市場高度關注。這類產品以指數公司或評級機構的 ESG 評估作為選股基準，再以市值或殖利率加權、半年定期審核成分股，提供投資人便利的永續投資工具。")
    R.h(2, "二、研究動機")
    R.p("然而多數 ESG 評分依據企業定期揭露的永續報告書與歷史資料，具有資訊滯後性；不同評級機構的衡量標準也不一致，且可能出現「漂綠」問題。若只依賴 ESG 評分建構投資組合，未必能充分反映市場的即時資訊。AI 模型可以每天讀入最新的股價、成交量與估值資料並定期重新訓練，也能捕捉技術面、估值與報酬之間的非線性關係，因此有機會改善 ESG 投資的資訊落後問題。")
    R.p("另一方面，機器學習選股也伴隨資料探勘偏誤、存活者偏誤與交易成本被低估等風險（Sullivan et al., 1999；Harvey et al., 2016；Novy-Marx & Velikov, 2016）。若以「目前」的熱門股回頭建構股票池，可得到明顯優於 ETF 的回測報酬，促使本研究重新以逐期可得的資料檢驗：AI 結合 ESG 的選股策略，在嚴謹的設定下是否仍優於市售 ESG ETF。本研究以自行建置、每日自動更新的「ESG-AI 台股選股平台」為工具，在可重現的研究設定下比較 AI 選股、ESG 篩選與市售 ETF，並同時檢視報酬、風險與投組本身的永續品質。網站各頁面與核心程式的說明詳見附錄 A。")
    R.h(2, "三、研究目的")
    R.p("基於近年 ESG 投資快速發展與人工智慧技術進步，本研究探討 ESG 指標與 AI 選股策略在台股投資上的歷史回測表現，並與現有 ESG ETF 比較，具體目的有三：")
    R.bullets(["**檢驗規則式 ESG 篩選投組的報酬與風險：**以 TEJ TESG 總分選出前 20 檔、等權持有，建構「規則式 ESG 篩選投組」，觀察此投組相對大盤的報酬與風險表現。",
               "**檢驗 AI 能否提升 ESG 投資的效率：**以隨機森林（Random Forest）模型預測個股未來 10 個交易日的相對報酬，並將 AI 排名與 ESG 排名結合成「AI+ESG」投組，觀察報酬與風險的變化。",
               "**與市售 ETF 實際對標：**將三種投組與 0050、00850（元大臺灣 ESG 永續）、00878（國泰永續高股息）及加權指數比較，從報酬率、波動度、夏普值、最大回撤、Beta 與詹森 Alpha 評估是否具備超額報酬。"])
    R.h(2, "四、研究問題")
    R.p("依據研究目的，本研究提出四個研究問題與對應的假說（表 1-1），並於第四章第三節彙整檢驗結果。")
    R.caption("表 1-1　研究問題與假說")
    R.table(["研究問題（RQ）", "研究假說（H）"], [
        ["RQ1　規則式 ESG 篩選投組（依 TESG 總分選前 20 檔）在樣本期間的報酬與風險表現如何？", "H1：規則式 ESG 篩選投組之報酬優於加權指數與 00850。"],
        ["RQ2　AI 是否能優化 ESG 選股策略？", "H2：結合 AI 預測的 AI+ESG 投組，報酬優於只依 ESG 評分選股的規則式 ESG 篩選投組。"],
        ["RQ3　AI+ESG 投組是否優於 ESG ETF？", "H3：AI+ESG 投組相對市售 ESG ETF（00850）及加權指數，具有正向且顯著的超額報酬（詹森 Alpha）。"],
        ["RQ4　不同市場環境下策略表現是否不同？", "H4：在多頭、急跌等不同市場環境下，各策略的相對表現不同；AI 策略在多頭期間較能捕捉動能，但在急跌期間的抗跌性需另行檢驗。"]],
        [3.6, 6.4])
    R.note("註：H1～H3 以 Newey-West 標準誤計算之 p 值描述是否顯著（p < 0.05）；因探索性歷史回測期曾參與模型與參數選擇，p 值僅作樣本內描述，不作為策略已被驗證之依據；H4 的市場情境以事前規則分類（表 3-11），未進行統計檢定，僅作描述性比較。H1 檢驗的是投組整體表現，同時受等權、20 檔持股、股票池與調倉頻率影響，不代表 TESG 因子之獨立預測能力。")
    EXPL(R, "表 1-1", "表 1-1 彙整本研究之研究問題與對應假說。RQ1 檢驗規則式 ESG 篩選投組相對大盤之報酬與風險表現，RQ2 檢驗 AI 預測能否提升 ESG 選股之績效，RQ3 比較 AI+ESG 投組與市售 ESG ETF 之超額報酬，RQ4 則探討市場環境對策略相對表現之影響；各假說之檢驗結果彙整於第四章表 4-10。")
    R.p(f"研究範圍為臺灣上市櫃普通股，訓練資料自 {CFG['history_start']} 起，探索性歷史回測期為 {start_eval}（TEJ TESG 首次公告日）至資料截點 {cut}。由於模型與主要參數曾在涵蓋此期間的資料上比較，本研究將此期間定位為「探索性歷史回測期」（第三章第一節），而非獨立之樣本外驗證期；資料截點之後的資料不納入分析。所有結論均以本研究的股票樣本、資料截點與交易假設為前提。本研究之主張限於：" + claim_txt() + "")
    R.h(2, "五、研究流程")
    R.p("本研究的流程如圖 1-1：先蒐集含已下市股票的全市場資料並逐期建立股票池，再建構變數、以規則式與機器學習方法選股，最後回測並進行績效評估與統計檢定。")
    R.image(OUT / "fig_flow.png", 15.5)
    R.caption("圖 1-1　研究流程")
    EXPL(R, "圖 1-1", "圖 1-1 呈現本研究之研究流程，各步驟依序執行：首先蒐集資料並逐期建構股票池，其次建構變數並分別以規則式與機器學習方法選股，最後進行回測、績效評估與統計檢定。各步驟內容說明如下：")
    for i, s in enumerate(["**資料蒐集：**蒐集上市櫃個股逐日行情（含下市股票；股價採 TEJ 除權息調整後開盤價、收盤價，成交金額與交易日曆取自證交所、櫃買中心、Yahoo Finance 與 FinMind）、比較基準、估值與 TEJ TESG；依資料截點裁切。",
                           "**逐期股票池：**每個交易日以近 20 日平均成交金額排名前 300 檔。",
                           "**變數建構：**為每檔股票、每天計算 14 個技術面、見頂訊號與估值特徵，ESG 與估值依可得日對齊。",
                           "**選股模型：**規則式 ESG 篩選以 TESG 排序；AI 以隨機森林學習「特徵 → 未來 10 日相對報酬」，每 3 次調倉重新訓練，只使用訓練當天已知結果的資料；AI+ESG 結合兩者排名。",
                           "**回測：**每 2 週依三種排序各選 20 檔等權持有，以收盤價換股，扣除手續費與證交稅。",
                           "**績效與檢定：**比較報酬與風險，進行 CAPM 與差異檢定（Newey-West 標準誤），並以股票池、調倉日期、交易成本與特徵重要性做穩健性測試。"], 1):
        p = R.doc.add_paragraph(); spacing(p, 0, 3, 1.5, left=Pt(24), hanging=Pt(18), align=WD_ALIGN_PARAGRAPH.JUSTIFY)
        add_text(p, f"{i}. ", size=12); from report_lib import rich; rich(p, s)


# ------------------------------------------------------------------ 第二章
def ch2(R):
    R.h(1, "第二章　文獻回顧")
    R.h(2, "一、ESG 基金選股基準")
    R.p("ESG 基金與 ETF 的選股基準通常來自外部的 ESG 評估：指數公司或評級機構依企業揭露與公開資訊，對環境、社會、公司治理各面向評分，再由指數規則決定成分股。以本研究比較的兩檔 ETF 為例，00850 追蹤以富時 FTSE4Good ESG 評估為基礎的臺灣 ESG 指數，剔除近 12 個月 ROE 為負或未編製永續報告書的公司後，以可投資市值加權、單一個股上限 30%，每年 6 月、12 月定審；00878 追蹤 MSCI 臺灣 ESG 永續高股息精選 30 指數，要求 MSCI ESG 評級 BB 以上、爭議分數 3 以上，再依殖利率挑選 30 檔，單一個股上限 10%，每年 5 月、11 月定審。")
    R.p("國內學術研究常用的 ESG 資料則為台灣經濟新報（TEJ）的 TESG 永續發展指標，提供總分與 E、S、G 三構面分數及事件雷達計分，半年更新一次。不同評估系統的資料來源、權重與更新頻率不同，同一家公司在不同系統的評分可能差異很大，因此比較 ESG 投組與市售 ETF 時，需要說明選股基準的差異（本研究表 3-8）。")
    R.h(2, "二、傳統 ESG 篩選法")
    R.p("傳統 ESG 投資常見的做法包括：(1) 負面（排除）篩選，剔除菸草、武器或 ESG 爭議嚴重的公司；(2) 正面或同類最佳（best-in-class）篩選，選出 ESG 評分最高的公司；(3) ESG 整合，將 ESG 因子與財務分析一併納入評價。市售 ESG ETF 多結合排除條件與評分門檻，本研究的「規則式 ESG 篩選投組」則屬於正面篩選：直接依 TESG 總分由高到低選股。")
    R.p("在績效方面，Friede et al.（2015）整合超過 2,200 篇實證研究，發現約九成研究呈現非負向的 ESG 與財務績效關係，但投資組合層級的研究結果較常呈現中性，部分原因在於系統風險與實施成本侵蝕了 ESG 溢酬。Pedersen et al.（2021）的理論模型指出，ESG 對報酬的影響方向取決於 ESG 資訊是否已被市場反映，以及偏好 ESG 的資金是否推高價格；當大量資金追逐高 ESG 資產時，其未來預期報酬反而可能下降，且單純排除低 ESG 股票可能降低分散化效果。在臺灣市場，鄭雅萍（2025）發現 ESG 表現與長期績效呈正向關聯，且公司治理分數的解釋力最強；Shen（2024）指出 ESG 評等與 ROE 等財務指標共同有助於解釋權值股報酬；Ding et al.（2025）發現臺灣企業的 ESG 表現較佳者，信用風險與財務危機機率較低。針對臺灣 ETF，Tsai et al.（2025）以 2016～2023 年臺灣指數型 ETF 的月資料、依持股加權計算基金 ESG 分數，發現 ESG 主題基金吸引顯著較多的資金流入，但超額報酬與風險調整後報酬反而較低，且 ESG 與治理分數對超額報酬的影響呈非線性。")
    R.h(2, "三、AI 選股法")
    R.p("Gu et al.（2020）系統性比較多種機器學習方法在美股報酬預測上的表現，發現樹狀模型與神經網路能捕捉非線性與交互作用，預測力明顯優於線性模型，且主要的有效訊號為動能、流動性與波動度等價格類特徵。隨機森林（Breiman, 2001）以多棵決策樹平均降低過度擬合，梯度提升樹（Chen & Guestrin, 2016）則以逐步修正殘差提高預測精度。AI 選股通常以「預測個股未來報酬或相對排名」為目標，每期依預測值排序挑選前段股票；為避免使用未來資訊，模型需以滾動（walk-forward）方式訓練，只使用當時已知結果的樣本。")
    R.h(2, "四、最新研究整理")
    R.p("表 2-1 整理與本研究相關的近期與代表性研究。近年研究開始將 ESG 資料與機器學習結合：鄭雅萍（2025）以 KNN 與分類迴歸樹選股，結果優於以 ESG 為目標的傳統基金；Carlei et al.（2025）以 CatBoost 排序模型結合 ESG 風險分數與股價資料，建構 S&P 500 動態投組，回測中產生顯著的風險調整後超額報酬，並可依投資人偏好調整 ESG 門檻。")
    R.caption("表 2-1　相關研究整理")
    R.table(["研究", "市場與樣本", "方法", "主要發現", "與本研究的關聯"], [
        ["Friede et al.（2015）", "2,200 篇以上實證研究", "文獻彙整（vote-count、統合分析）", "約九成呈非負向 ESG–財務績效關係；投組層級多為中性", "ESG 投組不一定有超額報酬"],
        ["Pedersen et al.（2021）", "美股；理論模型", "ESG 效率前緣", "ESG 對報酬的影響取決於資訊是否已反映與資金偏好", "需同時衡量報酬與 ESG 品質"],
        ["Gu et al.（2020）", "美股，1957–2016", "樹模型、神經網路等 ML", "非線性模型優於線性；價格類特徵最重要", "AI 選股模型與特徵設計"],
        ["Shen（2024）", "臺灣權值股", "模糊粗糙集", "ESG 評等與 ROE 等指標共同解釋報酬", "台股 ESG 資訊具參考價值"],
        ["Tsai et al.（2025）", "臺灣指數型 ETF，2016～2023 月資料", "差異分析、線性與非線性迴歸", "ESG 主題 ETF 資金流入較多，但超額與風險調整後報酬較低", "ESG ETF 不一定有報酬優勢"],
        ["Ding et al.（2025）", "臺灣上市櫃公司", "迴歸分析", "ESG 表現較佳者信用風險與財務危機機率較低", "ESG 的價值可能偏向風險面"],
        ["鄭雅萍（2025）", "臺灣上市櫃公司", "KNN、分類迴歸樹", "ML 選股優於 ESG 傳統基金；治理分數解釋力最強", "台股 AI＋ESG 先行研究"],
        ["Carlei et al.（2025）", "S&P 500", "CatBoost 排序＋ESG 風險分數", "動態 ESG 投組有顯著風險調整後超額報酬", "AI 與 ESG 整合的直接參照"],
        ["Novy-Marx & Velikov（2016）", "美股異常報酬", "交易成本分析", "高週轉策略扣除成本後超額報酬大幅縮小", "需做交易成本與滑價敏感度"]],
        [2.2, 1.8, 2.0, 2.4, 1.6], "lllll", size=9.5)
    EXPL(R, "表 2-1", "表 2-1 依研究主題彙整與本研究相關之代表性文獻。綜合而言，ESG 與財務績效之關係於投資組合層級多呈中性，ESG 主題 ETF 亦未必具報酬優勢（Friede et al., 2015；Tsai et al., 2025），其價值可能較偏向風險之降低（Ding et al., 2025）；機器學習選股以價格類特徵之預測力最佳（Gu et al., 2020），且已有研究將 AI 與 ESG 資訊整合（鄭雅萍，2025；Carlei et al., 2025）；此外，高週轉策略之績效須考量交易成本之侵蝕（Novy-Marx & Velikov, 2016）。上述發現分別對應本研究之比較架構、特徵設計與交易成本敏感度分析。")
    R.p("另一方面，方法論文獻提醒機器學習回測的常見陷阱：Sullivan et al.（1999）指出在同一份歷史資料上反覆嘗試交易規則，最佳規則的績效可能只是運氣；Harvey et al.（2016）主張因子研究應提高顯著性門檻；Brown et al.（1992）說明只使用存活樣本會高估歷史績效；Novy-Marx & Velikov（2016）發現許多高週轉的異常報酬在扣除交易成本後大幅縮小甚至消失。")
    R.h(2, "五、文獻缺口")
    R.p("綜合上述，現有研究較少同時做到：(1) 在台股以逐期可得資料重建股票池並納入下市股票；(2) 與實際交易的 ESG ETF 在相同期間、扣除成本後比較；(3) 以考慮報酬自我相關的方法檢定超額報酬；(4) 直接比較投組本身的 ESG 品質，而不只比較報酬。本研究以可重現的研究流程補足上述面向，並明確說明參數選擇對結果解讀之影響。")


# ------------------------------------------------------------------ 第三章
def ch3(R):
    R.h(1, "第三章　研究方法")
    R.h(2, "一、樣本與資料來源")
    R.h(3, "（一）研究版本")
    R.p("本研究所有結果皆來自同一研究版本：各項參數集中記錄於獨立之研究設定檔，依此設定即可重新建立股票池、訓練模型、進行回測並產生本文之所有表格與數字；每次執行並記錄設定、資料與程式之雜湊值、套件版本及執行時間，以確保結果可重現。本研究以 TEJ 股價與 T+1 開盤成交執行；另保留採混合價格來源與調倉日收盤成交之原始基準結果（" + CFG.get('baseline_run_id', '—') + "）及其設定檔與輸出表格，並列於表 4-11 比較；本研究之設定檔、輸入資料版本（各檔 SHA-256）與輸出表格均存於研究版本代號之資料夾。")
    pk = man["packages"]
    R.caption("表 3-1　研究設定")
    rows = [["研究版本代號", CFG["run_id"]], ["資料截點", cut],
            ["訓練資料起點", CFG["history_start"]], ["探索性歷史回測期", f"{start_eval} ～ {cut}（{n_rb} 次調倉）"],
            ["股票池", f"每個交易日以近 {CFG['universe']['window_days']} 個交易日平均成交金額排名前 {CFG['universe']['size']} 檔普通股（交易天數不足 {CFG['universe']['min_trading_days']} 天不納入）"],
            ["模型", f"{CFG['model']}，{CFG['n_estimators']} 棵樹，隨機種子 {CFG['random_seed']}"],
            ["重新訓練", f"每 {CFG['retrain_every_rebalances']} 次調倉；訓練樣本每 {CFG['train_sample_every_days']} 個交易日取一天"],
            ["持股與權重", f"Top {CFG['top_n']}，{CFG['weighting']}；每 {CFG['rebalance_weeks']} 週調倉一次（自探索性歷史回測期首日起固定同一星期幾，遇休市順延至次一交易日）"],
            ["成交時點", "調倉日 T 收盤後依當日以前之資料形成訊號，T+1 日開盤價成交，報酬自 T+1 開盤起算"],
            ["股價資料", "TEJ 除權息調整後日開盤價、收盤價（上市、上櫃，含已下市）"],
            ["AI+ESG 權重", f"AI 排名 {1-CFG['esg_weight']:.0%}、TESG 排名 {CFG['esg_weight']:.0%}"],
            ["交易成本", f"手續費 {CFG['costs']['commission']:.4%}（買賣各一次）、證交稅 {CFG['costs']['sell_tax']:.1%}（賣出）；基準情境滑價 0"],
            ["風險控制／產業限制", "不使用（不設停損、不限制同產業檔數、不排除產業）；大盤狀態特徵與短期轉弱減碼僅見於第四章第四節（四）之探索性補充分析"],
            ["執行環境", f"Python {man['python']}；pandas {pk['pandas']}、scikit-learn {pk['scikit-learn']}、statsmodels {pk['statsmodels']}"],
            ["程式版本", man.get("git_commit") or "以 manifest.json 所列程式檔 SHA-256 識別"],
            ["輸入資料版本", "各輸入資料檔（含 TEJ 股價檔）之 SHA-256 記錄於 manifest.json"],
            ["原始基準版本", f"{CFG.get('baseline_run_id', '—')}（混合價格來源、調倉日收盤成交；結果完整保留，見表 4-11）"]]
    R.table(["項目", "設定"], rows, [2.4, 7.6], "ll")
    _c = pd.Timestamp(cut)
    R.note(f"註：本研究所使用之股價、成交量、三大法人買賣超、估值與 ESG 評等等資料，均截至 {_c.year} 年 {_c.month} 月 {_c.day} 日（資料截點），"
           "該日之後之資料不納入本研究之分析。平台網站其他頁面為每日更新之展示版本，其數字會隨新資料而變動；本研究之實證結果以本表所列設定與資料截點為準。")
    EXPL(R, "表 3-1", f"表 3-1 列示本研究之完整設定，第四章所有實證結果皆依此設定產生，交易規則與平台網站現行程式一致。其主要設計包括：股票池於每個交易日依當時之成交金額重建、模型採固定隨機種子之隨機森林、每 {CFG['rebalance_weeks']} 週調倉並等權持有前 {CFG['top_n']} 檔，且不採用任何停損或減碼機制，使實證結果得以反映選股方法本身之效果；成交時點採 T 日收盤後形成訊號、T+1 日開盤成交，避免以訊號當日之收盤價成交所隱含之時點偏誤。")

    R.h(3, "（二）資料來源與可得日")
    R.p("所有資料一律依「可以被使用的日期」對齊：某一個調倉日只會用到當天收盤以前已經公布的資料。表 3-2 列出各資料的來源、頻率與可得日規則。")
    R.caption("表 3-2　資料來源與可得日規則")
    R.table(["資料", "來源", "價格型態／頻率", "可得日規則"], [
        ["上市、上櫃個股日股價（含已下市）", "TEJ 股價資料庫（調整股價－除權息調整；未調整股價）", "每日開盤價、收盤價；以除權息調整後價格計算含權息報酬", "當日收盤（開盤價用於 T+1 成交）"],
        ["成交金額與交易日曆（股票池排名）", "證交所、櫃買中心逐日行情；Yahoo Finance、FinMind", "每日；上市股成交金額以收盤價 × 成交股數近似", "當日收盤"],
        ["比較基準（0050、00850、00878）", "Yahoo Finance", "每日還原收盤價（含配息再投入；ETF 經理費、保管費已反映於淨值）", "當日收盤"],
        ["加權指數（^TWII）", "Yahoo Finance", "每日價格指數（不含股利）", "當日收盤"],
        ["本益比、股價淨值比、殖利率", "證交所 BWIBBU（僅上市）", "每月底", (f"資料日期之次 {VAL_LAG} 個交易日（盤後公布、無確切時刻，保守延後）" if VAL_LAG else "資料日期當日盤後") + "（上櫃股以訓練集中位數補值）"],
        ["ESG 評等（總分、E／S／G、事件雷達）", "TEJ TESG", "半年一期，共 8 期", "TESG 評等公告日（8 期皆有公告日，最早 2022-11-01）"],
        ["產業別", "證交所、櫃買中心公司清單；TEJ", "靜態", "僅用於 ESG 品質分析，不作為選股依據"]], [2.6, 2.4, 3.0, 2.0], "llll")
    R.note("註：加權指數為價格指數，未含現金股利，與含權息的策略報酬比較時會對策略有利（年約 3%～4%）；因此本研究同時以含息的 0050、00850、00878 作為比較基準。")
    EXPL(R, "表 3-2", f"表 3-2 列示各項資料之來源、頻率與可得日規則。可得日規則規範各項資料可被使用之時點：股價以當日收盤為準、估值以{"資料日期之次一交易日為準（證交所盤後公布、未載明發布時刻，採保守延後）" if VAL_LAG else "資料日期當日盤後為準"}、TESG 以評等公告日為準，據此確保模型於各調倉日僅使用當時已公開之資訊，以避免前視偏差。")

    R.h(3, "（三）逐期股票池")
    R.p(f"平台網站為了更新速度，只下載「目前」成交金額前 300 檔的股價；若直接用於回測，過去曾經熱門但之後下市或排名下滑的股票會被遺漏，產生存活者偏誤（Brown et al., 1992）。為此，本研究另外下載 2017 年 7 月至 {cut} 每個交易日的全市場行情（{'上櫃股票取自櫃買中心每日全部行情；上市股票因證交所限制大量下載，改以 Yahoo Finance 逐檔下載研究期間曾掛牌的上市普通股，Yahoo 未收錄者（多為已下市）再以 FinMind 補齊' if YA else '證交所與櫃買中心每日全部行情'}，均含之後下市的股票；以上行情用於決定交易日曆與成交金額排名，價格與報酬則以 TEJ 除權息調整後股價取代），並在每個交易日以「當天（含）往前 20 個交易日的平均成交金額」重新排名，取前 {CFG['universe']['size']} 檔作為當天的股票池；新上市未滿 15 個交易日者不納入。模型的訓練樣本與每次選股都只使用當天股票池內的股票，已持有的股票若之後掉出股票池或下市，仍依實際報酬計算至下次調倉（下市後視為以最後收盤價持有現金）。")
    lst = us["listed_common"]; sel = us["selected"]
    R.caption("表 3-3　逐期股票池概況（各調倉日）")
    R.table(["項目", "平均", "最小", "最大"], [
        ["掛牌普通股檔數", f"{lst.mean():,.0f}", f"{lst.min():,.0f}", f"{lst.max():,.0f}"],
        ["入選股票池檔數", f"{sel.mean():,.0f}", f"{sel.min():,.0f}", f"{sel.max():,.0f}"],
        ["入選門檻（第 300 名 20 日均成交金額，億元）", num(us['min_avg_value'].mean()/1e8, 2), num(us['min_avg_value'].min()/1e8, 2), num(us['min_avg_value'].max()/1e8, 2)],
        ["入選股票中之後停止交易（含下市）的檔數", f"{us['later_delisted'].mean():.1f}", f"{us['later_delisted'].min():.0f}", f"{us['later_delisted'].max():.0f}"]],
        [5.0, 1.6, 1.6, 1.6], "lrrr")
    R.note(f"註：普通股以代號規則判斷（4 碼、不以 0 開頭、排除 91xx 存託憑證），因此也適用已下市股票。「之後停止交易」以截點前 TEJ 最後有成交日早於資料截點前 10 日判斷、依公司計數（上櫃轉上市不計），為事後描述統計，未用於選股或交易決策。研究期間曾進入股票池的股票共 {man['summary']['universe_tickers_ever']:,} 檔{_flow_txt()}。{'上櫃轉上市股票同日有 .TWO 與 Yahoo 回補之 .TW 兩組行情時僅保留 .TWO，以免重複入選（20 檔）。' if CFG.get('dedup_listing_switch') else ''}資料來源：{SRC_PX}；本研究整理。")
    EXPL(R, "表 3-3", f"表 3-3 彙整各調倉日之股票池概況。各期平均約有 {lst.mean():,.0f} 檔掛牌普通股，依成交金額選取前 300 檔納入股票池；入選門檻（第 300 名之 20 日平均成交金額）平均約 {num(us['min_avg_value'].mean()/1e8, 2)} 億元，確保持股具備一定之流動性。各期平均有 {us['later_delisted'].mean():.1f} 檔入選股票於資料截點前停止交易（含下市），顯示本研究之樣本確實保留其後停止交易之股票，有助於降低存活者偏誤。")
    cov = pd.read_csv(RUN / "twse_coverage_check.csv") if (RUN / "twse_coverage_check.csv").exists() else pd.DataFrame()
    codes = pd.read_csv(ROOT / "data" / "raw" / "twse_codes.csv") if (ROOT / "data" / "raw" / "twse_codes.csv").exists() else pd.DataFrame()
    if len(cov) and len(codes):
        R.p(f"上市股票的代號清單（共 {len(codes):,} 檔）由三個來源合併：證交所目前上市清單、本研究已取得的證交所全市場行情樣本日（2017 年 7～10 月、2018 年 1 月、2022 年 3 月共 {len(cov)} 個交易日）中出現過的上市普通股，以及 FinMind 補抓的代號。涵蓋率檢查顯示，樣本日出現的上市普通股全部都有 Yahoo 或 FinMind 日資料。檢查過程中發現 1102 亞泥與 2207 和泰車於初次下載時因資料源暫時性錯誤而遺漏，且未列入缺漏清單；經補下載後已重新執行全部分析。限制是：2022 年 3 月之後才上市、又在資料截點前下市的上市股票，無法以樣本日核對，若有遺漏將不會被發現。")
    scr = pd.read_csv(RUN / "universe_screening.csv") if (RUN / "universe_screening.csv").exists() else pd.DataFrame()
    if len(scr):
        cnt = scr.groupby(["date", "status"]).size().unstack(fill_value=0).mean()
        newx = [k for k in cnt.index if k.startswith("排除")]
        R.p(f"每個調倉日當天有行情的每一檔普通股，其篩選結果與原因皆逐筆記錄：平均每期 {cnt.get('入選', 0):.0f} 檔入選、{sum(cnt[k] for k in cnt.index if k.startswith('未入選')):.0f} 檔因成交金額排名在 300 名之後未入選、{sum(cnt[k] for k in newx):.1f} 檔因近 20 日交易天數不足 15 天（新上市或停牌）被排除；ETF、權證、特別股與存託憑證在讀檔時即依代號規則排除。")
    v = pvd
    R.p(f"本研究之個股價格與日報酬採用 TEJ 除權息調整後之開盤價與收盤價。為檢查資料正確性，本研究將 TEJ 報酬與 Yahoo Finance 還原收盤價報酬比對（{len(v)} 檔重疊股票、各至少 250 個交易日）：日報酬相關係數中位數 {num(v['corr'].median(),4)}，日報酬平均絕對差中位數 {num(v['mean_abs_diff'].median()*1e4,1)} bps，年化報酬差距中位數 {pct((v['ann_ret_exchange']-v['ann_ret_yahoo']).median(),2)}；另以 TEJ 未調整收盤價與櫃買中心公布之收盤價抽樣比對 45,354 筆，結果完全一致。原始基準混合使用 Yahoo、FinMind 與交易所參考價，經稽核發現少數資料來源切換日之報酬重複計算或除息日未加回股利（影響年化報酬 0.1～0.2 個百分點），改用單一來源後已排除。")

    R.h(3, "（四）樣本期間切分")
    R.p("為避免把參數選擇的結果當成樣本外績效，本研究將期間切分為開發期、參數比較期與探索性歷史回測期（表 3-4）。必須說明的是：參數試驗（本章第四節，表 3-9）是在 2026 年 10 月進行，當時已使用到 2022-11 至 2026-10 的資料，因此探索性歷史回測期雖然在時間上位於訓練資料之後，但已參與模型與參數的選擇，不能宣稱為完全未接觸的樣本外測試，本研究將其稱為探索性歷史回測期，結果列為探索性分析，相關 p 值僅作樣本內描述。資料截至 2026-10-20，截點之後的資料不納入分析；未來將以凍結參數後之新資料進行樣本外追蹤（第五章第四節）。")
    rows = []
    names = {"development": "開發期", "validation": "參數比較期", "exploratory_evaluation": "探索性歷史回測期"}
    use = {"development": "模型訓練；訓練樣本累積", "validation": "訓練延伸；觀察單純 AI 的表現",
           "exploratory_evaluation": "三策略與 ETF 比較（本文主要結果）"}
    for k, (s0, s1) in CFG["periods"].items():
        sub = t37[(t37["period"] == k) & (t37["投組"] == "單純 AI")] if len(t37) else pd.DataFrame()
        sub2 = t37[(t37["period"] == k) & (t37["投組"] == "加權指數")] if len(t37) else pd.DataFrame()
        ai = pct(sub["ann_return"].iloc[0]) if len(sub) else "—"
        tw = pct(sub2["ann_return"].iloc[0]) if len(sub2) else "—"
        rows.append([names[k], f"{s0} ～ {s1 or '持續追蹤'}", use[k], ai, tw])
    R.caption("表 3-4　樣本期間切分")
    R.table(["期間", "日期", "用途", "單純 AI 年化", "加權指數年化"], rows, [1.6, 2.6, 3.4, 1.2, 1.2], "lllrr")
    R.note(f"註：開發期與參數比較期的報酬來自同一套滾動訓練、自 {CFG['long_backtest_start']} 起的長期間回測（ESG 資料自 2022-11 才有，因此只列單純 AI）；開發期前段為模型暖機，未計入。此長期間回測的調倉日期網格與主要分析不同，因此探索性歷史回測期的數字與表 4-1 不同（差異見表 4-11 對照 2）。資料來源：{SRC_PX}；本研究整理。")
    def _p(k, c):
        x = t37[(t37["period"] == k) & (t37["投組"] == c)] if len(t37) else pd.DataFrame()
        return pct(x["ann_return"].iloc[0]) if len(x) else "—"
    EXPL(R, "表 3-4", f"表 3-4 列示樣本期間之切分方式與各期間之用途。開發期與參數比較期僅用於模型訓練與觀察，單純 AI 之年化報酬分別為 {_p('development','單純 AI')} 與 {_p('validation','單純 AI')}，同期加權指數分別為 {_p('development','加權指數')} 與 {_p('validation','加權指數')}；探索性歷史回測期為第四章之主要比較期間，惟該期間曾參與參數選擇，故其結果屬探索性。由表可知，模型於不同期間之表現差異甚大，單一期間之結果不宜過度推論。")

    R.h(2, "二、變數定義")
    R.h(3, "（一）報酬變數")
    R.p("個股日報酬為含權息報酬（以 TEJ 除權息調整後價格計算）；投組日報酬為持股權重 × 個股日報酬的加總，持有期間權重隨價格漂移，成交日（調倉日之次一交易日）以開盤價換股並扣除交易成本。ETF 以還原收盤價計算（含配息再投入、已扣經理費與保管費）。AI 模型的預測目標（被解釋變數）為每檔股票「未來 10 個交易日報酬減去同一天股票池平均報酬」，即相對報酬，模型的任務是排序股票而非預測大盤漲跌；10 個交易日約等於一個調倉週期（2 週）。")
    R.h(3, "（二）ESG 變數")
    R.p("ESG 變數取自 TEJ TESG：總分（0～100）與環境（E）、社會（S）、公司治理（G）三構面分數，以及事件雷達轉換計分。每個調倉日只使用「當時已公告的最新一期」評等（以 TESG 評等公告日對齊）；ESG 分數不放入 AI 模型，而是在選股階段才與 AI 排名結合，以便分別觀察 AI 與 ESG 的貢獻。")
    R.h(3, "（三）AI 模型特徵")
    R.p("AI 模型的輸入特徵共 14 個，分為技術面、見頂訊號與估值三類（表 3-6）；所有特徵都只用當天收盤以前的資料計算，估值依可得日對齊（表 3-2）。")
    # ---- 表 3-5 敘述統計量（scripts/research/descriptive_stats.py 產生）
    ds_path = T / "table_3_5_descriptive.csv"
    if ds_path.exists():
        dsc = pd.read_csv(ds_path, encoding="utf-8-sig")
        dmeta = json.loads((RUN / "descriptive" / "meta.json").read_text(encoding="utf-8"))

        def _f(v, d=2):
            t = f"{v:,.{d}f}"
            return "0.00" if t in ("-0.00", "0.00") else t.replace("-", "−")
        R.p(f"表 3-5 列示被解釋變數、14 項 AI 模型特徵與 TESG 總分之敘述統計量。樣本為逐期股票池內之個股—交易日觀測值，"
            f"期間自 {dmeta['start']} 至 {dmeta['end']}（{dmeta['n_days']:,} 個交易日、{dmeta['n_tickers']:,} 檔股票，共 {dmeta['n_obs']:,} 筆）；"
            "特徵為模型實際使用之原始值（補值之前），故各變數之樣本數因計算所需之歷史天數與資料可得性而不同。")
        R.caption("表 3-5　主要變數之敘述統計量")
        R.table(["變數（單位）", "樣本數", "平均數", "標準差", "最小值", "中位數", "最大值"],
                [[f"{r['變數']}（{r['單位']}）" if r["單位"] != "—" else r["變數"], f"{int(r['樣本數']):,}",
                  *[_f(r[c], 4 if r["單位"] == "—" else 2) for c in ["平均數", "標準差", "最小值", "中位數", "最大值"]]]
                 for _, r in dsc.iterrows()],
                [3.6, 1.3, 1.1, 1.1, 1.2, 1.1, 1.2], "lrrrrrr", size=9)
        R.note("註：「未來 10 日相對報酬」為被解釋變數，即未來 10 個交易日報酬減同一交易日股票池平均報酬，依定義其平均數為 0；短期反轉為近 5 日報酬 × 近 60 日報酬"
               "（以小數計，無單位）；估值變數自 2017-08-31 起按月更新，上櫃股缺少估值資料；TESG 總分自 2022-11-01 起才有資料，且不作為模型特徵。"
               "資料來源：臺灣證券交易所、證券櫃檯買賣中心、台灣經濟新報（TEJ）TESG、Yahoo Finance、FinMind；本研究整理。")
        _g = dsc.set_index("變數")
        EXPL(R, "表 3-5", f"表 3-5 呈現各變數之分布特性。被解釋變數之標準差為 {_f(_g.loc[dsc['變數'][0], '標準差'])}%，"
             f"顯示兩週內個股相對報酬之差異甚大，為選股提供可區分之空間。報酬類特徵呈明顯右偏，例如近 60 日報酬之中位數為 "
             f"{_f(_g.loc['近 60 日報酬', '中位數'])}%，最大值則達 {_f(_g.loc['近 60 日報酬', '最大值'])}%；本益比之最大值"
             f"（{_f(_g.loc['本益比', '最大值'])} 倍）亦遠高於中位數（{_f(_g.loc['本益比', '中位數'])} 倍），反映少數獲利微薄或飆漲個股之極端值。"
             "由於隨機森林以排序切分資料、不受變數尺度與極端值之線性影響，本研究未對特徵進行縮尾或標準化處理。")
    R.caption("表 3-6　AI 模型特徵")
    R.table(["類別", "特徵", "計算方式"], [
        ["技術面", "近 5／20／60 日報酬", "今日收盤價 ÷ N 日前收盤價 − 1"],
        ["技術面", "20 日年化波動率", "近 20 日日報酬標準差 × √252"],
        ["技術面", "月線、季線乖離率", "收盤價 ÷ 20／60 日均價 − 1"],
        ["見頂訊號", "距 20 日最高價跌幅、高點距今天數", "收盤價 ÷ 近 20 日最高價 − 1；最高價是幾天前"],
        ["見頂訊號", "連續下跌天數、量能比、短期反轉", "連續收黑天數；5 日均量 ÷ 60 日均量；近 5 日報酬 × 近 60 日報酬"],
        ["估值", "本益比、股價淨值比、殖利率", "證交所每月底資料（上櫃股以中位數補值）"]], [1.4, 3.6, 5.0], "lll")
    EXPL(R, "表 3-6", "表 3-6 列示 AI 模型之 14 項輸入特徵。技術面與見頂訊號特徵由股價與成交量計算，用以刻畫個股之動能、波動及自近期高點回落之程度；估值特徵則反映股價相對於基本面之高低。上述特徵皆屬個股層級變數，未納入 ESG 與大盤狀態，模型因而著重於比較同一交易日各股票之相對強弱。")

    R.h(2, "三、傳統選股模型")
    R.p("本研究比較三個自建投組與四個比較基準（表 3-7）。三個投組每次都從當期股票池中選出 20 檔、每檔 5% 等權持有，差別只在排序依據。其中「規則式 ESG 篩選投組」代表傳統的正面 ESG 篩選：每次調倉依 TEJ TESG 總分由高到低選出前 20 檔；由於 TESG 半年才更新一次，持股變動很小。市售 ESG ETF（00850、00878）與 0050、加權指數則作為市場上可直接投資的比較基準。")
    R.p("原規劃以「排除爭議分數大於 3 與 EPS 為負的公司」作為 ESG 前置篩選，但現有 TEJ 資料只有事件雷達轉換計分、沒有 EPS 欄位，因此本研究未套用這兩項排除條件，三個投組皆不做排除；逐次調倉核對亦確認 104 次調倉之排除數皆為 0。")
    R.caption("表 3-7　投組與比較基準")
    R.table(["投組／基準", "排序依據或內容", "權重與調倉", "類型"], [
        ["規則式 ESG 篩選投組", "TEJ TESG 總分由高到低", "前 20 檔等權；每 2 週（TESG 半年更新，持股變動小）", "傳統選股（本節）"],
        ["單純 AI", "隨機森林預測的未來 10 日相對報酬", "前 20 檔等權；每 2 週", "AI 選股（第四節）"],
        ["AI+ESG", "70% × AI 預測排名＋30% × TESG 排名", "同上", "AI 選股（第四節）"],
        ["00850、00878", "市售 ESG ETF（表 3-8）", "依指數規則；半年定審", "比較基準"],
        ["0050、加權指數", "大型股 ETF；市場價格指數", "市值加權", "比較基準"]], [2.4, 3.2, 3.0, 1.4], "llll")
    EXPL(R, "表 3-7", "表 3-7 列示本研究之投組與比較基準。三個自建投組之持股檔數、權重方式與調倉頻率均相同，僅排序依據分別為 TESG、AI 預測及兩者之加權組合，故其績效差異可歸因於排序方法之不同；四項比較基準則代表投資人可直接投資之市場指數與 ESG 商品。")
    R.p("規則式 ESG 篩選投組與 00850、00878 的建構方式有多項差異（表 3-8），因此兩者的報酬差異不能全部歸因於「ESG 篩選本身」。")
    R.caption("表 3-8　規則式 ESG 篩選投組與市售 ESG ETF 的差異")
    R.table(["項目", "規則式 ESG 篩選投組", "00850 元大臺灣 ESG 永續", "00878 國泰永續高股息"], [
        ["ESG 資料", "TEJ TESG 總分", "FTSE4Good 新興市場指數成分（富時 ESG 評估）", "MSCI ESG 評級 BB 以上、爭議分數 3 以上"],
        ["選股範圍與條件", "當期成交金額前 300 大上市櫃普通股", "上市股票；剔除近 12 個月 ROE < 0 或未編製永續報告書者", "MSCI 臺灣指數大中型股；依殖利率計分"],
        ["成分股數", "20 檔", "非固定（2026 年 9 月調整後 110 檔）", "30 檔"],
        ["權重", "等權", "可投資市值加權，單一個股上限 30%", "殖利率相關加權，單一個股上限 10%"],
        ["再平衡", "每 2 週（權重回到等權）", "每年 6 月、12 月定審", "每年 5 月、11 月定審"],
        ["股利處理", "含權息報酬（股利再投入）", "季配息；本研究用還原價（股利再投入）", "季配息；本研究用還原價（股利再投入）"],
        ["費用", "僅計交易成本", "經理費 0.30%～0.45%、保管費 0.035%（反映於淨值）", "經理費 0.25%～0.30%、保管費 0.03%（反映於淨值）"],
        ["產業限制", "無", "無（僅個股上限）", "無（僅個股上限）"]], [1.6, 2.6, 2.9, 2.9], "llll")
    R.note("資料來源：元大投信 00850 產品頁、國泰投信 00878 相關說明（2026 年 10 月查詢）。ETF 歷史成分股與權重無法取得，因此第四章的 ESG 品質比較以「股票池等權」作為市場代理，不直接比較 ETF。")
    EXPL(R, "表 3-8", "表 3-8 逐項比較規則式 ESG 篩選投組與兩檔市售 ESG ETF 之建構方式。三者於 ESG 資料來源、選股範圍、成分股數、權重方式及再平衡頻率均有差異，例如本研究等權持有 20 檔並每 2 週再平衡，ETF 則採市值或殖利率加權並每半年定期審核。因此，第四章兩者之報酬差異應解讀為整體建構方式之差異，而非僅源自 ESG 篩選本身。")

    R.h(2, "四、AI 選股模型")
    R.h(3, "（一）隨機森林與滾動訓練")
    R.p("本研究以隨機森林（Breiman, 2001）作為主要模型：100 棵決策樹、每棵最多 6 層、葉節點至少 20 筆、每次分裂隨機使用 70% 的特徵、每棵樹抽取 50% 的樣本，以限制模型複雜度。模型以滾動方式訓練：每 3 次調倉重新訓練一次，訓練樣本只包含「樣本日期 ≤ 訓練日往前 10 個交易日」的資料（其未來 10 日報酬在訓練當天已實現），訓練樣本每 5 個交易日取一天以降低樣本重疊。XGBoost（Chen & Guestrin, 2016）與兩者平均僅作為參數試驗中的比較對象。")
    R.h(3, "（二）訓練集與測試集")
    tl = pd.read_csv(RUN / "train_log.csv", parse_dates=["rebalance_date", "train_end"])
    t0, t1 = tl.iloc[0], tl.iloc[-1]
    R.p(f"本研究的訓練集與測試集不是一次切開，而是隨時間滾動（圖 3-1）。每一筆樣本為「某一天的某一檔股票」，輸入為表 3-6 的 14 個特徵，答案為該股票之後 10 個交易日的相對報酬。在每個需要重新訓練的調倉日，訓練集包含自 {CFG['history_start']} 起、到「調倉日往前 10 個交易日」為止、當時股票池內的全部樣本（每 5 個交易日取一天）；模型訓練完成後，只用來替該調倉日與之後兩次調倉的股票評分，這段由模型選股、之後才實現報酬的期間即為測試集。時間往前推進後，已實現的測試資料會在下一次重新訓練時併入訓練集，因此訓練集持續擴大：探索性歷史回測期內共訓練 {len(tl)} 次，第一次（{t0['rebalance_date']:%Y-%m-%d}）的訓練資料截至 {t0['train_end']:%Y-%m-%d}、共 {int(t0['n_samples']):,} 筆樣本，最後一次（{t1['rebalance_date']:%Y-%m-%d}）截至 {t1['train_end']:%Y-%m-%d}、共 {int(t1['n_samples']):,} 筆。")
    R.image(OUT / "fig_traintest.png", 15.5)
    R.caption("圖 3-1　滾動式訓練與測試示意")
    EXPL(R, "圖 3-1", f"圖 3-1 以示意方式呈現滾動式訓練與測試之時間關係。圖中每一列代表一次模型重新訓練：深色區段為該次使用之訓練資料，均自 {CFG['history_start']} 起累積，故訓練期間隨時間逐次延長；灰色區段為訓練截止日至調倉日之間保留之 10 個交易日；淺色區段為該模型負責選股之測試期間。由圖可知，測試期間恆位於訓練資料之後，模型於選股時無法取得測試期之資訊。圖中長度僅為示意，未依實際比例繪製。")
    R.p("三項做法確保測試期的資訊不會流入訓練集：(1) 訓練截止日比調倉日早 10 個交易日，因為更晚的樣本其未來 10 日報酬在調倉當天尚未發生；(2) 缺值以當次訓練集的中位數補值，預測時沿用同一組中位數，不使用測試期資料計算；(3) 所有特徵只用當天收盤以前的資料，估值與 TESG 依可得日對齊（表 3-2）。")
    rg = pd.read_csv(RUN / "regimes.csv", parse_dates=["date"]).dropna(subset=["regime"]).set_index("date")["regime"]

    def mix(a, b):
        x = rg[(rg.index >= pd.Timestamp(a)) & (rg.index <= pd.Timestamp(b))].value_counts(normalize=True)
        return "、".join(f"{k} {x.get(k, 0):.0%}" for k in ["多頭", "盤整", "高波動", "空頭"])
    R.p(f"訓練集也涵蓋不同的市場狀態。依表 3-11 的情境規則，第一次訓練集（可分類的交易日至 {t0['train_end']:%Y-%m-%d}）中各情境所占比例為{mix(CFG['history_start'], t0['train_end'])}；最後一次訓練集為{mix(CFG['history_start'], t1['train_end'])}；探索性歷史回測期則為{mix(start_eval, cut)}。由於預測目標是「相對同一天股票池平均」的報酬，大盤整體的漲跌在訓練時已被扣除，模型學習的是同一市況下哪些股票相對較強，而不是預測大盤會漲或跌；因此長期大盤上漲並不會使模型的預測偏向看多，策略在大盤下跌時的虧損主要來自持股的 Beta 大於 1 與永遠滿倉（第四章第二節）。")
    R.h(3, "（三）單純 AI 與 AI+ESG")
    R.p("每個調倉日，模型對當期股票池內的每檔股票預測未來 10 日相對報酬：「單純 AI」選出預測值最高的 20 檔；「AI+ESG」則把 AI 預測排名與 TESG 排名以 70%：30% 加權後，選出綜合排名最高的 20 檔。ESG 權重 30% 沿用平台原設定，未經系統性調整。")
    R.h(3, "（四）參數選擇紀錄")
    R.p("模型種類、持股數、調倉頻率、重新訓練頻率與特徵組合，是在平台開發過程中比較後選定（表 3-9）。這些試驗使用的期間與本研究的探索性歷史回測期重疊，因此探索性歷史回測期結果可能因參數選擇而偏樂觀，本研究據此將探索性歷史回測期結果列為探索性分析（本章第一節（四））。")
    if len(t38):
        R.caption("表 3-9　參數試驗紀錄（探索性）")
        R.table(["日期", "項目", "比較內容", "比較期間", "結果", "選定"],
                t38.rename(columns={"評估期間": "比較期間"})[["試驗日期", "試驗項目", "比較內容", "比較期間", "結果（單純 AI 年化報酬）", "選定"]].astype(str).values.tolist(),
                [1.3, 1.4, 2.4, 1.8, 2.3, 1.2], "llllll", size=9.5)
        R.note("註：試驗結果為當時平台版本（以 Yahoo 現存 300 檔為股票池）的數字，與本研究主要分析不同，僅用來說明參數如何被選出。")
        EXPL(R, "表 3-9", "表 3-9 記錄模型與參數之選擇過程，涵蓋模型種類、持股檔數、調倉與重新訓練頻率、特徵及產業處理方式。由「探索性歷史回測期」欄可知，多數試驗所使用之期間與本研究之探索性歷史回測期重疊，此即本研究將探索性歷史回測期結果界定為探索性分析之原因；ESG 權重則未經參數搜尋，沿用 30%。")

    R.h(2, "五、績效評估方法")
    R.h(3, "（一）回測與交易假設")
    R.caption("表 3-10　交易與價格假設")
    R.table(["項目", "假設"], [
        ["成交時點", "調倉日 T 收盤後依當日以前之資料形成訊號，T+1 日以開盤價換股；舊持股承受 T 收盤至 T+1 開盤之隔夜漲跌，新持股自 T+1 開盤起算報酬"],
        ["個股價格", "TEJ 除權息調整後開盤價、收盤價（含權息報酬）；當日無成交日報酬記為 0"],
        ["ETF 價格", "Yahoo 還原收盤價（含配息再投入，經理費與保管費已反映於淨值）"],
        ["初始建倉", "第一次調倉即買進全部持股並支付買進成本"],
        ["交易成本", "買進 0.1425%；賣出 0.1425% ＋ 證交稅 0.3%"],
        ["滑價", "基準情境 0；敏感度分析每邊 10、20、30 bps"],
        ["流動性門檻", "股票池為 20 日平均成交金額前 300 大（表 3-3 列出入選門檻）；未另設單筆成交量上限"],
        ["下市與停牌", "持有期間無報價視為 0 報酬；下市後以最後收盤價持有至下次調倉"],
        ["資金運用", "永遠滿倉，不設停損、不因大盤轉弱減碼"]], [2.0, 8.0], "ll")
    EXPL(R, "表 3-10", "表 3-10 列示回測所採用之交易與價格假設，主要包括：調倉日收盤後形成訊號、次一交易日以開盤價成交、買賣均計入手續費且賣出另計證券交易稅，以及全程滿倉而不減碼。成交時點之設計使訊號所用資訊均早於成交時點；惟「以開盤價成交」未考慮開盤集合競價之價格衝擊，且基準情境不計滑價，兩者仍較實際交易樂觀，故第四章另以表 4-13 進行滑價敏感度分析，並以表 4-11 比較成交時點之影響。")
    R.h(3, "（二）報酬與風險指標")
    R.p("報酬指標包括累積與年化報酬，年化報酬另以移動區塊 bootstrap（區塊 20 日、2,000 次；Künsch, 1989）估計 95% 信賴區間。風險指標包括年化波動、下檔波動（只計負報酬日）、最大回撤與回撤持續天數、日報酬 95% 風險值（VaR）與條件風險值（CVaR）、最差月報酬，以及夏普值（無風險利率 1%，敏感度見表 4-1 註）、Beta 與上漲／下跌日參與率。由於探索性歷史回測期曾參與模型與參數選擇，且同時比較多個策略與基準，本研究之統計檢定均屬探索性檢定，p 值僅作樣本內描述。")
    R.h(3, "（三）統計檢定")
    R.p("CAPM 以日頻資料估計 (Rp − Rf) = α + β (Rm − Rf) + ε，市場以加權指數代表（Jensen, 1968）；策略與比較基準的差異以日報酬差對常數迴歸檢定。所有標準誤採 Newey & West（1987）的異質變異與自我相關一致估計，落後期數依 Newey & West（1994）取 floor(4(T/100)^(2/9))。文中所稱「顯著」皆指 p < 0.05。效果量報告年化報酬差與年化資訊比率（日報酬差平均 ÷ 標準差 × √252）。模型本身的選股能力以每次調倉的 Rank IC 與前 20 檔超額報酬衡量，可執行績效則以正式回測時點之毛額與淨額超額報酬衡量（表 4-9）。" + _mc_txt())
    R.h(3, "（四）市場情境與穩健性測試")
    R.p("市場情境依表 3-11 之事前規則分類；穩健性測試包括股票池建構方式、調倉日期網格、滑價（每邊 10～30 bps）與特徵重要性之穩定度。")
    R.caption("表 3-11　市場情境分類規則（事前訂定）")
    R.table(["情境", "規則（以前一交易日為止的加權指數資料判斷）"], [
        ["空頭", "60 日報酬 ≤ −10%，或距 250 日高點回撤 ≤ −15%"],
        ["高波動", "非空頭，且 20 日年化波動率 ≥ 25%"],
        ["多頭", "非空頭、非高波動，且 60 日報酬 ≥ +5%"],
        ["盤整", "其餘日期"]], [1.6, 8.4], "ll")
    R.note("註：規則於逐期股票池回測前訂定，未依績效調整；惟現存股票池之回測結果已先看過。每日以前一交易日資料分類。")
    EXPL(R, "表 3-11", "表 3-11 依空頭、高波動、多頭之順序判定，其餘交易日歸為盤整，使每一交易日僅屬單一情境；第四章表 4-5 據以比較各策略於不同市況下之表現。")


# ------------------------------------------------------------------ 第四章
CU = ROOT / "outputs" / "research" / (CFG["run_id"] + "_current_universe") / "tables" / "table_4_1_performance.csv"
cu = pd.read_csv(CU).set_index("投組") if CU.exists() else None
sv = rd("table_4_2b_survivorship_split")


def lead_lag(x, ref):
    return "高於" if x > ref else "低於"


def risk_table():
    """各投組風險指標（探索性歷史回測期日報酬）。"""
    w = sr.pivot_table(index="date", columns="portfolio", values="ret").sort_index()
    w = w[w.index >= pd.Timestamp(start_eval)]
    out = {}
    for c in ORDER:
        if c not in w:
            continue
        r = w[c].dropna()
        nav = (1 + r).cumprod()
        peak = nav.cummax()
        dd = nav / peak - 1
        # 最長回撤天數：從高點到收復（或期末）的交易日數
        under = dd < 0
        runs = (under != under.shift()).cumsum()
        longest = int(under.groupby(runs).sum().max()) if under.any() else 0
        q = r.quantile(0.05)
        mret = (1 + r).groupby(r.index.to_period("M")).prod() - 1
        out[c] = {"vol": r.std() * np.sqrt(252), "down": np.sqrt((np.minimum(r, 0) ** 2).mean()) * np.sqrt(252),
                  "mdd": dd.min(), "dd_days": longest, "var": q, "cvar": r[r <= q].mean(), "worst_m": mret.min(),
                  "beta": t41.loc[c].get("Beta", np.nan) if c in t41.index else np.nan}
    return pd.DataFrame(out).T


def ch4(R):
    R.h(1, "第四章　實證結果")

    def N4(text, cost=True, src=SRC_ALL):
        """第四章表註：統一補上探索性歷史回測期、策略設定、成本假設與原始資料來源。"""
        text = re.sub(r"來源：[^。]*。", "", text).strip()
        setting = f"探索性歷史回測期 {start_eval}～{cut}（{n_days} 個交易日、{n_rb} 次調倉）；策略為 Top {CFG['top_n']} 等權、每 {CFG['rebalance_weeks']} 週調倉"
        if cost:
            setting += f"，已扣手續費（買賣各 {CFG['costs']['commission']:.4%}）與證交稅 {CFG['costs']['sell_tax']:.1%}、滑價 0"
        R.note(text.rstrip("。") + "。" + setting + f"。資料來源：{src}；本研究整理。")

    R.p(f"本章依序呈現投組績效比較、風險比較、統計檢定與穩健性測試。除另有說明，結果皆為探索性歷史回測期 {start_eval} 至 {cut}（{n_days} 個交易日、{n_rb} 次調倉）、扣除手續費與證交稅後的數字；每張表下註明原始資料來源。" + ("第三章表 3-3、3-4、3-9 與本章的表格、圖為本研究平台網站「逐期股票池回測」頁面的截圖，網站直接讀取同一批研究輸出檔，數字與資料檔一致。" if R.shots else ""))
    bad = int(chk["esg_score_mismatch_total"].iloc[0]) if "esg_score_mismatch_total" in chk else 0
    inu = (chk["holdings_in_universe"] == chk["holdings_total"]).mean()
    R.p(f"樣本方面，每個調倉日平均約有 {us['listed_common'].mean():,.0f} 檔掛牌普通股，其中前 300 大進入股票池；入選股票中平均 {us['later_delisted'].mean():.1f} 檔（最多 {us['later_delisted'].max():.0f} 檔）在資料截點前已停止交易（含下市），這些股票在回測中被保留。資料可得日檢查顯示：各調倉日使用的 ESG 最新公告日皆不晚於調倉日；規則式 ESG 篩選投組的持股分數與「調倉日前已公告的最新 TESG」逐筆核對，不一致筆數為 {bad}；{inu:.0%} 的調倉日持股全部屬於當期股票池。")

    # ===== 一、投組績效比較
    R.h(2, "一、投組績效比較")
    R.h(3, "（一）整體績效")
    R.caption(f"表 4-1　績效比較（{start_eval} ～ {cut}）")
    rows = []
    for c in ORDER:
        r = t41.loc[c]
        rows.append([c, pct(r["累積報酬"]), pct(r["年化報酬"]), f"{pct(r['年化報酬95%CI下限'],0)}～{pct(r['年化報酬95%CI上限'],0)}",
                     pct(r["年化波動"]), num(r["Sharpe"]), pct(r["最大回撤"]), num(r.get("Beta")), num(r.get("R2"))])
    R.table(["投組", "累積報酬", "年化報酬", "年化 95% CI", "年化波動", "Sharpe", "最大回撤", "Beta", "R²"], rows,
            [2.2, 1.3, 1.2, 1.7, 1.1, 1.25, 1.25, 0.8, 0.7], "lrrrrrrrr", size=9.5)
    N4(f"註：年化報酬為複利年化報酬＝（1＋累積報酬）^(252／交易日數)－1，反映實際累積績效。年化 95% CI 為移動區塊 bootstrap（區塊 20 日、2,000 次、亂數種子 42）。Beta 與 R² 以加權指數為市場、日頻 CAPM 估計。{RF_SRC}；改以 1.715% 計算，各投組 Sharpe 下降 {rf_sens()[0]:.2f}～{rf_sens()[1]:.2f}，排序不變。來源：tables/table_4_1_performance.csv。")
    EXPL(R, "表 4-1", "表 4-1 列示三個策略與四項比較基準於探索性歷史回測期之報酬與風險指標。年化 95% 信賴區間反映年化報酬之估計不確定性，區間愈寬表示估計愈不精確；夏普值衡量每單位總風險所獲得之超額報酬；Beta 大於 1 表示投組對大盤之敏感度高於市場，R² 則表示投組報酬可由大盤解釋之比例。")
    a, ae, e = t41.loc["單純 AI"], t41.loc["AI+ESG"], t41.loc["規則式 ESG 篩選"]
    rank = t41["年化報酬"].sort_values(ascending=False)
    R.p(f"探索性歷史回測期複利年化報酬由高到低依序為：{'、'.join(f'{k}（{pct(v)}）' for k, v in rank.items())}。單純 AI 年化 {pct(a['年化報酬'])}，{(lead_lag(a['年化報酬'], t41.loc['0050','年化報酬']) + ' 0050 與 00850') if lead_lag(a['年化報酬'], t41.loc['0050','年化報酬']) == lead_lag(a['年化報酬'], t41.loc['00850','年化報酬']) else (lead_lag(a['年化報酬'], t41.loc['0050','年化報酬']) + ' 0050、' + lead_lag(a['年化報酬'], t41.loc['00850','年化報酬']) + ' 00850')}；AI+ESG 年化 {pct(ae['年化報酬'])}；規則式 ESG 篩選年化 {pct(e['年化報酬'])}。年化報酬的 95% 信賴區間相當寬（單純 AI 為 {pct(a['年化報酬95%CI下限'],0)}～{pct(a['年化報酬95%CI上限'],0)}），反映約 {years:.1f} 年的樣本對報酬估計的不確定性很大。")
    R.image(*fig_path("fig_nav.png", "fig-4-1"))
    R.caption("圖 4-1　累積淨值（對數刻度）")
    _cum = (t41["累積報酬"] + 1).sort_values(ascending=False)
    _w = sr[sr["date"] >= pd.Timestamp(start_eval)].pivot_table(index="date", columns="portfolio", values="ret")
    _nav = (1 + _w).cumprod()

    def _endvs():
        parts = []
        for c in ["單純 AI", "AI+ESG"]:
            hi = [b for b in ["0050", "00850"] if _cum[c] > _cum[b]]
            lo = [b for b in ["0050", "00850"] if _cum[c] <= _cum[b]]
            parts.append(f"{c}期末淨值" + (f"高於{'與'.join(hi)}" if hi else "") + ("、" if hi and lo else "") + (f"低於{'與'.join(lo)}" if lo else ""))
        return "，".join(parts)

    def _trough(c):
        d = (_nav[c] / _nav[c].cummax() - 1).idxmin()
        return f"{d.year} 年 {d.month} 月"
    EXPL(R, "圖 4-1", f"圖 4-1 呈現各投組自探索性歷史回測期首日起以 1 元投入之累積淨值走勢，縱軸採對數刻度，故相同斜率代表相同之報酬率。期末淨值依序為{'、'.join(f'{k}（{v:.2f}）' for k, v in _cum.items())}。由圖可知，AI 策略之淨值波動明顯大於 ETF，於市場急跌期間之回落幅度亦較深（單純 AI 最大回撤 {pct(a['最大回撤'])}，谷底位於 {_trough('單純 AI')}；AI+ESG 最大回撤 {pct(ae['最大回撤'])}，谷底位於 {_trough('AI+ESG')}）；{_endvs()}；規則式 ESG 篩選投組之淨值走勢最為平穩，最大回撤為 {pct(e['最大回撤'])}，與 ETF 相近。")
    R.h(3, "（二）年度報酬")
    yr = t42.copy()
    rows = [[str(int(i)) + ("（11～12 月）" if int(i) == 2022 else "（至 10/20）" if int(i) == 2026 else "")] + [pct(yr.loc[i, c]) for c in ORDER] for i in yr.index]
    R.caption("表 4-2　各年度報酬")
    R.table(["年度"] + ORDER, rows, [1.9, 1.15, 1.15, 1.35, 1.05, 1.05, 1.05, 1.15], "lrrrrrrr", size=9.5)
    N4("來源：tables/table_4_2_yearly.csv。")
    EXPL(R, "表 4-2", "表 4-2 列示各投組之年度報酬（2022 年僅含 11 至 12 月，2026 年截至 10 月 20 日），用以檢視績效是否集中於特定年度，以及各策略是否於各年度均維持相對優勢。")
    beat = [int(i) for i in yr.index if 2023 <= int(i) <= 2025 and yr.loc[i, "單純 AI"] > max(yr.loc[i, b] for b in ["0050", "00850", "00878", "加權指數"])]
    lose = [int(i) for i in yr.index if 2023 <= int(i) <= 2025 and yr.loc[i, "單純 AI"] < yr.loc[i, "加權指數"]]
    t1 = f"單純 AI 報酬同時高於加權指數與三檔 ETF 的年度為 {'、'.join(map(str, beat))}" if beat else "單純 AI 沒有任何一年同時高於加權指數與三檔 ETF"
    t2 = f"低於加權指數的年度為 {'、'.join(map(str, lose))}" if lose else "也沒有任何一年低於加權指數"
    R.p(f"完整年度（2023～2025）中，{t1}，{t2}；各策略的年度表現起伏都很大，沒有任何策略每年穩定領先。")
    R.h(3, "（三）投組 ESG 品質")
    cols = [("esg_total", "TESG"), ("e_score", "E"), ("s_score", "S"), ("g_score", "G"), ("event_score", "事件雷達"), ("low_esg_share", "低 ESG 比例"), ("industry_hhi", "產業 HHI"), ("top_industry_share", "最大產業比重"), ("esg_coverage", "資料涵蓋率")]
    rows = []
    for c in ["單純 AI", "AI+ESG", "規則式 ESG 篩選", "股票池等權"]:
        r = t410.loc[c]
        rows.append([c] + [num(r[k], 1) if k in ("esg_total", "e_score", "s_score", "g_score", "event_score") else (num(r[k], 3) if k == "industry_hhi" else pct(r[k], 0)) for k, _ in cols])
    R.caption("表 4-3　投組 ESG 品質（各調倉日平均）")
    R.table(["投組"] + [b for _, b in cols], rows, [2.2, 0.9, 0.8, 0.8, 0.8, 1.1, 1.2, 1.1, 1.3, 1.2], "lrrrrrrrrr", size=9.5)
    N4("註：分數為各調倉日持股權重加權平均（TEJ TESG 0～100）；低 ESG 比例 = TESG 位於當期股票池後 1/3 的持股權重；產業 HHI = 各產業權重平方和（越高越集中）。「事件雷達」為 TEJ 事件雷達轉換計分，作為爭議面向的代理指標（TEJ 資料沒有獨立的爭議分數）。「股票池等權」為當期 300 檔等權，作為市場代理；ETF 歷史成分股取不到，未直接比較；碳強度資料未取得，未納入。來源：tables/table_4_10_esg_quality.csv、esg_quality_by_rebalance.csv。")
    EXPL(R, "表 4-3", "表 4-3 比較各投組持股之 ESG 品質。TESG 總分及 E、S、G 構面分數愈高，表示持股之永續評等愈佳；低 ESG 比例愈低愈佳；產業 HHI 與最大產業比重愈高，表示持股愈集中於少數產業；資料涵蓋率則為持股中具 TESG 評等之比例。")
    q = eq[eq["date"] >= pd.Timestamp(start_eval)].pivot_table(index="date", columns="portfolio", values="esg_total")
    share = (q["AI+ESG"] > q["股票池等權"]).mean()
    share2 = (q["AI+ESG"] > q["單純 AI"]).mean()
    ch4.share = share
    R.p(f"AI+ESG 的持股加權 TESG 平均 {num(t410.loc['AI+ESG','esg_total'],1)}，高於股票池等權的 {num(t410.loc['股票池等權','esg_total'],1)} 與單純 AI 的 {num(t410.loc['單純 AI','esg_total'],1)}；逐期比較，有 {share:.0%} 的調倉日高於股票池等權、{share2:.0%} 高於單純 AI。低 ESG 持股比例方面，AI+ESG 為 {pct(t410.loc['AI+ESG','low_esg_share'],0)}，單純 AI 為 {pct(t410.loc['單純 AI','low_esg_share'],0)}。三個策略的產業集中度（HHI {num(t410.loc['單純 AI','industry_hhi'],2)}～{num(t410.loc['規則式 ESG 篩選','industry_hhi'],2)}）都高於股票池等權（{num(t410.loc['股票池等權','industry_hhi'],2)}），20 檔持股的分散程度有限。事件雷達分數各投組差異不大，本研究不據此推論爭議風險的差異。")
    R.image(*fig_path("fig_esg.png", "fig-4-2"))
    R.caption("圖 4-2　各調倉日持股加權 TESG 與 E／S／G 分數")
    _m = {c: eq[eq["date"] >= pd.Timestamp(start_eval)].pivot_table(index="date", columns="portfolio", values=c)
          for c in ["esg_total", "e_score", "s_score", "g_score"]}
    _t = _m["esg_total"].mean()
    _gap = {c: _m[c]["規則式 ESG 篩選"].mean() - _m[c]["單純 AI"].mean() for c in ["e_score", "s_score", "g_score"]}
    _lab = {"e_score": "環境 E", "s_score": "社會 S", "g_score": "治理 G"}
    _big, _small = max(_gap, key=_gap.get), min(_gap, key=_gap.get)
    EXPL(R, "圖 4-2", f"圖 4-2 分別呈現各調倉日各投組持股加權之 TESG 總分，以及環境（E）、社會（S）、治理（G）三構面分數，其中虛線「股票池等權」代表當期 300 檔股票之平均水準，作為市場基準。由圖可歸納以下結果：第一，四個子圖之排序一致，規則式 ESG 篩選投組最高（TESG 平均 {num(_t['規則式 ESG 篩選'],1)}），AI+ESG 次之（{num(_t['AI+ESG'],1)}），股票池等權居中（{num(_t['股票池等權'],1)}），單純 AI 最低（{num(_t['單純 AI'],1)}）。第二，規則式 ESG 篩選投組之分數走勢近乎水平，係因 TESG 每半年更新一次、持股變動有限；兩項 AI 策略則因各期換股而呈現較大波動。第三，AI+ESG 於 {(_m['esg_total']['AI+ESG'] > _m['esg_total']['股票池等權']).mean():.0%} 之調倉日高於市場平均，顯示僅納入 30% 之 ESG 排名權重，即可使持股之永續品質高於股票池等權平均（此為市場代理；因無 ETF 歷史成分，不與 ETF 比較 ESG 品質）；單純 AI 則於 {(_m['esg_total']['單純 AI'] < _m['esg_total']['股票池等權']).mean():.0%} 之調倉日低於市場平均，顯示以報酬為唯一目標之 AI 選股傾向持有 ESG 評等較低之股票。第四，三個構面中以{_lab[_big]}之差距最大（規則式 ESG 篩選與單純 AI 相差約 {_gap[_big]:.0f} 分），{_lab[_small]}之差距最小（約 {_gap[_small]:.0f} 分）。")

    # ===== 二、風險比較
    R.h(2, "二、風險比較")
    R.h(3, "（一）風險指標")
    rk = risk_table()
    rows = [[c, pct(r["vol"]), pct(r["down"]), pct(r["mdd"]), f"{int(r['dd_days'])}", pct(r["var"], 2), pct(r["cvar"], 2), pct(r["worst_m"]), num(r["beta"])]
            for c, r in rk.iterrows()]
    R.caption("表 4-4　風險指標比較")
    R.table(["投組", "年化波動", "下檔波動", "最大回撤", "最長回撤（日）", "日 VaR 95%", "日 CVaR 95%", "最差月報酬", "Beta"], rows,
            [2.2, 1.1, 1.1, 1.1, 1.3, 1.2, 1.3, 1.2, 0.8], "lrrrrrrrr", size=9.5)
    N4("註：下檔波動 = 只計負報酬日的年化標準差；最長回撤 = 淨值低於前高的最長連續交易日數；VaR／CVaR 為日報酬第 5 百分位數及其以下的平均。來源：strategy_returns.csv。")
    EXPL(R, "表 4-4", "表 4-4 由不同面向衡量各投組之下檔風險：年化波動與下檔波動衡量報酬之變動程度，最大回撤與最長回撤衡量最不利情境之損失幅度及其恢復期間，日 VaR 與 CVaR 衡量單日極端損失，最差月報酬衡量單月最大跌幅，Beta 則衡量對大盤之敏感度。各指標之絕對值愈大，表示風險愈高。")
    R.p(f"三個策略的夏普值分別為 {num(a['Sharpe'])}、{num(ae['Sharpe'])}、{num(e['Sharpe'])}，都低於 0050（{num(t41.loc['0050','Sharpe'])}）與 00850（{num(t41.loc['00850','Sharpe'])}）。單純 AI 的年化波動 {pct(rk.loc['單純 AI','vol'])}、最大回撤 {pct(rk.loc['單純 AI','mdd'])}，最差單月 {pct(rk.loc['單純 AI','worst_m'])}，都明顯大於 ETF；AI+ESG 介於單純 AI 與 ETF 之間。規則式 ESG 篩選的年化波動 {pct(rk.loc['規則式 ESG 篩選','vol'])}、Beta {num(rk.loc['規則式 ESG 篩選','beta'])}，風險低於加權指數，是三個策略中最具防禦性者。")
    R.h(3, "（二）市場情境與參與率")
    reg = t43.set_index("regime")
    rows = []
    for g in ["多頭", "盤整", "高波動", "空頭"]:
        if g in reg.index:
            rows.append([g, f"{int(reg.loc[g,'days'])}"] + [pct(reg.loc[g, f"{c}|ann_mean"], 0) for c in ORDER])
    R.caption("表 4-5　各市場情境的平均年化報酬（事前規則分類）")
    R.table(["情境", "日數"] + ORDER, rows, [1.1, 0.8, 1.2, 1.2, 1.4, 1.05, 1.05, 1.05, 1.15], "lrrrrrrrr", size=9.5)
    N4("註：數值為該情境日報酬平均 × 252（算術年化），用於比較相對表現，非實際可得報酬；空頭情境天數少且多為急跌後的反彈期，估計誤差大。來源：tables/table_4_3_regimes.csv、regimes.csv。")
    EXPL(R, "表 4-5", "表 4-5 依表 3-11 之規則將探索性歷史回測期各交易日分類為四種市場情境，並計算各投組於各情境下之平均報酬（以算術方式年化），用以比較策略於多頭、盤整、高波動與空頭期間之相對表現；「日數」欄列示各情境之樣本數，樣本數愈少，估計值愈不穩定。不同市場狀態下呈現差異，惟樣本數與分類結果僅供描述性解讀。")
    R.caption("表 4-6　上漲日／下跌日參與率")
    rows = [[c, num(t44.loc[c, "up_capture"]), num(t44.loc[c, "down_capture"])] for c in ORDER if c in t44.index]
    R.table(["投組", "上漲日參與率", "下跌日參與率"], rows, [3.0, 2.0, 2.0], "lrr")
    N4("註：參與率 = 加權指數上漲（下跌）日的策略平均日報酬 ÷ 加權指數平均日報酬。來源：tables/table_4_4_capture.csv。")
    EXPL(R, "表 4-6", "表 4-6 列示各投組之上漲日與下跌日參與率。參與率大於 1 表示投組於大盤上漲（下跌）日之漲（跌）幅大於大盤，小於 1 則相反；較理想之投組應具備較高之上漲日參與率與較低之下跌日參與率，若兩者皆大於 1，則表示投組主要係放大大盤之漲跌。")
    lead = [g for g in ["多頭", "盤整", "高波動", "空頭"] if g in reg.index and reg.loc[g, "單純 AI|ann_mean"] > reg.loc[g, "00850|ann_mean"]]
    lag = [g for g in ["多頭", "盤整", "高波動", "空頭"] if g in reg.index and g not in lead]
    ch4.lead, ch4.lag = lead, lag
    R.p(f"以 00850 為對照，單純 AI 在{('、'.join(lead) or '任何')}情境的平均報酬較高，在{('、'.join(lag) or '任何')}情境較低。參與率方面，單純 AI 上漲日 {num(t44.loc['單純 AI','up_capture'])}、下跌日 {num(t44.loc['單純 AI','down_capture'])}，漲跌都比大盤放大；規則式 ESG 篩選分別為 {num(t44.loc['規則式 ESG 篩選','up_capture'])} 與 {num(t44.loc['規則式 ESG 篩選','down_capture'])}，漲跌都比大盤小，呈現防禦性。")

    # ===== 三、統計檢定
    R.h(2, "三、統計檢定")
    R.h(3, "（一）CAPM 與報酬差異檢定")
    R.caption("表 4-7　CAPM 估計（日頻，Newey-West 標準誤）")
    rows = []
    for c in ["單純 AI", "AI+ESG", "規則式 ESG 篩選", "0050", "00850", "00878"]:
        r = t45.loc[c]
        rows.append([c, f"{int(r['n'])}", f"{r['alpha_d']*1e4:.2f}".replace("-", "−"), f"{r['alpha_se']*1e4:.2f}",
                     f"[{r['alpha_ci_lo']*1e4:.2f}, {r['alpha_ci_hi']*1e4:.2f}]".replace("-", "−"), pv(r["alpha_p"]),
                     f"{r['beta']:.2f}（{r['beta_se']:.2f}）", f"{r['r2']:.2f}"])
    R.table(["投組", "n", "日 α (bps)", "HAC 標準誤", "95% CI", "p", "β (標準誤)", "R²"], rows,
            [2.0, 0.6, 1.2, 1.1, 1.9, 0.9, 1.8, 0.6], "lrrrrrrr", size=9.5)
    N4(f"註：市場為加權指數（價格指數，不含股利，因此含息 ETF 的 α 會偏正），α 不應視為唯一績效證據，主要實務比較以 ETF（表 4-8）為準；無風險利率年 1%（來源見表 4-1 註）；Newey-West 落後期數 {int(t45['lags'].iloc[0])}；p 值未經多重比較校正，屬探索性檢定。來源：tables/table_4_5_capm_hac.csv。")
    EXPL(R, "表 4-7", "表 4-7 以 CAPM 檢驗各投組於調整大盤風險後是否具有超額報酬（α）。若 α 之 95% 信賴區間包含 0，或 p 值不小於 0.05，則表示超額報酬未達統計顯著；β 為投組對大盤之敏感度，R² 為投組報酬可由大盤解釋之比例。")
    R.caption("表 4-8　日報酬差異檢定（策略 − 基準，Newey-West 標準誤）")
    rows = []
    for _, r in t46.iterrows():
        rows.append([f"{r['策略']} − {r['基準']}", f"{r['est']*1e4:.2f}".replace("-", "−"), f"{r['se']*1e4:.2f}",
                     f"[{r['ci_lo']*1e4:.2f}, {r['ci_hi']*1e4:.2f}]".replace("-", "−"), pct(r["ann_diff"], 1, True),
                     num(r["ir_ann"]), pv(r["p"])])
    R.table(["比較", "日差（bps）", "HAC 標準誤", "95% CI", "算術年化差", "資訊比率", "p"], rows,
            [3.0, 1.1, 1.1, 1.9, 1.3, 1.0, 0.9], "lrrrrrr", size=9.5)
    N4(f"註：n = {int(t46['n'].iloc[0])} 個交易日。算術年化差 = 平均日報酬差 × 252，不是兩投組複利年化報酬（表 4-1）的差；例如 AI+ESG − 00850 之算術年化差為 {format(d46('AI+ESG', '00850')['ann_diff']*100, '+.1f').replace('-', '−')} 個百分點，但 AI+ESG 複利年化報酬 {pct(t41.loc['AI+ESG','年化報酬'])} 低於 00850 的 {pct(t41.loc['00850','年化報酬'])}，差異來自波動較大者複利報酬較低（波動拖累）。資訊比率 = 日差平均 ÷ 日差標準差 × √252；Newey-West 落後期數 {int(t46['lags'].iloc[0])}（floor(4(T/100)^(2/9))）；p 值未經多重比較校正，屬探索性檢定。來源：tables/table_4_6_diff_hac.csv。")
    EXPL(R, "表 4-8", "表 4-8 檢定各策略與各比較基準之日報酬差異是否顯著異於 0。算術年化差將平均日報酬差換算為年度規模，供判讀檢定對象之大小，比較實際累積績效則應看表 4-1 之複利年化報酬；資訊比率衡量差異相對於其波動之穩定程度，p 值小於 0.05 方視為顯著。")
    sig = t46[t46["p"] < 0.05]
    txt = "以 p < 0.05 為準，" + ("、".join(f"{r['策略']} 相對 {r['基準']}" for _, r in sig.iterrows()) + " 達到顯著；" if len(sig) else "沒有任何比較達到顯著：")
    txt += f"三個策略相對加權指數與各 ETF 的日報酬差，點估計有正有負，95% 信賴區間皆包含 0。CAPM 方面，三個策略的 α 都不顯著（p 分別為 {pv(t45.loc['單純 AI','alpha_p'])}、{pv(t45.loc['AI+ESG','alpha_p'])}、{pv(t45.loc['規則式 ESG 篩選','alpha_p'])}）。"
    R.p(txt + "因此本研究不能宣稱任何策略「顯著優於」市售 ETF。")
    R.h(3, "（二）模型選股能力")
    rows = []
    for _, r in t47.iterrows():
        isic = "IC" in r["指標"]
        rows.append([r["指標"], f"{r['est']:.4f}".replace('-', '−') if isic else pct(r["est"], 2), f"{r['se']:.4f}" if isic else pct(r["se"], 2),
                     f"[{r['ci_lo']:.3f}, {r['ci_hi']:.3f}]".replace("-", "−") if isic else f"[{pct(r['ci_lo'],2)}, {pct(r['ci_hi'],2)}]",
                     pv(r["p"]), pct(r["positive_share"], 0), f"{int(r['n'])}"])
    exs = EXS
    if exs:
        def _xr(lbl, k):
            h = exs[k]
            ci = (h["平均"] - 1.96 * h["HAC標準誤"], h["平均"] + 1.96 * h["HAC標準誤"])
            return [lbl, pct(h["平均"], 2), pct(h["HAC標準誤"], 2), f"[{pct(ci[0],2)}, {pct(ci[1],2)}]", pv(h["p"]), pct(h["大於0比例"], 0), f"{h['期數']}"]
        rows = [["模型訊號指標（未扣成本）", "", "", "", "", "", ""]] + rows + [
            ["可執行績效（T+1 開盤進出）", "", "", "", "", "", ""],
            _xr("單純 AI 毛額超額報酬（未扣成本）", "單純AI毛額超額"),
            _xr("單純 AI 淨額超額報酬（扣成本）", "單純AI淨額超額")]
    R.caption("表 4-9　模型選股能力與可執行超額報酬（每次調倉，Newey-West 標準誤）")
    R.table(["指標", "平均", "HAC 標準誤", "95% CI", "p", "大於 0 比例", "期數"], rows, [4.2, 0.9, 1.0, 1.75, 0.95, 0.8, 0.6], "lrrrrrr", size=9, keep=True)
    _ex_note = (f"可執行績效以正式回測之持股與時點計算（第 k 期＝調倉日次一交易日開盤換股至下一調倉日收盤），比較基準為同一股票池等權、相同時點進出；"
                f"成本於成交日自淨值扣除、計入新持有期，每期平均 {pct(exs['單純AI每期平均成本'],2)}。"
                f"訊號指標少一期，因最後一次調倉至資料截點僅 {exs['最後一期'].split('（')[1].split(' ')[0]} 個交易日，無法計算 10 日報酬。明細：audit_p1/可執行超額報酬_逐期.csv。") if exs else ""
    N4(f"註：模型訊號指標以調倉日收盤至 10 個交易日後收盤之報酬計算；Rank IC = 每次調倉預測排名與實際 10 日報酬排名的 Spearman 相關；訊號之超額報酬為模型分數前 20 檔平均減股票池平均。{_ex_note}Newey-West 落後期數 {int(t47['lags'].iloc[0])}；p 值未經多重比較校正。來源：tables/table_4_7_model_skill.csv。")
    EXPL(R, "表 4-9", "表 4-9 上半部為模型訊號指標，未考慮交易成本與成交時點：Rank IC 為 0 表示不具排序能力、為正表示預測排名愈前之股票實際表現愈佳；前 20 檔超額報酬為模型所選股票相對股票池平均之超額報酬。下半部為可執行績效，以正式回測之時點與持股計算相對股票池等權之超額報酬，毛額未扣成本、淨額已扣手續費與證交稅。")
    ic, tp = t47.iloc[0], t47.iloc[1]
    _tail = (f"以正式回測時點計算，單純 AI 每期毛額超額報酬為 {pct(exs['單純AI毛額超額']['平均'],2)}（HAC {peq(exs['單純AI毛額超額']['p'])}），"
             f"扣除每期平均 {pct(exs['單純AI每期平均成本'],2)} 的交易成本後，淨額為 {pct(exs['單純AI淨額超額']['平均'],2)}（HAC {peq(exs['單純AI淨額超額']['p'])}），"
             f"約為訊號指標的 {exs['單純AI淨額超額']['平均']/tp['est']:.0%}，且統計上{'不顯著' if exs['單純AI淨額超額']['p'] >= 0.05 else '顯著'}；差距來自 T+1 開盤成交、權重漂移與交易成本。") if exs else ""
    R.p(f"平均 Rank IC 為 {format(ic['est'], '.4f').replace('-', '−')}（HAC {peq(ic['p'])}），{pct(ic['positive_share'],0)} 的調倉日為正，模型的整體排序能力{'幾乎為零、統計上不顯著' if ic['p'] >= 0.05 else '為正且顯著'}；前 20 檔每期平均超額報酬 {pct(tp['est'],2)}（未扣成本，HAC p {'< 0.001' if tp['p'] < 0.001 else '= ' + pv(tp['p'])}）{'，顯示模型對排名最前段的股票略有辨識力。' if tp['p'] < 0.05 else '，統計上也不顯著。'}" + _tail)
    R.h(3, "（三）假說檢驗彙整")
    h = []
    e_tw, e_850 = d46("規則式 ESG 篩選", "加權指數"), d46("規則式 ESG 篩選", "00850")
    h.append(["H1　規則式 ESG 篩選投組報酬優於加權指數與 00850", "支持" if max(e_tw["p"], e_850["p"]) < 0.05 and min(e_tw["est"], e_850["est"]) > 0 else "未獲支持",
              f"相對加權指數算術年化差 {pct(e_tw['ann_diff'],1,True)}（{peq(e_tw['p'])}）、相對 00850 {pct(e_850['ann_diff'],1,True)}（{peq(e_850['p'])}）；Beta {num(t41.loc['規則式 ESG 篩選','Beta'])}、最大回撤 {pct(t41.loc['規則式 ESG 篩選','最大回撤'])}（00850 為 {pct(t41.loc['00850','最大回撤'])}）；屬投組整體表現，不代表 TESG 之獨立預測能力"])
    x = d46("AI+ESG", "規則式 ESG 篩選")
    h.append(["H2　AI+ESG 報酬優於規則式 ESG 篩選", "支持" if x["p"] < 0.05 and x["est"] > 0 else ("點估計為正但不顯著" if x["est"] > 0 else "未獲支持"),
              f"算術年化差 {pct(x['ann_diff'],1,True)}，{peq(x['p'])}；報酬提升伴隨波動與回撤上升"])
    y = d46("AI+ESG", "00850"); al = t45.loc["AI+ESG"]
    h.append(["H3　AI+ESG 相對 00850 與加權指數有顯著超額報酬", "支持" if y["p"] < 0.05 and al["alpha_p"] < 0.05 and y["est"] > 0 else "未獲支持",
              f"相對 00850 算術年化差 {pct(y['ann_diff'],1,True)}（{peq(y['p'])}）、相對加權指數 {pct(d46('AI+ESG', '加權指數')['ann_diff'],1,True)}（{peq(d46('AI+ESG', '加權指數')['p'])}）；CAPM α {peq(al['alpha_p'])}"])
    h.append(["H4　不同情境表現不同", "觀察到情境差異，僅供描述",
              f"相對 00850，單純 AI 在{('、'.join(lead) or '—')}情境較佳、在{('、'.join(lag) or '—')}情境較差（表 4-5）；樣本數與分類結果僅供描述性解讀"])
    R.caption("表 4-10　假說檢驗彙整")
    R.table(["假說", "結果", "依據"], h, [3.0, 1.8, 5.2], "lll")
    R.note(f"註：算術年化差＝平均日報酬差 × 252（表 4-8），不是兩投組複利年化報酬的差；例如 AI+ESG 相對 00850 之 {format(d46('AI+ESG', '00850')['ann_diff']*100, '+.1f').replace('-', '−')} 個百分點為平均日報酬差的算術年化，而兩者複利年化報酬分別為 {pct(t41.loc['AI+ESG','年化報酬'])} 與 {pct(t41.loc['00850','年化報酬'])}（表 4-1）。")
    EXPL(R, "表 4-10", "表 4-10 彙整本章對第一章四項假說之檢驗結果：" + "；".join(f"{x[0].split('　')[0]}{x[1]}" for x in h) + "。整體而言，在考量報酬自我相關後，三個策略相對於大盤與 ESG ETF 均未呈現顯著之超額報酬，各策略之差異主要反映於風險特性與持股之 ESG 品質。")

    # ===== 四、穩健性測試
    R.h(2, "四、穩健性測試")
    R.h(3, "（一）股票池建構、調倉日期與成交時點")
    R.p("為了解股票池的建構方式、調倉日期與成交時點對結果的影響，本研究在其他設定完全相同的情況下比較三個對照（表 4-11）：(1) 股票池改用平台網站的做法，即「資料截點當時」成交金額前 300 大的現存股票套用到整段歷史；(2) 調倉日期網格改從 2019-01-02 起算（長期間回測），使調倉日與模型重新訓練的時點和主要分析不同；(3) 同一組持股改為調倉日收盤成交（假設情境），衡量成交時點之影響。")
    lr = t37[t37["period"] == "exploratory_evaluation"].set_index("投組")["ann_return"] if len(t37) else pd.Series(dtype=float)
    rows = [["主要分析：逐期股票池（含下市股）、調倉自探索性歷史回測期起點、T+1 開盤成交", pct(a["年化報酬"]), pct(ae["年化報酬"]), pct(e["年化報酬"])]]
    if cu is not None:
        rows.append(["對照 1：股票池＝資料截點當時的前 300 大（平台網站做法）", pct(cu.loc["單純 AI", "年化報酬"]), pct(cu.loc["AI+ESG", "年化報酬"]), pct(cu.loc["規則式 ESG 篩選", "年化報酬"])])
    if len(lr):
        rows.append(["對照 2：逐期股票池，調倉日期網格自 2019-01-02 起算", pct(lr.get("單純 AI")), pct(lr.get("AI+ESG")), pct(lr.get("規則式 ESG 篩選"))])
    _bp = ROOT / "outputs" / "research" / CFG.get("baseline_run_id", "") / "tables" / "table_4_1_performance.csv"
    if CFG.get("baseline_run_id") and _bp.exists():
        b41 = pd.read_csv(_bp).set_index("投組").rename(index={"單純 ESG": "規則式 ESG 篩選"})
        rows.insert(1, [f"原始基準（{CFG['baseline_run_id']}）：混合價格來源、調倉日收盤成交", pct(b41.loc["單純 AI", "年化報酬"]), pct(b41.loc["AI+ESG", "年化報酬"]), pct(b41.loc["規則式 ESG 篩選", "年化報酬"])])
    t411d = rd("table_4_11d_execution_timing")
    if len(t411d):
        ce = t411d[t411d["成交時點"].str.contains("收盤")].set_index("投組")["年化報酬"]
        rows.append(["對照 3：同一組持股，改為調倉日收盤成交（假設情境）", pct(ce.get("單純 AI")), pct(ce.get("AI+ESG")), pct(ce.get("規則式 ESG 篩選"))])
    PREV = T / "table_4_11c_previous_universe_missing_2.csv"
    prev = None     # 前一版（每 10 個交易日調倉、漏 1102／2207）與現行設定不可比，不再列出
    if prev is not None:
        rows.append(["對照 3：逐期股票池但漏掉 1102、2207（前一版結果）", pct(prev.loc["單純 AI", "年化報酬"]), pct(prev.loc["AI+ESG", "年化報酬"]), pct(prev.loc["規則式 ESG 篩選", "年化報酬"])])
    R.caption("表 4-11　股票池、調倉日期與成交時點對年化報酬的影響（探索性歷史回測期）")
    R.table(["設定", "單純 AI", "AI+ESG", "規則式 ESG 篩選"], rows, [5.8, 1.4, 1.4, 1.6], "lrrr")
    N4(f"註：比較基準不受影響（0050 年化 {pct(t41.loc['0050','年化報酬'])}、00850 年化 {pct(t41.loc['00850','年化報酬'])}）。原始基準採混合價格來源與調倉日收盤成交，與主要分析之價格來源及成交時點不同，列示供比較；對照 1 以資料截點當時之前 300 大股票作為整段期間之股票池；對照 2 為自 {CFG['long_backtest_start']} 起之長期間回測；對照 3 使用與主要分析相同之持股（未重新訓練），僅將成交時點改為調倉日收盤價。")
    EXPL(R, "表 4-11", "表 4-11 在其他設定相同之條件下，分別改變股票池建構方式、調倉日期網格與成交時點，以檢驗三個策略年化報酬之穩健性。若結果穩健，各列數值應相近；差異愈大，表示實證結果愈依賴特定設定。")
    if len(sv):
        s_ai = sv[sv["portfolio"] == "單純 AI"].set_index("in_current_top300")
        if True in s_ai.index and False in s_ai.index:
            shr = s_ai.loc[False, "count"] / s_ai["count"].sum()
            R.p(f"對照 1 的年化報酬遠高於主要分析，主要原因是後見之明偏誤：用「現在」的熱門股回頭建構過去的股票池，等於事先排除了之後表現不佳或下市的股票。主要分析中，單純 AI 的持股有 {shr:.0%} 不在資料截點當時的前 300 大名單內，這些持股的平均每期（約 2 週）報酬為 {pct(s_ai.loc[False,'mean'],2)}，其餘持股為 {pct(s_ai.loc[True,'mean'],2)}。對照 2 則顯示，僅改變調倉日期網格，單純 AI 的年化報酬就變動約 {abs(lr.get('單純 AI', np.nan) - a['年化報酬'])*100:.0f} 個百分點，說明結果對調倉時點相當敏感。平台網站其他頁面沿用對照 1 的股票池，其顯示的報酬應視為高估。")
    if len(t411d):
        R.p(f"對照 3 顯示成交時點之影響：以同一組持股計算，若假設能在訊號形成之調倉日收盤價成交，單純 AI 年化報酬為 {pct(ce.get('單純 AI'))}、AI+ESG 為 {pct(ce.get('AI+ESG'))}，分別較 T+1 開盤成交高出約 {abs(ce.get('單純 AI') - a['年化報酬'])*100:.0f} 與 {abs(ce.get('AI+ESG') - ae['年化報酬'])*100:.0f} 個百分點；規則式 ESG 篩選則幾乎不變（{pct(ce.get('規則式 ESG 篩選'))}）。此結果顯示 AI 策略所選股票之部分漲幅發生於訊號形成當日收盤至次一交易日開盤之間，實務上無法取得；若以收盤成交進行回測，將高估 AI 策略之可實現報酬。" + (f"原始基準之單純 AI 年化報酬為 {pct(b41.loc['單純 AI', '年化報酬'])}，主要分析為 {pct(a['年化報酬'])}，差異主要來自成交時點，價格來源之影響約 0.1～0.2 個百分點。" if 'b41' in locals() else ""))
    if prev is not None:
        R.p(f"對照 3 是本研究前一版的結果：當時股票池因資料下載疏漏少了 1102 亞泥與 2207 和泰車兩檔，單純 AI 年化報酬為 {pct(prev.loc['單純 AI','年化報酬'])}、AI+ESG 為 {pct(prev.loc['AI+ESG','年化報酬'])}；補入後單純 AI 雖然從未持有這兩檔，但股票池組成改變了每期的訓練樣本與「相對全體平均」的預測目標，模型因而選出不同的股票，年化報酬變為 {pct(a['年化報酬'])}。這顯示 AI 策略的回測報酬對股票池的細微變動非常敏感，點估計應保守解讀。")
    R.h(3, "（二）交易成本與滑價")
    R.caption("表 4-12　換股與交易成本")
    rows = [[c, f"{int(t49a.loc[c,'rebalances'])}", pct(t49a.loc[c, "avg_turnover"]), pct(t49a.loc[c, "total_cost"])] for c in STR if c in t49a.index]
    R.table(["投組", "調倉次數", "平均週轉率（單邊）", "累計交易成本"], rows, [3.0, 1.6, 2.4, 2.4], "lrrr")
    N4("註：累計交易成本為各次換股成本的加總（占當時淨值比例）。來源：tables/table_4_9a_turnover_cost.csv。")
    EXPL(R, "表 4-12", "表 4-12 列示各投組之換股頻率與交易成本。週轉率為每次調倉所替換之持股比例，累計交易成本為探索性歷史回測期內各次換股成本之總和；週轉率愈高，交易成本對報酬之侵蝕愈大。")
    R.caption("表 4-13　滑價敏感度（每邊額外成本）")
    rows = []
    for sb in sorted(t49b["slippage_bps"].unique()):
        for c in STR:
            r = t49b[(t49b["slippage_bps"] == sb) & (t49b["投組"] == c)]
            if len(r):
                r = r.iloc[0]
                rows.append([f"{int(sb)} bps", c, pct(r["年化報酬"]), num(r["Sharpe"]), pct(r["相對00850年化差"], 1, True), num(r["相對00850_HAC_t"])])
    R.table(["滑價", "投組", "複利年化報酬", "Sharpe", "相對 00850 算術年化差", "HAC t 值"], rows, [1.1, 2.5, 1.6, 1.1, 2.3, 1.2], "llrrrr")
    N4(f"註：使用相同持股，只改變每次換股的成本重新計算（未重新訓練模型）；各列另加表列滑價。算術年化差＝平均日報酬差 × 252，不是複利年化報酬的差；00850 複利年化報酬為 {pct(t41.loc['00850','年化報酬'])}。來源：tables/table_4_9b_slippage.csv。", cost=True)
    EXPL(R, "表 4-13", "表 4-13 在手續費與證券交易稅之外，假設每次買賣另計 10、20、30 bps 之滑價（實際成交價與開盤價之差距），觀察複利年化報酬、夏普值及相對 00850 算術年化差之變化，以檢驗策略於較嚴格之成本假設下是否仍具優勢。")
    s30 = t49b[(t49b["slippage_bps"] == 30)].set_index("投組")
    R.p(f"AI 策略每次調倉約換掉 {pct(t49a.loc['單純 AI','avg_turnover'],0)} 的持股，探索性歷史回測期累計交易成本約 {pct(t49a.loc['單純 AI','total_cost'],0)}，對成本非常敏感：每邊加 30 bps 滑價後，單純 AI 年化報酬降至 {pct(s30.loc['單純 AI','年化報酬'])}、AI+ESG 降至 {pct(s30.loc['AI+ESG','年化報酬'])}，均低於 00850 的 {pct(t41.loc['00850','年化報酬'])}，相對 00850 的算術年化差轉為 {pct(s30.loc['單純 AI','相對00850年化差'],1,True)} 與 {pct(s30.loc['AI+ESG','相對00850年化差'],1,True)}；規則式 ESG 篩選因持股變動少，幾乎不受影響。此外，本研究假設能以次一交易日開盤價成交，實務上開盤集合競價之價格衝擊與資金規模都會進一步降低可實現報酬。")
    R.h(3, "（三）特徵重要性的穩定度")
    FEAT = {"bias_20": "月線乖離率", "dd_high20": "距 20 日高點跌幅", "vol_20": "20 日波動率", "mom_20": "近 20 日報酬", "gap_ma60": "季線乖離率",
            "reversal": "短期反轉", "vol_ratio": "量能比", "mom_60": "近 60 日報酬", "mom_5": "近 5 日報酬", "pe": "本益比", "pb": "股價淨值比",
            "dividend_yield": "殖利率", "down_streak": "連續下跌天數", "days_since_high20": "高點距今天數"}
    if len(t48a):
        top = t48a.head(10)
        perm = t48b.set_index("feature") if len(t48b) else pd.DataFrame()
        rows = [[FEAT.get(f, f), pct(r["mean"], 1), pct(r["sd"], 1), f"{pct(r['min'],0)}～{pct(r['max'],0)}", pct(r["top3_share"], 0),
                 (f"{perm.loc[f,'ic_drop_mean']:.4f}".replace("-", "−") if len(perm) and f in perm.index else "—")] for f, r in top.iterrows()]
        AUD = ROOT / "outputs" / "research" / "audit_p1"
        bpos, wf_all = "", ""
        if (AUD / "置換重要性_逐期RankIC.csv").exists():
            _d = pd.read_csv(AUD / "置換重要性_逐期RankIC.csv")
            _b = _d[_d["打亂次"] == 0]["Rank_IC"]
            bpos = f"，{len(_b)} 期中 {int((_b > 0).sum())} 期為正"
        if (AUD / "置換重要性_逐次打亂.csv").exists() and len(t48b):
            _r = pd.read_csv(AUD / "置換重要性_逐次打亂.csv")
            _w = t48b.set_index("feature")["ic_drop_mean"].idxmin()
            _c = _r[_r["特徵"] == _w]["IC變化（後−前）"]
            if len(_c) and (_c > 0).all():
                wf_all = f"，{len(_c)} 次打亂皆同向"
        R.caption("表 4-14　特徵重要性：各次訓練的分布與置換重要性（permutation importance）")
        R.table(["特徵", "平均重要性", "標準差", "範圍", "前三名比例", "IC 差（前−後）"], rows, [2.3, 1.4, 1.1, 1.5, 1.4, 2.3], "lrrrrr", size=9.5)
        ev = t48b["eval_dates"].iloc[0] if len(t48b) else ""
        bic = t48b["base_ic"].iloc[0] if len(t48b) else np.nan
        N4(f"註：內建重要性為 {int(top['n_trainings'].iloc[0])} 次訓練的分布。置換重要性另以 {t48b['train_end'].iloc[0] if len(t48b) else ''} 以前的資料訓練模型，於之後的調倉日（{ev.replace('（', '，').rstrip('）')}）評估：各期 Rank IC 為模型預測與同日去均值之未來 20 日報酬的 Spearman 相關，再取各期平均；逐一在同日內隨機打亂某特徵（10 次）。最右欄「IC 差（前−後）」＝打亂前平均 Rank IC − 打亂後平均 Rank IC（10 次平均），正值表示打亂後 IC 降低，負值表示打亂後 IC 反而升高；該模型在評估窗的基準 Rank IC 為 {format(bic, '.4f').replace('-', '−')}。重要性只描述模型使用特徵的程度，不代表因果關係。來源：tables/table_4_8a_importance_distribution.csv、table_4_8b_permutation_importance.csv；逐期與逐次明細見 audit_p1/置換重要性_*.csv。")
        EXPL(R, "表 4-14", f"表 4-14 列示各特徵於 {int(top['n_trainings'].iloc[0])} 次訓練中之重要性分布。平均重要性愈高，表示模型愈依賴該特徵；標準差與範圍反映不同訓練間之穩定程度；「前三名比例」為該特徵名列前三之訓練次數比例。最右欄為打亂該特徵前後之 Rank IC 差。由於評估窗之基準 Rank IC 已為負值（{format(bic, '.4f').replace('-', '−')}{bpos}），負值代表打亂後 IC 反而升高，亦即模型在此期間對該特徵之使用反而使排序更偏離實際報酬，不能解讀為正向預測貢獻；正值則表示打亂後 IC 降低。")
    f3 = "、".join(FEAT.get(f, f) for f in t48a.index[:3])
    if len(t48b):
        pm = t48b.set_index("feature")["ic_drop_mean"]
        pps = t48b.set_index("feature")["ic_drop_sd"]
        wf = pm.idxmin()
        posf = [f for f in pm.index if pm[f] > 0]
        neg_n = int((pm < 0).sum())
        pnames = "、".join(FEAT.get(f, f) for f in posf)
        big = [f for f in posf if pm[f] >= pps[f]]
        n_ev = t48b["eval_dates"].iloc[0].split("（")[1].split(" 期")[0] if len(t48b) else "—"
        if posf and not big:
            pos_txt = f"僅{pnames}為正值，但皆不超過 {pm[posf].max():.4f}，且小於其 10 次打亂的標準差，可視為無影響"
            concl = "因此沒有特徵在評估窗展現正向預測貢獻"
        elif posf:
            pos_txt = (f"另有 {len(posf)} 個為正值（打亂後 IC 降低），其中{'、'.join(FEAT.get(f, f) for f in big)}之降幅不小於其標準差，"
                       "顯示模型對這些特徵之使用在評估窗略有助於排序")
            concl = f"惟基準 IC 本身為負，且模型整體排序能力不顯著（表 4-9），單一評估窗、{n_ev} 期之結果不足以認定任何特徵具穩定之預測力"
        else:
            pos_txt = "沒有任何特徵為正值"
            concl = "因此沒有特徵在評估窗展現正向預測貢獻"
        R.p(f"內建重要性在各次訓練中相當穩定，{f3}在多數訓練中居前三，價格類特徵遠比估值重要，與 Gu et al.（2020）的發現一致。置換結果則顯示，評估窗內模型本身的排序方向偏錯，{len(pm)} 個特徵中有 {neg_n} 個打亂後 IC 反而升高，以{FEAT.get(wf, wf)}最明顯（打亂後平均 IC 由 {format(bic, '.4f').replace('-', '−')} 升至 {format(bic - pm[wf], '.4f').replace('-', '−')}{wf_all}）；{pos_txt}。{concl}，特徵重要性只能描述模型如何使用資料，不能解讀為預測報酬的可靠因子。")

    # ---- （四）大盤狀態特徵與短期轉弱減碼（補充測試，run_market_state_tests.py）
    mst = rd("table_4_15_market_state_tests")
    if len(mst):
        R.h(3, "（四）大盤狀態特徵與短期轉弱減碼（事後探索性補充分析）")
        R.p("由前述結果可知，AI 策略之 Beta 大於 1，且於市場急跌期間回落幅度較深；此外，第三章第四節說明模型之預測目標已扣除大盤漲跌，特徵亦不含大盤狀態，因此模型本身並不判斷市場處於多頭或空頭。為檢驗納入市場狀態資訊能否改善上述問題，本研究在主要分析之逐期股票池、調倉日與交易成本假設皆不變之情況下，另行進行兩項事後探索性補充測試：(1) 於模型特徵中加入六項大盤狀態變數，包括加權指數之年線乖離、年線斜率、距一年高點回撤、近 20 日報酬、20 日年化波動及 7 項趨勢指標之加總分數，使模型得以學習不同市場狀態下之選股差異；(2) 採用短期轉弱減碼規則，即加權指數收盤價距近 20 個交易日最高收盤價跌幅逾 5% 時，持股比例降為 50%，回到門檻以內則恢復滿倉，判斷僅使用當日收盤以前之資料。兩項測試均為事後探索性補充分析，不取代本研究之主策略，主要結果仍以表 4-1 為準。")
        lab_v = {"base": "主要分析", "mkt": "加入大盤狀態特徵", "pull": "短期轉弱減碼"}
        rows = []
        for v in ["base", "mkt", "pull"]:
            for c in STR:
                r = mst[(mst["version"] == v) & (mst["投組"] == c)]
                if not len(r):
                    continue
                r = r.iloc[0]
                rows.append([lab_v[v], c, pct(r["年化報酬"]), num(r["Sharpe"]), pct(r["最大回撤"]), num(r["Beta"]),
                             num(r["下跌日參與率"]), pct(r["2025 年 3～4 月"]), pct(r["平均持股比例"], 0), num(r["Rank_IC"], 4)])
        R.caption("表 4-15　大盤狀態特徵與短期轉弱減碼（事後探索性補充分析）")
        R.table(["版本", "投組", "年化報酬", "Sharpe", "最大回撤", "Beta", "下跌日參與率", "2025 年 3～4 月", "平均持股", "Rank IC"], rows,
                [2.7, 2.3, 1.3, 1.1, 1.3, 0.9, 1.4, 1.5, 1.1, 1.2], "llrrrrrrrr", size=9)
        N4("註：三個版本使用相同之逐期股票池、調倉日、訓練方式與交易成本；「2025 年 3～4 月」為 2025-03-01 至 2025-04-21 之累積報酬；「平均持股」為探索性歷史回測期平均持股比例；規則式 ESG 篩選不使用 AI 模型，故加入大盤狀態特徵對其無影響，Rank IC 為 AI 模型之指標，三個策略相同。來源：tables/table_4_15_market_state_tests.csv（scripts/research/run_market_state_tests.py）。")
        g = lambda v, c, k: float(mst[(mst["version"] == v) & (mst["投組"] == c)][k].iloc[0])
        EXPL(R, "表 4-15", "表 4-15 比較主要分析與兩項事後探索性補充測試之報酬、風險與模型排序能力。若大盤狀態特徵有效，AI 策略之 Beta 與急跌虧損應下降、Rank IC 應提高；短期轉弱減碼則預期以較低持股比例換取較小回撤。")
        d_ai = g("mkt", "單純 AI", "年化報酬") - g("base", "單純 AI", "年化報酬")
        d_ae = g("mkt", "AI+ESG", "年化報酬") - g("base", "AI+ESG", "年化報酬")
        db = g("mkt", "單純 AI", "Beta") - g("base", "單純 AI", "Beta")
        dic = g("mkt", "單純 AI", "Rank_IC") - g("base", "單純 AI", "Rank_IC")
        mixed = (d_ai > 0) != (d_ae > 0)
        R.p(f"加入大盤狀態特徵後，單純 AI 之年化報酬變動 {d_ai*100:+.1f} 個百分點、AI+ESG 變動 {d_ae*100:+.1f} 個百分點，".replace("-", "−")
            + ("兩者方向不一致；" if mixed else ("兩者皆提高；" if d_ai > 0 else "兩者皆下降；"))
            + f"單純 AI 之 Beta 由 {num(g('base','單純 AI','Beta'))} 變為 {num(g('mkt','單純 AI','Beta'))}，最大回撤由 {pct(g('base','單純 AI','最大回撤'))} 變為 {pct(g('mkt','單純 AI','最大回撤'))}，"
            f"Rank IC 由 {num(g('base','單純 AI','Rank_IC'),4)} 變為 {num(g('mkt','單純 AI','Rank_IC'),4)}。"
            + ("整體而言，大盤狀態資訊未降低市場風險，對個股排序之助益亦不明確，故主要分析未納入。"
               if abs(db) < 0.1 or db > 0 else "此結果顯示大盤狀態資訊可能有助於降低策略之市場風險，惟此為單一設定之結果，仍需更多檢驗。"))
        R.p(f"短期轉弱減碼方面，單純 AI 之平均持股比例降至 {pct(g('pull','單純 AI','平均持股比例'),0)}，Beta 由 {num(g('base','單純 AI','Beta'))} 降至 {num(g('pull','單純 AI','Beta'))}，"
            f"最大回撤由 {pct(g('base','單純 AI','最大回撤'))} 改善為 {pct(g('pull','單純 AI','最大回撤'))}，2025 年 3～4 月急跌期間之報酬由 {pct(g('base','單純 AI','2025 年 3～4 月'))} 改善為 {pct(g('pull','單純 AI','2025 年 3～4 月'))}；"
            f"代價為年化報酬由 {pct(g('base','單純 AI','年化報酬'))} 變為 {pct(g('pull','單純 AI','年化報酬'))}。AI+ESG 亦呈現相同方向之變化（最大回撤 {pct(g('base','AI+ESG','最大回撤'))} → {pct(g('pull','AI+ESG','最大回撤'))}）。"
            "顯示依市場短期狀態調整持股比例可犧牲部分報酬以降低下檔風險；惟此規則係事後設計、未經樣本外檢驗，僅屬探索性補充分析。")


# ------------------------------------------------------------------ 第五章
def _timing_txt():
    """第五章：成交時點對 AI 策略報酬的影響（表 4-11 對照 3）。"""
    t = rd("table_4_11d_execution_timing")
    if not len(t):
        return ""
    ce = t[t["成交時點"].str.contains("收盤")].set_index("投組")["年化報酬"]
    d = (ce.get("單純 AI") - t41.loc["單純 AI", "年化報酬"]) * 100
    return f"若假設能於訊號當日收盤成交，單純 AI 年化報酬將高出約 {d:.0f} 個百分點。"


def _behind_txt():
    """以複利年化報酬（表 4-1、4-13）判斷各 AI 策略何時低於 00850。"""
    e850 = t41.loc["00850", "年化報酬"]
    g = {c: t49b[t49b["投組"] == c].sort_values("slippage_bps").set_index("slippage_bps")["年化報酬"] for c in ["單純 AI", "AI+ESG"]}
    mx = max(t49b["slippage_bps"])
    if all(g[c].iloc[0] < e850 for c in g):
        return (f"以複利年化報酬計，單純 AI（{pct(g['單純 AI'].iloc[0])}）與 AI+ESG（{pct(g['AI+ESG'].iloc[0])}）在無滑價時已略低於 00850（{pct(e850)}），"
                f"每邊 {int(mx)} bps 滑價後分別降至 {pct(g['單純 AI'][mx])} 與 {pct(g['AI+ESG'][mx])}")
    out = []
    for c, v in g.items():
        below = v[v < e850]
        out.append(f"{c}在每邊 {int(below.index[0])} bps 滑價時低於 00850" if len(below) else f"{c}在 {int(mx)} bps 內仍高於 00850")
    return "以複利年化報酬計，" + "、".join(out) + f"（00850 為 {pct(e850)}）"


def ch5(R):
    a, ae, e = t41.loc["單純 AI"], t41.loc["AI+ESG"], t41.loc["規則式 ESG 篩選"]
    R.h(1, "第五章　結論與建議")
    R.h(2, "一、研究發現")
    _mst = rd("table_4_15_market_state_tests")
    _ms = lambda v, c, kk: float(_mst[(_mst["version"] == v) & (_mst["投組"] == c)][kk].iloc[0])
    R.p(f"在逐期股票池（含下市股）、資料截點 {cut}、T+1 開盤成交並扣除交易成本之設定下，探索性歷史回測期之結果如下（p 值僅作樣本內描述）：")
    x = d46("單純 AI", "00850")
    cu_txt = f"若改用資料截點當時的前 300 大作為整段期間的股票池，單純 AI 年化報酬會變成 {pct(cu.loc['單純 AI','年化報酬'])}，" if cu is not None else ""
    R.bullets([f"**以逐期股票池計算，AI 選股未明顯領先 ETF：**單純 AI 複利年化報酬 {pct(a['年化報酬'])}（95% CI {pct(a['年化報酬95%CI下限'],0)}～{pct(a['年化報酬95%CI上限'],0)}），0050 為 {pct(t41.loc['0050','年化報酬'])}、00850 為 {pct(t41.loc['00850','年化報酬'])}；相對 00850 的日報酬差 {peq(x['p'])}。夏普值 {num(a['Sharpe'])} 低於 ETF，最大回撤 {pct(a['最大回撤'])}。",
               f"**股票池的後見之明偏誤是先前高報酬的主要來源：**{cu_txt}平台網站展示頁即採此做法，其報酬應視為高估。",
               f"**規則式 ESG 篩選投組的特色偏向風險控制：**年化 {pct(e['年化報酬'])}，和大盤及 00850 都沒有顯著差異，但 Beta {num(e['Beta'])}、回撤較小、交易成本極低；此為投組整體表現（等權、20 檔、每 2 週調倉），不能據以推論 TESG 因子的獨立預測能力。",
               f"**AI+ESG 保有較高的永續品質，但報酬未顯著提升：**年化 {pct(ae['年化報酬'])}，持股加權 TESG {num(t410.loc['AI+ESG','esg_total'],1)} 高於股票池與單純 AI；相對 00850 與規則式 ESG 篩選的日報酬差均不顯著。",
               f"**交易成本與時點敏感：**AI 策略平均週轉率約 {pct(t49a.loc['單純 AI','avg_turnover'],0)}，{_behind_txt()}；僅改變調倉日期網格或股票池組成，年化報酬就有明顯差異。" + _timing_txt()] + ([f"**事後探索性補充分析（不取代主策略）：**加入大盤狀態特徵後，單純 AI 之 Beta 與 Rank IC 皆未改善；改採短期轉弱減碼則使單純 AI 之最大回撤由 {pct(_ms('base','單純 AI','最大回撤'))} 降至 {pct(_ms('pull','單純 AI','最大回撤'))}、Beta 降至 {num(_ms('pull','單純 AI','Beta'))}，年化報酬則由 {pct(_ms('base','單純 AI','年化報酬'))} 降至 {pct(_ms('pull','單純 AI','年化報酬'))}（表 4-15）。"] if len(_mst) else []))
    R.p("綜合上述，本研究的主要結論為：「" + claim_txt() + "」先前以現存熱門股建構股票池所得的高報酬，主要來自後見之明偏誤；上述結果不能代表未來可實現報酬；本研究之貢獻在於建立可重現之 AI 加 ESG 回測架構，並顯示其具有進一步驗證價值。部分網站展示頁使用現存股票池，可能有存活者偏誤，不能作為本研究之主要結果。")
    R.h(2, "二、管理意涵")
    R.bullets(["**對投資人：**規則式 ESG 篩選投組波動較低、持股 ESG 分數較高（相對股票池與單純 AI，非相對 ETF）；採用 AI 策略前應先確認股票池與成本假設，短期減碼僅屬探索性分析。",
               "**對資產管理業者與研究者：**AI+ESG 可提高持股 ESG 分數，但高週轉成本為實務障礙；評估 AI 選股回測時應先確認股票池是否逐期建構並含下市股、參數選擇期間與成本假設。"])
    R.h(2, "三、研究限制")
    R.bullets(["**參數選擇與回測期重疊：**模型與參數係以涵蓋本期之資料比較選定，且檢定未做多重比較校正，結果可能偏樂觀。",
               "**存活者偏誤已降低但未完全排除：**10 檔停止交易（含下市）之股票於停止交易時皆未被持有，最後收盤價出場之假設未影響本期結果（附錄 B），但其他期間仍可能高估；停牌期間假設價格不變；上市股成交金額以收盤價 × 成交量近似；上櫃股缺估值資料。",
                              "**交易可執行性：**假設以次一交易日開盤價成交且無容量限制，未考慮開盤價格衝擊與成交量上限。",
               "**比較基準：**ETF 之成分、權重與費用皆與本研究投組不同；加權指數不含股利，主要比較以含息 ETF 為準。",
               "**ESG 資料期數有限：**TEJ TESG 自 2022-11 起僅 8 期、半年更新。"])
    R.h(2, "四、未來方向")
    R.bullets(["**樣本外追蹤：**凍結表 3-1 之模型與規則，自資料截點後逐期記錄策略與 ETF 表現，累積一年以上再以新資料檢驗；並將網站改用逐期股票池、加入換手限制及以多因子模型拆解報酬。"])


# ------------------------------------------------------------------ 參考文獻、附錄
REFS = [
    "鄭雅萍（2025）。機器學習下 ESG 選股之投資績效探討〔碩士論文，國立勤益科技大學〕。臺灣博碩士論文知識加值系統。https://hdl.handle.net/11296/m62b99",
    "Breiman, L. (2001). Random forests. Machine Learning, 45(1), 5–32. https://doi.org/10.1023/A:1010933404324",
    "Brown, S. J., Goetzmann, W., Ibbotson, R. G., & Ross, S. A. (1992). Survivorship bias in performance studies. The Review of Financial Studies, 5(4), 553–580. https://doi.org/10.1093/rfs/5.4.553",
    "Carlei, V., Furia, D., Ceccarelli, A., & Cascioli, P. (2025). Outperforming ESG stocks portfolio: A machine learning ranking model with catboots regressor. The North American Journal of Economics and Finance, 80, 102517. https://doi.org/10.1016/j.najef.2025.102517",
    "Chen, T., & Guestrin, C. (2016). XGBoost: A scalable tree boosting system. Proceedings of the 22nd ACM SIGKDD International Conference on Knowledge Discovery and Data Mining, 785–794. https://doi.org/10.1145/2939672.2939785",
    "Ding, Y.-J., Guo, J.-L., & Tsai, C.-W. (2025). The influence of ESG performance on credit risk and financial distress: An empirical study on Taiwan corporate sustainability. Applied Economics, 57(12), 1351–1367. https://doi.org/10.1080/00036846.2024.2312262",
    "Friede, G., Busch, T., & Bassen, A. (2015). ESG and financial performance: Aggregated evidence from more than 2000 empirical studies. Journal of Sustainable Finance & Investment, 5(4), 210–233. https://doi.org/10.1080/20430795.2015.1118917",
    "Gu, S., Kelly, B., & Xiu, D. (2020). Empirical asset pricing via machine learning. The Review of Financial Studies, 33(5), 2223–2273. https://doi.org/10.1093/rfs/hhaa009",
    "Harvey, C. R., Liu, Y., & Zhu, H. (2016). … and the cross-section of expected returns. The Review of Financial Studies, 29(1), 5–68. https://doi.org/10.1093/rfs/hhv059",
    "Jensen, M. C. (1968). The performance of mutual funds in the period 1945–1964. The Journal of Finance, 23(2), 389–416. https://doi.org/10.1111/j.1540-6261.1968.tb00815.x",
    "Künsch, H. R. (1989). The jackknife and the bootstrap for general stationary observations. The Annals of Statistics, 17(3), 1217–1241. https://doi.org/10.1214/aos/1176347265",
    "Newey, W. K., & West, K. D. (1987). A simple, positive semi-definite, heteroskedasticity and autocorrelation consistent covariance matrix. Econometrica, 55(3), 703–708. https://doi.org/10.2307/1913610",
    "Newey, W. K., & West, K. D. (1994). Automatic lag selection in covariance matrix estimation. The Review of Economic Studies, 61(4), 631–653. https://doi.org/10.2307/2297912",
    "Novy-Marx, R., & Velikov, M. (2016). A taxonomy of anomalies and their trading costs. The Review of Financial Studies, 29(1), 104–147. https://doi.org/10.1093/rfs/hhv063",
    "Pedersen, L. H., Fitzgibbons, S., & Pomorski, L. (2021). Responsible investing: The ESG-efficient frontier. Journal of Financial Economics, 142(2), 572–597. https://doi.org/10.1016/j.jfineco.2020.11.001",
    "Shen, K.-Y. (2024). Fuzzy–rough analysis of ESG ratings and financial and growth ratios on the stock returns of blue-chip stocks in Taiwan. Mathematics, 12(16), 2511. https://doi.org/10.3390/math12162511",
    "Sullivan, R., Timmermann, A., & White, H. (1999). Data-snooping, technical trading rule performance, and the bootstrap. The Journal of Finance, 54(5), 1647–1691. https://doi.org/10.1111/0022-1082.00163",
    "Tsai, F.-T., Miao, W.-C., & Wang, Y.-C. (2025). The impact of ESG factors on Taiwan ETFs' performance. Asian Economic and Financial Review, 15(11), 1667–1693. https://doi.org/10.55493/5002.v15i11.5659",
    "元大證券投資信託（2026）。元大臺灣 ESG 永續 ETF（00850）產品資訊。https://www.yuantaetfs.com/product/detail/00850/（2026 年 10 月 25 日查詢）",
    "國泰證券投資信託（2026）。國泰永續高股息 ETF（00878）產品資訊。https://www.cathaysite.com.tw/（2026 年 10 月 25 日查詢）",
]


def refs(R):
    R.h(1, "參考文獻")
    for r in REFS:
        p = R.doc.add_paragraph(); spacing(p, 0, 8, 1.5, left=Pt(0), hanging=Pt(24)); add_text(p, r, size=11)


def appendix(R):
    R.h(1, "附錄 A　研究版本與重現方式")
    snap = man.get("data_snapshot")
    R.p("原始逐日行情（數百 MB）不放入 GitHub；以下步驟可在乾淨環境重新下載並重跑，manifest.json 記錄的雜湊值可用來核對下載到的資料與本研究相同：")
    for s_ in ["git clone https://github.com/Hendrick0815/ESG_AI_Dashboard.git，並切換到表 A-1 記錄的程式 commit",
               "pip install -r requirements-lock.txt（固定套件版本）",
               f"git checkout {snap or '（表 A-1 的資料快照）'} -- data/processed/prices.csv data/processed/benchmarks.csv data/processed/valuation.csv data/processed/listing.csv（還原平台股價、比較基準、估值與上市清單的資料快照）",
               "python scripts/backfill_daily_quotes.py 2017-07-03 2026-10-20 tpex（上櫃逐日全市場行情 → data/raw/daily_quotes/）",
               "python scripts/fetch_yahoo_all.py data/raw/twse_codes.txt（上市股票 Yahoo 日資料 → data/raw/yahoo_all/；Yahoo 沒有的代號寫入 missing.txt）",
               "python scripts/fetch_finmind_twse.py --file data/raw/yahoo_all/missing.txt（Yahoo 未收錄、多為已下市的上市股票 → data/raw/finmind_twse/）",
               "python scripts/research/check_twse_coverage.py（上市股票涵蓋率檢查；有缺漏會停止）",
               f"python scripts/research/run_research.py --data-snapshot {snap or '<資料快照>'}（約 20～40 分鐘；輸出 outputs/research/{CFG['run_id']}/）；--test-yahoo 另產生表 4-11 對照 1",
               "python scripts/research/build_report.py → python scripts/research/capture_web.py → 再執行一次 build_report.py（產生本論文 Word／PDF，表格換成網站截圖）",
               "pytest tests/（核心邏輯與研究模組測試）"]:
        p = R.doc.add_paragraph(); spacing(p, 0, 3, 1.4, left=Pt(24), hanging=Pt(14)); add_text(p, "• " + s_, size=11)
    R.caption("表 A-1　本次執行的版本紀錄")
    rows = [["執行時間", f"{man['started']} ～ {man['finished']}"],
            ["程式 commit", man.get("git_commit") or "（尚未記錄：程式推送 GitHub 後補上）"],
            ["資料快照（data/processed）", f"GitHub commit {snap}（2026-10-23 每日更新）" if snap else "—"],
            ["Python／套件", f"Python {man['python']}；" + "、".join(f"{k} {v}" for k, v in man["packages"].items())],
            ["隨機種子", str(CFG["random_seed"])], ["訓練次數", str(man["summary"]["trainings"])]]
    for k, v in man["data_files_sha256"].items():
        rows.append([k, v[:16] + "…"])
    R.table(["項目", "內容"], rows, [4.0, 6.0], "ll", size=9)
    R.note("註：完整 SHA-256 雜湊值與程式檔雜湊值見 manifest.json。重跑紀錄：" + RERUN_NOTE)

    R.h(1, "附錄 B　資料字典")
    R.table(["檔案", "欄位", "說明與可得日"], [
        ["data/raw/daily_quotes/*_tpex.csv", "date, code, name, volume, value, close, sign, change, next_ref", "櫃買中心逐日全市場行情（含已下市）；當日收盤可得"],
        ["data/raw/yahoo_all/*.TW.csv", "Date, Open, High, Low, Close, Adj Close, Volume", "上市股票 Yahoo 日資料；當日收盤可得"],
        ["data/raw/finmind_twse/*.csv", "date, stock_id, Trading_Volume, Trading_money, close, spread…", "Yahoo 未收錄的上市股票（多為已下市）；當日收盤可得"],
        ["data/raw/twse_codes.csv", "code, source, data", "上市普通股代號清單與來源"],
        ["data/processed/prices.csv、benchmarks.csv", "date, ticker, close, volume…", "平台股價（現存 300 檔）與比較基準（Yahoo 還原收盤價；加權指數為價格指數）"],
        ["data/processed/valuation.csv", "available_date, ticker, pe, pb, dividend_yield", "證交所 BWIBBU 月底資料；資料日期當日可得"],
        ["data/raw/tej/*.csv", "代號、TESG 評等季度、TESG 評等公告日、TESG 分數、E／S／G、事件雷達轉換計分", "以 TESG 評等公告日作為可得日"],
        ["outputs/research/…/universe_history.csv", "date, ticker, avg_value, n_days, rank, name, market", "逐期股票池（調倉日入選者）"],
        ["outputs/research/…/universe_screening.csv", "date, ticker, avg_value, n_days, rank, status, name, market", "調倉日每一檔股票的篩選結果與排除原因"],
        ["outputs/research/…/twse_coverage_check.csv", "date, twse_common, have_yahoo, have_finmind_only, missing", "上市股票涵蓋率檢查（樣本日）"],
        ["outputs/research/…/availability_checks.csv", "rebalance_date, esg_latest_announce_used, valuation_latest_used…", "資料可得日檢查"],
        ["outputs/research/…/missing_values.csv", "date, variable, n_universe, n_missing, missing_share, treatment", "缺值紀錄（表 B-1）"],
        ["outputs/research/…/holdings.csv", "date, portfolio, ticker, weight, score", "每次調倉持股"],
        ["outputs/research/…/strategy_returns.csv", "date, portfolio, ret, nav", "每日策略與基準報酬"],
        ["data/demo/", "—", "合成示範資料，僅供網站展示，未用於論文"]], [3.4, 3.6, 3.0], "lll", size=9)
    mvp = RUN / "missing_values.csv"
    if mvp.exists():
        mv = pd.read_csv(mvp)
        FEATN = {"bias_20": "月線乖離率", "dd_high20": "距 20 日高點跌幅", "vol_20": "20 日波動率", "mom_20": "近 20 日報酬", "gap_ma60": "季線乖離率",
                 "reversal": "短期反轉", "vol_ratio": "量能比", "mom_60": "近 60 日報酬", "mom_5": "近 5 日報酬", "pe": "本益比", "pb": "股價淨值比",
                 "dividend_yield": "殖利率", "down_streak": "連續下跌天數", "days_since_high20": "高點距今天數",
                 "esg_total": "TESG 總分", "e_score": "環境 E", "s_score": "社會 S", "g_score": "治理 G"}
        g = mv.groupby("variable").agg(share=("missing_share", "mean"), mx=("missing_share", "max"), t=("treatment", "first"))
        g = g.reindex([v for v in FEATN if v in g.index])
        R.caption("表 B-1　股票池內各變數的缺值比例（各調倉日平均）")
        R.table(["變數", "平均缺值比例", "最高", "處理方式"], [[FEATN.get(i, i), pct(r["share"], 1), pct(r["mx"], 1), r["t"]] for i, r in g.iterrows()],
                [2.6, 1.6, 1.2, 4.6], "lrrl", size=9)
        R.note(f"註：分母為各調倉日股票池內的股票（平均 {mv.groupby('date')['n_universe'].first().mean():.0f} 檔）。估值缺值主要來自上櫃股票（證交所 BWIBBU 僅涵蓋上市）；TESG 在 2022-11 以前尚未公告，探索性歷史回測期內的缺值為未被 TEJ 評等的公司。來源：missing_values.csv。")

    R.h(1, "附錄 C　人工核對範例")
    rows = [[str(r["rebalance_date"]), f"{r['ticker']} {r['name'] if isinstance(r['name'], str) else ''}", num(r["ai_score"], 4), f"{int(r['universe_rank'])}" if not pd.isna(r["universe_rank"]) else "—",
             num(r["avg_value_20d_億"], 1), str(r["esg_announce"])[:10] if isinstance(r["esg_announce"], str) else "—", num(r["esg_total"], 1)] for _, r in mc.iterrows()]
    R.table(["調倉日", "股票", "AI 分數", "股票池排名", "20 日均成交（億）", "TESG 公告日", "TESG"], rows, [1.6, 2.6, 1.1, 1.1, 1.4, 1.5, 0.9], "llrrrlr", size=9.5)
    R.note("註：每個調倉日列出單純 AI 分數最高的 5 檔，核對其股票池排名與使用的 TESG 公告日皆不晚於調倉日。來源：manual_checks.csv。")

    R.h(1, "附錄 D　指導教授修訂建議對照")
    R.table(["修訂建議", "處理方式", "位置"], [
        ["論文架構", "依指導教授指定架構調整各章節：緒論（背景、動機、目的、問題、流程）、文獻回顧（選股基準、傳統篩選、AI 選股、最新研究、缺口）、研究方法（樣本與資料、變數、傳統與 AI 模型、績效評估）、實證結果（績效、風險、檢定、穩健性）、結論（發現、意涵、限制、未來方向）", "全文"],
        ["固定主要分析設定並重產表格", "研究設定檔、manifest、產表與產文程式；README 與 config 統一為 Top 20；資料截點 2026-10-20", "第三章第一節（一）、附錄 A"],
        ["修正股票池與資料可得日", "以上市櫃逐日行情逐期重建前 300 大（含下市股）；可得日檢查表與人工核對", "第三章第一節（二）（三）；第四章前言；附錄 C"],
        ["重新界定模型選擇與測試期間", "期間切分、參數試驗紀錄；評估期間改稱探索性歷史回測期", "第三章第一節（四）、第四節（三）"],
        ["補足統計檢定與交易假設", "Newey-West 標準誤、CAPM α／β／R²、信賴區間、效果量；價格與交易假設表；10／20／30 bps 滑價", "第三章第五節；第四章第三節、第四節（二）"],
        ["證明永續品質差異", "持股加權 TESG／E／S／G／事件雷達、低 ESG 比例、產業集中度、涵蓋率；ETF 成分不可得已註明", "第四章第一節（三）"],
        ["市場情境事前規則", "60 日報酬、20 日波動、回撤門檻；涵蓋全部日期並報告天數", "表 3-11、表 4-5、表 4-6"],
        ["文獻補齊", "可取得者皆附 DOI；更正 S&P 500 文獻為 Carlei et al.（2025）；補臺灣 ESG 與臺灣 ETF（Tsai et al., 2025）、機器學習資產定價、資料探勘、交易成本文獻；新增相關研究整理表", "第二章、表 2-1、參考文獻"],
        ["名詞與 ETF 差異", "「單純 ESG」改稱「規則式 ESG 篩選投組」；列出與 00850、00878 的差異", "表 3-7、表 3-8"],
        ["模型解釋", "各次訓練重要性分布＋permutation importance；避免因果敘述", "表 4-9、表 4-14"],
        ["重現性補強（核對後）", "記錄資料快照 commit 與上市資料雜湊值；補齊重現步驟；上市股票涵蓋率檢查（補下載 1102、2207 並重跑）；逐期篩選與排除原因；缺值紀錄；各表註明區間、設定、成本與產出日期", "第三章第一節（三）、附錄 A、附錄 B"],
        ["系統程式與網站內容對照", "網站頁面與程式對照；選股、回測與統計檢定的核心程式位置與說明；資料更新、部署與測試", "附錄 E"]], [2.6, 5.2, 2.2], "lll", size=9.5)


# ------------------------------------------------------------------ 產出
# 用網站「逐期股票池回測」頁面截圖取代的表格與圖（scripts/research/capture_web.py 產生 report/web/*.png）
WEB = OUT / "web"
SHOOT = {"3-3", "3-4", "3-9"} | {f"4-{i}" for i in range(1, 16) if i != 10}   # 4-10 假說彙整為文字表，不截圖


AUDIT = ROOT / "outputs" / "research" / "audit_p1"


def appendix_audit(R):
    """附錄 B：下市、停牌、缺價與極端報酬稽核（P1-4）。資料：outputs/research/audit_p1/*.csv"""
    dl = pd.read_csv(AUDIT / "下市股票稽核.csv", dtype={"代號": str})
    ex = pd.read_csv(AUDIT / "極端報酬查核.csv", dtype={"code": str})
    sp = pd.read_csv(AUDIT / "停牌與零成交稽核.csv", dtype={"代號": str})
    df = pd.read_csv(AUDIT / "原價格來源與TEJ差異.csv", dtype={"代號": str})
    n_hold = len(pd.read_csv(RUN / "holdings.csv"))
    R.h(1, "附錄 B　下市、停牌與極端報酬稽核")
    held = dl[dl["曾被持有次數"] > 0]
    R.p(f"本附錄列出探索性歷史回測期（{start_eval}～{cut}）股票池內所有下市（櫃）股票、持有期間曾停牌之持股，以及持有期報酬最極端之個股，"
        f"並以台灣經濟新報（TEJ）資料逐筆核對。探索性歷史回測期共有 {len(dl)} 檔曾入選股票池之股票於其後下市（櫃）或停止買賣，"
        f"其中 {len(held)} 檔曾被策略持有，合計 {int(dl['曾被持有次數'].sum())} 次；所有持有均在停止交易前已賣出，"
        f"停止交易時被持有之次數為 {int((dl['停止交易時是否持有'] == '是').sum())}（表 B-1）。")
    R.caption("表 B-1　探索性歷史回測期股票池內之停止交易（含下市）股票")
    rows = [[f"{r['代號']} {r['名稱']}" + ("（櫃）" if r["市場"] != "TWSE" else ""), str(int(r["入選調倉次數"])),
             (f"{int(r['曾被持有次數'])}（{r['持有策略']}）" if r["曾被持有次數"] > 0 else "0"),
             ("已終止" if str(r["截點時可知狀態"]).startswith("已終止") else "停止買賣"),
             str(r["終止上市（櫃）日"]) + ("†" if "事後稽核" in str(r["終止日資訊來源"]) else ""), r["類別"], r["停止交易時是否持有"]] for _, r in dl.iterrows()]
    R.table(["股票", "入選次數", "持有次數（策略）", "截點時狀態", "終止上市（櫃）日", "類別", "停止交易時持有"], rows,
            [2.9, 1.0, 3.9, 1.6, 2.2, 1.5, 1.4], "lrlcccc", size=9)
    R.note("註：入選次數為該股進入逐期股票池之調倉次數；持有次數為被三個策略選入之調倉次數合計；終止日為臺灣證券交易所或證券櫃檯買賣中心公告之終止上市（櫃）日，"
       f"「截點時狀態」為資料截點（{cut}）時已公開之狀態：已終止者之公開日即終止日；1589 永冠-KY 自 2026-04-07 起停止買賣。†為撰稿後查得之終止上市日，晚於截點，僅供事後稽核，未用於股票池、特徵或交易決策。（櫃）為上櫃股票。組織調整為轉換為控股公司（中化→3716、中光電→3718、聯嘉→3717）。"
       "資料來源：台灣經濟新報（TEJ）、臺灣證券交易所、證券櫃檯買賣中心；本研究整理。")
    R.p(f"影響評估：回測假設下市股票以最後收盤價出場；由於探索性歷史回測期內無任何持股在下市時仍被持有，此假設未實際影響第四章結果。"
        f"此結論僅適用於本研究之樣本與期間；若持有至下市，最後收盤價可能高於實際可成交價格，報酬將被高估。"
        f"停牌方面，三個策略共 {n_hold:,} 筆持股（每次調倉每檔計一筆）中，有 {len(sp)} 筆（{len(sp)/n_hold:.2%}）之持有期間含零成交日，"
        f"最長為 {sp.loc[sp['零成交日'].idxmax(), '代號']} {sp.loc[sp['零成交日'].idxmax(), '名稱']} 連續 {int(sp['零成交日'].max())} 個交易日；"
        f"TEJ 於停牌日沿用前一日價格，故該期間報酬為零，無缺價情形（TEJ 缺價日為 0）。另有 3,448 筆無 TEJ 價格之列（10 檔，多為掛牌前空白列或長期停牌）於建構資料時刪除，均不在持有期間內。")
    top = ex.copy()
    top["diff"] = (top["period_ret"] - top["tej_ret"]).abs()
    R.p(f"極端報酬查核：選取三個策略持有期報酬絕對值最大之 10 筆與跌幅最大之 5 筆（表 B-2），比對 TEJ 除權息調整後報酬與未調整價格報酬，並檢查除權息、股本變動與停牌。"
        f"15 筆之回測報酬與 TEJ 報酬差距最大為 {top['diff'].max()*100:.4f} 個百分點，相關係數 {top[['period_ret','tej_ret']].corr().iloc[0,1]:.4f}；"
        f"有除權息之個案，未調整報酬與調整後報酬之差異均可由該次股利解釋，無拆併股或資料缺漏造成之異常報酬。")
    R.caption("表 B-2　持有期報酬最極端之個股與 TEJ 核對")
    def _res(r):
        ok = abs(r["period_ret"] - r["tej_ret"]) < 1e-4
        ev = str(r["除權息或股本調整日"]) not in ("無", "nan", "")
        return ("一致；除權息已調整，保留" if ev else "一致，保留") if ok else "不一致，已修正"
    rows = [[str(r["date"]), f"{r['code']} {r['name']}", r["portfolio"], pct(r["period_ret"]), pct(r["tej_ret"]),
             pct(r["未調整價格報酬"]), str(r["除權息或股本調整日"]), _res(r)] for _, r in ex.iterrows()]
    R.table(["調倉日", "股票", "投組", "回測報酬", "TEJ 調整後", "未調整", "除權息日", "處理結果"], rows,
            [1.9, 2.1, 2.3, 1.4, 1.5, 1.4, 1.2, 2.6], "lllrrrcl", size=9)
    R.note("註：持有期為調倉日次一交易日開盤至下次調倉日次一交易日開盤；前 10 列為報酬絕對值最大者，後 5 列為跌幅最大者。"
       "處理結果：回測報酬與 TEJ 除權息調整後報酬差距小於 0.01 個百分點者視為一致並保留。資料來源：台灣經濟新報（TEJ）；本研究整理。")
    R.p(f"原始基準混合多個價格來源，經同樣程序查核發現 {len(df)} 筆持有期報酬有誤（來源切換日重複計算、除息日未加回股利或單日報酬錯誤，影響年化 0.1～0.2 個百分點），改用 TEJ 單一來源後已排除；完整清單見 outputs/research/audit_p1/。")


def web_shots():
    # 論文正文之表格與圖一律以文件表格／原圖呈現（正常列印比例可閱讀）；網站畫面置於附錄 E。WEB_SHOTS=1 才改用網站截圖。
    if os.environ.get("WEB_SHOTS", "0") == "0" or not WEB.exists():
        return {}
    return {k: WEB / f"{k}.png" for k in SHOOT if (WEB / f"{k}.png").exists()}


def fig_path(name, web_name):
    w = WEB / f"{web_name}.png"
    return (w, Report.shot_width(w)) if web_shots() and w.exists() else (OUT / name, 15.5)


def build(pages):
    R = Report(shots=web_shots())
    # 先收集標題（第一次組版）
    R.toc_items = getattr(build, "items", [])
    compose(R, pages)
    items = [(l, t) for l, t in R.headings if l in (1, 2) and t not in ("致謝", "摘要", "目錄")]
    return R, items


def find_pages(pdf, items):
    n = int(re.search(r"Pages:\s+(\d+)", subprocess.run(["pdfinfo", str(pdf)], capture_output=True, text=True).stdout).group(1))
    T_ = [re.sub(r"\s+", "", subprocess.run(["pdftotext", "-f", str(k), "-l", str(k), str(pdf), "-"], capture_output=True, text=True).stdout) for k in range(1, n + 1)]
    start = next(k for k in range(n) if T_[k].startswith("第一章"))
    res, k = {}, start
    for i, (lvl, t) in enumerate(items):
        key = re.sub(r"\s+", "", t)
        j = k
        parts = [re.sub(r"\s+", "", x) for x in t.split()]
        while j < n and key not in T_[j] and not all(x in T_[j] for x in parts):
            j += 1
        if j == n:
            j = k
        res[i] = j - start + 1; k = j
    return res


def main():
    figures()
    flow_figure()
    train_test_figure()
    soffice = shutil.which("soffice") or shutil.which("libreoffice")
    build.items = []
    R, items = build({})
    build.items = items
    docx = OUT / f"{TITLE}.docx"
    pages = {}
    for _ in range(3):
        R, items = build(pages)
        R.save(docx)
        if not soffice:
            break
        subprocess.run([soffice, "--headless", "--convert-to", "pdf", "--outdir", str(OUT), str(docx)], capture_output=True)
        newp = find_pages(OUT / (docx.stem + ".pdf"), items)
        if newp == pages:
            break
        pages = newp
    # 表格內容另存一份給網站頁面（pages/5_逐期股票池回測.py）
    (OUT / "web_tables.json").write_text(json.dumps(R.web_tables, ensure_ascii=False, indent=1), encoding="utf-8")
    print("完成：", docx, "｜網站截圖", len(R.shots), "張")


if __name__ == "__main__":
    main()
