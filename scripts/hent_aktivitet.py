"""
Henter siste aktivitet fra desentraliserte sosiale medier og lagrer den på nettsiden.

- Mastodon (snabelen.no): siste innlegg, via det åpne API-et
- Pixelfed (pixelfed.social): de seks siste bildene, via Atom-strømmen

Kjøres automatisk av GitHub (se .github/workflows/aktivitet.yml).
Resultatet lagres i data/aktivitet.json, og bildene i bilder/pixelfed/ i liten størrelse,
så de som besøker siden ikke kobles til andre servere.
"""

import html
import io
import json
import os
import re
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone

from PIL import Image

MASTODON_SERVER = "https://snabelen.no"
MASTODON_BRUKER = "miaholte"
PIXELFED_FEED = "https://pixelfed.social/users/miaholte.atom"
ANTALL_BILDER = 6
BILDEBREDDE = 600  # piksler; nok til skarpe bilder i rutenettet

ROT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATAFIL = os.path.join(ROT, "data", "aktivitet.json")
BILDEMAPPE = os.path.join(ROT, "bilder", "pixelfed")


def hent(url):
    req = urllib.request.Request(url, headers={"User-Agent": "miaholte.com aktivitet (GitHub Actions)"})
    with urllib.request.urlopen(req, timeout=30) as svar:
        return svar.read()


def html_til_tekst(innhold):
    """Gjør HTML fra et innlegg om til ren tekst (avsnitt blir linjeskift)."""
    tekst = re.sub(r"<br\s*/?>", "\n", innhold, flags=re.I)
    tekst = re.sub(r"</p>\s*<p>", "\n\n", tekst, flags=re.I)
    tekst = re.sub(r"<[^>]+>", "", tekst)
    return html.unescape(tekst).strip()


def hent_mastodon():
    konto = json.loads(hent(f"{MASTODON_SERVER}/api/v1/accounts/lookup?acct={MASTODON_BRUKER}"))
    innlegg = json.loads(hent(
        f"{MASTODON_SERVER}/api/v1/accounts/{konto['id']}/statuses"
        "?limit=5&exclude_replies=true&exclude_reblogs=true"
    ))
    # Hopp over innlegg som ikke er offentlige
    innlegg = [i for i in innlegg if i.get("visibility") == "public"]
    if not innlegg:
        return None
    siste = innlegg[0]
    return {
        "tekst": html_til_tekst(siste["content"]),
        "dato": siste["created_at"],
        "url": siste["url"],
    }


def hent_pixelfed():
    ns = {"a": "http://www.w3.org/2005/Atom", "media": "http://search.yahoo.com/mrss/"}
    rot = ET.fromstring(hent(PIXELFED_FEED))
    bilder = []
    for entry in rot.findall("a:entry", ns):
        lenke = entry.find("a:link[@rel='alternate']", ns)
        if lenke is None:
            lenke = entry.find("a:link", ns)
        url = lenke.get("href") if lenke is not None else None
        tittel = html_til_tekst(entry.findtext("a:title", default="", namespaces=ns))
        dato = entry.findtext("a:updated", default="", namespaces=ns)

        # Bildeadressen: media:content, ellers første <img> i innholdet
        bilde_url = None
        media = entry.find("media:content", ns)
        if media is not None:
            bilde_url = media.get("url")
        if not bilde_url:
            innhold = entry.findtext("a:content", default="", namespaces=ns) or entry.findtext("a:summary", default="", namespaces=ns)
            treff = re.search(r'<img[^>]+src="([^"]+)"', html.unescape(innhold))
            if treff:
                bilde_url = treff.group(1)
        if not bilde_url or not url:
            continue
        bilder.append({"kilde": bilde_url, "url": url, "tekst": tittel, "dato": dato})
        if len(bilder) == ANTALL_BILDER:
            break
    return bilder


def lagre_bilder(bilder):
    """Laster ned bildene, gjør dem små og lagrer dem som WebP. Sletter ikke gamle filer."""
    os.makedirs(BILDEMAPPE, exist_ok=True)
    resultat = []
    for b in bilder:
        filnavn = re.sub(r"[^a-zA-Z0-9]", "", b["url"].rstrip("/").split("/")[-1])[:40] or "bilde"
        sti = os.path.join(BILDEMAPPE, f"{filnavn}.webp")
        if not os.path.exists(sti):
            img = Image.open(io.BytesIO(hent(b["kilde"]))).convert("RGB")
            img.thumbnail((BILDEBREDDE, BILDEBREDDE * 2))
            img.save(sti, "WEBP", quality=78)
        resultat.append({
            "bilde": f"bilder/pixelfed/{filnavn}.webp",
            "url": b["url"],
            "tekst": b["tekst"],
            "dato": b["dato"],
        })
    return resultat


def main():
    gammel = {}
    if os.path.exists(DATAFIL):
        with open(DATAFIL, encoding="utf-8") as f:
            gammel = json.load(f)

    data = {"mastodon": gammel.get("mastodon"), "pixelfed": gammel.get("pixelfed", [])}

    # Hvis en tjeneste er nede, beholdes det som ble hentet sist
    try:
        data["mastodon"] = hent_mastodon() or data["mastodon"]
    except Exception as e:
        print("Mastodon feilet:", e)
    try:
        data["pixelfed"] = lagre_bilder(hent_pixelfed()) or data["pixelfed"]
    except Exception as e:
        print("Pixelfed feilet:", e)

    if data["mastodon"] == gammel.get("mastodon") and data["pixelfed"] == gammel.get("pixelfed"):
        print("Ingen endringer.")
        return

    data["oppdatert"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    os.makedirs(os.path.dirname(DATAFIL), exist_ok=True)
    with open(DATAFIL, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    print("Oppdatert.")


if __name__ == "__main__":
    main()
