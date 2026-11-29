"""整理「下次繳交項目」：把六項繳交物放進同一個資料夾，並產生最終研究設定包（zip）與網站截圖彙整 PDF。

輸出：outputs/research/<run_id>/繳交資料/
  1_論文.pdf、1_論文（變更處紅字標示）.pdf
  2_資料與交易時點稽核表.pdf
  3_下市與異常報酬查核附件.pdf（論文附錄 B 頁面）＋ 原始查核表 csv
  4_最終研究設定包.zip（設定檔、版本資訊、執行紀錄、輸出表格、程式執行說明與亂數種子）
  5_更新後網站截圖.pdf
  6_一頁式答辯摘要.pdf（答辯與重現資料第 1 頁）、6_答辯與重現資料（完整）.pdf
用法：python scripts/research/build_submission.py
"""
import json
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

from pypdf import PdfReader, PdfWriter

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from report_lib import Report  # noqa: E402

ROOT = HERE.parents[1]
CFG = json.loads((ROOT / "research_config.json").read_text(encoding="utf-8"))
RUN = ROOT / "outputs" / "research" / CFG["run_id"]
REP = RUN / "report"
AUD = ROOT / "outputs" / "research" / "audit_p1"
OUT = RUN / "繳交資料"
TAG = "thesis-v3-2026-10-20"
COMMIT = "267342bd6bcd2f323f5edb4c51d168fbe8c7402b"
DETAIL = {   # 8_R01–R07 稽核明細：(來源檔, 說明)
    "R01_選股條件稽核.csv": ("選股條件稽核.csv", "R01 三策略每次調倉之候選數、排除數、20 檔持股"),
    "R01_選股條件稽核_摘要.json": ("選股條件稽核_摘要.json", "R01 彙總（排除總數、持股與凍結版本一致）"),
    "R01_研究設定程式正文網站對照表.pdf": ("研究設定程式正文網站對照表.pdf", "R01 研究設定—程式—正文—網站對照"),
    "R02_置換重要性稽核表.pdf": ("置換重要性稽核表.pdf", "R02 欄位公式、置換前後逐期 Rank IC、10 次打亂"),
    "R02_置換重要性_逐期RankIC.csv": ("置換重要性_逐期RankIC.csv", "R02 14 特徵 × 10 次 × 12 期逐期 IC"),
    "R02_置換重要性_逐次打亂.csv": ("置換重要性_逐次打亂.csv", "R02 每次打亂之平均 IC"),
    "R02_置換重要性_彙總.csv": ("置換重要性_彙總.csv", "R02 各特徵 IC 差與標準差"),
    "R05_可執行超額報酬稽核表.pdf": ("可執行超額報酬稽核表.pdf", "R05 訊號口徑與可執行毛額、淨額超額報酬"),
    "R05_可執行超額報酬_逐期.csv": ("可執行超額報酬_逐期.csv", "R05 每期實際毛額、成本、淨額績效"),
    "R06_股票池停止交易計數.csv": ("股票池停止交易計數.csv", "R06 各調倉日入選股票之後停止交易檔數"),
    "R07_樣本流向與估值可得日稽核表.pdf": ("樣本流向與估值可得日稽核表.pdf", "R07 樣本流向與估值可使用日"),
    "R07_樣本流向表.csv": ("樣本流向表.csv", "R07 逐步篩選紀錄（1,360 → 1,357 → 1,356）"),
    "R07_估值可得日抽查.csv": ("估值可得日抽查.csv", "R07 每次調倉之估值資料日期與可使用日"),
}


