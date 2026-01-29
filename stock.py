import argparse
from email import header
import os
import re
import sys
import time
from datetime import datetime

import requests
from requests.exceptions import SSLError
from urllib3.exceptions import InsecureRequestWarning
from wcwidth import wcswidth

API_BASE = "https://mis.twse.com.tw/stock/api/getStockInfo.jsp"
INDEX_URL = "https://mis.twse.com.tw/stock/index.jsp"
DEFAULT_WATCHLIST = "watchlist.txt"
DEFAULT_BATCH_SIZE = 50
DEFAULT_REFRESH = 10
DEFAULT_CONFIG = "config.json"
DEFAULT_COLUMNS = [
    "code",
    "name",
    "price",
    "change",
    "change_pct",
    "volume_lots",
    "status",
    "quote_time",
]

ANSI_RE = re.compile(r"\x1b\[[0-9;]*m")
COLOR_GREEN = "\x1b[32m"
COLOR_RED = "\x1b[31m"
COLOR_YELLOW = "\x1b[33m"
COLOR_RESET = "\x1b[0m"


def is_color_enabled(use_color):
    if not use_color:
        return False
    return sys.stdout.isatty() and os.environ.get("NO_COLOR") is None


def safe_float(value):
    try:
        return float(value) if value not in ["-", "", None] else 0.0
    except ValueError:
        return 0.0


def safe_int(value):
    try:
        return int(value) if value not in ["-", "", None] else 0
    except ValueError:
        return 0


def pick_price(stock_data):
    last = stock_data.get("z")
    if last and last != "-":
        return safe_float(last)

    for key in ["b", "a"]:
        levels = (stock_data.get(key) or "").split("_")
        for p in levels:
            if p and p != "-":
                return safe_float(p)

    return 0.0


def build_ex_ch(codes):
    ex_ch_list = []
    for raw_code in codes:
        ex, code = split_ex(raw_code)
        if not code:
            continue
        if ex:
            ex_ch_list.append(f"{ex}_{code}.tw")
        else:
            ex_ch_list.append(f"tse_{code}.tw")
            ex_ch_list.append(f"otc_{code}.tw")
    return ex_ch_list


def chunk_list(items, size):
    for i in range(0, len(items), size):
        yield items[i : i + size]


def warmup_session(session, verify_ssl):
    headers = {"User-Agent": "Mozilla/5.0", "Accept-Language": "zh-TW,zh;q=0.9,en-US;q=0.8"}
    try:
        session.get(INDEX_URL, headers=headers, timeout=10, verify=verify_ssl)
    except requests.RequestException:
        return


def fetch_batch(ex_ch_list, session, verify_ssl):
    params = {
        "ex_ch": "|".join(ex_ch_list),
        "json": "1",
        "delay": "0",
        "_": str(int(time.time() * 1000)),
    }
    headers = {
        "User-Agent": "Mozilla/5.0",
        "Accept-Language": "zh-TW,zh;q=0.9,en-US;q=0.8",
    }
    last_err = None
    for _ in range(2):
        try:
            resp = session.get(
                API_BASE, params=params, headers=headers, timeout=10, verify=verify_ssl
            )
            resp.raise_for_status()
            data = resp.json()
        except SSLError as exc:
            last_err = f"連線失敗: {exc}"
            continue
        except requests.RequestException as exc:
            last_err = f"連線失敗: {exc}"
            continue

        rtcode = data.get("rtcode")
        if rtcode and rtcode != "0000":
            return None, f"API 錯誤 {rtcode}: {data.get('rtmessage', '-')}"

        if data.get("msgArray") is not None:
            return data, None

        user_delay = safe_int(data.get("userDelay"))
        time.sleep(min(user_delay / 1000, 1.0))

    return None, last_err or "API 回應不完整（缺少 msgArray）"


def fetch_all(codes, session, batch_size, verify_ssl):
    ex_ch_list = build_ex_ch(codes)
    result_map = {}
    errors = []
    for batch in chunk_list(ex_ch_list, batch_size):
        data, err = fetch_batch(batch, session, verify_ssl)
        if err:
            errors.append(err)
            continue
        for item in data.get("msgArray", []) or []:
            ex = item.get("ex")
            code = item.get("c")
            if not ex or not code:
                continue
            result_map[(ex, code)] = item
    return result_map, errors


