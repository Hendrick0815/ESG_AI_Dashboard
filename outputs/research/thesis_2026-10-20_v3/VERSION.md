# 研究版本凍結紀錄

| 項目 | 內容 |
|---|---|
| 版本標籤（git tag） | thesis-v3-2026-10-20 |
| 研究版本代號（run_id） | thesis_2026-10-20_v3 |
| 凍結日期 | 2026-11-29 |
| 資料截點 | 2026-10-20 |
| 主策略設定 | Random Forest、Top 20 等權、每 2 週調倉、T 日收盤後訊號、T+1 開盤成交、TEJ 除權息調整價格 |
| 本版修正 | 上櫃轉上市重複代號去除（dedup_listing_switch = true）；估值可得日延後 1 個交易日 |
| 前一版本 | thesis_2026-10-20_v2（保留，不再修改） |
| 原始基準版本 | thesis_2026-10-20（保留，不再修改） |
| 設定檔 SHA-256 | 5cc6965e0e6fbb342b068f7b71c7c360f56635bfc13f59b6d517120c7f9c771f |
| manifest.json SHA-256 | 81a782a2228c08dd798e9c4cf325a4095eb7b9a1dee84ff39d9fc83b7f04f306 |
| 輸入資料檔 | 16 項（雜湊值見 manifest.json） |
| 輸出表格 | 19 個（tables/） |

規則：
1. 本資料夾之結果即論文第三、四章所用之數字，不再覆寫；`run_research.py` 與 `run_market_state_tests.py` 偵測到本版本已存在時會拒絕執行（除非加 `--overwrite`）。
2. 任何程式、資料或設定之修改，一律在 research_config.json 改用新的 run_id 另行產出，並與本版本比較。
3. 事後新增之功能（大盤狀態特徵、短期轉弱減碼）僅屬探索性補充分析，不取代主策略。

## 輸出表格雜湊值
| 檔案 | SHA-256 |
|---|---|
| tables/table_3_3_universe_summary.csv | 10d06f1255d29824076dcabb76b504e58f6f880c226974be3b11e0f2717f0991 |
| tables/table_3_5_descriptive.csv | 021cd34257ed52d98f5cf4e64dbac5bd5b1cbe2c4c19e97f708c81ac245b3ced |
| tables/table_3_7_period_split.csv | 306077b03aa419a8811065cea9856a30590c83311eac3682b05273fdca47f3b1 |
| tables/table_3_8_parameter_trials.csv | fa3a4973fd21e759f12122bf843e3dce4f4e23ab4790af4cd8f9a7c942ab68d8 |
| tables/table_4_10_esg_quality.csv | aa06b3ca3cd4469d9c21902c4f28029b44ceafac252b0314879ad51edd71fe56 |
| tables/table_4_11d_execution_timing.csv | 464a45e0b8fa22b4d89e13e7e8556ecc7ff33c7f770fbd0a41d55af516f53ce7 |
| tables/table_4_15_market_state_tests.csv | 99236889f407889ca57652c3c275796bb648aa104421e77242f58cbbdb41b7b0 |
| tables/table_4_1_performance.csv | c72eebc475605c05002319a79755cff78b3e2149b4fd5aa2c43b23e74f62b8b9 |
| tables/table_4_2_yearly.csv | b17ab76334424ca3fdbe159d2aca79fdd68f8eab47025598961ef8d10c2566ca |
| tables/table_4_2b_survivorship_split.csv | 07b68a719643d74b4e401e82d44830eff8ebd035c05ec56fc2d7845a981c7d8e |
| tables/table_4_3_regimes.csv | e4c560992ae100cb88b50fdae2e875ea92dcea7feef9f044fe5beecd1923b3da |
| tables/table_4_4_capture.csv | 64c29c54ac5765ccb439c5e094cccb5a42c8e21420b03bca7fa163f2d0929590 |
| tables/table_4_5_capm_hac.csv | 73897ff8d484cdd5fcb676dd03417d1cef841ecc90e59f3b9de61ce351f76f6a |
| tables/table_4_6_diff_hac.csv | f2259794fab0794545c9ad7b918ff4fbb8d73a31f9d3d837d0be3f040f771da6 |
| tables/table_4_7_model_skill.csv | 76c4b9cdd3f20b9f1de8be579c16dc1e5c4659200c02859db776e8034de91e9b |
| tables/table_4_8a_importance_distribution.csv | 901a573ab27d1fc02ae92b12f03b07f7d74e05559c3498ad43aba20798a291e4 |
| tables/table_4_8b_permutation_importance.csv | b8dde387369a43c272ad6cac107c339ecad319d849f153d33877cb867188fa0c |
| tables/table_4_9a_turnover_cost.csv | 065e2a6b3623191325477d9892828c0d023437c095913902570349c9c5dc4a84 |
| tables/table_4_9b_slippage.csv | 265e3849c6bf6a1124d278ef905864d1ad79eaf729ef558e8fc1d5d91da9b75f |