def tej_readme(m):
    h = m["data_files_sha256"]
    tesg = [k for k in h if "tesg" in k]
    px = [k for k in h if "tej/prices" in k]
    other = [k for k in h if k not in tesg + px]
    L = ["# TEJ 原始資料說明", "",
         "TEJ（台灣經濟新報）資料受學校授權限制，不隨本設定包散布；以下列出欄位清單、筆數與 SHA-256，供以相同方式取得後核對。", "",
         "## 校內複查之取得方式",
         "1. 於校內網路（或學校圖書館電子資源登入）進入學校訂閱之 TEJ Pro 資料庫。",
         "2. TESG：「TEJ ESG 資料庫」之 TESG 永續指標，匯出全部上市櫃公司、評等季度 2022/12～2026/06（含評等公告日）。",
         "3. 股價：以「特殊轉檔」整批匯出「調整股價(日)-除權息調整」（adj）與「未調整股價(日)」（unadj），期間 2017-07-01～2026-10-20，"
         "市場含上市、上櫃、已下市、已下櫃，篩選「普通股」；匯出日期 2026-11-23。",
         "4. 匯出後只保留 4 碼、不以 0 開頭、排除 91xx 之代號，存成下表檔名，以 SHA-256 核對（`sha256sum <檔名>`）。", "",
         "## 檔案與雜湊值", "| 檔案 | 內容 | SHA-256 |", "|---|---|---|"]
    desc = {"tesg_2022-2026.csv": "TESG 2022/12～2026/06，15,354 筆、1,974 家",
            "tesg_2026Q2.csv": "TESG 2026/06 補充，1,937 筆",
            "tej_adj_tpex": "上櫃調整股價，1,912,566 筆、962 檔", "tej_adj_twse": "上市調整股價，2,321,608 筆、1,143 檔",
            "tej_unadj_tpex": "上櫃未調整股價，1,912,567 筆、962 檔", "tej_unadj_twse": "上市未調整股價，2,321,608 筆、1,143 檔"}
    for k in tesg + px:
        d = next((v for kk, v in desc.items() if kk in k), "")
        L.append(f"| {k} | {d} | `{h[k]}` |")
    L += ["", "## 欄位清單", "### TESG（tesg_*.csv，26 欄）",
          "代號、名稱、TESG評等季度、TESG評等公告日、採用永續報告書年度、採用永續報告書是否驗證、交易所產業名、SASB主產業、SASB子產業、"
          "TESG等級、TESG分數、TESG升降等、TESG全產業排名、TESG_SASB主產業排名、TESG_SASB子產業排名、TESG_交易所產業排名、事件雷達轉換計分、"
          "環境構面分數、社會構面分數、公司治理構面分數、環境／社會／公司治理構面之 SASB 主產業與子產業排名（6 欄）。", "",
          "研究實際使用：代號、名稱、TESG評等季度、TESG評等公告日（可使用日）、交易所產業名、SASB主產業、TESG等級、TESG分數、"
          "環境／社會／公司治理構面分數、事件雷達轉換計分（對應程式：src/loaders/tej.py TEJ_ALIASES）。", "",
          "### 股價（tej_*_daily_*.csv.gz，7 欄）",
          "| 欄位 | 說明 |", "|---|---|", "| code | 證券代碼（4 碼） |", "| name | 證券名稱（匯出當時） |", "| date | 交易日 |",
          "| open | 開盤價（元） |", "| close | 收盤價（元） |", "| volume_k | 成交量（千股） |", "| tej_market | 匯出時市場別（TPEx／TWSE） |", "",
          "## 其他輸入資料（公開來源，可由程式重新下載）", "| 檔案 | SHA-256 |", "|---|---|"]
    L += [f"| {k} | `{v}` |" for k, v in h.items() if k in other]
    return "\n".join(L) + "\n"


def pdf_pages(src, dst, start_text=None, first=None, last=None):
    rd = PdfReader(str(src))
    n = len(rd.pages)
    if start_text:
        first = next(i for i in range(n) if start_text in (rd.pages[i].extract_text() or ""))
        last = n - 1
    w = PdfWriter()
    for i in range(first, last + 1):
        w.add_page(rd.pages[i])
    with open(dst, "wb") as f:
        w.write(f)