def parse_stock(stock_data, code, ex):
    current_price = pick_price(stock_data)
    previous_close = safe_float(stock_data.get("y"))
    price_change = current_price - previous_close
    price_change_percentage = (price_change / previous_close * 100) if previous_close else 0

    tlong = safe_int(stock_data.get("tlong"))
    quote_time = (
        datetime.fromtimestamp(tlong / 1000).strftime("%Y-%m-%d %H:%M:%S")
        if tlong
        else "-"
    )

    volume_shares = safe_int(stock_data.get("v"))
    volume_lots = volume_shares / 1000 if volume_shares else 0
    if stock_data.get("t") and stock_data.get("t") != "-":
        status = "盤中"
    else:
        status = "盤後"

    return {
        "ex": ex,
        "code": stock_data.get("c") or code,
        "name": stock_data.get("n") or "-",
        "price": current_price,
        "change": price_change,
        "change_pct": price_change_percentage,
        "open": safe_float(stock_data.get("o")),
        "high": safe_float(stock_data.get("h")),
        "low": safe_float(stock_data.get("l")),
        "prev_close": previous_close,
        "volume_lots": volume_lots,
        "quote_time": quote_time,
        "status": status,
    }


def format_change(value):
    sign = "+" if value > 0 else ""
    return f"{sign}{value:.2f}"


def format_change_pct(value):
    sign = "+" if value > 0 else ""
    return f"{sign}{value:.2f}%"


def format_volume_lots(value):
    if value >= 100000:
        return f"{value/1000:.1f}萬"
    if value >= 10000:
        return f"{value/1000:.2f}萬"
    return f"{value:.0f}"


def colorize_change(text, value, enable_color, color_mode):
    if not enable_color:
        return text
    if color_mode == "tw":
        up_color = COLOR_RED
        down_color = COLOR_GREEN
    else:
        up_color = COLOR_GREEN
        down_color = COLOR_RED
    if value > 0:
        return f"{up_color}{text}{COLOR_RESET}"
    if value < 0:
        return f"{down_color}{text}{COLOR_RESET}"
    return f"{COLOR_YELLOW}{text}{COLOR_RESET}"


def build_column_defs(enable_color, color_mode):
    return {
        "code": ("代碼", 6, "l", lambda it: f"{it['code']}"),
        "name": ("名稱", 12, "l", lambda it: f"{it['name']}"),
        "price": ("現價", 8, "r", lambda it: f"{it['price']:.2f}"),
        "change": (
            "漲跌",
            8,
            "r",
            lambda it: colorize_change(
                format_change(it["change"]), it["change"], enable_color, color_mode
            ),
        ),
        "change_pct": (
            "漲跌%",
            8,
            "r",
            lambda it: colorize_change(
                format_change_pct(it["change_pct"]),
                it["change_pct"],
                enable_color,
                color_mode,
            ),
        ),
        "volume_lots": ("成交量(張)", 12, "r", lambda it: f"{format_volume_lots(it['volume_lots'])}"),
        "status": ("狀態", 6, "l", lambda it: f"{it['status']}"),
        "quote_time": ("時間", 19, "l", lambda it: f"{it['quote_time']}"),
    }


def print_table(items, columns, enable_color, color_mode):
    if not items:
        print("沒有可顯示的資料。")
        return

    column_defs = build_column_defs(enable_color, color_mode)
    cols = [c for c in columns if c in column_defs]
    if not cols:
        cols = DEFAULT_COLUMNS

    def pad(text, width, align):
        s = str(text)
        plain = ANSI_RE.sub("", s)
        display = wcswidth(plain)
        if display < 0:
            display = len(plain)
        if display >= width:
            return s
        pad_len = width - display
        if align == "r":
            return (" " * pad_len) + s
        return s + (" " * pad_len)

    header = " ".join(
        pad(column_defs[c][0], column_defs[c][1], column_defs[c][2]) for c in cols
    )
    print(header)
    print("-" * (len(header) + 20))
    for it in items:
        print(
            " ".join(
                pad(column_defs[c][3](it), column_defs[c][1], column_defs[c][2]) for c in cols
            )
        )


