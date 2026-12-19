"""Optional refresh from CCDC's public history table. No network on application startup."""

import time
from io import StringIO
from pathlib import Path

import pandas as pd
import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

ROOT = Path(__file__).resolve().parent
URL = "https://yield.chinabond.com.cn/cbweb-pbc-web/pbc/historyQuery"


def download(end="2026-12-18"):
    session = requests.Session()
    session.mount(
        "https://",
        HTTPAdapter(max_retries=Retry(total=3, backoff_factor=2, status_forcelist=(429, 502, 503, 504))),
    )
    tables = []
    cache = ROOT / "raw"
    cache.mkdir(exist_ok=True)
    for year in range(2006, int(end[:4]) + 1):
        until = min(end, f"{year}-12-31")
        path = cache / (until + ".html")
        if not path.exists():
            r = session.get(
                URL,
                params={
                    "startDate": f"{year}-01-01",
                    "endDate": until,
                    "gjqx": 0,
                    "qxId": "hzsylqx",
                    "locale": "cn_ZH",
                },
                timeout=30,
            )
            r.raise_for_status()
            s = r.content.decode("utf8")
            if "中债国债收益率曲线</td>" not in s:
                raise ValueError((year, s[:100]))
            path.write_text(s, encoding="utf8")
            time.sleep(1)
        table = pd.read_html(StringIO(path.read_text(encoding="utf8")), header=0)[-1]
        rows = table.loc[table["曲线名称"] == "中债国债收益率曲线"].drop(columns=["曲线名称"])
        assert rows.columns.tolist() == [
            "日期",
            "3月",
            "6月",
            "1年",
            "3年",
            "5年",
            "7年",
            "10年",
            "30年",
        ]
        assert rows["日期"].between(f"{year}-01-01", until).all()
        print(year, len(rows), rows.isna().sum().sum())
        tables.append(rows)
    curve = pd.concat(tables).sort_values("日期").set_index("日期").apply(pd.to_numeric, errors="coerce")
    assert curve.index.is_unique
    curve = curve.dropna()
    assert ((curve > 0) & (curve < 12)).all().all()
    curve.to_csv(ROOT / "curve.csv", float_format="%.4f")
    print(curve.shape, curve.iloc[[0, -1]])


if __name__ == "__main__":
    download()
