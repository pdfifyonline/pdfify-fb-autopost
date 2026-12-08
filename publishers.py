"""Platform publishers used by post_all.py (Facebook + Instagram)."""
import time

import requests

from generate_cards import CFG

G = f"https://graph.facebook.com/{CFG['graph_version']}"


def _check(r, what):
    try:
        data = r.json()
    except ValueError:
        data = {"raw": r.text[:300]}
    if r.status_code >= 400 or (isinstance(data, dict) and "error" in data):
        err = data.get("error", data) if isinstance(data, dict) else data
        raise RuntimeError(f"{what} failed ({r.status_code}): {err}")
    return data


# ---------------------------------------------------------------- Facebook
def fb_post_photo(page_id, token, image, caption="", published=True):
    """Uploads a photo to the Page. published=False keeps it hidden (used to get a public URL for stories)."""
    data = {"published": "true" if published else "false", "access_token": token}
    if caption:
        data["caption"] = caption
    with open(image, "rb") as fh:
        r = requests.post(f"{G}/{page_id}/photos", data=data, files={"source": fh}, timeout=120)
    return _check(r, "Facebook photo")          # {"id": photo_id, "post_id": ...}


def fb_photo_url(photo_id, token):
    """Public image URL of a Facebook photo (Instagram/Threads fetch images from a URL)."""
    r = requests.get(f"{G}/{photo_id}", params={"fields": "images", "access_token": token}, timeout=60)
    imgs = _check(r, "Facebook photo URL").get("images") or []
    if not imgs:
        raise RuntimeError("Facebook returned no image URL")
    return max(imgs, key=lambda i: i.get("width", 0))["source"]


# ---------------------------------------------------------------- Instagram
def ig_account_id(page_id, token):
    r = requests.get(f"{G}/{page_id}", params={"fields": "instagram_business_account", "access_token": token}, timeout=60)
    acc = _check(r, "Instagram lookup").get("instagram_business_account")
    if not acc:
        raise RuntimeError("No Instagram professional account is linked to this Facebook Page")
    return acc["id"]


def ig_publish(ig_id, token, image_url, caption=None, story=False):
    params = {"image_url": image_url, "access_token": token}
    if story:
        params["media_type"] = "STORIES"
    else:
        params["caption"] = caption or ""
    cid = _check(requests.post(f"{G}/{ig_id}/media", data=params, timeout=60), "Instagram container")["id"]
    for _ in range(12):                                   # wait until Instagram finished fetching the image
        st = requests.get(f"{G}/{cid}", params={"fields": "status_code", "access_token": token}, timeout=60).json()
        if st.get("status_code") == "FINISHED":
            break
        if st.get("status_code") == "ERROR":
            raise RuntimeError(f"Instagram could not process the image: {st}")
        time.sleep(5)
    pub = _check(requests.post(f"{G}/{ig_id}/media_publish", data={"creation_id": cid, "access_token": token}, timeout=60),
                 "Instagram publish")
    return pub.get("id")
