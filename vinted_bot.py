#!/usr/bin/env python3
"""
Bot Vinted : surveille des recherches Vinted et envoie une notification ntfy
quand une annonce est une bonne affaire.

Deux modes par recherche (voir config.json) :
  - "revente" : bénéfice net estimé >= min_profit, prix entre price_min et price_max
  - "perso"   : article à acheter pour soi, prix sous la médiane des annonces similaires

Aucune dépendance : Python 3.9+ uniquement.

Utilisation :
  python vinted_bot.py               -> un passage (pour GitHub Actions)
  python vinted_bot.py --loop        -> tourne en continu (sur ton PC)
  python vinted_bot.py --dry-run     -> affiche les alertes sans notifier
  python vinted_bot.py --test-notif  -> envoie une notification de test
"""

import argparse
import http.cookiejar
import json
import os
import random
import statistics
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
CONFIG_PATH = HERE / "config.json"
SEEN_PATH = HERE / "seen.json"
SEEN_MAX = 5000

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)

# Identifiants d'état Vinted
CONDITIONS = {
    "neuf_avec_etiquette": 6,
    "neuf_sans_etiquette": 1,
    "tres_bon_etat": 2,
    "bon_etat": 3,
    "satisfaisant": 4,
}
CONDITION_LABELS = {
    6: "Neuf avec étiquette",
    1: "Neuf sans étiquette",
    2: "Très bon état",
    3: "Bon état",
    4: "Satisfaisant",
}
CONDITION_BY_TEXT = {v.lower(): k for k, v in CONDITION_LABELS.items()}


# ----------------------------------------------------------------------------
# Accès à Vinted
# ----------------------------------------------------------------------------
class VintedClient:
    def __init__(self, domain, delay_range=(3.0, 6.0)):
        self.base = f"https://{domain}"
        self.delay_range = delay_range
        self.jar = http.cookiejar.CookieJar()
        self.opener = urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(self.jar)
        )
        self._has_session = False

    def _request(self, url, accept="application/json"):
        req = urllib.request.Request(
            url,
            headers={
                "User-Agent": USER_AGENT,
                "Accept": accept,
                "Accept-Language": "fr-FR,fr;q=0.9",
                "Referer": self.base + "/",
            },
        )
        with self.opener.open(req, timeout=30) as resp:
            return resp.read()

    def _open_session(self):
        # La page d'accueil fournit les cookies nécessaires à l'API.
        self._request(self.base + "/", accept="text/html")
        self._has_session = True
        self._pause()

    def _pause(self):
        time.sleep(random.uniform(*self.delay_range))

    def search(self, text, status_ids, per_page=96, page=1):
        if not self._has_session:
            self._open_session()
        params = [
            ("search_text", text),
            ("order", "newest_first"),
            ("per_page", str(per_page)),
            ("page", str(page)),
        ]
        params += [("status_ids[]", str(s)) for s in status_ids]
        url = self.base + "/api/v2/catalog/items?" + urllib.parse.urlencode(params)
        for attempt in range(2):
            try:
                data = json.loads(self._request(url))
                self._pause()
                return data.get("items", [])
            except urllib.error.HTTPError as e:
                if e.code in (401, 403) and attempt == 0:
                    # Session expirée : on la renouvelle une fois.
                    self.jar.clear()
                    self._open_session()
                    continue
                raise
        return []


# ----------------------------------------------------------------------------
# Lecture des annonces
# ----------------------------------------------------------------------------
def parse_price(item):
    p = item.get("price")
    if isinstance(p, dict):
        p = p.get("amount")
    try:
        return float(str(p).replace(",", "."))
    except (TypeError, ValueError):
        return None


def item_condition(item):
    sid = item.get("status_id")
    if isinstance(sid, int) and sid in CONDITION_LABELS:
        return sid
    text = str(item.get("status") or "").strip().lower()
    return CONDITION_BY_TEXT.get(text)


def size_matches(item, sizes):
    if not sizes:
        return True
    title = str(item.get("size_title") or "").upper()
    first = title.split("/")[0].strip()
    wanted = {s.upper() for s in sizes}
    return first in wanted


