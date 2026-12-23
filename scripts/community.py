#!/usr/bin/env python3
"""Writes the community's data the Skraft app reads: `<out>/community/community.json` and the
news' thumbnails beside it, from the Open Collective collective (its news, tiers, donors).

Usage: scripts/community.py <out>   (the folder the site is published from)

On any failure to read Open Collective, it keeps what the live site serves, so a deploy never
takes the data away; if that cannot be read either, it writes nothing and the app keeps the
last data it read.

Environment: OPENCOLLECTIVE_SLUG (default `skraft`), OPENCOLLECTIVE_TOKEN (optional, a
personal token: a higher rate limit), COMMUNITY_TIERS (another tiers' file than
community-tiers.json: a trial on another collective).
"""

import html.parser
import io
import json
import os
import sys
import unicodedata
import urllib.request
from datetime import datetime, timezone

API = "https://api.opencollective.com/graphql/v2"
SITE = "https://skraft.app"
SLUG = os.environ.get("OPENCOLLECTIVE_SLUG", "skraft")
TOKEN = os.environ.get("OPENCOLLECTIVE_TOKEN")
# Open Collective refuses the default urllib agent.
AGENT = "skraft-site-community/1 (+https://skraft.app)"
NEWS = 4
DONORS = 12
FACES = 5
# The most active subscriptions read: those to a membership tier make the patrons.
PATRONS = 200
THUMB_WIDTH = 480
# The donors' pictures, this many pixels high (shown at most 32 points: 64 for a Retina screen).
AVATAR = 64
# The format of community.json: the app reads only the versions it knows.
VERSION = 1

QUERY = """
query ($slug: String!, $year: DateTime!) {
  account(slug: $slug) {
    ... on AccountWithContributions {
      totalFinancialContributors
      tiers { nodes { legacyId slug name type interval amount { valueInCents currency }
        contributors(limit: %(faces)d) { totalCount nodes { since account { id name slug type isIncognito imageUrl(height: %(avatar)d) } } } } }
    }
    recent: members(role: [BACKER, MEMBER], limit: %(recent)d, orderBy: {field: CREATED_AT, direction: DESC}) {
      nodes { since account { id name slug type isIncognito imageUrl(height: %(avatar)d) } }
    }
    subscriptions: orders(filter: INCOMING, onlyActiveSubscriptions: true, limit: %(patrons)d) {
      nodes { createdAt tier { type } fromAccount { id name slug type isIncognito imageUrl(height: %(avatar)d) } }
    }
    stats { totalAmountReceived(dateFrom: $year) { valueInCents currency } }
    updates(limit: %(news)d, onlyPublishedUpdates: true) { nodes { slug title publishedAt summary html isPrivate } }
  }
}
""" % {"faces": FACES, "patrons": PATRONS, "recent": DONORS * 2, "news": NEWS, "avatar": AVATAR}


def get(url, data=None, headers=None, timeout=30):
    h = {"User-Agent": AGENT, **(headers or {})}
    with urllib.request.urlopen(urllib.request.Request(url, data, h), timeout=timeout) as r:
        return r.read()


def query():
    year = datetime.now(timezone.utc).strftime("%Y-01-01T00:00:00Z")
    body = json.dumps({"query": QUERY, "variables": {"slug": SLUG, "year": year}}).encode()
    headers = {"Content-Type": "application/json"}
    if TOKEN:
        headers["Personal-Token"] = TOKEN
    answer = json.loads(get(API, body, headers))
    if answer.get("errors") or not answer.get("data", {}).get("account"):
        raise RuntimeError(f"Open Collective: {answer.get('errors')}")
    return answer["data"]["account"]


class Text(html.parser.HTMLParser):
    """The text of some HTML: its tags taken away, its entities read."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []

    def handle_data(self, data):
        self.parts.append(data)


def plain(markup):
    """A news' summary as plain text on one line: no tags, no emoji (the app's fonts have
    none), its spaces folded."""
    text = Text()
    text.feed(markup or "")
    kept = "".join(c for c in "".join(text.parts) if unicodedata.category(c) != "So" and c not in "\ufe0f\u200d")
    return " ".join(kept.split())


class FirstImage(html.parser.HTMLParser):
    """The first picture of a news' HTML."""

    def __init__(self):
        super().__init__()
        self.src = None

    def handle_starttag(self, tag, attrs):
        if tag == "img" and self.src is None:
            src = dict(attrs).get("src")
            if src and src.startswith("https://"):
                self.src = src


def person(account, since, folder):
    """A donor as the app shows them: their name (empty when anonymous: the app says
    « Anonyme »), since when, their picture (a real one, copied beside the data; none for Open
    Collective's default drawing, which the app replaces by initials) and their profile (none
    for an anonymous or a guest account, which has no page of its own)."""
    anonymous = account.get("isIncognito")
    slug = account.get("slug") or ""
    who = {"name": "" if anonymous else account.get("name") or "", "since": (since or "")[:10]}
    if not anonymous and not slug.startswith("guest-"):
        who["url"] = f"https://opencollective.com/{slug}"
    src = account.get("imageUrl") or ""
    # A picture of their own has its hash in its path (…/<slug>/<hash>/avatar/64.png).
    if not anonymous and len(src.split("/")) > 6 and avatar(src, os.path.join(folder, "avatars", f"{slug}.png")):
        who["avatar"] = f"avatars/{slug}.png"
    return who