def print_detail(items):
    for it in items:
        print("=" * 60)
        print(f"{it['code']} {it['name']} ({it['ex']})  狀態: {it['status']}")
        print(
            f"現價: {it['price']:.2f}  漲跌: {format_change(it['change'])}  "
            f"漲跌%: {format_change_pct(it['change_pct'])}"
        )
        print(f"開盤: {it['open']:.2f}  最高: {it['high']:.2f}  最低: {it['low']:.2f}")
        print(f"昨收: {it['prev_close']:.2f}  成交量(張): {format_volume_lots(it['volume_lots'])}")
        print(f"時間: {it['quote_time']}")
    if items:
        print("=" * 60)


def load_watchlist(path):
    if not os.path.exists(path):
        return []
    try:
        with open(path, "r", encoding="utf-8") as f:
            raw = f.read()
    except OSError:
        return []
    return parse_codes(raw)


def load_config(path):
    if not os.path.exists(path):
        return {}
    try:
        with open(path, "r", encoding="utf-8") as f:
            import json

            return json.load(f)
    except (OSError, ValueError):
        return {}


def init_config(path):
    data = {
        "watchlist": DEFAULT_WATCHLIST,
        "refresh": DEFAULT_REFRESH,
        "batch_size": DEFAULT_BATCH_SIZE,
        "detail": False,
        "auto_refresh": True,
        "use_color": True,
        "color_mode": "tw",
        "columns": DEFAULT_COLUMNS,
    }
    try:
        with open(path, "w", encoding="utf-8") as f:
            import json

            json.dump(data, f, ensure_ascii=False, indent=2)
        return True
    except OSError:
        return False


def parse_codes(text):
    text = text.replace("\n", ",").replace(" ", ",")
    codes = [c.strip() for c in text.split(",") if c.strip()]
    return codes


def split_ex(code):
    if ":" in code:
        ex, real_code = code.split(":", 1)
        ex = ex.strip().lower()
        real_code = real_code.strip()
        if ex in ["tse", "otc"] and real_code:
            return ex, real_code
    return None, code.strip()


def query_stocks(codes, session, batch_size, verify_ssl):
    result_map, errors = fetch_all(codes, session, batch_size, verify_ssl)

    items = []
    for raw_code in codes:
        ex, code = split_ex(raw_code)
        if not code:
            continue
        if ex:
            data = result_map.get((ex, code))
        else:
            data = result_map.get(("tse", code)) or result_map.get(("otc", code))
            ex = data.get("ex") if data else None
        if not data:
            errors.append(f"{code} 查無資料（tse/otc）")
            continue
        items.append(parse_stock(data, code, ex or "-"))

    return items, errors


def is_ssl_error(message):
    return "SSLError" in message or "CERTIFICATE_VERIFY_FAILED" in message


def run_once(codes, detail, batch_size, verify_ssl, columns, use_color, color_mode):
    with requests.Session() as session:
        warmup_session(session, verify_ssl)
        items, errors = query_stocks(codes, session, batch_size, verify_ssl)

        if verify_ssl and any(is_ssl_error(err) for err in errors):
            requests.packages.urllib3.disable_warnings(category=InsecureRequestWarning)
            warmup_session(session, False)
            items, errors = query_stocks(codes, session, batch_size, False)
    items.sort(key=lambda x: (x["code"], x["ex"]))
    if detail:
        print_detail(items)
    else:
        print_table(items, columns, is_color_enabled(use_color), color_mode)
    for err in errors:
        print(f"⚠ {err}")


def parse_args(argv):
    parser = argparse.ArgumentParser(description="上班族友善的股票追蹤工具")
    parser.add_argument("-s", "--stocks", help="股票代碼（逗號分隔），可用 tse:2330/otc:6488")
    parser.add_argument("-w", "--watchlist", help="自選股清單檔案")
    parser.add_argument("-r", "--refresh", type=int, help="自動刷新秒數（0 不刷新）")
    parser.add_argument("--detail", action="store_true", help="顯示詳細資訊")
    parser.add_argument("--batch-size", type=int, help="單次查詢筆數上限")
    parser.add_argument("--config", default=DEFAULT_CONFIG, help="設定檔路徑")
    parser.add_argument("--init-config", action="store_true", help="建立設定檔模板")
    return parser.parse_args(argv)


