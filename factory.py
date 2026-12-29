#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""LEONIDA RADAR: content.csv -> 4:5 PNG kartlar + captions.csv. Video/FFmpeg yok."""
import csv
import json
import sys
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont
from validate_rows import load_valid, format_problems, row_platforms

ROOT = Path(__file__).resolve().parent
CW, CH = 1080, 1350

def hex2rgb(value):
    value = value.lstrip("#")
    return tuple(int(value[i:i+2], 16) for i in (0, 2, 4))

def tr_upper(value):
    return value.replace("i", "İ").replace("ı", "I").upper()

def load_brand():
    brand = json.loads((ROOT / "brand.json").read_text(encoding="utf-8"))
    brand["rgb"] = {k: hex2rgb(v) for k, v in brand["colors"].items()}
    return brand

def font(brand, kind, size):
    path = ROOT / brand["fonts"][kind]
    if not path.exists():
        raise FileNotFoundError(f"Font dosyası bulunamadı: {path}")
    return ImageFont.truetype(str(path), size)

def wrap(text, fnt, max_w, draw):
    words, lines, current = text.split(), [], ""
    for word in words:
        candidate = (current + " " + word).strip()
        if draw.textlength(candidate, font=fnt) <= max_w:
            current = candidate
        else:
            if current:
                lines.append(current)
            current = word
    if current:
        lines.append(current)
    return lines

def fit_text(draw, brand, text, kind, start, min_size, max_w, max_h, spacing=1.18):
    size = start
    while size >= min_size:
        fnt = font(brand, kind, size)
        lines = wrap(text, fnt, max_w, draw)
        if all(draw.textlength(line, font=fnt) <= max_w for line in lines) and len(lines) * size * spacing <= max_h:
            return fnt, lines, size
        size -= 4
    fnt = font(brand, kind, min_size)
    return fnt, wrap(text, fnt, max_w, draw), min_size

def make_logo(brand, size=512, with_bg=True):
    s = size * 4
    bg = brand["rgb"]["bg"] + (255,) if with_bg else (0, 0, 0, 0)
    image = Image.new("RGBA", (s, s), bg)
    draw = ImageDraw.Draw(image)
    center = s // 2
    main, accent = brand["rgb"]["main"], brand["rgb"]["accent"]
    radius = int(s * 0.36)
    draw.ellipse([center-radius, center-radius, center+radius, center+radius],
                 outline=main, width=int(s * 0.045))
    r2 = int(s * 0.19)
    draw.ellipse([center-r2, center-r2, center+r2, center+r2],
                 outline=accent, width=int(s * 0.025))
    draw.line([center, center, center+int(radius*0.92), center-int(radius*0.92)],
              fill=accent, width=int(s * 0.04))
    dot = int(s * 0.045)
    px, py = center + int(radius*0.55), center - int(radius*0.2)
    draw.ellipse([px-dot, py-dot, px+dot, py+dot], fill=main)
    return image.resize((size, size), Image.Resampling.LANCZOS)

def cover_crop(image, width, height):
    image = image.convert("RGB")
    ratio = max(width / image.width, height / image.height)
    image = image.resize((int(image.width*ratio)+1, int(image.height*ratio)+1),
                         Image.Resampling.LANCZOS)
    x, y = (image.width-width)//2, (image.height-height)//2
    return image.crop((x, y, x+width, y+height))

def gradient_bg(brand, width=CW, height=CH):
    top = brand["rgb"]["bg"]
    main = brand["rgb"]["main"]
    mid = tuple(int(x*0.55+y*0.45) for x, y in zip(top, main))
    bottom = tuple(int(v*0.35+t*0.65) for v, t in zip(mid, top))
    image = Image.new("RGB", (width, height))
    draw = ImageDraw.Draw(image)
    for y in range(height):
        t = y / max(1, height-1)
        color = tuple(int(top[i]*(1-t)+bottom[i]*t) for i in range(3))
        draw.line([(0, y), (width, y)], fill=color)
    return image.convert("RGBA")

