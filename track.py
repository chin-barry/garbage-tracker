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
import ssl
import urllib.request
from datetime import datetime, timedelta, timezone

CAR = os.environ.get("CAR", "KEL-0262")
# 舊網域 datacenter.taichung.gov.tw 已經查不到（DNS 不存在），改由國家開放資料平臺查出新網址
META_URL = "https://data.gov.tw/api/v2/rest/dataset/83558"
LOG = "log.csv"
DEBUG = "debug.txt"
TW = timezone(timedelta(hours=8))
FIELDS = ["run_time", "status", "car", "lineid", "record_time", "location", "X", "Y", "speed", "note"]


def now():
    return datetime.now(TW).strftime("%Y-%m-%d %H:%M:%S")


# Python 3.13+ 預設開啟 VERIFY_X509_STRICT，臺中市府憑證缺 Subject Key Identifier 會被擋。
# 只關掉「嚴格模式」，憑證鏈與主機名稱仍照常驗證。
SSL_CTX = ssl.create_default_context()
SSL_CTX.verify_flags &= ~getattr(ssl, "VERIFY_X509_STRICT", 0)


def get(url):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 garbage-tracker-test"})
    with urllib.request.urlopen(req, timeout=30, context=SSL_CTX) as r:
        return r.read().decode("utf-8-sig", errors="replace")


def find_data_urls(meta):
    """從資料集說明裡挑出所有下載網址，新網域、JSON 排前面。"""
    urls = []
    # 正規做法：解析 JSON，取 distribution[].resourceDownloadUrl
    try:
        for d in json.loads(meta).get("result", {}).get("distribution", []):
            if d.get("resourceDownloadUrl"):
                urls.append(d["resourceDownloadUrl"])
    except (ValueError, AttributeError):
        pass
    # 備援：JSON 會把 / 跳脫成 \/，先還原再用正規表示式撈
    urls += re.findall(r"https?://[^\s\"'<>;,\\]+", meta.replace("\\/", "/"))
    urls = [u for u in dict.fromkeys(urls) if "taichung.gov.tw" in u and "swagger/yaml" not in u
            and "api-docs" not in u]
    urls.sort(key=lambda u: ("newdatacenter" not in u, "json" not in u.lower()))
    return urls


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
    if os.environ.get("DATA_URL"):
        candidates = [os.environ["DATA_URL"]]
    else:
        try:
            meta = get(META_URL)
        except Exception as e:
            write({"run_time": run_time, "status": "查不到資料網址", "note": f"data.gov.tw: {type(e).__name__}: {e}"[:300]})
            return
        candidates = find_data_urls(meta)
        if not candidates:
            with open(DEBUG, "w", encoding="utf-8") as f:
                f.write(meta[:20000])
            write({"run_time": run_time, "status": "找不到資料網址", "note": "資料集說明已存到 debug.txt"})
            return

    # 每個候選網址都試，記下哪個成功、哪個失敗
    errors, recs, data_url = [], None, None
    for url in candidates[:6]:
        try:
            raw = get(url)
            parsed = records(json.loads(raw))
            if parsed:
                recs, data_url = parsed, url
                break
            errors.append(f"{url} → 空資料")
        except Exception as e:
            errors.append(f"{url} → {type(e).__name__}: {e}"[:200])
    with open(DEBUG, "w", encoding="utf-8") as f:
        f.write("候選網址：\n" + "\n".join(candidates) + "\n\n失敗紀錄：\n" + "\n".join(errors))
    if recs is None:
        write({"run_time": run_time, "status": "連線失敗", "note": " | ".join(errors)[:500]})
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