def interactive_loop(verify_ssl, refresh, batch_size, columns, watchlist_path, detail, use_color, color_mode):
    print("請輸入股票代碼（逗號分隔）開始查詢，或輸入指令。")
    print("指令：list | start | add 2330 | del 2330 | exit")
    current_codes = []

    def start_refresh(codes_to_run):
        if not codes_to_run:
            print("清單是空的，無法開始。")
            return
        if refresh > 0:
            print(f"開始自動刷新（每 {refresh} 秒），按 Ctrl+C 返回輸入。")
            try:
                while True:
                    os.system("cls" if os.name == "nt" else "clear")
                    run_once(
                        codes_to_run,
                        detail=detail,
                        batch_size=batch_size,
                        verify_ssl=verify_ssl,
                        columns=columns,
                        use_color=use_color,
                        color_mode=color_mode,
                    )
                    time.sleep(refresh)
            except KeyboardInterrupt:
                print("\n回到輸入模式。")
        else:
            run_once(
                codes_to_run,
                detail=detail,
                batch_size=batch_size,
                verify_ssl=verify_ssl,
                columns=columns,
                use_color=use_color,
                color_mode=color_mode,
            )

    while True:
        raw = input("> ").strip()
        if raw.lower() == "exit":
            break
        if raw.lower() == "list":
            current_codes = load_watchlist(watchlist_path)
            if not current_codes:
                print(f"找不到 {watchlist_path} 或內容為空。")
            else:
                print(f"已載入：{', '.join(current_codes)}")
            continue
        if raw.lower() == "start":
            current_codes = load_watchlist(watchlist_path)
            if not current_codes:
                print(f"找不到 {watchlist_path} 或內容為空。")
                continue
            print(f"已載入：{', '.join(current_codes)}")
            start_refresh(current_codes)
            continue
        if raw.lower().startswith("add "):
            added = parse_codes(raw[4:])
            if not added:
                print("請提供股票代碼。")
                continue
            current_set = set(current_codes)
            for code in added:
                current_set.add(code)
            current_codes = sorted(current_set)
            print(f"已加入：{', '.join(added)}")
            continue
        if raw.lower().startswith("del "):
            removed = parse_codes(raw[4:])
            if not removed:
                print("請提供股票代碼。")
                continue
            current_codes = [c for c in current_codes if c not in set(removed)]
            print(f"已移除：{', '.join(removed)}")
            continue

        current_codes = parse_codes(raw)
        if not current_codes:
            print("請輸入股票代碼或指令。")
            continue
        start_refresh(current_codes)


def resolve_settings(args, config):
    watchlist_path = args.watchlist or config.get("watchlist") or DEFAULT_WATCHLIST
    refresh = args.refresh if args.refresh is not None else config.get("refresh", DEFAULT_REFRESH)
    batch_size = args.batch_size if args.batch_size is not None else config.get(
        "batch_size", DEFAULT_BATCH_SIZE
    )
    detail = args.detail or bool(config.get("detail", False))
    auto_refresh = bool(config.get("auto_refresh", True))
    use_color = bool(config.get("use_color", True))
    color_mode = config.get("color_mode", "tw")
    columns = config.get("columns", DEFAULT_COLUMNS)
    return watchlist_path, refresh, batch_size, detail, auto_refresh, use_color, color_mode, columns


def main(argv):
    args = parse_args(argv)
    if args.init_config:
        if init_config(args.config):
            print(f"已建立設定檔：{args.config}")
        else:
            print("建立設定檔失敗。")
        return

    config = load_config(args.config)
    watchlist_path, refresh, batch_size, detail, auto_refresh, use_color, color_mode, columns = resolve_settings(
        args, config
    )

    verify_ssl = True

    if args.stocks:
        codes = parse_codes(args.stocks)
    else:
        interactive_loop(verify_ssl, refresh, batch_size, columns, watchlist_path, detail, use_color, color_mode)
        return

    if auto_refresh and refresh > 0:
        while True:
            os.system("cls" if os.name == "nt" else "clear")
            run_once(
                codes,
                detail=detail,
                batch_size=batch_size,
                verify_ssl=verify_ssl,
                columns=columns,
                use_color=use_color,
                color_mode=color_mode,
            )
            time.sleep(refresh)
    else:
        run_once(
            codes,
            detail=detail,
            batch_size=batch_size,
            verify_ssl=verify_ssl,
            columns=columns,
            use_color=use_color,
            color_mode=color_mode,
        )


if __name__ == "__main__":
    main(sys.argv[1:])
