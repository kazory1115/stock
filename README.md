# 股票追蹤工具（stock.py）

這是給上班族快速看盤的 CLI 工具。  
支援：多檔查詢、清單模式、盤中/盤後、漲跌顏色、設定檔。

---

## 1. 初始化（第一次必做）

```bash
python stock.py --init-config
```

會產生 `config.json`，你可以依需求調整。

---

## 2. 安裝依賴

此工具需要 `wcwidth` 來修正中文字對齊：

```bash
pip install wcwidth
```

---

## 3. 一鍵建立 watchlist.txt

你可以直接建立 `watchlist.txt`，內容以逗號或換行分隔：

```bash
echo 2330,0050,2317 > watchlist.txt
```

或使用互動模式輸入：

```bash
python stock.py
> 2330,0050
```

---

## 4. 基本使用

### 直接查詢股票

```bash
python stock.py -s 2330,0050
```

### 進入互動模式

```bash
python stock.py
```

進入後你可以：
- 直接輸入 `2330,0050` → 立即開始刷新
- 或輸入指令操作

---

## 5. 互動指令

| 指令 | 說明 |
|------|------|
| `list` | 讀取 `watchlist.txt` 並顯示 |
| `start` | 讀取 `watchlist.txt` 並開始刷新 |
| `add 2330,0050` | 加入股票到目前清單 |
| `del 2330` | 從目前清單移除股票 |
| `exit` | 離開程式 |

> 刷新中按 `Ctrl + C` 會回到輸入模式

---

## 6. watchlist.txt

你可以建立 `watchlist.txt`，內容範例：

```
2330,0050,2317
```

系統會以逗號或換行解析。

---

## 7. 設定檔（config.json）

範例：

```json
{
  "watchlist": "watchlist.txt",
  "refresh": 10,
  "batch_size": 50,
  "detail": false,
  "auto_refresh": true,
  "use_color": true,
  "color_mode": "tw",
  "columns": ["code","name","price","change","change_pct","volume_lots","status","quote_time"]
}
```

### 欄位說明

- `refresh`：刷新秒數（0 表示不自動刷新）
- `batch_size`：單次查詢上限
- `auto_refresh`：是否自動刷新
- `use_color`：是否顯示顏色
- `color_mode`：`tw` = 紅漲綠跌，`us` = 綠漲紅跌
- `columns`：輸出欄位順序與顯示項目

---

## 8. 顯示欄位說明

| 欄位 | 說明 |
|------|------|
| 代碼 | 股票代碼 |
| 名稱 | 股票名稱 |
| 現價 | 最新成交價 |
| 漲跌 | 現價 - 昨收 |
| 漲跌% | 漲跌百分比 |
| 成交量(張) | 當日成交張數 |
| 狀態 | 盤中 / 盤後 |
| 時間 | 報價時間 |

---

## 9. 顏色顯示

- 漲 > 0：紅色  
- 跌 < 0：綠色  
- 平盤：黃色  

若不想顯示顏色：

```bash
set NO_COLOR=1
```

---

## 10. 常見用法範例

### 進入互動模式，直接輸入代碼
```
python stock.py
> 2330,0050
```

### 直接跑清單
```
python stock.py
> start
```

---

## 11. 離開方式

- 刷新中：`Ctrl + C`
- 輸入模式：`exit`

---

## 12. 常見問題排查

### 1) SSL 憑證錯誤（CERTIFICATE_VERIFY_FAILED）
這通常是公司代理或憑證鏈問題。工具會自動偵測並退到 `verify=False` 重試。  
若仍失敗，請確認公司代理是否阻擋或需要安裝根憑證。

### 2) 查無資料
可能原因：
- 代碼錯誤或不存在  
- 上市/上櫃未自動偵測成功  
- 可改用 `tse:2330` 或 `otc:6488` 指定交易所  

### 3) 沒有顏色
顏色只會在「終端機」顯示，若導出到檔案會自動關閉。  
也可以手動關閉：

```bash
set NO_COLOR=1
```

---

## 13. Windows / Linux 差異

| 項目 | Windows | Linux/macOS |
|------|---------|-------------|
| 清除畫面 | `cls` | `clear` |
| 設定環境變數 | `set NO_COLOR=1` | `export NO_COLOR=1` |

---

## 14. FAQ

### 為什麼盤後還顯示盤中？
API 回傳的 `t` 欄位若仍有值，工具會判斷為盤中。  
若你想強制以時間判斷，我可以改成「看台灣時間 13:30 後視為盤後」。

### 為什麼偶爾顯示 0 或沒有成交？
盤中某些時段 API 可能短暫回傳空值，會顯示 0。  
通常下一次刷新就會回復正常。
