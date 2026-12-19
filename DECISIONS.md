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

## 2026-12-16 目前調整方向討論

**Steward：** PuiPui32071

1.  /reveal 顯示所有意見的原文會太長：調整「揭曉結果」的內容，並新增「表決紀錄」
2. 目前限制 AI 整理重點在 3 點以內，可能忽略某些意見：調整 prompt，不強制列 3 點以內
3. 每個選項都要發表，但選項常常會混在一起評估：設計核心目的是要保留反對意見，所以維持要針對每個保留和反對的選項發表意見
4. 移除表態進度功能 [#19](https://github.com/avrillucs15/AI-in-the-loop-group18/pull/19)
5. 移除「這不是我的意思」按鈕
6. 意見如果有轉述別人的想法，在summary的時候會被寫成像是直接論述的意見，忽略引述的部分：調整 prompt

| 方向 | 項目 | 來源或去處 | 格式 | 誰提供 / 誰收到 |
| ----- | ----- | ----- | ----- | ----- |
| 輸入 | 決策問題與選項 | 提議者輸入 `/decide 期末專題要做到什麼程度？` 並填 2–3 個選項 | 問題一句文字＋選項清單 | 提議者 |
| 輸入 | 表態期限 | 預設 24 小時，提議者可改 | 日期時間 | 提議者 |
| 輸入 | 每位成員的立場 | 成員點按鈕表態（私下提交，截止前他人看不到） | 對每個選項選「支持／保留／反對」＋一句理由（選後兩者時必填）＋是否具名 | 每位成員 |
| 輸出 | 揭曉結果 | 期限到時或提議者 `/reveal` 發在討論串 | 每個選項的支持／保留／反對人數 + AI 整理的顧慮重點（標示「AI 整理」），並顯示「看表決紀錄」按鈕 | 每位成員 |
| 輸出 | 表決紀錄 | 成員點擊「看表決紀錄」時發到成員私訊 | 每個選項的支持／保留／反對人數 + 保留與反對意見原文（匿名或具名） | 點擊「看表決紀錄」的成員 |
| 輸出 | 結論紀錄 | 定案後產生，發到提議者私訊 | 欄位：日期、問題、選項、各選項表態人數、最終決定、保留意見與處理方式 | 提議者提交 PR，其他成員 review |

## 2026-12-18 — Code steward changed
14:11

**What:** [mengzeleecs15] is the code steward for the team from now on.



14:46

**What:** [avrillucs15] is the code steward for the team from now on.

## 2026-12-18 移除 confirm_view
- 移除 AI 整理的提議者確認（confirm_view）：AI 整理直接放進揭曉結果。
- 捨棄：發布前由提議者把關 AI 內容。
- 原因：原文已可在「表決紀錄」查看，成員能自行對照 AI 整理是否失真。
- 主導：PuiPui32071
- 待驗證：使用者測試時，成員是否真的會按「看表決紀錄」對照原文。

## 2026-12-18 — Code steward changed

15:37

**What:** [stue1202] is the code steward for the team from now on.

## 2026-12-18 期限到自動揭曉
- 期限到時由 bot 自動揭曉，提議者仍可提前用 `/reveal`；兩條路共用 `reveal_decision()`，並用 `claim_reveal()`（一條 `UPDATE … WHERE status = 'open'`）搶揭曉權，同時揭曉時只有一邊成功。
- `is_open()` 從「只看狀態」改成「看狀態 + 期限」：期限一過就不能再表態，不必等自動揭曉跑到。連帶改變：`record_view` 改用狀態判斷是否能看紀錄。
- 採用：定期掃描資料庫（每 60 秒）。捨棄：每個決定一個計時器。
- 原因：bot 重啟後資料庫裡過期的決定還能補揭曉，不用重建計時器。
- 取捨：自動揭曉最多多等一個檢查週期；連續失敗 3 次後放棄並私訊提議者一次（不發在討論串，因為失敗原因很可能就是發不進討論串）。失敗計數只存在記憶體，bot 重啟後會再重試 3 次，可能再通知一次。
- 待驗證：實際在 Discord 上等期限到，確認揭曉卡、AI 整理與「看表決紀錄」按鈕都正常。

## 2026-12-18 — Code steward changed

15:59

**What:** [PuiPui32071] is the code steward for the team from now on.

## 2026-12-19 — Code steward changed

**What:** [avrillucs15] is the code steward for the team from now on.
