"""datasheet-claim-guard (Readable Version):
Zero-dependency provenance validator and Schema.org / llms.txt compiler for hardware engineering teams.

Prevents cross-SKU parameter extrapolation by requiring every specification claim to carry an explicit
provenance tier:
  - T1: Published verbatim in the exact model's controlled datasheet, register map, or certificate.
  - T2: Confirmed in writing by factory hardware engineering for the exact named SKU/revision only.
  - T3: Standard platform or industry integration procedure (never presented as SKU-specific guarantee).
  - U : Unverified or revision-dependent boundary (must never be asserted as fact or extrapolated).
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

VALID_TIERS = ("T1", "T2", "T3", "U")
REQUIRED_CLAIM_KEYS = ("id", "topic", "model", "parameter", "tier", "en", "conditions", "revision", "date")


class ClaimValidationError(ValueError):
    """Raised when a hardware claim database violates provenance rules."""


def load_claims_doc(path: str | Path) -> dict[str, Any]:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    validate_claims_doc(data)
    return data


def validate_claims_doc(doc: dict[str, Any]) -> list[str]:
    if not isinstance(doc, dict):
        raise ClaimValidationError("Root document must be a JSON object.")
    topics = doc.get("topics")
    claims = doc.get("claims")
    if not isinstance(topics, list) or not topics:
        raise ClaimValidationError("'topics' must be a non-empty list.")
    if not isinstance(claims, list) or not claims:
        raise ClaimValidationError("'claims' must be a non-empty list.")

    topic_ids: set[str] = set()
    for idx, topic in enumerate(topics):
        tid = topic.get("id", "")
        if not tid or tid in topic_ids:
            raise ClaimValidationError(f"Duplicate or missing topic id at index {idx}: {tid!r}")
        if not topic.get("en"):
            raise ClaimValidationError(f"Topic {tid} missing 'en' question heading.")
        topic_ids.add(tid)

    claim_ids: set[str] = set()
    warnings: list[str] = []
    for idx, claim in enumerate(claims):
        for key in REQUIRED_CLAIM_KEYS:
            if not str(claim.get(key, "")).strip():
                raise ClaimValidationError(f"Claim at index {idx} missing required field {key!r}.")
        cid = claim["id"]
        if cid in claim_ids:
            raise ClaimValidationError(f"Duplicate claim id: {cid!r}")
        claim_ids.add(cid)
        if claim["topic"] not in topic_ids:
            raise ClaimValidationError(f"Claim {cid} references unknown topic {claim['topic']!r}.")
        tier = claim["tier"]
        if tier not in VALID_TIERS:
            raise ClaimValidationError(f"Claim {cid} has invalid tier {tier!r}; expected one of {VALID_TIERS}.")
        if tier == "U":
            forbidden_assertions = claim.get("forbidden_assertions", [])
            if not isinstance(forbidden_assertions, list):
                raise ClaimValidationError(f"Claim {cid} 'forbidden_assertions' must be a list when present.")
            if not forbidden_assertions:
                warnings.append(f"U-tier claim {cid} ({claim['model']} {claim['parameter']}) has no forbidden_assertions patterns.")
    return warnings


def audit_reply_draft(draft_text: str, doc: dict[str, Any], mentioned_models: list[str] | None = None) -> list[dict[str, str]]:
    """Check an engineering reply draft against U-tier forbidden assertions and cross-SKU extrapolation."""
    validate_claims_doc(doc)
    active_models = {
        m.upper() for m in (mentioned_models or [])
    } or {
        c["model"].upper()
        for c in doc["claims"]
        if c["model"].upper() != "ALL" and re.search(r"\b" + re.escape(c["model"]) + r"\b", draft_text, re.I)
    }

    findings: list[dict[str, str]] = []
    for claim in doc["claims"]:
        model = claim["model"].upper()
        pats = claim.get("forbidden_assertions", [])
        if model != "ALL" and active_models and model not in active_models:
            if not any(any(am in p.upper() for am in active_models) for p in pats):
                continue
        for pat in pats:
            if re.search(pat, draft_text, re.I):
                findings.append({
                    "claim_id": claim["id"],
                    "model": claim["model"],
                    "tier": claim["tier"],
                    "pattern": pat,
                    "reason": f"Draft asserts unverified/forbidden pattern {pat!r} on {claim['model']} ({claim['parameter']}).",
                })
    return findings


def compile_jsonld_graph(
    doc: dict[str, Any],
    org_name: str,
    org_url: str,
    page_url: str,
    headline: str,
    lang: str = "en",
) -> dict[str, Any]:
    """Compile server-renderable Schema.org Organization + TechArticle + FAQPage JSON-LD @graph."""
    validate_claims_doc(doc)
    org_id = org_url.rstrip("/") + "/#organization"
    by_topic: dict[str, list[dict[str, Any]]] = {}
    for c in doc["claims"]:
        by_topic.setdefault(c["topic"], []).append(c)

    questions = []
    for t in doc["topics"]:
        q_text = t.get(lang) or t["en"]
        parts = [
            f"[{c['tier']} {c['model']} {c['parameter']}] {(c.get(lang) or c['en'])} (Scope: {c['conditions']}; Rev: {c['revision']})"
            for c in by_topic.get(t["id"], [])
        ]
        questions.append({
            "@type": "Question",
            "name": f"{t['id']}: {q_text}",
            "acceptedAnswer": {"@type": "Answer", "text": " ".join(parts)},
        })

    return {
        "@context": "https://schema.org",
        "@graph": [
            {"@type": "Organization", "@id": org_id, "name": org_name, "url": org_url},
            {
                "@type": "TechArticle",
                "@id": page_url.rstrip("/") + "/#article",
                "headline": headline,
                "url": page_url,
                "inLanguage": lang,
                "author": {"@id": org_id},
                "publisher": {"@id": org_id},
            },
            {"@type": "FAQPage", "@id": page_url.rstrip("/") + "/#faq", "mainEntity": questions},
        ],
    }


def compile_llms_txt(doc: dict[str, Any], site_title: str, summary: str, page_url: str, full: bool = False) -> str:
    """Compile /llms.txt (concise index) or /llms-full.txt (inline provenance claims for long-context RAG)."""
    validate_claims_doc(doc)
    lines = [
        f"# {site_title}",
        "",
        f"> {summary}",
        "",
        "## Hardware Provenance Index",
        "",
        f"- [Hardware Integration Provenance FAQ]({page_url}): {len(doc['topics'])} engineering topics and {len(doc['claims'])} T1/T2/T3/U provenance-tagged specification claims.",
    ]
    if full:
        lines.extend(["", "## Atomic Provenance Claims", ""])
        by_topic: dict[str, list[dict[str, Any]]] = {}
        for c in doc["claims"]:
            by_topic.setdefault(c["topic"], []).append(c)
        for t in doc["topics"]:
            lines.append(f"### {t['id']}: {t['en']}")
            for c in by_topic.get(t["id"], []):
                lines.append(f"- [{c['id']} | {c['tier']} | {c['model']} | {c['parameter']}] {c['en']} (Scope: {c['conditions']}; Rev: {c['revision']})")
            lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="datasheet-claim-guard", description="Validate T1/T2/T3/U hardware claims and compile JSON-LD / llms.txt.")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_val = sub.add_parser("validate", help="Validate a claims JSON file")
    p_val.add_argument("claims_json")

    p_aud = sub.add_parser("audit-draft", help="Audit an engineering reply draft for unverified U-tier assertions")
    p_aud.add_argument("claims_json")
    p_aud.add_argument("draft_file")

    p_ld = sub.add_parser("compile-jsonld", help="Emit Schema.org TechArticle + FAQPage JSON-LD @graph")
    p_ld.add_argument("claims_json")
    p_ld.add_argument("--org-name", required=True)
    p_ld.add_argument("--org-url", required=True)
    p_ld.add_argument("--page-url", required=True)
    p_ld.add_argument("--headline", required=True)

    p_llms = sub.add_parser("compile-llms", help="Emit /llms.txt or /llms-full.txt")
    p_llms.add_argument("claims_json")
    p_llms.add_argument("--title", required=True)
    p_llms.add_argument("--summary", required=True)
    p_llms.add_argument("--page-url", required=True)
    p_llms.add_argument("--full", action="store_true")

    args = parser.parse_args(argv)
    doc = load_claims_doc(args.claims_json)

    if args.cmd == "validate":
        warns = validate_claims_doc(doc)
        print(f"OK: {len(doc['topics'])} topics, {len(doc['claims'])} claims validated ({len(warns)} warnings).")
        return 0
    if args.cmd == "audit-draft":
        draft = Path(args.draft_file).read_text(encoding="utf-8")
        hits = audit_reply_draft(draft, doc)
        if hits:
            print(json.dumps({"status": "BLOCKED", "findings": hits}, indent=2, ensure_ascii=False))
            return 1
        print(json.dumps({"status": "PASS", "findings": []}))
        return 0
    if args.cmd == "compile-jsonld":
        print(json.dumps(compile_jsonld_graph(doc, args.org_name, args.org_url, args.page_url, args.headline), indent=2, ensure_ascii=False))
        return 0
    if args.cmd == "compile-llms":
        sys.stdout.write(compile_llms_txt(doc, args.title, args.summary, args.page_url, full=args.full))
        return 0
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
