#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""content.csv doğrulama: Instagram + TikTok fotoğraf gönderileri."""
import csv
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
FIELDS = ["id", "series", "headline", "d1", "d2", "d3", "final", "topic_tag", "source"]
OPTIONAL_FIELDS = ["bg", "publish_at", "platforms"]
PLATFORM_MAP = {"ig": "instagram", "tt": "tiktok"}
REQUIRED = ["id", "series", "headline", "d1", "d2", "d3", "final", "topic_tag", "source"]
TEXT_FIELDS = ["headline", "d1", "d2", "d3", "final"]
MAX_LEN = {"series": 20, "headline": 60, "d1": 90, "d2": 90, "d3": 90, "final": 70}
MAX_HEADLINE_WORDS = 9
BANNED = ["sızıntı", "sızdırıl", "leak", "torrent", "crack", "korsan", "hile kodu"]
WARN_WORDS = ["spoiler", "hile"]

def row_platforms(row):
    raw = (row.get("platforms") or "").strip().lower()
    if raw in ("", "all"):
        return {"instagram", "tiktok"}
    result = set()
    for token in re.split(r"[+|;\s]+", raw):
        if not token:
            continue
        if token == "all":
            return {"instagram", "tiktok"}
        if token not in PLATFORM_MAP:
            raise ValueError(f"platforms değeri hatalı: '{token}'. Yalnızca ig ve tt kullanılabilir.")
        result.add(PLATFORM_MAP[token])
    if not result:
        raise ValueError("platforms boş sonuç verdi; ig veya tt belirtin.")
    return result

def parse_publish_at(value):
    value = (value or "").strip()
    if not value:
        return None
    from datetime import datetime, timezone, timedelta
    tr = timezone(timedelta(hours=3))
    for fmt in ("%Y-%m-%d %H:%M", "%Y-%m-%dT%H:%M"):
        try:
            return datetime.strptime(value, fmt).replace(tzinfo=tr)
        except ValueError:
            pass
    raise ValueError(f"publish_at biçimi hatalı: '{value}' (YYYY-MM-DD HH:MM kullanın)")

def due_at_utc(row):
    from datetime import timezone
    dt = parse_publish_at(row.get("publish_at"))
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:00.000Z") if dt else None

def check_row(row, root=ROOT):
    errors, warnings = [], []
    for key in REQUIRED:
        if not (row.get(key) or "").strip():
            errors.append(f"'{key}' boş")
    if row.get("id") and not re.fullmatch(r"\d{1,12}", row["id"].strip()):
        errors.append("id yalnızca rakamlardan oluşmalı")
    for key, limit in MAX_LEN.items():
        if len(row.get(key, "")) > limit:
            errors.append(f"'{key}' {limit} karakter sınırını aşıyor")
    if len(row.get("headline", "").split()) > MAX_HEADLINE_WORDS:
        errors.append(f"manşet en fazla {MAX_HEADLINE_WORDS} kelime olabilir")
    tag = row.get("topic_tag", "").strip()
    if tag and (not tag.startswith("#") or " " in tag):
        errors.append("topic_tag '#' ile başlamalı ve boşluk içermemeli")
    combined = " ".join(row.get(k, "") for k in TEXT_FIELDS + ["topic_tag"]).lower()
    for word in BANNED:
        if word in combined:
            errors.append(f"yasak ifade: '{word}'")
            break
    for word in WARN_WORDS:
        if word in combined:
            warnings.append(f"'{word}' ifadesi içerik açısından kontrol edilmeli")
            break
    source = row.get("source", "").strip()
    if source and not re.match(r"^https?://", source, flags=re.I):
        errors.append("source geçerli http/https URL olmalı")
    bg = row.get("bg", "").strip()
    if bg and not (Path(root) / "backgrounds" / bg).exists():
        errors.append(f"arka plan dosyası bulunamadı: backgrounds/{bg}")
    if bg and Path(bg).suffix.lower() not in (".jpg", ".jpeg", ".png", ".webp"):
        errors.append("bg yalnızca JPG, JPEG, PNG veya WEBP olabilir; video arka planı desteklenmiyor")
    try:
        row_platforms(row)
    except ValueError as exc:
        errors.append(str(exc))
    try:
        from datetime import datetime, timezone
        scheduled = parse_publish_at(row.get("publish_at"))
        if scheduled and scheduled <= datetime.now(timezone.utc).astimezone(scheduled.tzinfo):
            warnings.append("publish_at geçmişte; yayıncı bu satırı atlayabilir")
    except ValueError as exc:
        errors.append(str(exc))
    return errors, warnings

def read_raw(path):
    with open(path, encoding="utf-8-sig", newline="") as handle:
        reader = csv.reader(handle)
        header = next(reader, None)
        if not header:
            raise ValueError("content.csv boş")
        rows = [(number, row) for number, row in enumerate(reader, start=2) if any(cell.strip() for cell in row)]
    return header, rows

def load_valid(path, root=ROOT):
    header, raw_rows = read_raw(path)
    missing = [field for field in FIELDS if field not in header]
    if missing:
        raise ValueError("content.csv başlıkları eksik: " + ", ".join(missing))
    problems, valid, seen = [], [], set()
    for line_no, raw in raw_rows:
        rid = raw[0].strip() if raw else "?"
        if len(raw) != len(header):
            problems.append((line_no, rid, "ERR", f"sütun sayısı uyuşmuyor: {len(raw)} / {len(header)}"))
            continue
        row = {key: (value or "").strip() for key, value in zip(header, raw)}
        for optional in OPTIONAL_FIELDS:
            row.setdefault(optional, "")
        if rid in seen:
            problems.append((line_no, rid, "ERR", "aynı id birden fazla kullanılmış"))
            continue
        seen.add(rid)
        errors, warnings = check_row(row, root)
        for warning in warnings:
            problems.append((line_no, rid, "WARN", warning))
        if errors:
            for error in errors:
                problems.append((line_no, rid, "ERR", error))
            continue
        valid.append(row)
    return valid, problems

def format_problems(problems):
    return "\n".join(f"satır {line} (id {rid}) {kind}: {message}"
                     for line, rid, kind, message in problems)

if __name__ == "__main__":
    path = sys.argv[1] if len(sys.argv) > 1 else ROOT / "content.csv"
    valid, problems = load_valid(path)
    print(format_problems(problems) or "Sorun yok.")
    errors = sum(1 for item in problems if item[2] == "ERR")
    print(f"\nGeçerli satır: {len(valid)} | Hatalı satır: {errors}")
    sys.exit(1 if errors else 0)
