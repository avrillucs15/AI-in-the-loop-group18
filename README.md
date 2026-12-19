# TeamSync

讓團隊在 Discord 做決定前，每個人先私下表態（支持／保留／反對），再同時揭曉。

## 架構
<img width="1344" height="820" alt="image" src="https://github.com/user-attachments/assets/917e5064-d9a3-421d-9a4d-55074c1387f3" />


## 事前準備：建立 Discord bot

1. 在 Discord Developer Portal 建立 application，到 Bot 頁取得 token
2. OAuth2 → URL Generator 勾選 `bot` 與 `applications.commands`，用產生的網址把 bot 加入伺服器
3. 開啟 Discord 開發者模式，右鍵伺服器複製伺服器 ID

## Setup

1. 需要 Python 3.11 以上：clone 此 repo 並進入資料夾
2. 建立虛擬環境並安裝套件：`python -m venv .venv`，`source .venv/bin/activate` 啟用後 `pip install -r requirements.txt`
3. 建立 `.env`：在專案根目錄複製範例檔，再填入設定（見下方「環境變數」）
   - macOS / Linux：`cp .env.example .env`
   - Windows（PowerShell）：`Copy-Item .env.example .env`
4. 啟動：`python -m teamsync.bot`，看到「已登入」即成功
5. 在 Discord 試 `/ping`、`/decide`（在表單填問題與選項）、按「表態」、`/reveal 編號`、按「看表決紀錄」

## 環境變數

bot 啟動時會從專案根目錄的 `.env` 讀取設定（`teamsync/config.py`）。

| 變數 | 必填 | 說明 |
| --- | --- | --- |
| `DISCORD_TOKEN` | 是 | Discord Developer Portal → Bot 頁取得的 bot token |
| `GUILD_ID` | 是 | 要註冊 slash command 的伺服器 ID（純數字，見「事前準備」第 3 步） |
| `DB_PATH` | 否 | SQLite 資料庫檔案路徑，預設 `teamsync.db`；檔案不存在會自動建立 |
| `ANTHROPIC_API_KEY` | 使用 AI 整理時必填 | Anthropic API key，到 Anthropic Console 建立 |
| `ANTHROPIC_MODEL` | 使用 AI 整理時必填 | AI 整理使用的 Claude 模型 ID，例如 `claude-sonnet-5-5` |

- 缺少 `DISCORD_TOKEN` 或 `GUILD_ID` 時 bot 會直接啟動失敗（`KeyError`）；`GUILD_ID` 不是數字會出現 `ValueError`。
- `ANTHROPIC_API_KEY` 與 `ANTHROPIC_MODEL` 留空時 bot 仍可啟動，表態與揭曉照常運作，但 AI 整理會無法使用。要用 AI 整理就兩個都要填。

> ⚠️ **不要 commit `.env`**：裡面有 bot token 與 API key 等機密。`.env` 已列在 `.gitignore`，請只修改 `.env.example` 來新增或說明變數（不要填入真實值）。若不小心把 token 推上 GitHub，請立刻到 Developer Portal 重設 token。

## 使用方式
| 指令 | 說明 |
| --- | --- |
| `/decide` | 發起一個決策，在彈出表單中填入問題、兩到三個選項與期限；bot 會開一個討論串並放上「表態」按鈕 |
| `/reveal` | 提前揭曉所有人的表態，限提議者使用；揭曉後不能再表態。沒有手動揭曉的話，期限到時 bot 會自動揭曉（每分鐘檢查一次，bot 需持續運作） |
| `/conclude` | 記錄最終決定與保留意見的處理方式，限提議者使用；bot 會產生可直接貼進 DECISIONS.md 的紀錄 |
| `/ping` | 確認 bot 是否正常運作 |

| 按鈕與自動功能 | 說明 |
| --- | --- |
| 表態 | 對每個選項選擇「支持／保留／反對」，選後兩者時必須填理由，並可選擇匿名或具名；只有自己看得到，揭曉前可以重新表態 |
| 表態人數 | 討論串首則訊息會顯示已表態的人，但不顯示任何人的立場內容 |
| 揭曉結果 | 揭曉時發在討論串，只顯示各選項的支持／保留／反對人數與 AI 整理的重點，不顯示理由原文和任何人的名字 |
| 看表決紀錄 | 揭曉結果下方的按鈕；按下後 bot 會私訊完整表決紀錄給你，包含各選項的人數與每則保留／反對理由的原文（匿名者顯示「匿名」，具名者顯示名字）。只有已揭曉的決定能看；收不到私訊時，請到 Discord 的隱私設定允許伺服器成員私訊 |
| AI 整理 | 揭曉時，AI 會把保留與反對意見整理成重點，直接放進揭曉結果並標示「AI 整理」（不經人工確認，成員可按「看表決紀錄」對照原文）；AI 失敗或逾時會顯示「AI 整理暫時無法使用」；AI 不會收到任何人的名字 |

## 測試

`pytest`

執行 12 個 AI prompt 案例（會呼叫設定的 Anthropic 模型並產生 API 費用）：

`python tests/prompt_suite/run_suite.py`

結果預設寫入 `tests/prompt_suite/results/latest.json`。程式會檢查輸出數量和禁止詞；摘要是否涵蓋每個案例的預期重點仍需人工核對。

## 專案結構

`teamsync/` 內分為 `db/`（資料存取）、`cogs/`（slash command）、`ui/`（按鈕與顯示）、`ai/`（AI 整理）、`records/`（決策紀錄）。

## 範例
1. 使用 `/decide` 建立一個決定 <br>
   <img width="697" height="344" alt="image" src="https://github.com/user-attachments/assets/de83589c-f836-4637-8891-c72b3410e4f0" />
2. 點按「表態」按鈕並表態 <br>
   <img width="713" height="458" alt="image" src="https://github.com/user-attachments/assets/179732ba-a5d6-4c60-b52c-d47c610ae9ca" />
3. 若選擇「保留」或「反對」，輸入保留或反對的理由 <br>
   <img width="575" height="613" alt="image" src="https://github.com/user-attachments/assets/e58b2c4b-5e55-447b-a918-847bad48647b" />
4. 填寫完畢 <br>
   <img width="680" height="250" alt="image" src="https://github.com/user-attachments/assets/fcf5cb7d-af67-4e7e-a367-3a5b37892e1e" />
5. 使用 `/reveal` 揭曉決定 <br>
   <img width="475" height="388" alt="image" src="https://github.com/user-attachments/assets/fadfd7a0-e433-4dce-a041-f975916bd10b" />
6. 點擊 `看表決紀錄` ，bot 會以私訊方式提供表決意見原文（匿名的意見會顯示匿名） <br>
   <img width="472" height="313" alt="image" src="https://github.com/user-attachments/assets/c727ab52-9dc8-4177-9ca4-db8a04b22dc8" />
7. 使用 `/conclude` 記錄最終決定，bot 會產生可貼進 DECISIONS.md 的紀錄 <br>
   <img width="692" height="235" alt="image" src="https://github.com/user-attachments/assets/ab0c37c7-5e90-4b47-93f9-fe6711f4fcee" />
