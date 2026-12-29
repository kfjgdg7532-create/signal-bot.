import os
import requests
import pandas as pd
import yfinance as yf

TG_TOKEN = os.environ["TG_TOKEN"].strip()
TG_CHAT = os.environ["TG_CHAT"].strip()
PAIRS = [("GC=F", "SI=F"), ("SI=F", "GC=F"), ("NQ=F", "ES=F"), ("ES=F", "NQ=F")]
RR = 2.0
SEEN_FILE = "seen.txt"
seen = set(open(SEEN_FILE).read().splitlines()) if os.path.exists(SEEN_FILE) else set()

def notify(msg):
    print(msg)
    r = requests.get(f"https://api.telegram.org/bot{TG_TOKEN}/sendMessage",
                     params={"chat_id": TG_CHAT, "text": msg}, timeout=10)
    if not r.ok:
        raise SystemExit(f"telegram error {r.status_code}")

def get(symbol, interval, period):
    d = yf.download(symbol, interval=interval, period=period, auto_adjust=True, progress=False)
    if isinstance(d.columns, pd.MultiIndex):
        d.columns = [c[0] for c in d.columns]
    return d.dropna().iloc[:-1]

def find_zones(d):
    zones = []
    avg = (d["Close"] - d["Open"]).abs().rolling(20).mean()
    for i in range(21, len(d)):
        a, b, c = d.iloc[i-2], d.iloc[i-1], d.iloc[i]
        found = []
        if c["Low"] > a["High"]:
            found.append(("buy", a["High"], c["Low"]))
        if c["High"] < a["Low"]:
            found.append(("sell", c["High"], a["Low"]))
        strong = abs(c["Close"] - c["Open"]) > 1.5 * avg.iloc[i-1]
        if strong and b["Close"] < b["Open"] and c["Close"] > b["High"]:
            found.append(("buy", b["Low"], b["High"]))
        if strong and b["Close"] > b["Open"] and c["Close"] < b["Low"]:
            found.append(("sell", b["Low"], b["High"]))
        later = d["Close"].iloc[i+1:]
        for side, lo, hi in found:
            broken = (later < lo).any() if side == "buy" else (later > hi).any()
            if not broken:
                zones.append((side, lo, hi))
    return zones

def htf_zones(symbol):
    h1 = get(symbol, "60m", "60d")
    h4 = h1.resample("4h").agg({"Open": "first", "High": "max", "Low": "min", "Close": "last"}).dropna()
    return find_zones(h1) + find_zones(h4)

def swings(s, kind, n=3):
    out = []
    for i in range(n, len(s) - n):
        w = s.iloc[i-n:i+n+1]
        if s.iloc[i] == (w.max() if kind == "high" else w.min()):
            out.append(i)
    return out

def check(s1, s2):
    a, b = get(s1, "5m", "5d"), get(s2, "5m", "5d")
    idx = a.index.intersection(b.index)
    a, b = a.loc[idx], b.loc[idx]
    zones = htf_zones(s1)
    for side in ("sell", "buy"):
        col, other = ("High", "Low") if side == "sell" else ("Low", "High")
        kind, opp = ("high", "low") if side == "sell" else ("low", "high")
        sign = 1 if side == "sell" else -1
        pts = swings(a[col], kind)
        if len(pts) < 2:
            continue
        p, s = pts[-2], pts[-1]
        def ext(x):
            w = b[col].iloc[max(0, x-3):x+4]
            return w.max() if side == "sell" else w.min()
        a_made = sign * (a[col].iloc[s] - a[col].iloc[p]) > 0
        b_made = sign * (ext(s) - ext(p)) > 0
        if a_made == b_made:
            continue
        stop = a[col].iloc[s]
        if not any(z == side and lo <= stop <= hi for z, lo, hi in zones):
            continue
        before = [i for i in swings(a[other], opp) if i < s]
        if not before:
            continue
        level = a[other].iloc[before[-1]]
        after = a.iloc[s+1:]
        if (sign * (after[col] - stop) > 0).any():
            continue
        broke = after[sign * (level - after["Close"]) > 0]
        if broke.empty:
            continue
        later = a.loc[a.index > broke.index[0]]
        touched = later[sign * (later[col] - level) >= 0]
        if touched.empty:
            continue
        t = touched.index[0]
        if t < a.index[-3]:
            continue
        key = f"{s1}|{side}|{a.index[s]}"
        if key in seen:
            continue
        target = level - sign * RR * abs(stop - level)
        word = "بيع" if side == "sell" else "شراء"
        notify(f"إشارة {word} {s1}\nالوقت: {t}\nالدخول: {level:.2f}\nالستوب: {stop:.2f}\nالهدف: {target:.2f}\n\nللوسيط: خذ إغلاق شمعة 5 دقائق {a.index[-1].tz_convert('Asia/Baghdad'):%H:%M} وأضف:\nدخول {level - a['Close'].iloc[-1]:+.2f}\nستوب {stop - a['Close'].iloc[-1]:+.2f}\nهدف {target - a['Close'].iloc[-1]:+.2f}")
        seen.add(key)
        with open(SEEN_FILE, "a") as f:
            f.write(key + "\n")
for s1, s2 in PAIRS:
    try:
        check(s1, s2)
    except Exception as e:
        print("error", s1, e)
print("done")
