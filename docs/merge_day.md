# Merge Day: Team Worksheet
## One session, all four of you together | about 60 minutes (plus ~15 minutes of steward prep) | one worksheet per team

> **說明：** CP2 規劃文件（11/23）原訂 **11/26 晚上** 舉行 merge day，由 B（code steward）事先寫 merge plan；當天沒有舉行，merge plan 也沒有事先寫。
> **11/29** 各 PR 集中合併：#15、#13、#14、#12、#16 的部分是 **11/29 依 GitHub 紀錄事後補寫**；D 的 PR 與 fresh-clone 測試的部分是 **11/29 當天實際進行時填寫**。各項回答已於 11/29 由組員確認。
> Merge plan 與結果記錄在 `DECISIONS.md` 的「2026-11-29 Merge day：merge plan 與結果」。

**When.** 2026-11-29（原訂 11/26）。#15、#13、#14、#12、#16 是**各自線上進行**：沒有一起開會，各自 approve 後按 merge，在群組用文字溝通。今晚 22:40 之後的 #19、#20、#18 與 fresh-clone 測試，**四人在 Discord 語音上一起進行**（分享螢幕）。

---

## Part 0 ★ | The steward's merge plan (current code steward: avrillucs15)

> 依據 CP2 規劃 §5.2：每人只改自己的檔案，相依關係靠 skeleton 的 stub 解開，原本預期「誰先 merge 都能跑」。

**List every open branch and pull request:**

| # | Branch / PR | What it does (one line) | Author | Ready? (yes / needs work / close it) | Touches the same files as… |
|---|---|---|---|---|---|
| 1 | #15 feat/b-reveal | 揭曉顯示：`tally()`、`build_reveal_embed()`（匿名不顯示身份、理由分欄） | avrillucs15 | yes | 無（`ui/reveal.py`、`tests/test_reveal.py`） |
| 2 | #13 feat/summarizer | AI 整理的提議者確認流程 `run_summary_flow()` | mengzeleecs15 | yes | `db/decisions.py`、`models.py`（A 的 #12 會用到）、`README.md` |
| 3 | #14 feat/b-stance-form | 表態表單（立場選單、具名選單、理由必填、`get_responder_ids()`） | avrillucs15 | yes | 無（`ui/stance_form.py`、`db/stances.py`、`tests/test_stances.py`） |
| 4 | #12 feat/reveal | `/reveal` 完整版：限提議者、改狀態、接上 #15 與 #13 | PuiPui32071 | steward request changes → 已修正（bc86614） | `cogs/decide.py`；呼叫 #15、#13 的函式，依賴 #14 的 `is_open()` |
| 5 | #16 docs/decision.md | DECISIONS.md 更新（CP2 分工與 steward 輪值） | PuiPui32071 | yes | `DECISIONS.md` |
| 6 | #19 feat/progress | 表態人數：`build_progress_text()`、`refresh_progress()` | stue1202 | yes | `ui/progress.py`；#14 的表單送出後會呼叫它 |
| 7 | #20 feat/conclude | `/conclude`、`render_record()`、`save_conclusion()` | stue1202 | yes（PuiPui32071 approve） | `cogs/conclude.py`、`records/`、`db/conclusions.py`、`db/summaries.py`（C 的檔案）、`bot.py`、**`README.md`（和 #18 相同）** |
| 8 | #18 docs/readme | README 與 DECISIONS.md 更新（含補回 .env 設定、clone test 紀錄） | PuiPui32071 | yes | **`README.md`（和 #20 相同）**、`DECISIONS.md` |

**Merge order** (and why):

> 1. #15、#13、#14：各自只改自己的檔案，彼此不衝突，先進 main
> 2. #12：呼叫 #15 的 `build_reveal_embed()`、#13 的 `run_summary_flow()`，並依賴 #14 的 `is_open()`；放最後才不會只顯示 stub、揭曉後還能表態
> 3. #16：只改 DECISIONS.md
> 4. D 的表態人數，再來 D 的 `/conclude`：分支落後 main 最多，最後處理；`/conclude` 要改 `bot.py`，放最後

**Conflicts we expect:**

> - #12 的分支在 #11 merge 前開出，要先合併 main，並和 #13 改過的 `db/decisions.py`、`models.py` 一起重測
> - D 的舊分支（`feat/d-progress`、`feat/d-conclude`）從 skeleton 之前的 commit 開出，要從最新的 main 重開或 rebase；`refresh_progress()` 舊版讀的 `decision.channel_id`、`decision.responder_names` 在 `Decision` 裡不存在，要改用 `thread_id`、`message_id` 與 `get_responder_ids()`
> - `bot.py` 的 `EXTENSIONS` 要加上 conclude
> - #18（README）和 #20（`/conclude`）都改了 `README.md`：先 merge 一個，另一個要先合併 main、解決 README 衝突再 merge

**What "done" means today:**

> main 上 `pytest` 全部通過，且從新的 clone 照 README 能跑完 `/decide` → 表態 → `/reveal` → AI 整理（→ `/conclude`）。

**PRs we will close without merging, and why:**

> 不關閉任何 PR。D 的舊分支 `feat/d-progress`、`feat/d-conclude` 沒有開過 PR，改從最新的 main 重開成 #19、#20，舊分支不再使用。來不及 merge 的 PR 保持 open，轉成 Phase 3 issue。

---

## Part 1 | Agree the plan (5 min)