def settings_pack():
    m = json.loads((RUN / "manifest.json").read_text(encoding="utf-8"))
    c = m["config"]
    readme = f"""# 最終研究設定包（{c['run_id']}）

版本標籤：{TAG}（GitHub：Hendrick0815/ESG_AI_Dashboard）｜資料截點：{c['data_cutoff']}｜原始基準版本：{c.get('baseline_run_id')}

## 內容
| 檔案 | 說明 |
|---|---|
| research_config.json | 研究設定檔（本版所有參數） |
| VERSION.md | 版本凍結紀錄：版本標籤、設定檔與執行紀錄雜湊值、各輸出表格雜湊值 |
| manifest.json | 執行紀錄：執行時間、Python 與套件版本、{len(m['data_files_sha256'])} 項輸入資料與 {len(m['code_sha256'])} 個程式檔之 SHA-256 |
| tables/*.csv | 論文第三、四章之輸出表格（論文數字皆由此讀取） |
| TEJ原始資料說明.md | TEJ 原始資料之欄位清單、筆數、SHA-256 與校內取得方式（TEJ 資料受授權限制，不隨包附上） |
| 執行說明.md | 本文件 |

## 程式版本
| 項目 | 內容 |
|---|---|
| git tag | {TAG} |
| commit | {COMMIT}（{TAG} 所指之提交；repo：https://github.com/Hendrick0815/ESG_AI_Dashboard） |
| 32 個程式檔 SHA-256 | 見 manifest.json 之 code_sha256 |

## 亂數種子
| 用途 | 種子 | 程式位置 |
|---|---|---|
| 隨機森林模型 | random_state = 42 | src/models.py（固定為 42，與研究設定檔 random_seed 相同） |
| 全域 numpy 亂數 | np.random.seed({c['random_seed']}) | scripts/research/run_research.py |
| permutation importance | default_rng({c['random_seed']}) | scripts/research/run_research.py |
| 年化報酬區塊 bootstrap（區塊 20 日、2,000 次） | seed = 42 | src/research/stats.py bootstrap_ci_ann() |

## 程式執行說明
1. 取得程式：`git clone https://github.com/Hendrick0815/ESG_AI_Dashboard`，`git checkout {TAG}`。
2. 環境：Python {m['python']}；`pip install -r requirements.txt`（套件版本：{"、".join(f"{k} {v}" for k, v in m["packages"].items())}）。
3. 資料：data/raw/ 下之逐日行情、TEJ TESG、TEJ 股價（data/raw/tej/prices/）；以 manifest.json 之 SHA-256 核對。
4. 產生結果（版本已凍結，重現時請先把 research_config.json 的 run_id 改為新名稱）：
   - `python scripts/research/run_research.py`（主要分析，約 15 分鐘）
   - `python scripts/research/run_research.py --test-yahoo`（股票池對照：資料截點當時前 300 大）
   - `python scripts/research/descriptive_stats.py`（表 3-5 敘述統計）
   - `python scripts/research/run_market_state_tests.py`（表 4-15 探索性補充分析）
5. 產生文件：`build_report.py`（論文）→ `capture_web.py` → `build_report.py`（放入網站截圖）→ `capture_pages.py` → `build_code_doc.py`；
   另有 `build_timing_audit.py`（時點稽核表）、`build_defense_pack.py`（答辯與重現資料）、`mark_changes.py`（變更處標示版）。
6. 核對：新產出之 tables/*.csv 與 VERSION.md 所列雜湊值一致即完成重現。
"""
    z = OUT / "4_最終研究設定包.zip"
    with zipfile.ZipFile(z, "w", zipfile.ZIP_DEFLATED) as f:
        f.writestr("最終研究設定包/執行說明.md", readme)
        f.writestr("最終研究設定包/TEJ原始資料說明.md", tej_readme(m))
        for name in ["research_config.json", "VERSION.md", "manifest.json"]:
            f.write(RUN / name, f"最終研究設定包/{name}")
        for t in sorted((RUN / "tables").glob("*.csv")):
            f.write(t, f"最終研究設定包/tables/{t.name}")
    return z