def brand_matches(item, brands):
    if not brands:
        return True
    b = str(item.get("brand_title") or "").strip().lower()
    return b in {x.lower() for x in brands}


def photo_url(item):
    photo = item.get("photo") or {}
    return photo.get("url") or photo.get("full_size_url")


def item_url(item, domain):
    url = item.get("url")
    if url:
        return url if url.startswith("http") else f"https://{domain}{url}"
    return f"https://{domain}/items/{item.get('id')}"


# ----------------------------------------------------------------------------
# Calculs
# ----------------------------------------------------------------------------
def offer_price(price, cfg):
    o = cfg["offer"]
    offer = price - o["discount_eur"]
    if offer < price * o["min_ratio"]:
        offer = price * o["fallback_ratio"]
    return max(1, round(offer))


def buy_cost(price, costs):
    """Ce que tu paies vraiment à l'achat (protection acheteur + envoi + emballage)."""
    return (
        price * (1 + costs["buyer_protection_percent"] / 100)
        + costs["buyer_protection_fixed"]
        + costs["shipping_in"]
        + costs["packaging"]
    )


def reference_medians(items, min_n):
    """Médiane des prix par état ; repli sur la médiane globale si trop peu d'annonces."""
    by_cond, all_prices = {}, []
    for it in items:
        price = parse_price(it)
        if price is None:
            continue
        all_prices.append(price)
        by_cond.setdefault(item_condition(it), []).append(price)
    overall = statistics.median(all_prices) if len(all_prices) >= min_n else None
    medians = {
        c: statistics.median(ps) for c, ps in by_cond.items() if len(ps) >= min_n
    }
    return medians, overall, len(all_prices)


def evaluate_watch(watch, items, cfg):
    """Renvoie la liste des bonnes affaires pour une recherche, la meilleure en premier."""
    domain = cfg["domain"]
    pool = [
        it for it in items
        if brand_matches(it, watch.get("brands"))
        and size_matches(it, watch.get("sizes"))
        and parse_price(it) is not None
    ]
    medians, overall, n_ref = reference_medians(pool, cfg["min_reference_listings"])
    deals = []
    for it in pool:
        price = parse_price(it)
        cond = item_condition(it)
        median = medians.get(cond, overall)
        if median is None:
            continue
        deal = {
            "id": it.get("id"),
            "title": it.get("title", ""),
            "brand": it.get("brand_title", ""),
            "size": it.get("size_title", ""),
            "condition": CONDITION_LABELS.get(cond, it.get("status", "?")),
            "price": price,
            "median": median,
            "gap_pct": (median - price) / median * 100,
            "offer": offer_price(price, cfg),
            "url": item_url(it, domain),
            "photo": photo_url(it),
            "n_ref": n_ref,
        }
        if watch["mode"] == "revente":
            if not (watch.get("price_min", 0) <= price <= watch.get("price_max", 1e9)):
                continue
            resale = median * cfg["resale_discount"]
            deal["resale"] = resale
            deal["profit"] = resale - buy_cost(price, cfg["costs"])
            deal["profit_offer"] = resale - buy_cost(deal["offer"], cfg["costs"])
            if deal["profit"] < watch.get("min_profit", 20):
                continue
            deal["score"] = deal["profit"]
        else:  # perso
            if price >= median * watch.get("max_ratio_to_median", 1.0):
                continue
            # À écart égal, le neuf avec étiquette passe devant.
            deal["score"] = deal["gap_pct"] + (0.5 if cond == 6 else 0)
        deals.append(deal)
    deals.sort(key=lambda d: d["score"], reverse=True)
    return deals[: watch.get("top", 5)]


# ----------------------------------------------------------------------------
# Notifications ntfy
# ----------------------------------------------------------------------------
def format_deal(watch, d):
    lines = [
        f"{d['brand']} · taille {d['size']} · {d['condition']}",
        f"Prix : {d['price']:.0f} € (médiane annonces similaires : {d['median']:.0f} €, "
        f"-{d['gap_pct']:.0f} %)",
    ]
    if watch["mode"] == "revente":
        lines.append(
            f"Bénéfice net estimé : {d['profit']:.0f} € "
            f"({d['profit_offer']:.0f} € si l'offre passe)"
        )
    lines.append(f"Offre conseillée : {d['offer']} €")
    lines.append(
        f"Message : « Bonjour, l'article m'intéresse beaucoup, accepteriez-vous "
        f"{d['offer']} € ? Je peux payer tout de suite. Merci ! »"
    )
    title = f"[{watch['name']}] {d['title']}"[:120]
    return title, "\n".join(lines)