| Merge # | Driver | Reviewer on screen |
|---|---|---|
| 1 #15 | mengzeleecs15（按 merge） | mengzeleecs15（steward approve） |
| 2 #13 | mengzeleecs15 | stue1202 |
| 3 #14 | mengzeleecs15 | mengzeleecs15 |
| 4 #12 | avrillucs15 | avrillucs15（先 request changes，修正後 approve） |
| 5 #16 | avrillucs15 | avrillucs15 |
| 6 #19 | PuiPui32071（按 merge） | PuiPui32071（steward approve） |
| 7 #20 | PuiPui32071（按 merge） | PuiPui32071（steward approve） |
| 8 #18 | avrillucs15（按 merge） | avrillucs15（steward approve） |

> 註：#15、#13、#14、#12 不是在同一個 session 裡「當場」合併，而是各自線上 approve 後，在 12:21–13:51 之間陸續 merge，沒有一起開會。

---

## Part 2 ★ | Merge one at a time (about 35 min)

| # | PR | Conflicts? (where) | How we resolved them | Tests after merge (pass / fail) | App runs on `main`? |
|---|---|---|---|---|---|
| 1 | #15（12:21，squash） | 無 | — | 沒有每次 merge 後各自測 | 沒有每次 merge 後各自測 |
| 2 | #13（12:29，squash） | 沒有 git 衝突，但 #13 改 README 時**覆蓋了 #9 新增的 .env 設定**，到 fresh-clone 測試才發現 | 在 95732ab 補回（隨 #18 merge） | 沒有每次 merge 後各自測 | 沒有每次 merge 後各自測 |
| 3 | #14（12:32，squash） | 無（只改自己的檔案） | — | 沒有每次 merge 後各自測 | 沒有每次 merge 後各自測 |
| 4 | #12（13:51，merge commit） | 分支落後 main，先合併 main（5eab795、c249ebf），沒有衝突 | 依 steward review 把 `defer()` 移到改狀態之前、任一步失敗都退回 open（bc86614） | pass（#12 merge 後由李崑銘在 main 上測試） | yes，沒有發現問題 |
| 5 | #16（21:38，merge commit） | 無 | — | — | — |
| 6 | #19（22:58，PuiPui32071 merge） | 無 | — | pass（PuiPui32071 測試） | yes |
| 7 | #20（23:17，PuiPui32071 merge） | 無（雖然和 #18 都改 README，自動合併成功） | — | pass | yes |
| 8 | #18（23:14，avrillucs15 merge） | 無 | — | pass | yes |

> 註：#13、#14、#15 用 squash merge，和 walking skeleton 時約定的「用 merge commit 保留每個 commit」不同；作者仍是 PR 作者，contributor graph 不受影響，但 PR 內的多個 commit 被壓成一個。

---

## Part 3 ★ | The fresh-clone test (10 min)

| | |
|---|---|
| Who did it | 李崑銘（PuiPui32071），約 22:30，在 #19、#18、#20 merge 之前的 main 上 |
| Did the README work without help? (yes / partly / no) | partly |
| What was missing from the README? | 建立 `.env` 的步驟與環境變數說明不見了（#9 加的內容被 #13 覆蓋），已在 95732ab 補回 |
| Did the main task work end to end? | 部分：`/decide` → 表態 → `/reveal` 可以跑完；AI 整理沒有正確回應，開 issue #17（[bug] Handle empty AI summary results explicitly） |
| Any API key or setup step that only one person knows? | 沒有，README 都有寫（補回 .env 說明之後） |

---

## Part 4 ★ | Record the outcome (5 min)

**Add the outcome under the steward's merge plan in `DECISIONS.md`:**

> **Outcome (2026-11-29):** merged #15, #13, #14, #12, #16, #19, #18, #20; closed none（D 的舊分支沒有開 PR，改開 #19、#20）. 沒有 git 衝突，但 #13 修改 README 時覆蓋了 #9 新增的 .env 設定，由 fresh-clone 測試發現，在 95732ab 補回（#18）. Fresh-clone test by 李崑銘: README 補回 .env 說明後可以照著設定；`/decide` → 表態 → `/reveal` 可以跑完，AI 整理沒有正確回應. `main` 的 pytest 通過，主流程除了 AI 整理都能運作. Left for after CP2: issue #17（AI 整理空結果的處理），以及 DECISIONS.md「Merge Day - clone test」中的兩個設計問題（二選一決策過於笨重、理由綁選項或每人只寫一次）.

**Team check:**

1. **What made merging harder than it needed to be?**
   > 原訂 11/26 的 merge day 延到 11/29，PR 1 也沒有在 11/25 前 merge，所有 PR 集中在截止當天合併；#12 的分支開得早又落後 main，要多一次合併與重測；#13 改 README 時覆蓋了 #9 的內容，因為沒有 git 衝突，直到 fresh-clone 測試才發現。
2. **One habit we will change for Phase 3:**
   > merge plan 要在 merge 之前寫進 DECISIONS.md，並寫出 PR 之間的相依關係。規劃時以為「有 stub 就誰先 merge 都能跑」，實際上 #12 的順序會影響行為。PR 開短一點、早點 merge，每次 merge 後在 main 上重跑測試。
3. **Could each of us run the prototype and do the main task without help?**
   > 可以，四個人都在自己的電腦上跑過 main。

---

## Quick checklist (for you, not for grading)

☐ The merge plan was in `DECISIONS.md` before the session started（#12–#16 是事後補寫；D 的部分事前寫）
☐ All four of us were there（今晚 #19 之後的部分四人都在；中午的 merge 是各自線上進行）
☑ Every open PR was merged or closed with a reason
☐ Tests and the app were run on `main` after each merge（中午的 #15、#13、#14 沒有每次都測；#12 之後與今晚的每次 merge 都有測）
☑ Someone other than the steward ran the fresh-clone test（李崑銘）
☐ The outcome is written under the merge plan（Outcome 已寫在本工作單 Part 4；要再加進 DECISIONS.md 的 merge plan 條目下）
☑ This worksheet is saved as `docs/merge_day.md`