def web_shots_pdf():
    from PIL import Image
    pages = REP / "pages"
    tmp = OUT / "_crops"
    tmp.mkdir(exist_ok=True)

    def crop(name, frac):
        im = Image.open(pages / f"{name}.png")
        w, h = im.size
        p = tmp / f"{name}.png"
        im.crop((0, 0, w, min(h, int(w * frac)))).save(p)
        return p

    items = [
        ("圖 1　首頁：展示型回測警語", crop("home", 0.62),
         "首頁頂端以黃色警示框標示「展示型回測，非本研究主要結果」，說明股票池為「目前」前 300 大、含存活者偏誤，並附「前往本研究主要結果：逐期股票池回測」連結；績效期間標示為「回測期間」。"),
        ("圖 2　側邊欄：實驗功能標示", pages / "sidebar_exploratory.png",
         "側邊欄之「風險控制」與「短期轉弱減碼」均標示為「探索性補充分析」，預設關閉；說明文字註明為事後新增之設定、不取代研究主策略、未經樣本外檢驗。"),
        ("圖 3　策略回測頁：展示型回測警語", crop("backtest_perf", 0.62),
         "策略回測頁同樣於頂端顯示展示型回測警語與主要結果頁連結；期間選項為「全部回測期間」。"),
        ("圖 4　逐期股票池回測頁（本研究主要結果）", crop("thesis", 0.75),
         "動態（逐期）股票池結果頁：頂端列出本研究主張，說明固定設定、探索性歷史回測期、T+1 開盤成交與 TEJ 價格，並註明 p 值僅作樣本內描述；表格與論文第三、四章相同。"),
        ("圖 5　策略回測頁方法說明：探索性補充分析標示", crop("backtest_method", 1.6),
         "方法說明分頁中，「風險控制」與「短期轉弱減碼」小節標題註明「選用；探索性補充分析，不取代主策略」，回測規則載明 T+1 開盤成交。"),
    ]
    R = Report()
    R.h(1, "更新後網站截圖")
    R.p(f"網站：esgaidashboard.streamlit.app｜截圖日期：2026-11-29｜程式版本：{TAG}", indent=False, size=10)
    for i, (cap, img, desc) in enumerate(items):
        if i:
            R.page_break()
        R.caption(cap)
        R.image(img, width_cm=15.5)
        R.p(desc, indent=False, size=10.5)
    docx = tmp / "5_更新後網站截圖.docx"
    R.save(docx)
    soffice = shutil.which("soffice") or shutil.which("libreoffice")
    subprocess.run([soffice, "--headless", "--convert-to", "pdf", "--outdir", str(OUT), str(docx)], capture_output=True)
    shutil.rmtree(tmp)


