#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Yayın öncesi PNG kart ve açıklama kontrolleri. FFmpeg/MP4 kontrolü yok."""
import csv
import re
import sys
from pathlib import Path
from PIL import Image
from validate_rows import load_valid, row_platforms

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "out"
errors = []

def err(message):
    errors.append(message)
    print("HATA:", message)

rows, problems = load_valid(ROOT / "content.csv")
if not rows:
    print("Geçerli satır yok.")
    sys.exit(1)

caps_path = OUT / "captions.csv"
if not caps_path.exists():
    print("out/captions.csv bulunamadı. Önce python factory.py çalıştırın.")
    sys.exit(1)

with caps_path.open(encoding="utf-8-sig", newline="") as handle:
    captions = list(csv.DictReader(handle))

headlines = [row["headline"].strip().lower() for row in rows]
if len(set(headlines)) != len(headlines):
    err("Aynı manşet birden fazla kullanılmış.")

def check_cards(row):
    cards = sorted(OUT.glob(f"{row['id']}_c*.png"),
                   key=lambda p: int(re.search(r"_c(\d+)\.png$", p.name).group(1)))
    if len(cards) != 5:
        err(f"{row['id']}: tam 5 kart bekleniyor; bulunan {len(cards)}")
        return
    for path in cards:
        try:
            with Image.open(path) as image:
                if image.size != (1080, 1350):
                    err(f"{path.name}: boyut {image.size}; 1080x1350 olmalı")
            if path.stat().st_size > 8 * 1024 * 1024:
                err(f"{path.name}: 8 MB sınırını aşıyor")
        except Exception as exc:
            err(f"{path.name}: görsel okunamadı ({exc})")
    print(f"OK: {row['id']} — 5 kart, 1080x1350")

expected = {(row["id"], platform) for row in rows for platform in row_platforms(row)}
actual = {(item.get("id", ""), item.get("platform", "")) for item in captions}
for missing in sorted(expected - actual):
    err(f"{missing[0]}/{missing[1]}: açıklama kaydı eksik")

for row in rows:
    print(f"[{row['id']}] {'+'.join(sorted(row_platforms(row)))}")
    check_cards(row)

for item in captions:
    platform = item.get("platform", "")
    caption = item.get("caption", "")
    tags = re.findall(r"#\w+", caption, flags=re.UNICODE)
    label = f"{item.get('id')}/{platform}"
    if platform not in ("instagram", "tiktok"):
        err(f"{label}: desteklenmeyen platform")
        continue
    if len(set(tag.lower() for tag in tags)) > 5:
        err(f"{label}: 5'ten fazla benzersiz hashtag")
    limit = 2200 if platform == "instagram" else 4000
    if len(caption) > limit:
        err(f"{label}: açıklama {limit} karakter sınırını aşıyor")
    if "Kaynak:" not in caption:
        err(f"{label}: kaynak satırı yok")
    if "bağlantılı değildir" not in caption:
        err(f"{label}: bağımsızlık uyarısı yok")
    if platform == "tiktok" and (not item.get("title") or len(item["title"]) > 90):
        err(f"{label}: TikTok fotoğraf başlığı 1-90 karakter olmalı")

print("\nSONUÇ:", "BAŞARILI — yayın öncesi kontroller geçti" if not errors else f"{len(errors)} hata var")
sys.exit(1 if errors else 0)
