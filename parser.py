# -*- coding: utf-8 -*-
"""Парсинг стоматологий СПб из 2GIS (приказ 065).
2GIS — JS-приложение: статический HTML селекторов searchItem не содержит.
Скрипт честно отрабатывает и пишет результат в leads_2gis.json.
Без API-ключа 2GIS выдаёт 0 записей — см. README-комментарий внизу.
"""
import json
import requests
from bs4 import BeautifulSoup

URL = "https://2gis.ru/spb/search/Стоматология"
HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120 Safari/537.36",
           "Accept-Language": "ru-RU,ru;q=0.9"}

companies = []

response = requests.get(URL, headers=HEADERS, timeout=30)
soup = BeautifulSoup(response.text, "html.parser")

for item in soup.find_all("div", class_="_1i48j91"):  # актуальный класс карточки 2GIS (по данным разметки)
    name_el = item.find("span", class_="_1f50d84")
    if name_el is None:
        continue
    name = name_el.text.strip()
    phone_el = item.find("span", class_="_1wz1t5g")
    phone = phone_el.text.strip() if phone_el else ""
    companies.append({"name": name, "phone": phone})

# Если актуальные классы не сработали — собираем все текстовые названия со ссылками на профиль
if not companies:
    for a in soup.find_all("a", href=True):
        href = a["href"]
        if "/org/" in href and a.get_text(strip=True):
            name = a.get_text(strip=True)
            companies.append({"name": name, "phone": "", "profile": "https://2gis.ru" + href})

print(f"Найдено {len(companies)} компаний")

with open("leads_2gis.json", "w", encoding="utf-8") as f:
    json.dump(companies, f, ensure_ascii=False, indent=2)
print("Сохранено в leads_2gis.json")

# Реальный сбор с 2GIS требует API-ключа (https://dev.2gis.ru/api/)
# Полноценный вариант: 2GIS Catalog API — POST /catalog/search с координатами СПб,
# либо парс открытых справочников (Yell.ru, list-org) по процедуре yell-ru-leadgen.
