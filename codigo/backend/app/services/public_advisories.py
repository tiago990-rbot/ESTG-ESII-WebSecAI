"""Recent public CERT-EU advisories matched locally against identifiers from the Lab."""
from datetime import timezone
from email.utils import parsedate_to_datetime
from html import unescape
import re
from urllib.parse import urlsplit
from xml.etree import ElementTree

from app.core.config import number
from app.services import passive_sources, providers


FEED = "https://cert.europa.eu/publications/security-advisories-rss"
CVE = re.compile(r"\bCVE-[0-9]{4}-[0-9]{4,12}\b", re.I)
ADVISORY = re.compile(r"/publications/security-advisories/[0-9]{4}-[0-9]{3,5}/?")


def publication(raw):
    try:
        stamp = parsedate_to_datetime(raw.replace(" CET", " +0100").replace(" CEST", " +0200"))
        return stamp.astimezone(timezone.utc).isoformat() if stamp.tzinfo else None
    except (TypeError, ValueError):
        return None


def read_feed(payload):
    # The documented RSS source is UTF-8. Reject document types and entity declarations.
    try:
        document = payload.decode("utf-8-sig")
        if re.search(r"<!\s*(?:DOCTYPE|ENTITY)", document, re.I):
            raise ValueError()
        root = ElementTree.fromstring(document)
    except (ElementTree.ParseError, ValueError) as error:
        raise providers.SourceError("error", "O CERT-EU devolveu um feed RSS inválido.") from error
    channel = root.find("channel")
    if root.tag != "rss" or channel is None or not channel.findtext("title"):
        raise providers.SourceError("error", "A resposta do CERT-EU não contém o canal RSS esperado.")
    entries = []
    for item in channel.findall("item")[:20]:
        link = urlsplit((item.findtext("link") or "").strip())
        if link.scheme != "https" or link.netloc != "cert.europa.eu" or not ADVISORY.fullmatch(link.path):
            continue
        title = " ".join(unescape(item.findtext("title", "")).split())
        identifiers = sorted(set(CVE.findall(title.upper() + " " + item.findtext("description", "").upper())))
        if identifiers:
            entries.append({"meta": {
                "title": title[:160], "url": "https://cert.europa.eu" + link.path,
                "date": publication(item.findtext("pubDate", "")), "cves": identifiers,
            }})
    return entries


def lookup(cves):
    limit = number("CERT_EU_DAILY_LIMIT", 4)
    if not limit:
        return providers.Result("not_configured", "CERT-EU desativado nesta instalação.")

    def request():
        providers.reserve("cert_eu", limit, daily=True)
        body = providers.json_request("GET", FEED, raw=True, headers={"Accept": "application/rss+xml, application/xml"})
        return providers.Result("success", "Feed público recente do CERT-EU consultado.", read_feed(body))

    feed = passive_sources.cached("cert_eu", "recent-advisories", request, ttl=21600)
    if feed.status != "success":
        return feed
    found = {}
    for entry in feed.evidence:
        meta = entry["meta"]
        for cve in set(cves).intersection(meta["cves"]):
            found.setdefault(cve, {"cve": cve, **{key: meta[key] for key in ("title", "url", "date")}})
    return providers.Result(
        "success" if found else "no_results",
        feed.message + " A correspondência usa os CVEs explicitamente identificados no feed recente.",
        [{"meta": item} for item in found.values()],
    )
