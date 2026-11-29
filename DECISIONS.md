# Decisions Log

## 2026-09-21 — Initial code steward
**What:** [mengzeleecs15] is the initial code steward for the team.

**Why:** [assigned by team agreement]

## 2026-10-23 — Code steward changed
**What:** [stue1202] is the code steward for the team from 2026-10-23 to 2026-11-06.

**Why:** [每兩週換一個 Code steward，有人提名並有多數人同意決定]

## 2026-10-23 — 專案方向微調與收束
**What:** 把專案方向從籠統的「意見不合」收斂成一個完整、具體的問題與設計（詳見Group18_CP1.md）

**Why:** 原本問題過於籠統，並難以產出具體設計與衡量計劃。

## 2026-11-23 技術選型：Python + discord.py + SQLite
**What:** 選擇：Python 3.11、discord.py 2.4、SQLite（aiosqlite）
**Why:** 相較 Node.js + discord.js 等其他工具，組員們更加熟悉

## 2026-11-23 資料格式定案（walking skeleton）
**What:** 5 張資料表（decisions、options、stances、ai_summaries、conclusions）與 models.py；立場分 support／reserved／oppose 三種
**Why:** 必要的文件

## 2026-11-23 保留意見預設匿名
**What:** 表態預設匿名，表態時可改為具名
**Why:** P2 訪談顯示有社交壓力時不敢說
## 2026-11-23 送給 AI 的資料不含使用者資訊
**What:** 呼叫 AI 時，只傳送 Concern 的選項代號、立場、理由，不再帶入使用者 ID 或名稱。
**Why:** 系統採匿名設計，若把整筆表態直接送給 AI，可能洩漏誰說了什麼。這樣切分也符合 CP1 4.5 Human-AI Boundary，讓 AI 只拿到完成任務所需的最少資料。

## 2026-11-23 重新表態直接覆蓋舊紀錄
**What:** save_stances 先刪除此人在該決定的舊表態，再寫入新的，只保留最後一次。
**Why:** 淘汰：保留每次修改的歷史（較複雜，揭曉只需要最終立場）。影響：評估時看不到「改過幾次立場」，需要時再加。

## 2026-11-23 按鈕處理方式
**What:** 按鈕 custom_id 寫成 stance:<編號>，由 cog 監聽所有按鈕事件；之後每種按鈕都用自己的前綴
**Why:** 用 View 物件 callback 的按鈕在 bot 重啟後就失效，而決定可能開好幾天；把決定編號寫進 custom_id、由 cog 統一處理，重啟後舊按鈕仍可用，也不用替每個決定各註冊一個 View。

## 2026-11-23 更換code steward
從stue1202換成avrillucs15

## 2026-11-23 CP2 分工與 code steward 輪值
- 原則：每人負責一條縱向路徑（指令 → 模組 → 自己的資料表檔案），只透過 models.py 與函式介面合作；walking skeleton 全員共同完成，之後每人 2 個 PR
- PuiPui32071 決定流程｜cogs/decide.py、db/decisions.py
  - PR 1：/decide 改用彈出表單（問題、2–3 選項、期限）、開討論串與首則訊息、揭曉後拒絕表態的狀態檢查、get_by_message()、set_status() + 測試
  - PR 2：/reveal 限提議者、狀態轉換、串接 avrillucs1 的揭曉顯示與 mengzeleecs15 的 AI 流程
- avrillucs1 表態｜ui/stance_form.py、ui/reveal.py、db/stances.py
  - PR 1：立場選單、具名選單、理由表單（保留／反對必填）、可重新表態、get_responder_ids()
  - PR 2：tally()、揭曉 embed（匿名／具名）+ test_reveal.py
- mengzeleecs15 AI 整理｜ai/、db/summaries.py
  - PR 1：summarize()、system prompt、save_summary()、prompt test suite 執行腳本
  - PR 2：run_summary_flow()（私訊提議者確認、發布、AI 失敗處理）
- stue1202 進度與結論｜ui/progress.py、cogs/conclude.py、records/、db/conclusions.py
  - PR 1：build_progress_text()、refresh_progress() + 測試
  - PR 2：/conclude、render_record()、save_conclusion() + 測試
- Code steward（作者 → steward）：PuiPui32071 → avrillucs1、avrillucs1 → mengzeleecs15、mengzeleecs15 → stue1202、stue1202 → PuiPui32071；12 小時內回覆，至少一則實質留言；每個 PR 的 steward 記在本檔
- 期限：PR 1 於 11/24 晚發出、11/25 晚前 merge；PR 2 於 11/27 18:00 前 merge（功能凍結）
- 備案：11/26 中午 AI 整理仍無法運作 → 改為不使用 AI，mengzeleecs15 改接評估報告
- 主導：全員會議（PuiPui32071 記錄）

## 2026-11-29 Merge day：merge plan 與結果（補登）
> 依據 CP2 規劃文件（11/23）§5.2、§6：原訂 11/26 晚上 merge day，由 steward 事先寫 merge plan；預期靠 stub「誰先 merge 都能跑」。11/26 沒有舉行，也沒有事先寫計畫。#15、#13、#14、#12、#16 於 11/29 中午各自線上 merge，以下為事後補寫；#19、#20、#18 與 fresh-clone 測試於 11/29 晚上四人在語音上一起進行。工作單見 `docs/merge_day.md`。

**Steward：** avrillucs15

**順序與理由：**
1. #15 揭曉顯示、#13 AI 確認流程、#14 表態表單：各自只改自己的檔案
2. #12 /reveal 完整版：呼叫 #15、#13 的函式並依賴 #14 的 `is_open()`，放最後才不會只顯示 stub、揭曉後還能表態
3. #16 DECISIONS.md 更新
4. #19 表態人數 → #18 README → #20 /conclude：D 的分支落後 main 最多，最後處理；#18 與 #20 都改 README

**預期衝突：** #12 落後 main，須先合併再測；D 的舊分支要從最新 main 重開；#18 與 #20 都改 `README.md`。
**不 merge：** 無。D 的舊分支沒有開 PR，改開 #19、#20。
**完成的定義：** main 上 `pytest` 全過，從新的 clone 照 README 能跑完 `/decide` → 表態 → `/reveal` → AI 整理 → `/conclude`。

**Outcome（2026-11-29）：** merged #15、#13、#14、#12、#16、#19、#18、#20，沒有關閉的 PR。沒有 git 衝突，但 #13 修改 README 時覆蓋了 #9 新增的 .env 設定，由李崑銘的 fresh-clone 測試發現，在 95732ab 補回（#18）。補回後照 README 可以設定；`/decide` → 表態 → `/reveal` 可以跑完，AI 整理沒有正確回應（#17）。main 的 pytest 通過，四人都能在自己電腦跑 main。留到 CP2 之後：#17，以及下表的兩個設計問題。

## 2026-11-29 Merge Day - clone test
| 發現的問題 | 解決方案 |
| --- | --- |
| PR [#9](https://github.com/avrillucs15/AI-in-the-loop-group18/pull/9) 新增的 .env 設置被 PR [#13](https://github.com/avrillucs15/AI-in-the-loop-group18/pull/13) 覆蓋了 | 在 commit 95732ab 補回 |
| AI summary 的功能無法正確回應 | 新增 issue [#17](https://github.com/avrillucs15/AI-in-the-loop-group18/issues/17) 之後解決 |
| 二選一決策過於笨重 | 暫定可能開放只開一個選項，大家回覆支持或不支持就等於要跟不要，之後確定 |
| 每個選項都要發表，但選項常常會混在一起評估 | 暫定理由應綁在選項，或由每人只寫一次，之後解決 |
