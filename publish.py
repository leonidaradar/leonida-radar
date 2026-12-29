#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""PNG carousel/photo publisher: Instagram carousel + TikTok photo post."""
import csv
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from datetime import timedelta
from pathlib import Path

from validate_rows import load_valid, due_at_utc, parse_publish_at, row_platforms

ROOT = Path(__file__).resolve().parent
API = os.environ.get("BUFFER_API_URL", "https://api.buffer.com")
KEY = "".join(os.environ.get("BUFFER_API_KEY", "").split())
BASE = "".join(os.environ.get("MEDIA_BASE_URL", "").split()).rstrip("/") + "/"
STATE_FILE = Path(os.environ.get("STATE_FILE", str(ROOT / "published.json")))
OUT = Path(os.environ.get("OUT_DIR", str(ROOT / "out")))
CONTENT = Path(os.environ.get("CONTENT_FILE", str(ROOT / "content.csv")))
SERVICES = ("instagram", "tiktok")
DEFAULTS = {
    "max_per_run": 10,
    "queue_limit": 10,
    "ai_generated": False,
    "media_wait_seconds": 600,
    "mode": "addToQueue",
}

class Fatal(Exception):
    pass

def load_cfg():
    cfg = dict(DEFAULTS)
    path = ROOT / "autopilot_config.json"
    if path.exists():
        cfg.update(json.loads(path.read_text(encoding="utf-8")))
    return cfg

def gql(query, variables=None):
    body = json.dumps({"query": query, "variables": variables or {}}).encode()
    request = urllib.request.Request(
        API, data=body, method="POST",
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {KEY}"}
    )
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            data = json.loads(response.read().decode())
    except urllib.error.HTTPError as exc:
        if exc.code == 401:
            raise Fatal("Buffer API anahtarı reddedildi (401).")
        if exc.code == 429:
            raise Fatal("Buffer istek sınırı aşıldı (429).")
        raise Fatal(f"Buffer HTTP hatası: {exc.code}")
    except urllib.error.URLError as exc:
        raise Fatal(f"Buffer bağlantı hatası: {exc.reason}")
    if data.get("errors"):
        raise Fatal("Buffer GraphQL hatası: " + "; ".join(e.get("message", "?") for e in data["errors"]))
    return data["data"]

def get_org():
    data = gql("query { account { organizations { id name } } }")
    orgs = data["account"]["organizations"]
    if not orgs:
        raise Fatal("Buffer hesabında organizasyon bulunamadı.")
    override = os.environ.get("BUFFER_ORG_ID")
    if override:
        return override
    if len(orgs) > 1:
        raise Fatal("Birden fazla Buffer organizasyonu var. BUFFER_ORG_ID secret tanımlayın.")
    return orgs[0]["id"]

def get_channels(org):
    data = gql(
        "query($o: OrganizationId!) { channels(input: { organizationId: $o }) { id name service } }",
        {"o": org}
    )
    found = {}
    for channel in data["channels"]:
        service = str(channel["service"]).lower()
        if service in SERVICES:
            found.setdefault(service, []).append(channel)
    chosen = {}
    for service in SERVICES:
        override = os.environ.get(f"CHANNEL_{service.upper()}")
        matches = found.get(service, [])
        if override:
            chosen[service] = override
        elif len(matches) == 1:
            chosen[service] = matches[0]["id"]
        elif len(matches) > 1:
            raise Fatal(f"{service} için birden fazla kanal var. CHANNEL_{service.upper()} secret tanımlayın.")
        else:
            print(f"UYARI: Buffer'da {service} kanalı bağlı değil; atlanıyor.")
    if not chosen:
        raise Fatal("Buffer'da Instagram veya TikTok kanalı bulunamadı.")
    return chosen

def queue_count(org, channel_id):
    query = (
        "query($o: OrganizationId!, $c: [ChannelId!]) { "
        "posts(first: 100, input: { organizationId: $o, "
        "filter: { status: [scheduled], channelIds: $c } }) { edges { node { id } } } }"
    )
    try:
        return len(gql(query, {"o": org, "c": [channel_id]})["posts"]["edges"])
    except Fatal:
        return None

def media_ready(url, wait_seconds):
    end = time.time() + wait_seconds
    last = "bilinmiyor"
    while True:
        try:
            req = urllib.request.Request(url, method="GET")
            with urllib.request.urlopen(req, timeout=30) as response:
                content_type = response.headers.get("Content-Type", "")
                response.read(512)
                if response.status == 200 and content_type.startswith("image/"):
                    return
                last = f"HTTP {response.status}, Content-Type {content_type}"
        except (urllib.error.HTTPError, urllib.error.URLError) as exc:
            last = str(exc)
        if time.time() >= end:
            raise Fatal(f"Görsel adresi hazır değil: {url} ({last})")
        time.sleep(min(10, max(1, end-time.time())))

CREATE = """mutation CreatePost($input: CreatePostInput!) {
  createPost(input: $input) {
    ... on PostActionSuccess { post { id dueAt } }
    ... on MutationError { message }
  }
}"""

def card_urls(rid):
    paths = sorted(
        OUT.glob(f"{rid}_c*.png"),
        key=lambda path: int(re.search(r"_c(\\d+)\\.png$", path.name).group(1))
    )
    if len(paths) != 5:
        raise Fatal(f"{rid}: 5 kart bekleniyor, {len(paths)} bulundu.")
    return [f"{BASE}{path.name}" for path in paths]

