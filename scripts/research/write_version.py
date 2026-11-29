"""產生研究版本凍結紀錄 VERSION.md，並將設定檔複製到版本資料夾。
用法：python scripts/research/write_version.py（以 research_config.json 之 run_id 為準）"""
import hashlib, json, shutil
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CFG = json.loads((ROOT / "research_config.json").read_text(encoding="utf-8"))
RUN = ROOT / "outputs" / "research" / CFG["run_id"]
TAG = f"thesis-v{CFG['run_id'].split('_v')[-1]}-{CFG['data_cutoff']}"
h = lambda p: hashlib.sha256(p.read_bytes()).hexdigest()
shutil.copy(ROOT / "research_config.json", RUN / "research_config.json")
man = json.loads((RUN / "manifest.json").read_text(encoding="utf-8"))
tabs = sorted((RUN / "tables").glob("*.csv"))
L = ["# 研究版本凍結紀錄", "", "| 項目 | 內容 |", "|---|---|",
     f"| 版本標籤（git tag） | {TAG} |", f"| 研究版本代號（run_id） | {CFG['run_id']} |", f"| 凍結日期 | {date.today()} |",
     f"| 資料截點 | {CFG['data_cutoff']} |",
     "| 主策略設定 | Random Forest、Top 20 等權、每 2 週調倉、T 日收盤後訊號、T+1 開盤成交、TEJ 除權息調整價格 |",
     f"| 本版修正 | 上櫃轉上市重複代號去除（dedup_listing_switch = {str(CFG.get('dedup_listing_switch', False)).lower()}）；估值可得日延後 {CFG.get('valuation_lag_days', 0)} 個交易日 |",
     f"| 前一版本 | {CFG.get('previous_run_id', '—')}（保留，不再修改） |", f"| 原始基準版本 | {CFG.get('baseline_run_id', '—')}（保留，不再修改） |",
     f"| 設定檔 SHA-256 | {h(ROOT / 'research_config.json')} |", f"| manifest.json SHA-256 | {h(RUN / 'manifest.json')} |",
     f"| 輸入資料檔 | {len(man.get('data_files_sha256', man.get('data_files', {})))} 項（雜湊值見 manifest.json） |",
     f"| 輸出表格 | {len(tabs)} 個（tables/） |", "",
     "規則：", "1. 本資料夾之結果即論文第三、四章所用之數字，不再覆寫；`run_research.py` 與 `run_market_state_tests.py` 偵測到本版本已存在時會拒絕執行（除非加 `--overwrite`）。",
     "2. 任何程式、資料或設定之修改，一律在 research_config.json 改用新的 run_id 另行產出，並與本版本比較。",
     "3. 事後新增之功能（大盤狀態特徵、短期轉弱減碼）僅屬探索性補充分析，不取代主策略。", "",
     "## 輸出表格雜湊值", "| 檔案 | SHA-256 |", "|---|---|"] + [f"| tables/{t.name} | {h(t)} |" for t in tabs]
(RUN / "VERSION.md").write_text("\n".join(L) + "\n", encoding="utf-8")
print("完成：", RUN / "VERSION.md", TAG)