def send_ntfy(topic, server, title, message, click=None, attach=None, priority=4):
    payload = {
        "topic": topic,
        "title": title,
        "message": message,
        "priority": priority,
        "tags": ["shopping_cart"],
    }
    if click:
        payload["click"] = click
        payload["actions"] = [{"action": "view", "label": "Voir l'annonce", "url": click}]
    if attach:
        payload["attach"] = attach
    req = urllib.request.Request(
        server.rstrip("/") + "/",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=20) as resp:
        resp.read()


# ----------------------------------------------------------------------------
# Mémoire des annonces déjà signalées
# ----------------------------------------------------------------------------
def load_seen():
    try:
        return json.loads(SEEN_PATH.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return []


def save_seen(seen):
    SEEN_PATH.write_text(json.dumps(seen[-SEEN_MAX:]), encoding="utf-8")


# ----------------------------------------------------------------------------
# Passage complet
# ----------------------------------------------------------------------------
def run_once(cfg, topic, dry_run=False, client=None):
    client = client or VintedClient(cfg["domain"])
    seen = load_seen()
    seen_set = set(seen)
    sent = 0
    for watch in cfg["watches"]:
        if not watch.get("enabled", True):
            continue
        status_ids = [CONDITIONS[c] for c in watch["conditions"]]
        try:
            items = []
            for page in range(1, cfg.get("pages_per_search", 1) + 1):
                items += client.search(watch["search"], status_ids, page=page)
        except Exception as e:  # noqa: BLE001
            print(f"[{watch['name']}] erreur Vinted : {e}", file=sys.stderr)
            continue
        deals = evaluate_watch(watch, items, cfg)
        new = [d for d in deals if d["id"] not in seen_set]
        print(f"[{watch['name']}] {len(items)} annonces lues, "
              f"{len(deals)} affaires, {len(new)} nouvelles")
        for d in new:
            if sent >= cfg.get("max_notifications_per_run", 10):
                break
            title, msg = format_deal(watch, d)
            if dry_run or not topic:
                print("---\n" + title + "\n" + msg + "\n" + d["url"])
            else:
                try:
                    send_ntfy(topic, cfg["ntfy_server"], title, msg,
                              click=d["url"], attach=d["photo"])
                except Exception as e:  # noqa: BLE001
                    print(f"Notification impossible : {e}", file=sys.stderr)
                    continue
            seen.append(d["id"])
            seen_set.add(d["id"])
            sent += 1
    save_seen(seen)
    return sent


def main():
    ap = argparse.ArgumentParser(description="Bot de bonnes affaires Vinted")
    ap.add_argument("--loop", action="store_true", help="tourner en continu")
    ap.add_argument("--dry-run", action="store_true", help="afficher sans notifier")
    ap.add_argument("--test-notif", action="store_true", help="notification de test")
    args = ap.parse_args()

    cfg = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    topic = os.environ.get("NTFY_TOPIC") or cfg.get("ntfy_topic")

    if args.test_notif:
        if not topic:
            sys.exit("Renseigne ntfy_topic dans config.json (ou la variable NTFY_TOPIC).")
        send_ntfy(topic, cfg["ntfy_server"], "Bot Vinted",
                  "Ça marche ! Tu recevras ici les bonnes affaires.")
        print("Notification de test envoyée.")
        return

    if not topic and not args.dry_run:
        print("Pas de sujet ntfy configuré : les alertes s'afficheront seulement ici.")

    if args.loop:
        interval = cfg.get("loop_interval_minutes", 15) * 60
        while True:
            try:
                run_once(cfg, topic, args.dry_run)
            except Exception as e:  # noqa: BLE001
                print(f"Erreur : {e}", file=sys.stderr)
            time.sleep(interval + random.uniform(0, 60))
    else:
        run_once(cfg, topic, args.dry_run)


if __name__ == "__main__":
    main()