def card_background(brand, row):
    bgname = (row.get("bg") or "").strip()
    if not bgname:
        return gradient_bg(brand), False
    path = ROOT / "backgrounds" / bgname
    if not path.exists():
        raise FileNotFoundError(f"Arka plan bulunamadı: backgrounds/{bgname}")
    if path.suffix.lower() not in (".jpg", ".jpeg", ".png", ".webp"):
        raise ValueError(
            f"'{bgname}' video arka planı. Yeni sistem FFmpeg kullanmaz; bg alanına JPG/PNG/WEBP verin veya boş bırakın."
        )
    return cover_crop(Image.open(path), CW, CH).convert("RGBA"), True

def render_card(brand, base_bg, has_photo, kind, text, series, idx, n_slides, slide_no):
    rgb = brand["rgb"]
    base = base_bg.copy()
    if has_photo:
        base.alpha_composite(Image.new("RGBA", (CW, CH), (0, 0, 0, 120)))
        overlay = Image.new("RGBA", (CW, CH), (0, 0, 0, 0))
        od = ImageDraw.Draw(overlay)
        for y in range(CH):
            alpha = int(160 * max(0, (y-500)/(CH-500))) if y > 500 else 0
            if alpha:
                od.line([(0, y), (CW, y)], fill=(0, 0, 0, alpha))
        base.alpha_composite(overlay)

    d = ImageDraw.Draw(base)
    x0, x1 = 80, CW-80
    max_w = x1-x0
    base.alpha_composite(make_logo(brand, 84, with_bg=False), (x0, 64))
    d.text((x0+100, 80), "@"+brand["handle"], font=font(brand, "bold", 34), fill=rgb["text"])
    counter = f"{slide_no}/{n_slides}"
    counter_font = font(brand, "bold", 32)
    d.text((x1-int(d.textlength(counter, font=counter_font)), 82),
           counter, font=counter_font, fill=rgb["muted"])

    if kind == "headline":
        chip_font = font(brand, "bold", 34)
        chip = tr_upper(series)
        chip_w = int(d.textlength(chip, font=chip_font))+52
        d.rounded_rectangle([x0, 220, x0+chip_w, 288], radius=34, fill=rgb["main"])
        d.text((x0+26, 233), chip, font=chip_font, fill=(255,255,255))
        fnt, lines, size = fit_text(d, brand, tr_upper(text), "bold", 132, 70, max_w, 640)
        y = 340
        for line in lines:
            d.text((x0, y), line, font=fnt, fill=rgb["text"])
            y += int(size*1.16)
        d.rectangle([x0, y+14, x0+220, y+26], fill=rgb["accent"])
        d.text((x0, CH-190), "KAYDIR  →", font=font(brand, "bold", 46), fill=rgb["accent"])
    elif kind == "detail":
        d.text((x0, 230), f"{idx:02d}", font=font(brand, "bold", 170), fill=rgb["accent"])
        fnt, lines, size = fit_text(d, brand, text, "bold", 88, 56, max_w, 600)
        y = 470
        for line in lines:
            d.text((x0, y), line, font=fnt, fill=rgb["text"])
            y += int(size*1.2)
    else:
        fnt, lines, size = fit_text(d, brand, text, "bold", 92, 56, max_w, 420)
        y = 260
        for line in lines:
            d.text((x0, y), line, font=fnt, fill=rgb["text"])
            y += int(size*1.18)
        d.text((x0, y+40), "@"+brand["handle"], font=font(brand, "bold", 72), fill=rgb["accent"])
        base.alpha_composite(make_logo(brand, 200, with_bg=False), (x0, y+150))
        disclaimer_font = font(brand, "regular", 28)
        dy = CH-190
        for line in wrap(brand["disclaimer"], disclaimer_font, max_w, d):
            d.text((x0, dy), line, font=disclaimer_font, fill=rgb["muted"])
            dy += 36

    for i in range(n_slides):
        cx = CW//2 - (n_slides-1)*22 + i*44
        fill = rgb["main"] if i == slide_no-1 else (255,255,255,70)
        d.ellipse([cx-9, CH-62, cx+9, CH-44], fill=fill)
    return base.convert("RGB")

