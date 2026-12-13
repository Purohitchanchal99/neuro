"""Country-wise discovery catalogue for Neuronox knowledge sources.

The catalogue records candidate resources and their rights status. It does not
assume that free-to-read means downloadable, commercially reusable, or eligible
for AI ingestion. Actual ingestion remains controlled by source_registry.py.
"""
from __future__ import annotations
import argparse
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent
CATALOG_PATH = ROOT / "knowledge" / "catalog.json"
VALID_RIGHTS = {"granted", "denied", "permission_required", "unknown"}


def load_catalog(path: Path | str = CATALOG_PATH) -> dict:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    return load_catalog_from_data(data)


def load_catalog_from_data(data: dict) -> dict:
    if data.get("schema_version") != 1 or not isinstance(data.get("country_packs"), list):
        raise ValueError("Unsupported or invalid knowledge catalogue schema.")
    ids = []
    for pack in data["country_packs"]:
        if not pack.get("country_code") or not isinstance(pack.get("resources"), list):
            raise ValueError("Every country pack needs a country_code and resources list.")
        for resource in pack["resources"]:
            if not all(resource.get(k) for k in ("id", "title", "publisher", "subject", "url")):
                raise ValueError("Every resource needs id, title, publisher, subject and url.")
            if resource.get("ai_ingestion_permission") not in VALID_RIGHTS:
                raise ValueError(f"Invalid AI-ingestion rights status: {resource.get('id')}")
            if resource.get("commercial_use") not in VALID_RIGHTS:
                raise ValueError(f"Invalid commercial-use status: {resource.get('id')}")
            ids.append(resource["id"])
    if len(ids) != len(set(ids)):
        raise ValueError("Duplicate resource IDs in catalogue.")
    return data


def list_resources(data: dict | None = None) -> list[dict]:
    data = data or load_catalog()
    rows = []
    for pack in data["country_packs"]:
        for item in pack["resources"]:
            rows.append({"country": pack["country"], **item})
    return rows


def ingestion_candidates(data: dict | None = None) -> list[dict]:
    """Only return entries with explicit AI-ingestion and commercial clearance."""
    return [x for x in list_resources(data)
            if x.get("ai_ingestion_permission") == "granted"
            and x.get("commercial_use") == "granted"]


def main() -> None:
    parser = argparse.ArgumentParser(description="Inspect Neuronox country-wise medical source catalogue.")
    parser.add_argument("command", choices=["list", "eligible"])
    args = parser.parse_args()
    data = load_catalog()
    rows = ingestion_candidates(data) if args.command == "eligible" else list_resources(data)
    if not rows:
        print("No catalogue items are currently cleared for AI ingestion.")
        return
    for item in rows:
        print(f"{item['country']} | {item['id']} | {item['title']} | AI={item['ai_ingestion_permission']} | commercial={item['commercial_use']} | {item['url']}")

if __name__ == "__main__":
    main()