def avatar(src, path):
    """The picture at `src`, as a square PNG at `path`. False if it fails."""
    from PIL import Image

    if os.path.exists(path):
        return True
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        img = Image.open(io.BytesIO(get(src))).convert("RGBA")
        side = min(img.size)
        left, top = (img.width - side) // 2, (img.height - side) // 2
        img.crop((left, top, left + side, top + side)).resize((AVATAR, AVATAR), Image.LANCZOS).save(path, "PNG", optimize=True)
        return True
    except Exception as e:  # a picture missing is no reason to fail the rest
        print(f"avatar {src}: {e}", file=sys.stderr)
        return False


def thumbnail(src, path):
    """The picture at `src`, THUMB_WIDTH wide at most, as a JPEG at `path`. False if it fails."""
    from PIL import Image

    try:
        img = Image.open(io.BytesIO(get(src))).convert("RGB")
        if img.width > THUMB_WIDTH:
            img = img.resize((THUMB_WIDTH, round(img.height * THUMB_WIDTH / img.width)), Image.LANCZOS)
        img.save(path, "JPEG", quality=82, optimize=True)
        return True
    except Exception as e:  # a picture missing is no reason to fail the rest
        print(f"thumbnail {src}: {e}", file=sys.stderr)
        return False


def keys():
    """The app's key of each tier, by its legacy id (community-tiers.json, beside this folder)."""
    default = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "community-tiers.json")
    path = os.environ.get("COMMUNITY_TIERS", default)
    with open(path, encoding="utf-8") as f:
        return {k: v for k, v in json.load(f).items() if not k.startswith("_")}


def build(account, folder):
    collective = f"https://opencollective.com/{SLUG}"
    tier_keys = keys()
    news = []
    os.makedirs(os.path.join(folder, "news"), exist_ok=True)
    for u in account["updates"]["nodes"]:
        if u.get("isPrivate"):
            continue
        item = {
            "title": u["title"],
            "date": u["publishedAt"][:10],
            "summary": plain(u.get("summary")),
            "url": f"{collective}/updates/{u['slug']}",
        }
        first = FirstImage()
        first.feed(u.get("html") or "")
        if first.src and thumbnail(first.src, os.path.join(folder, "news", f"{u['slug']}.jpg")):
            item["image"] = f"news/{u['slug']}.jpg"
        news.append(item)
    tiers = []
    for t in account.get("tiers", {}).get("nodes", []):
        amount = t.get("amount") or {}
        tiers.append(
            {
                "slug": t["slug"],
                "key": tier_keys.get(str(t["legacyId"]), ""),
                "type": t.get("type") or "",
                "name": t["name"],
                "amount": amount.get("valueInCents"),
                "currency": amount.get("currency"),
                "interval": t.get("interval"),
                "url": f"{collective}/contribute/{t['slug']}-{t['legacyId']}/checkout",
                "donors": t["contributors"]["totalCount"],
                "faces": [person(c["account"], c.get("since"), folder) for c in t["contributors"]["nodes"]],
            }
        )
    # The cheapest first, as the app lays them out.
    tiers.sort(key=lambda t: t["amount"] or 0)
    # The patrons (« Mécène » in the app) first: an active subscription to a membership tier,
    # not a past one (Open Collective keeps a contributor once and for all); then the latest
    # donors, the newest first.
    donors, seen = [], set()
    for o in account["subscriptions"]["nodes"]:
        a = o.get("fromAccount")
        if (o.get("tier") or {}).get("type") == "MEMBERSHIP" and a and a["id"] not in seen:
            seen.add(a["id"])
            donors.append({**person(a, o.get("createdAt"), folder), "patron": True})
    for m in account["recent"]["nodes"]:
        a = m["account"]
        if a["id"] not in seen and sum(not d["patron"] for d in donors) < DONORS:
            seen.add(a["id"])
            donors.append({**person(a, m.get("since"), folder), "patron": False})
    received = account["stats"]["totalAmountReceived"]
    return {
        "version": VERSION,
        "generated": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "collective": collective,
        "donate": f"{collective}/donate",
        "news": news,
        "tiers": tiers,
        "donors": donors,
        "donor_count": account.get("totalFinancialContributors", len(donors)),
        "year_received": {"amount": received["valueInCents"], "currency": received["currency"]},
    }


def keep_live(folder):
    """What the live site serves, copied: the data and its pictures (the news' and the donors')."""
    data = json.loads(get(f"{SITE}/community/community.json"))
    people = data.get("donors", []) + [f for t in data.get("tiers", []) for f in t.get("faces", [])]
    for item, field in [(n, "image") for n in data.get("news", [])] + [(p, "avatar") for p in people]:
        if field in item and not keep_picture(item[field], folder):
            del item[field]
    return data


def keep_picture(name, folder):
    """The live site's picture `name`, copied in `folder`. False if it fails."""
    path = os.path.join(folder, name)
    if os.path.exists(path):
        return True
    try:
        picture = get(f"{SITE}/community/{name}")
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as f:
            f.write(picture)
        return True
    except Exception as e:  # a picture missing is no reason to fail the rest
        print(f"live picture {name}: {e}", file=sys.stderr)
        return False


def main():
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    folder = os.path.join(sys.argv[1], "community")
    os.makedirs(folder, exist_ok=True)
    try:
        data = build(query(), folder)
    except Exception as e:
        print(f"Open Collective could not be read ({e}): the live data is kept", file=sys.stderr)
        try:
            data = keep_live(folder)
        except Exception as e:
            print(f"the live data could not be read either ({e}): none published", file=sys.stderr)
            return
    with open(os.path.join(folder, "community.json"), "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    print(f"community.json: {len(data['news'])} news, {len(data['tiers'])} tiers, {len(data['donors'])} donors")


if __name__ == "__main__":
    main()
