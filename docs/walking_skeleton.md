# Walking Skeleton: Team Worksheet
## One session, all four of you together | about 75 minutes | one worksheet per team

> **說明：** 這份工作單是 **11/29 憑記憶事後補寫** 的。Walking skeleton 本身在 **2026-11-23 晚上（約 19:00–21:40）** 進行，當時照 `Walking Skeleton 實作步驟（Group 18 · 11/23）` 的流程做，沒有同時填這份工作單。
> 內容依據：當晚的實作步驟文件、CP2 規劃文件（11/23）、GitHub commit 紀錄與 PR #2。四人的句子與各項回答為 11/29 全員憑記憶確認。
> 產出：[PR #2 Feat/walking skeleton](https://github.com/avrillucs15/AI-in-the-loop-group18/pull/2)；`DECISIONS.md` 中 2026-11-23 的條目。

| 代號 | 成員 | GitHub |
|---|---|---|
| A | 李崑銘 | PuiPui32071 |
| B | 盧語沁 | avrillucs15 |
| C | 李孟澤 | mengzeleecs15（commit 名稱 mengzelee） |
| D | 鍾君逸 | stue1202 |

**When.** 2026-11-23（一）晚上，Discord 語音 + 分享螢幕。四人全程參與。

---

## Part 1 ★ | Say what the tool does in one sentence (10 min)

> Our tool helps **[who]** to **[do what]** by **[how, in plain words]**.

| | Sentence |
|---|---|
| Person A | 對於分組需要討論的學生，可以透過 discord bot 的決策->表態->決定的流程，解決意見不合或無意見的問題 |
| Person B | 幫助分組的學生在遇到意見不合或有多種選項在決定時，透過匿名和同步表態的方式，還有AI統整意見的功能讓溝通更順暢 |
| Person C | 這個工具是給小組組員在意見不合的時候可以用這個機器人來整理大家的意見。 |
| Person D | 這個工具可以拿來整理大家的意見並讓AI整理與仲裁減少衝突 |
| **Agreed sentence** | Our tool helps **修課專題的 4–5 人學生團隊** to **在 Discord 做決定前看到每個人真實的立場與保留意見** by **讓每個人先私下表態（支持／保留／反對＋理由），再同時揭曉**。 |

**Did all four sentences match?** ☐ Yes ☑ Mostly ☐ No

If they did not match, that is a useful finding. Write down the difference you had to settle:

> 方向一致（組員意見不合時，用 Discord bot 收集並整理大家的意見），只是各自強調的重點不同：A 強調「決策 → 表態 → 決定」的流程，也想解決「沒有意見」的情況；B 強調匿名、同步表態與 AI 統整；C 強調整理大家的意見；D 強調整理意見並由 AI 整理與仲裁。最大的差異是 D 的「仲裁」：我們的設計（CP1 Human-AI Boundary、CLAUDE.md）是 AI 只整理保留意見，不替團隊選擇或決定。共識句採用「先私下表態、再同時揭曉」，AI 只負責整理，不仲裁。（四句為 11/29 憑記憶補寫，非當晚原句）

---

## Part 2 ★ | Draw the path and split the work (10 min)

**1. Draw the path.**

```
[/decide 問題 | 選項A | 選項B] -> [存決定與選項到 SQLite] -> [發出附「表態」按鈕的訊息]
   -> [按按鈕存一筆表態] -> [/reveal 編號：印出資料庫內容]
```

**2. Check where you are.**

☑ **No (Route 1).** 當時專案還沒有任何程式碼。我們把「它會跑」定義為：一個決定能從 `/decide` 走到 `/reveal`，中間按按鈕會存一筆資料。

☐ **Yes (Route 2).**

**Our goal for today:**

> 一個例子：輸入 `/decide 期末要做到什麼程度？ | 過關就好 | 可以 demo`，按「表態」存一筆「支持選項 A」，輸出是 `/reveal` 印出的原始資料。同時把 CP2 規劃 §4.4 的所有函式先寫成 stub，之後每人只改自己的檔案。

**3. Split the building (with the hand-offs agreed).**

我們沒有分成四條分支各自做，而是在同一個分支 `feat/walking-skeleton` 上**輪流當 driver**（每輪約 20 分鐘，其他人當 navigator 念步驟、抓錯字）。每輪交接的介面照 §4.4 的函式簽名。

| Person or pair | Building task | Receives | Returns | Branch name |
|---|---|---|---|---|
| A（第 1、5 輪） | 專案骨架、設定檔、`/ping`；`/decide` 與表態按鈕 | `/decide` 的字串 | 決定訊息＋按鈕（custom_id `stance:<編號>`） | feat/walking-skeleton |
| B（第 2、6 輪） | `schema.sql`、`models.py`；`/reveal` 印原始資料 | 決定編號 | 原始表態列表的文字 | feat/walking-skeleton |
| C（第 3、7 輪） | 各模組 stub；README、DECISIONS.md | — | 簽名已定、內容空白的函式 | feat/walking-skeleton |
| D（第 4 輪） | `db/decisions.py`、`db/stances.py` 的資料存取與 pytest | `create_decision(...)`、`save_stances(...)` 的參數 | `Decision`、`list[Stance]` | feat/walking-skeleton |

**Things we are leaving out on purpose today:**

> 立場選單與理由表單、揭曉排版（匿名／具名）、AI 整理、`/conclude`、表態人數、討論串、每人各自的開發用 bot（當晚共用 A 建的一個 bot）。

---

## Part 3 ★ | Build your piece, then connect them together (30 min)

因為是輪流 driver，每一輪做完就直接接在前一輪後面，沒有獨立的「connect」階段。每輪開始時，由**下一位 driver** 先說明上一輪寫了什麼，再接著做。

| Piece | Built by | Explained by | Connected? (yes / with a fix / not yet) | What we had to fix at the connection |
|---|---|---|---|---|
| 骨架、設定、`/ping`（520d92a） | A | B | yes | 無 |
| 資料表、資料類別（c15d357） | B | C | yes | 無 |
| 各模組 stub（f061ab3） | C | D | with a fix | `requirements.txt` 修改兩次（2905e86、f78c3a2），原因事後記不清楚 |
| 資料存取與測試（7a65f99） | D | A | yes | 無 |
| `/decide` 與表態按鈕（c7b364f） | A | B | yes | 無 |
| `/reveal` 印原始資料（a9d0bbd） | B | C | yes | 無 |

**Where did it first run end to end?**

> 約 21:30，第 6 輪加上 `/reveal` 之後，兩個帳號各自按「表態」再 `/reveal`，看得到兩筆資料。

**What did we fake or stub?**

> - 按「表態」一律存「支持選項 A」，沒有立場選單
> - `/reveal` 直接印出 `<@user_id>｜選項｜立場｜理由`，沒有處理匿名（之後成為 Week 12 lab 的 finding、Issue #4）
> - `get_by_message()`、`set_status()`、`get_responder_ids()`、`tally()`、`build_reveal_embed()`、`summarize()`、`refresh_progress()`、`render_record()` 等全部是 stub
> - 四人共用一個 bot token

---

## Part 4 ★ | Open the pull request together (15 min)

| | |
|---|---|
| Link to the merged PR | https://github.com/avrillucs15/AI-in-the-loop-group18/pull/2 |
| Steward who reviewed | avrillucs15（B，11/23 起擔任 code steward） |
| Steward's comment (copy it here) | 「把walking skeleton先做出來了」 |
| How the author answered | 沒有回覆 |

> **誠實補充：** PR 在當晚 21:43 開出，但直到 **11/25 15:42** 才 approve 並 merge，沒有在 session 裡「當場 review」。Steward 的留言只是說明完成了什麼，不算課程要求的實質留言（問題、疑慮或具體建議）。實作步驟文件原本規劃由 D 當 steward、當場 review 並至少留一則實質留言，這一步沒有照做。

**Add one line to `DECISIONS.md`:**

> 已寫入 `DECISIONS.md`：「2026-11-23 資料格式定案（walking skeleton）」—— 5 張資料表與 `models.py`，立場分 support／reserved／oppose 三種。

---

## Part 5 | Team check (5 min)

1. **What worked well in how we worked together today?**

   > 輪流當 driver，四個人都有 commit 留在 PR #2 的歷史裡；事先準備好逐步的實作文件，每輪知道自己要做什麼；每輪由下一位 driver 先解釋上一輪的程式，每個人都看過、講過別人寫的部分。

2. **What was hard or awkward?**

   > 時間太長：從 19:00 左右開始到 21:40 才完成，約 2.5 小時，比模板建議的 75 分鐘多了一倍以上。7 輪 driver 輪替加上準備與收尾，一次做的範圍太大（同時要做出通路、又要把所有函式寫成 stub）。

3. **Who had the least chance to contribute, and what would help next time?**

   > 大家差不多：A、B、C 各當 2 輪 driver，D 當 1 輪（第 4 輪資料存取與測試），但每個人在其他輪都當 navigator，也都解釋過別人寫的程式。下次輪替時可以先排好，讓每人當 driver 的次數一樣。

4. **What is the one thing we will do differently in the next team session** (merge day)?

   > Steward 要在 session 當場 review、留實質留言再 merge，不要拖兩天。merge day 前先寫好 merge plan。

5. **Blockers we found** (technical or otherwise) and who will follow up:

   > 當晚沒有發現會擋住進度的阻礙。stub 留給各人的 PR 補完（分工見 CP2 規劃 §5.2 與 DECISIONS.md「2026-11-23 CP2 分工與 code steward 輪值」）。

---

## Quick checklist (for you, not for grading)

☑ All four of us were present for the session
☑ All four of us built a piece, and each piece was explained by someone who did not write it（由下一位 driver 解釋）
☑ We have one agreed sentence about what the tool does
☑ The pieces connected and something ran from input to output, even if some parts were faked
☐ The PR was reviewed by the steward with at least one real comment, and merged（有 merge，但留言不算實質留言）
☐ We saved this worksheet as `docs/walking_skeleton.md` and added a line to `DECISIONS.md`（DECISIONS.md 已有；工作單 11/29 補存）
