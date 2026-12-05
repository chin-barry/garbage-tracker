"""垃圾車位置記錄測試（只記錄，不通知）

每次執行：
1. 從臺中市 API 說明文件自動找出「垃圾及資源回收車動態資訊」的資料網址
2. 抓全部車輛位置，挑出指定車號
3. 把結果加到 log.csv；連線失敗也會記下原因

用 log.csv 回答三個問題：
- 國外機器（GitHub）連不連得到臺中的伺服器
- 車輛位置實際多久更新一次（看 record_time 欄）
- GitHub 排程實際延遲多少（看 run_time 欄）
"""

import csv
import json
import os
import re
import urllib.request
from datetime import datetime, timedelta, timezone

CAR = os.environ.get("CAR", "KEL-0262")
SPEC_URL = "https://datacenter.taichung.gov.tw/swagger/yaml/387150000I"
BASE = "https://datacenter.taichung.gov.tw"
LOG = "log.csv"
DEBUG = "debug.txt"
TW = timezone(timedelta(hours=8))
FIELDS = ["run_time", "status", "car", "lineid", "record_time", "location", "X", "Y", "speed", "note"]


def now():
    return datetime.now(TW).strftime("%Y-%m-%d %H:%M:%S")


def get(url):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 garbage-tracker-test"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read().decode("utf-8-sig", errors="replace")


def find_data_url(spec):
    """在 YAML 說明文件裡找出描述含「動態」的那條 API 路徑。"""
    current = None
    for line in spec.splitlines():
        m = re.match(r"^\s{2}['\"]?(/[^'\":\s]+)['\"]?:\s*$", line)
        if m:
            current = m.group(1)
            continue
        if current and "動態" in line:
            return BASE + current if current.startswith("/") else current
    return None


def norm(s):
    return re.sub(r"[^0-9A-Za-z]", "", str(s or "")).upper()


def records(data):
    """資料可能是 list，也可能包在 dict 裡，都攤平成 list。"""
    if isinstance(data, list):
        return data
    if isinstance(data, dict):
        for v in data.values():
            if isinstance(v, list):
                return v
    return []


def pick(rec, *keys):
    lower = {k.lower(): v for k, v in rec.items()}
    for k in keys:
        if k.lower() in lower:
            return lower[k.lower()]
    return ""


def write(row):
    new = not os.path.exists(LOG)
    with open(LOG, "a", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        if new:
            w.writeheader()
        w.writerow({k: row.get(k, "") for k in FIELDS})


def main():
    run_time = now()
    data_url = os.environ.get("DATA_URL") or None
    try:
        if not data_url:
            spec = get(SPEC_URL)
            data_url = find_data_url(spec)
            if not data_url:
                with open(DEBUG, "w", encoding="utf-8") as f:
                    f.write(spec[:20000])
                write({"run_time": run_time, "status": "找不到資料網址", "note": "說明文件已存到 debug.txt"})
                return
        raw = get(data_url)
    except Exception as e:  # 連線失敗也要留下紀錄，這本身就是測試結果
        write({"run_time": run_time, "status": "連線失敗", "note": f"{type(e).__name__}: {e}"[:300]})
        return

    try:
        recs = records(json.loads(raw))
    except Exception as e:
        with open(DEBUG, "w", encoding="utf-8") as f:
            f.write(raw[:20000])
        write({"run_time": run_time, "status": "資料格式看不懂", "note": f"{e}; 原始資料存到 debug.txt"})
        return

    mine = [r for r in recs if norm(pick(r, "car", "car_licence")) == norm(CAR)]
    if not mine:
        sample = ", ".join(sorted({str(pick(r, "car")) for r in recs})[:15])
        write({"run_time": run_time, "status": "沒看到這台車",
               "note": f"共 {len(recs)} 台在線；範例車號：{sample}；來源 {data_url}"})
        return

    for r in mine:
        write({
            "run_time": run_time,
            "status": "OK",
            "car": pick(r, "car"),
            "lineid": pick(r, "lineid", "linid"),
            "record_time": pick(r, "time"),
            "location": pick(r, "location"),
            "X": pick(r, "X", "longitude", "lon"),
            "Y": pick(r, "Y", "latitude", "lat"),
            "speed": pick(r, "SpeedValue", "speed"),
            "note": f"共 {len(recs)} 台在線",
        })


if __name__ == "__main__":
    main()
