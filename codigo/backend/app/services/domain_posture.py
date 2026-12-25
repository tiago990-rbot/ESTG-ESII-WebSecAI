"""Scope and compare saved domain observations."""
from app.services.scan_explanations import scan_checks

THREAT_SOURCES = {"urlhaus", "osint", "hibp_catalog", "exposure", "threatfox"}
COMPLETE = {"success", "no_results", "demo"}


def threat_signal(entry: dict) -> bool:
    review = entry.get("review") or {}
    if review.get("is_current") and (
        review.get("status") == "contested" or review.get("identity_status") == "does_not_match"
    ):
        return False
    category, provider, meta = entry["category"], entry["provider"], entry.get("meta", {})
    if meta.get("retained_from_earlier_attempt"):
        return False
    if provider == "urlhaus":
        return category == "malware"
    if provider == "threatfox":
        return category == "malware_indicator" and meta.get("scope") == "exact_domain_indicator"
    if provider == "exposure":
        return category == "exposure"
    if provider == "hibp_catalog":
        return category == "public_breach_metadata" and bool(meta.get("verified")) and not meta.get("fabricated")
    return provider == "osint" and category == "incident_report" and meta.get("scope") == "public_security_disclosure"


def compare_posture(before: dict, after: dict) -> list[dict]:
    def technical_checks(snapshot):
        technical = snapshot.get("technical") or {}
        return {entry["check_id"]: entry for entry in scan_checks(technical.get("details") or {})}

    def header_state(snapshot, name):
        details = (snapshot.get("technical") or {}).get("details") or {}
        http = details.get("http") or {}
        present = (http.get("headers") or {}).get(name)
        assessed = bool((http.get("header_assessments") or {}).get(name))
        return present, assessed

    def runs(snapshot):
        return {run["provider"]: run["status"] for run in snapshot["runs"]}

    def signals(snapshot):
        return {
            (entry["provider"], entry["source_url"], entry["title"], entry["meta"].get("indicator", "")): entry
            for entry in snapshot["evidence"] if threat_signal(entry)
        }

    earlier_runs, current_runs = runs(before), runs(after)
    earlier_checks, current_checks = technical_checks(before), technical_checks(after)
    changes = []
    technical_changed = earlier_runs.get("technical") in COMPLETE and current_runs.get("technical") in COMPLETE
    for key in dict.fromkeys([*earlier_checks, *current_checks]) if technical_changed else ():
        previous, current = earlier_checks.get(key, {}), current_checks.get(key, {})
        old, new = previous.get("observation"), current.get("observation")
        if key.startswith("headers.") and old != new:
            # Older collections stored only presence. A new label is not a change.
            name = key.removeprefix("headers.")
            was_present, was_assessed = header_state(before, name)
            is_present, is_assessed = header_state(after, name)
            if isinstance(was_present, bool) and was_present is is_present and not (was_assessed and is_assessed):
                continue
        if old != new:
            changes.append({
                "id": key, "group": "Análise técnica", "label": (current or previous)["label"],
                "before": old, "after": new,
            })

    earlier_signals, current_signals = signals(before), signals(after)
    for key in dict.fromkeys([*earlier_signals, *current_signals]):
        previous, current = earlier_signals.get(key), current_signals.get(key)
        provider, _, label, _ = key
        if bool(previous) == bool(current):
            continue
        changes.append({
            "id": (current or previous)["id"], "group": "Threat Intelligence", "label": label,
            "before": "Sinal registado" if previous else "Sem correspondência nesta recolha" if earlier_runs.get(provider) in COMPLETE else None,
            "after": "Sinal registado" if current else "Sem correspondência nesta recolha" if current_runs.get(provider) in COMPLETE else None,
        })

    for provider in sorted(THREAT_SOURCES | {"technical", "urlscan", "google_safe_browsing", "sec_edgar"}):
        old, new = earlier_runs.get(provider), current_runs.get(provider)
        if old != new:
            changes.append({"id": provider, "group": "Cobertura", "label": provider, "before": old, "after": new})
    return changes