def build_cards(brand, row, out_dir):
    parts = [("headline", row["headline"])]
    parts += [("detail", row[k].strip()) for k in ("d1", "d2", "d3")]
    parts += [("final", row["final"])]
    if len(parts) != 5 or any(not text.strip() for _, text in parts):
        raise ValueError(f"{row['id']}: tam olarak 5 kart için headline, d1, d2, d3 ve final dolu olmalı.")
    background, photo = card_background(brand, row)
    paths = []
    detail_index = 0
    for number, (kind, text) in enumerate(parts, start=1):
        if kind == "detail":
            detail_index += 1
        image = render_card(brand, background, photo, kind, text,
                            row["series"], detail_index, 5, number)
        path = out_dir / f"{row['id']}_c{number}.png"
        image.save(path, optimize=True)
        paths.append(path)
    return paths

def uniq(values):
    seen, result = set(), []
    for value in values:
        if value and value.lower() not in seen:
            seen.add(value.lower())
            result.append(value)
    return result

def captions_for(brand, row):
    topic = row["topic_tag"].strip()
    fixed = brand.get("fixed_tags", [])
    campaign = brand.get("campaign_tag", "").strip()
    ig_tags = uniq(fixed + [topic, campaign])[:5]
    tt_tags = uniq(fixed + [topic])[:5]
    details = "\n".join("• " + row[k].strip() for k in ("d1", "d2", "d3"))
    source = f"Kaynak: {row['source']}"
    disclaimer = brand["disclaimer"]
    ig = (f"{row['headline']}. {brand['name']}\n\n{brand['network_word']} olarak GTA 6 bilgisini kaynağıyla paylaşıyoruz.\n\n"
          f"{details}\n\n{row['final']}\n\n{source}\n{disclaimer}\n\n{' '.join(ig_tags)}")
    tt = (f"{row['headline']}\n\n{details}\n\n{row['final']}\n\n{source}\n{disclaimer}\n\n{' '.join(tt_tags)}")
    return [
        {"id": row["id"], "platform": "instagram", "title": "", "caption": ig},
        {"id": row["id"], "platform": "tiktok", "title": row["headline"][:90], "caption": tt},
    ]

def main():
    brand = load_brand()
    out_dir = ROOT / "out"
    out_dir.mkdir(exist_ok=True)
    for old in out_dir.glob("*_c*.png"):
        old.unlink()
    make_logo(brand, 1080).convert("RGB").save(out_dir / "avatar.png")
    rows, problems = load_valid(ROOT / "content.csv")
    (out_dir / "skipped.txt").write_text(format_problems(problems), encoding="utf-8")
    if problems:
        print("UYARI / ATLANAN SATIRLAR:\n" + format_problems(problems))
    if not rows:
        print("Geçerli satır yok.")
        sys.exit(1)

    captions = []
    for row in rows:
        platforms = row_platforms(row)
        # Instagram ve TikTok aynı beş görseli kullanır.
        paths = build_cards(brand, row, out_dir)
        captions.extend(captions_for(brand, row))
        print(f"[{row['id']}] {row['series']} ({'+'.join(sorted(platforms))}): {len(paths)} kart")

    with (out_dir / "captions.csv").open("w", newline="", encoding="utf-8-sig") as handle:
        writer = csv.DictWriter(handle, fieldnames=["id", "platform", "title", "caption"])
        writer.writeheader()
        writer.writerows(captions)
    print("Bitti. Sonraki adım: python check.py")

if __name__ == "__main__":
    main()
