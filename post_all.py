#!/usr/bin/env python3
"""
Posts today's PDFify tool card everywhere:
  Facebook Page (photo post) -> Instagram feed post -> Instagram story

Secrets (environment variables):
  FB_PAGE_ID, FB_PAGE_TOKEN     Facebook Page (the Instagram account is found automatically from the linked Page)

Usage:
  python post_all.py                  # post today's tool everywhere
  python post_all.py --dry-run        # build cards + captions only, post nothing
  python post_all.py --day 1          # post day 1 now
  python post_all.py --only facebook,instagram,instagram_story
  python post_all.py --force          # repost even if today's post is already logged
"""
import argparse
import csv
import os
import sys
from datetime import datetime, timezone

import publishers as pub
from generate_cards import CFG, OUT_DIR, ROOT, build_caption, make_post, render_story, start_date, today_local

LOG = ROOT / "post_log.csv"
SECRETS = ["FB_PAGE_TOKEN"]


def mask(msg):
    for k in SECRETS:
        v = os.getenv(k)
        if v:
            msg = msg.replace(v, "***")
    return msg


def logged_ok(day_iso, platform):
    if not LOG.exists():
        return False
    with open(LOG, newline="", encoding="utf-8") as fh:
        return any(len(r) > 4 and r[0] == day_iso and r[3] == platform and r[4] == "ok" for r in csv.reader(fh))


def write_log(day_iso, n, tool, platform, status, info):
    new = not LOG.exists()
    with open(LOG, "a", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        if new:
            w.writerow(["date", "day", "tool", "platform", "status", "info", "time_utc"])
        w.writerow([day_iso, n + 1, tool, platform, status, str(info)[:200],
                    datetime.now(timezone.utc).isoformat(timespec="seconds")])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--day", type=int)
    ap.add_argument("--only", help="comma list: facebook,instagram,instagram_story")
    a = ap.parse_args()
    dry = a.dry_run or os.getenv("DRY_RUN") == "1"
    only = set(a.only.split(",")) if a.only else None

    today = today_local()
    n = (a.day - 1) if a.day else (today - start_date()).days
    if n < 0:
        print(f"Start date {CFG['start_date']} not reached yet - nothing to post.")
        return 0
    day_iso = today.isoformat()

    tool, card, cap_fb = make_post(n)
    story = render_story(card, tool, OUT_DIR / f"story-{n+1:02d}-{tool['slug']}.jpg")
    cap_ig = build_caption(tool, n, "instagram")
    print(f"Day {n+1}: {tool['name']}\ncard : {card.name}\nstory: {story.name}\n\n--- Facebook ---\n{cap_fb}\n"
          f"\n--- Instagram ---\n{cap_ig}\n")
    if dry:
        print("DRY RUN - nothing was posted.")
        return 0

    env = os.environ.get
    page_id, token = env("FB_PAGE_ID"), env("FB_PAGE_TOKEN")
    if not page_id or not token:
        print("FB_PAGE_ID / FB_PAGE_TOKEN missing (set them as GitHub Secrets).", file=sys.stderr)
        return 2

    failures = 0

    def run(platform, fn):
        """Runs one platform, logs the result, never stops the others."""
        nonlocal failures
        if only and platform not in only:
            return None
        if not a.force and logged_ok(day_iso, platform):
            print(f"[{platform}] already posted today - skipped")
            return None
        try:
            info = fn()
            write_log(day_iso, n, tool["name"], platform, "ok", info)
            print(f"[{platform}] OK  {info}")
            return info
        except Exception as exc:
            failures += 1
            msg = mask(str(exc))
            write_log(day_iso, n, tool["name"], platform, "failed", msg)
            print(f"[{platform}] FAILED: {msg}", file=sys.stderr)
            return None

    # ---- Facebook (also gives us a public image URL for Instagram / Threads)
    state = {}

    def do_fb():
        res = pub.fb_post_photo(page_id, token, card, cap_fb)
        state["photo_url"] = pub.fb_photo_url(res["id"], token)
        return res.get("post_id") or res.get("id")
    run("facebook", do_fb)

    # ---- Instagram feed + story (needs an Instagram Business/Creator account linked to the Page)
    ig = {}

    def ig_id():
        if "id" not in ig:
            ig["id"] = env("IG_USER_ID") or pub.ig_account_id(page_id, token)
        return ig["id"]

    if CFG.get("instagram_feed", True):
        def do_ig_feed():
            url = state.get("photo_url") or pub.fb_photo_url(pub.fb_post_photo(page_id, token, card, published=False)["id"], token)
            return pub.ig_publish(ig_id(), token, url, caption=cap_ig)
        run("instagram", do_ig_feed)

    if CFG.get("instagram_story", True):
        def do_ig_story():
            sid = pub.fb_post_photo(page_id, token, story, published=False)["id"]
            return pub.ig_publish(ig_id(), token, pub.fb_photo_url(sid, token), story=True)
        run("instagram_story", do_ig_story)

    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
