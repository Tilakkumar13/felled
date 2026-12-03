"""Felled leads: collect recent investigations by journalists and NGOs on illegal deforestation.

Reads the public RSS feeds of investigative newsrooms and NGOs, keeps stories that are about forests
AND about illegality (land grabbing, illegal mining, logging, cattle laundering, violence, fraud...),
and writes leads.json for the site. Standard library only, so it runs anywhere, including GitHub Actions.
"""
import html
import json
import re
import sys
import time
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path

EN = ["illegal+deforestation", "land+grabbing", "illegal+mining"]
PT = ["desmatamento+ilegal", "grilagem", "garimpo"]
wp = lambda base, terms: [f"{base}/?s={t}&feed=rss2" for t in terms]   # WordPress search feeds: the newest posts matching a term
SOURCES = [
    # investigative journalism
    ("Mongabay", "journalism", ["https://news.mongabay.com/feed"] + wp("https://news.mongabay.com", EN)),
    ("InfoAmazonia", "journalism", ["https://infoamazonia.org/en/feed/"]),
    ("InSight Crime", "journalism", ["https://insightcrime.org/feed/", "https://insightcrime.org/topic/environmental-crime/feed/"]),
    ("OCCRP", "journalism", ["https://www.occrp.org/en/feed"]),
    ("ICIJ", "journalism", ["https://www.icij.org/feed/"]),
    ("Repórter Brasil", "journalism", ["https://reporterbrasil.org.br/feed/"] + wp("https://reporterbrasil.org.br", PT)),
    ("Sumaúma", "journalism", ["https://sumauma.com/en/feed/"] + wp("https://sumauma.com/en", EN)),
    ("((o))eco", "journalism", ["https://www.oeco.org.br/feed/"] + wp("https://www.oeco.org.br", PT)),
    ("Amazônia Real", "journalism", ["https://amazoniareal.com.br/feed/"] + wp("https://amazoniareal.com.br", PT)),
    ("Dialogue Earth", "journalism", ["https://dialogue.earth/en/feed/"] + wp("https://dialogue.earth/en", EN)),
    # NGOs
    ("Amazon Watch", "ngo", ["https://amazonwatch.org/feed"] + wp("https://amazonwatch.org", EN)),
    ("Forest Trends", "ngo", ["https://www.forest-trends.org/feed/"] + wp("https://www.forest-trends.org", EN)),
    ("Mighty Earth", "ngo", ["https://mightyearth.org/feed/"] + wp("https://mightyearth.org", EN)),
    ("Rainforest Foundation US", "ngo", ["https://www.rainforestfoundation.org/feed/"]),
    ("Greenpeace International", "ngo", ["https://www.greenpeace.org/international/feed/"]),
    ("Survival International", "ngo", ["https://www.survivalinternational.org/news.rss"]),
    ("Human Rights Watch", "ngo", ["https://www.hrw.org/rss/news"]),
]

FOREST = re.compile(r"deforest|desmat|deforestaci|rainforest|amazon|amazôn|amazoní|cerrado|gran chaco|land.?grab|grilag|garimp|"
                    r"illegal (logging|mining|gold|timber)|logging|madeireir|extração de madeira|timber|palm oil|dendê|cattle ranch|pecuári|ganader|"
                    r"\bsoy\b|soja|terra indígena|terras indígenas|indigenous (land|territor|reserve)|protected area|unidade de conservação|"
                    r"forest (loss|clearing|crime|destruction)|crimes? ambienta|environmental crime|queimada|wildfire.*forest|tropical forest", re.I)
CRIME = re.compile(r"illegal|ilegal|crime|criminal|crimin|smuggl|contraband|contrabando|launder|lavagem|lavado|mafia|máfia|gang|"
                   r"militia|milícia|fraud|fraude|corrupt|invas|invad|land.?grab|grilag|garimpo|traffick|tráfico|tráfego ilegal|"
                   r"murder|assassin|killed|threat|ameaça|amenaza|violen|embargo|bribe|propina|seized|apreens|operação|"
                   r"police operation|prosecut|indict|investigat|investigação|investigación|exposé|uncover|revela", re.I)