def build_input(service, channel_id, caption, title, urls, cfg, due_at=None):
    # URL tabanlı medya ekleme Buffer tarafından 2027-04-14 tarihinde kaldırılacak.
    assets = [{"image": {"url": url}} for url in urls]
    payload = {
        "text": caption,
        "channelId": channel_id,
        "schedulingType": "automatic",
        "mode": "customScheduled" if due_at else cfg["mode"],
        "assets": assets,
    }
    if due_at:
        payload["dueAt"] = due_at
    if service == "instagram":
        payload["metadata"] = {
            "instagram": {
                "type": "post",
                "shouldShareToFeed": True,
                "isAiGenerated": bool(cfg["ai_generated"]),
            }
        }
    elif service == "tiktok":
        payload["metadata"] = {
            "tiktok": {
                "title": (title or "")[:90],
                "isAiGenerated": bool(cfg["ai_generated"]),
            }
        }
    return payload

def load_state():
    if not STATE_FILE.exists():
        return {}
    try:
        return json.loads(STATE_FILE.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise Fatal(f"published.json okunamadı: {exc}")

def save_state(state):
    STATE_FILE.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")

def main():
    dry_run = "--dry-run" in sys.argv
    cfg = load_cfg()
    rows, problems = load_valid(CONTENT)
    if problems:
        print("İçerik kontrol notları:\n" + "\n".join(map(str, problems)))
    if not rows:
        raise Fatal("Yayınlanabilecek geçerli içerik yok.")

    captions = {}
    captions_path = OUT / "captions.csv"
    if not captions_path.exists():
        raise Fatal("out/captions.csv bulunamadı. Önce factory.py çalıştırın.")
    with captions_path.open(encoding="utf-8-sig", newline="") as handle:
        for item in csv.DictReader(handle):
            captions[(item["id"], item["platform"])] = item

    state = load_state()
    if dry_run:
        channels = {service: f"<{service}-channel>" for service in SERVICES}
        counts = {service: 0 for service in SERVICES}
        org = "<organization>"
        print("KURU ÇALIŞMA: Buffer'a istek gönderilmeyecek.")
    else:
        if not KEY:
            raise Fatal("BUFFER_API_KEY tanımlı değil.")
        if not BASE.startswith("https://"):
            raise Fatal("MEDIA_BASE_URL HTTPS adresi değil veya tanımlanmamış.")
        org = get_org()
        channels = get_channels(org)
        counts = {service: queue_count(org, channel) for service, channel in channels.items()}

    now_count = 0
    queue_full = set()
    for row in rows:
        rid = row["id"]
        due = due_at_utc(row)
        publish_at = parse_publish_at(row.get("publish_at"))
        targets = [service for service in SERVICES
                   if service in channels and service in row_platforms(row)]
        if not targets:
            continue
        if all(service in state.get(rid, {}) for service in targets):
            continue
        if publish_at:
            from datetime import datetime, timezone
            if publish_at <= datetime.now(timezone.utc).astimezone(publish_at.tzinfo) + timedelta(minutes=2):
                print(f"[{rid}] publish_at geçmiş/yakın; satır atlandı.")
                continue

        todo = [service for service in targets
                if service not in state.get(rid, {}) and service not in queue_full]
        if not todo:
            continue
        if now_count >= int(cfg["max_per_run"]):
            break

        urls = card_urls(rid)
        label = "+".join(todo)
        print(f"[{rid}] {row['headline']} -> {label}")
        if not dry_run:
            for url in urls:
                media_ready(url, int(cfg["media_wait_seconds"]))

        for service in todo:
            cap = captions.get((rid, service))
            if not cap:
                raise Fatal(f"{rid}/{service}: captions.csv içinde açıklama yok.")
            if not dry_run and counts.get(service) is not None and counts[service] >= int(cfg["queue_limit"]):
                print(f"  {service}: Buffer kuyruğu dolu ({counts[service]}/{cfg['queue_limit']}).")
                queue_full.add(service)
                continue

            payload = build_input(service, channels[service], cap["caption"], cap["title"], urls, cfg, due)
            if dry_run:
                print(f"  DRY RUN {service}: 5 görsel, metadata={json.dumps(payload.get('metadata'), ensure_ascii=False)}")
                continue

            result = gql(CREATE, {"input": payload})["createPost"]
            post = result.get("post")
            if not post:
                raise Fatal(f"{rid}/{service}: Buffer gönderiyi reddetti: {result.get('message', 'bilinmeyen hata')}")
            state.setdefault(rid, {})[service] = {
                "post_id": post["id"],
                "due": post.get("dueAt"),
            }
            save_state(state)
            if counts.get(service) is not None:
                counts[service] += 1
            print(f"  {service}: Buffer kuyruğuna eklendi ({post['id']}).")
        now_count += 1

    pending = 0
    for row in rows:
        for service in SERVICES:
            if service in channels and service in row_platforms(row) and service not in state.get(row["id"], {}):
                pending += 1
    print(f"\nÇalışma tamamlandı. Bekleyen platform gönderisi: {pending}")

if __name__ == "__main__":
    try:
        main()
    except Fatal as exc:
        print("HATA:", exc)
        sys.exit(1)