def index_pdf():
    """0_繳交清單：老師「下次繳交項目與複查順序」各項對應之檔案。"""
    import report_lib
    R = Report()
    R.h(3, "繳交清單")
    R.p(f"研究版本 {CFG['run_id']}；程式版本 {TAG}（commit {COMMIT[:7]}）；資料截點 {CFG['data_cutoff']}。", indent=False, size=10.5, after=2)
    R.caption("表 1　繳交項目與對應檔案")
    R.table(["繳交項目", "檔案", "內容"], [
        ["修訂後論文 PDF（色字或修改對照表標記 R01–R08 新版頁碼）", "1_論文.pdf\n1_論文（變更處紅字標示）.pdf\n7_變更紀錄表.pdf",
         "正文 49 頁；紅字標示相對 2026-11-15 版本之變更；變更紀錄表逐項列程式版本、變更前後數值與新版頁碼"],
        ["正式研究版本資料包", "4_最終研究設定包.zip",
         "設定檔、manifest、VERSION（tag 與雜湊值）、commit、輸出表格、執行說明與亂數種子；TEJ 原始資料之欄位清單、雜湊值與校內取得方式"],
        ["資料與交易時點稽核表", "2_資料與交易時點稽核表.pdf\n2_資料與交易時點_逐期.csv",
         "時點規則與程式位置；104 次調倉逐期列資料日期、估值可使用日、TESG 公告日、訊號日、T+1 成交日、報酬起算日"],
        ["R01、R02、R05、R07 明細（另含 R06）", "8_R01-R07稽核明細／", "R01 選股條件與持股檢核、R02 置換 IC 明細、R05 每期實際淨績效、R06 停止交易計數、R07 樣本流向表"],
        ["網站對照畫面", "5_更新後網站截圖.pdf", "首頁、策略回測、逐期股票池回測，以及現存股票池展示結果之偏誤警語"],
        ["下市與異常報酬查核（前次項目）", "3_下市與異常報酬查核附件.pdf 及 3_*.csv", "下市、停牌、極端報酬與價格來源差異"],
        ["一頁式答辯摘要（前次項目）", "6_一頁式答辯摘要.pdf\n6_答辯與重現資料（完整）.pdf", "研究貢獻、主要發現、不能主張的內容、限制與未來驗證計畫"],
    ], [5.0, 5.2, 7.0], "lll", size=9)
    R.caption("表 2　8_R01-R07稽核明細 內容")
    R.table(["檔案", "內容"], [[k, v[1]] for k, v in DETAIL.items()], [7.0, 10.2], "ll", size=8.5)
    docx = REP / "繳交清單.docx"
    R.save(docx)
    soffice = shutil.which("soffice") or shutil.which("libreoffice")
    if soffice:
        subprocess.run([soffice, "--headless", "--convert-to", "pdf", "--outdir", str(REP), str(docx)], capture_output=True)
        shutil.copy(REP / "繳交清單.pdf", OUT / "0_繳交清單.pdf")


def main():
    OUT.mkdir(exist_ok=True)
    shutil.copy(REP / "AI選股結合ESG與現有ETF的比較_變更處標示.pdf", OUT / "1_論文（變更處紅字標示）.pdf")
    shutil.copy(REP / "AI選股結合ESG與現有ETF的比較.pdf", OUT / "1_論文.pdf")
    shutil.copy(AUD / "資料與交易時點稽核表.pdf", OUT / "2_資料與交易時點稽核表.pdf")
    shutil.copy(AUD / "資料與交易時點_逐期.csv", OUT / "2_資料與交易時點_逐期.csv")
    pdf_pages(REP / "AI選股結合ESG與現有ETF的比較.pdf", OUT / "3_下市與異常報酬查核附件.pdf", start_text="表 B-1")
    for f in ["下市股票稽核.csv", "極端報酬查核.csv", "停牌與零成交稽核.csv", "原價格來源與TEJ差異.csv"]:
        shutil.copy(AUD / f, OUT / f"3_{f}")
    settings_pack()
    web_shots_pdf()
    pdf_pages(REP / "答辯與重現資料.pdf", OUT / "6_一頁式答辯摘要.pdf", first=0, last=0)
    shutil.copy(REP / "答辯與重現資料.pdf", OUT / "6_答辯與重現資料（完整）.pdf")
    if (REP / "變更紀錄表.pdf").exists():
        shutil.copy(REP / "變更紀錄表.pdf", OUT / "7_變更紀錄表.pdf")
    det = OUT / "8_R01-R07稽核明細"
    det.mkdir(exist_ok=True)
    for dst, (src, _) in DETAIL.items():
        shutil.copy(AUD / src, det / dst)
    index_pdf()
    for f in sorted(OUT.iterdir()):
        print(f.name)


if __name__ == "__main__":
    main()
