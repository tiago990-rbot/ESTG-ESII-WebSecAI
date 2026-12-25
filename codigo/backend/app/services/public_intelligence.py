"""Read-only public observations and disclosures for a dossier."""
import re

from app.core.config import number, value
from app.core.targets import parse_target
from app.services import passive_sources, providers


def threatfox(target):
    key = value("THREATFOX_AUTH_KEY")
    limit = number("THREATFOX_DAILY_LIMIT", 0)
    if not key or not limit:
        return providers.Result("not_configured", "ThreatFox requer chave e limite configurados.")
    domain = parse_target(target).host

    def request():
        providers.reserve("threatfox", limit, daily=True)
        providers.reserve("threatfox_minute", 1, minute=True)
        payload = providers.json_request(
            "POST", "https://threatfox-api.abuse.ch/api/v1/",
            headers={"Auth-Key": key},
            json={"query": "search_ioc", "search_term": domain, "exact_match": True},
        )
        status = payload.get("query_status")
        if status in {"no_result", "no_results"}:
            return providers.Result("no_results", "Sem correspondência exata de domínio no ThreatFox.")
        if status != "ok" or not isinstance(payload.get("data"), list):
            raise providers.SourceError("error", "O ThreatFox devolveu uma resposta inesperada.")
        entries = []
        for row in payload["data"][:30]:
            if not isinstance(row, dict) or row.get("ioc_type") != "domain":
                continue
            if str(row.get("ioc", "")).lower().rstrip(".") != domain:
                continue
            identifier = str(row.get("id", ""))
            if not re.fullmatch(r"[0-9]{1,12}", identifier):
                continue
            first_seen = row.get("first_seen")
            if isinstance(first_seen, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}", first_seen):
                first_seen += " UTC"
            entries.append(providers.item(
                "malware_indicator", "Domínio catalogado no ThreatFox",
                "O ThreatFox registou o domínio como indicador associado a malware. Confirma a data e o estado na referência.",
                "https://threatfox.abuse.ch/ioc/" + identifier + "/", "reported",
                scope="exact_domain_indicator", scan_at=providers.publication_date(first_seen),
            ))
            if len(entries) == 5:
                break
        return providers.Result("success" if entries else "no_results", "Consulta de correspondência exata no ThreatFox.", entries)

    return passive_sources.cached("threatfox", domain, request)


def sec_edgar(cik):
    agent = value("SEC_EDGAR_USER_AGENT")
    limit = number("SEC_EDGAR_DAILY_LIMIT", 5)
    if not agent or not limit:
        return providers.Result("not_configured", "SEC EDGAR requer um contacto do projeto e um limite configurados.")
    if not re.fullmatch(r"[0-9]{1,10}", cik) or not int(cik):
        return providers.Result("not_requested", "Indica o CIK público do emitente.")
    cik = cik.zfill(10)

    def request():
        providers.reserve("sec_edgar", limit, daily=True)
        providers.reserve("sec_edgar_minute", 1, minute=True)
        payload = providers.json_request(
            "GET", f"https://data.sec.gov/submissions/CIK{cik}.json",
            headers={"User-Agent": agent, "Accept": "application/json"},
        )
        if str(payload.get("cik", "")).lstrip("0") != cik.lstrip("0"):
            raise providers.SourceError("error", "O identificador do emitente devolvido pela SEC é diferente.")
        recent = payload.get("filings", {}).get("recent", {})
        fields = ("form", "items", "accessionNumber", "filingDate")
        columns = [recent.get(field) for field in fields]
        if not all(isinstance(column, list) for column in columns) or len({len(column) for column in columns}) != 1:
            raise providers.SourceError("error", "O histórico recente da SEC tem um formato inesperado.")
        name = str(payload.get("name") or f"CIK {cik}")[:100]
        entries = []
        for form, items, accession, published in zip(*columns):
            if form not in ("8-K", "8-K/A") or not isinstance(items, str) or "1.05" not in {item.strip() for item in items.split(",")}:
                continue
            if not isinstance(accession, str) or not re.fullmatch(r"[0-9]{10}-[0-9]{2}-[0-9]{6}", accession):
                continue
            address = f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{accession.replace('-', '')}/{accession}-index.htm"
            entries.append(providers.item(
                "issuer_disclosure", f"SEC {form} · Item 1.05 · {name}",
                "O emitente apresentou uma declaração de incidente. Confirma no documento se o incidente envolve a aplicação deste dossiê.",
                address, "reported", published, scope="declared_issuer", relevance="needs_review",
            ))
            if len(entries) == 5:
                break
        return providers.Result(
            "success" if entries else "no_results",
            "Histórico recente do emitente consultado para formulários 8-K e 8-K/A com Item 1.05.",
            entries,
        )

    return passive_sources.cached("sec_edgar", cik, request, ttl=21600)
