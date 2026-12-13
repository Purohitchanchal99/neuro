"""Generated, honest reports: licence audit and source catalogue."""
from collections import Counter
from datetime import date

from . import policy, registry
from .constants import PERMISSION_TIERS, PROFESSIONS


def _row(cells):
    return "| " + " | ".join(str(c if c is not None else "") .replace("|", "/") for c in cells) + " |"


def licence_audit(conn, countries):
    srcs = registry.list_sources(conn)
    tiers = Counter(s["permission_status"] for s in srcs)
    eligible = [s for s in srcs if policy.download_eligible(s)]
    out = [f"# Licence audit report (generated {date.today().isoformat()})", "",
           "Generated from the SQLite registry. Nothing here is a legal opinion; 'licence' values for unverified "
           "sources are what the publisher is *claimed* to say and have NOT been checked.", "",
           "## Summary", "",
           f"- Sources catalogued: **{len(srcs)}**",
           f"- Licence verified with evidence: **{sum(1 for s in srcs if s['licence_verified'])}**",
           f"- Eligible for download (all gates passed): **{len(eligible)}**",
           f"- Approved for retrieval: **{sum(1 for s in srcs if s['approved_for_retrieval'])}**", "",
           "## Tier counts", "", "| Tier | Meaning | Count |", "|---|---|---|"]
    out += [_row([t, d, tiers.get(t, 0)]) for t, d in PERMISSION_TIERS.items()]
    out += ["", "## Per-source audit", "",
            "| source_id | claimed licence | tier | licence verified | commercial | AI ingestion | download eligible | blockers |",
            "|---|---|---|---|---|---|---|---|"]
    for s in srcs:
        blockers = policy.download_gate(s)
        out.append(_row([s["source_id"], s["licence"], s["permission_status"], s["licence_verified"],
                         s["commercial_use_allowed"], s["AI_ingestion_allowed"], not blockers,
                         "; ".join(blockers) or "none"]))
    out += ["", "## Coverage by country and profession (catalogued sources, regardless of licence)", ""]
    profs = list(PROFESSIONS) + ["shared"]
    out += ["| profession | " + " | ".join(sorted(countries)) + " |", "|---|" + "---|" * len(countries)]
    for p in profs:
        counts = [sum(1 for s in srcs if s["profession"] == p and s["country"] == c) for c in sorted(countries)]
        out.append(_row([p] + counts))
    gaps = [p for p in PROFESSIONS if not any(s["profession"] == p or p in s["applicable_professions"] for s in srcs)]
    out += ["", "Professions with **no** catalogued candidate source yet: " + (", ".join(gaps) or "none") + "."]
    return "\n".join(out) + "\n"


def source_catalogue(conn):
    srcs = registry.list_sources(conn)
    out = [f"# Source catalogue (generated {date.today().isoformat()})", "",
           "Candidate sources only. Listing a source does **not** mean it may be downloaded or used. "
           "See `docs/LICENCE_POLICY.md`.", "",
           "| source_id | country | profession | classification | title | publisher | type | claimed licence | tier | access class |",
           "|---|---|---|---|---|---|---|---|---|---|"]
    for s in srcs:
        out.append(_row([s["source_id"], s["country"], s["profession"], s["classification"], s["title"],
                         s["publisher"], s["resource_type"], s["licence"], s["permission_status"], s["access_class"]]))
    return "\n".join(out) + "\n"
