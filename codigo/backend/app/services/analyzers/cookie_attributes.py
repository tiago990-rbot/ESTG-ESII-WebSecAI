"""Retain only the position and security attributes of each Set-Cookie field."""
import re


COOKIE_NAME = re.compile(r"[!#$%&'*+.^_`|~0-9A-Za-z-]+")
COOKIE_VALUE = re.compile(r'[\x21\x23-\x2b\x2d-\x3a\x3c-\x5b\x5d-\x7e]*')
SAME_SITE = {"strict", "lax", "none"}


def observe_cookie_attributes(fields: list[str]) -> dict:
    observations = []
    for position, field in enumerate(fields, 1):
        pair, *parameters = field.split(";")
        name, equals, value = pair.strip().partition("=")
        if value.startswith('"') and value.endswith('"') and len(value) >= 2:
            value = value[1:-1]
        if not equals or not COOKIE_NAME.fullmatch(name) or not COOKIE_VALUE.fullmatch(value):
            observations.append({"position": position, "status": "unreadable"})
            continue

        attributes = {}
        for parameter in parameters:
            key, _, argument = parameter.strip().partition("=")
            attributes[key.strip().lower()] = argument.strip().lower()
        same_site = attributes.get("samesite", "missing")
        if "samesite" in attributes and same_site not in SAME_SITE:
            same_site = "invalid"
        observations.append({
            "position": position,
            "status": "observed",
            "secure": "secure" in attributes,
            "httponly": "httponly" in attributes,
            "same_site": same_site,
        })

    known = [row for row in observations if row["status"] == "observed"]
    unreadable = len(observations) - len(known)

    def every(check):
        if any(not check(row) for row in known):
            return False
        return True if known and not unreadable else None

    return {
        "has_cookies": True if known else None if unreadable else False,
        "total": len(known),
        "observations": observations,
        "all_secure": every(lambda row: row["secure"]),
        "all_httponly": every(lambda row: row["httponly"]),
        "all_samesite": every(lambda row: row["same_site"] != "missing"),
        "all_samesite_valid": every(lambda row: row["same_site"] in SAME_SITE and (row["same_site"] != "none" or row["secure"])),
    }
