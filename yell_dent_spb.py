# -*- coding: utf-8 -*-
"""База стоматологий СПб с yell.ru (для лид-рассылки, приказ 065).
2GIS не отдаёт данные без API-ключа (JS-приложение) — yell.ru даёт полные телефоны.
"""
import re
import time
import csv
import urllib.parse

import requests
from bs4 import BeautifulSoup

HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120 Safari/537.36",
           "Accept-Language": "ru-RU,ru;q=0.9"}

BASE = "https://www.yell.ru"
CAT = "https://www.yell.ru/spb/top/stomatologii/"
MAX_CARDS = 40
out = "leads_stomatologii_spb.csv"

PHONE_RE = re.compile(r"(?:\+7|8)[\s\-()]*\d{3}[\s\-()]*\d{3}[\s\-()]*\d{2}[\s\-()]*\d{2}")


def get(url, tries=3):
    for i in range(tries):
        try:
            r = requests.get(url, headers=HEADERS, timeout=15)
            if r.status_code == 200:
                return r
        except Exception:
            pass
        time.sleep(2)
    return None


def clean_phone(p):
    return re.sub(r"[\s\-()]", "", p)


def card_urls():
    urls, page = [], 1
    while len(urls) < MAX_CARDS and page <= 3:
        u = CAT if page == 1 else CAT + f"?page={page}"
        r = get(u)
        if not r:
            break
        soup = BeautifulSoup(r.content, "html.parser")
        found = set()
        for a in soup.find_all("a", href=True):
            h = a["href"]
            if "/com/" in h:
                h = re.sub(r"\?.*$", "", h)
                if h.startswith("//"):
                    h = "https:" + h
                elif h.startswith("/"):
                    h = BASE + h
                found.add(h)
        new = [x for x in found if x not in urls]
        urls.extend(new)
        print(f"стр {page}: +{len(new)} карточек")
        if len(new) == 0:
            break
        page += 1
    return urls[:MAX_CARDS]


YELL_SUPPORT = "88493060310"


def parse_card(url):
    r = get(url)
    if not r:
        return None
    soup = BeautifulSoup(r.content, "html.parser")
    h1 = soup.find("h1")
    name = h1.get_text(strip=True) if h1 else ""
    # отсев страниц-отзывов
    if name.lower().startswith("отзывы о компании"):
        return None
    name = re.sub(r"Сеть$", "", name).strip()
    html = r.text
    # реальный номер клиники: первый полный (без масок), не равный номеру поддержки Yell
    phone = ""
    for m in PHONE_RE.findall(html):
        p = clean_phone(m)
        if "*" in p:
            continue
        if p == YELL_SUPPORT:
            continue
        phone = p
        break
    site = ""
    for a in soup.find_all("a", href=True):
        h = a["href"]
        if h.startswith("/go/?") and "url=" in h:
            q = urllib.parse.parse_qs(urllib.parse.urlparse("https:" + h if h.startswith("//") else h).query)
            if q.get("url"):
                site = q["url"][0]
                break
    if not site:
        ld = soup.find("script", type="application/ld+json")
        if ld and '"url"' in ld.string:
            mm = re.search(r'"url"\s*:\s*"([^"]+)"', ld.string)
            if mm:
                site = mm.group(1)
    if not name and not phone:
        return None
    return {"name": name, "phone": phone, "site": site, "url": url}


def main():
    urls = card_urls()
    print(f"карточек к парсингу: {len(urls)}")
    rows = []
    seen = set()
    for u in urls:
        c = parse_card(u)
        if not c:
            continue
        key = (c["name"].lower(), c["phone"])
        if key in seen:
            continue
        seen.add(key)
        rows.append(c)
        print(f"  {c['name'][:50]} | {c['phone']} | {c['site']}")
        time.sleep(0.4)
    with open(out, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["Название", "Телефон", "Сайт", "Ссылка"])
        for r in rows:
            w.writerow([r["name"], r["phone"], r["site"], r["url"]])
    print(f"ИТОГО: {len(rows)} стоматологий, сохранено в {out}")


if __name__ == "__main__":
    main()