TAG = re.compile(r"<[^>]+>")
UA = "Mozilla/5.0 (compatible; FelledBot/1.0; +https://github.com/Tilakkumar13/felled)"
DAYS = 120


def text(el, *names):
    for n in names:
        x = el.find(n)
        if x is not None and (x.text or "").strip():
            return x.text.strip()
    return ""


def brief(raw, n=300):
    s = re.sub(r"\s+", " ", html.unescape(TAG.sub(" ", raw or ""))).strip()
    s = re.sub(r"\s*The post .*?(appeared first|first appeared) on [^.]*\.?\s*$", "", s).strip()
    s = re.sub(r"\s*\[(…|\.\.\.)\]\s*$", "…", s)
    if len(s) <= n:
        return s
    cut = s[:n]
    end = max(cut.rfind(". "), cut.rfind("? "), cut.rfind("! "))
    return (cut[:end + 1] if end > 120 else cut.rsplit(" ", 1)[0] + "…").strip()


def when(s):
    if not s:
        return None
    try:
        d = parsedate_to_datetime(s)
    except Exception:
        try:
            d = datetime.fromisoformat(s.replace("Z", "+00:00"))
        except Exception:
            return None
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def fetch(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/rss+xml, application/xml, text/xml"})
    with urllib.request.urlopen(req, timeout=25) as r:
        return r.read()


def items(raw):
    root = ET.fromstring(raw)
    atom = "{http://www.w3.org/2005/Atom}"
    for it in root.iter("item"):
        yield {"title": text(it, "title"), "link": text(it, "link"), "date": text(it, "pubDate", "{http://purl.org/dc/elements/1.1/}date"),
               "body": text(it, "description", "{http://purl.org/rss/1.0/modules/content/}encoded")}
    for it in root.iter(atom + "entry"):
        link = it.find(atom + "link")
        yield {"title": text(it, atom + "title"), "link": link.get("href") if link is not None else "", "date": text(it, atom + "updated", atom + "published"),
               "body": text(it, atom + "summary", atom + "content")}


def main(out):
    now = datetime.now(timezone.utc)
    leads, report = [], []
    for name, kind, urls in SOURCES:
      n = 0
      for url in urls:
        try:
            raw = fetch(url)
            for it in items(raw):
                blob = f"{it['title']} {it['body']}"
                d = when(it["date"])
                if not it["link"] or not d or d < now - timedelta(days=DAYS):
                    continue
                # on topic: the title is about forests, or the story keeps coming back to them; and it is about wrongdoing
                body = TAG.sub(" ", it["body"] or "")
                if re.search(r"newsletter|edição #|edition #|podcast", it["title"], re.I):
                    continue
                if not ((FOREST.search(it["title"]) or len(FOREST.findall(body)) >= 3) and CRIME.search(blob)):
                    continue
                leads.append({"source": name, "kind": kind, "title": html.unescape(it["title"]), "url": it["link"],
                              "date": d.date().isoformat(), "brief": brief(it["body"]),
                              "text": re.sub(r"\s+", " ", html.unescape(TAG.sub(" ", blob)))[:2000]})
                n += 1
        except Exception as e:
            report.append(f"{name}: {url} failed ({type(e).__name__})")
        time.sleep(1)
      report.append(f"{name}: {n}")
    seen, uniq = set(), []
    for l in sorted(leads, key=lambda x: x["date"], reverse=True):
        k = re.sub(r"\W+", "", l["title"].lower())[:80]
        if k in seen:
            continue
        seen.add(k)
        uniq.append(l)
    data = {"updated": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "days": DAYS, "count": len(uniq),
            "sources": [{"name": n, "kind": k, "feeds": u} for n, k, u in SOURCES], "leads": uniq[:300]}
    Path(out).write_text(json.dumps(data, ensure_ascii=False, indent=1))
    print("\n".join(report))
    print(f"{len(uniq)} leads written to {out}")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "leads.json")
