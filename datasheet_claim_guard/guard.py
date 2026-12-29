"""datasheet-claim-guard (Readable Version):
Zero-dependency provenance validator and Schema.org / llms.txt compiler for hardware engineering teams.

Enforces four explicit provenance tiers (T1, T2, T3, U), requires a verifiable provenance source,
and blocks unsupported technical assertions on U-tier / negative-scope claims even when custom regexes are omitted.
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

# Built-in semantic hazard patterns automatically synthesized for U-tier or sleep-negated hardware parameters
AUTO_U_PATTERNS: list[tuple[str, list[str]]] = [
    (
        r"(uart|ttl|serial|logic|tx|rx|voltage)",
        [
            r"(?:accepts?|tolerates?|supports?|works?\s+with|compatible\s+with|connect(?:ed)?\s+(?:directly\s+)?to)\s*(?:3\.3\s*V\s*(?:and|/|or)\s*)?(?:5|12|24)\s*V",
            r"(?:5|12|24)\s*V\s*(?:tolerant|compatible|uart|ttl|logic|input|rx|tx)",
            r"(?:直接接|可接|兼容|耐压|支持)\s*(?:5|12|24)\s*V",
        ],
    ),
    (
        r"(stop|sleep|standby|idle_current|stop_current)",
        [
            r"(?:enters?|puts?\s+it\s+(?:in|to)|switches?\s+off\s+all|cuts?\s+all|zero)\s*(?:deep\s*)?(?:sleep|power)",
            r"(?:进入|切入)?(?:深度休眠|休眠模式|完全断电|零功耗)",
        ],
    ),
    (
        r"(connector|plug|header)",
        [
            r"\b(?:JST|Molex|Hirose|SUR0?\.8|BM0\dB|GH1\.25|SH1\.0|PicoBlade)\b",
        ],
    ),
    (
        r"(iec_report|certification)",
        [
            r"(?:includes?|provides?|holds?|has)\s+(?:an?\s+)?(?:independent|accredited|third-party)\s+IEC\s*60825-1\s+(?:test\s+)?report",
            r"(?:已有|附带|提供)(?:独立|第三方)\s*IEC\s*60825-1\s*(?:检测|测试)?报告",
        ],
    ),
    (
        r"(mount_pitch|mount_load|torque)",
        [
            r"\b\d+(?:\.\d+)?\s*(?:N\.?m|kgf|mm\s+hole\s+(?:pitch|spacing))\b",
        ],
    ),
]


class ClaimValidationError(ValueError):
    """Raised when a hardware claim database violates provenance rules."""


def synthesized_patterns_for_claim(claim: dict[str, Any]) -> list[str]:
    pats = list(claim.get("forbidden_assertions", []))
    tier = claim.get("tier", "")
    param = str(claim.get("parameter", ""))
    en_low = str(claim.get("en", "")).lower()
    is_sleep_negation = (tier == "T1" and "does not document a sleep mode" in en_low)
    if tier != "U" and not is_sleep_negation:
        return pats
    for param_re, rules in AUTO_U_PATTERNS:
        if re.search(param_re, param, re.I):
            for r in rules:
                if r not in pats:
                    pats.append(r)
    return pats


def load_claims_doc(path: str | Path) -> dict[str, Any]:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    validate_claims_doc(data)
    return data


def validate_claims_doc(doc: dict[str, Any], require_source: bool = False) -> list[str]:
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
        src_val = str(claim.get("source", "")).strip()
        if require_source and not src_val:
            raise ClaimValidationError(f"Claim {cid} missing required provenance 'source'.")
        if not src_val and tier in ("T1", "T2"):
            warnings.append(f"Claim {cid} ({tier}) has no explicit 'source' path/URL (only revision={claim['revision']!r}).")
        if "forbidden_assertions" in claim and not isinstance(claim["forbidden_assertions"], list):
            raise ClaimValidationError(f"Claim {cid} 'forbidden_assertions' must be a list when present.")
    return warnings


def audit_reply_draft(draft_text: str, doc: dict[str, Any], mentioned_models: list[str] | None = None) -> list[dict[str, str]]:
    """Check an engineering reply draft against custom + synthesized U-tier / cross-SKU assertions."""
    validate_claims_doc(doc)
    generic_buckets = {"ALL", "GENERAL", "CATALOG"}
    active_models = {
        m.upper() for m in (mentioned_models or [])
    } or {
        c["model"].upper()
        for c in doc["claims"]
        if c["model"].upper() not in generic_buckets and re.search(r"\b" + re.escape(c["model"]) + r"\b", draft_text, re.I)
    }

    findings: list[dict[str, str]] = []
    for claim in doc["claims"]:
        model = claim["model"].upper()
        pats = synthesized_patterns_for_claim(claim)
        if model not in generic_buckets:
            if active_models and model not in active_models:
                if not any(any(am in p.upper() for am in active_models) for p in pats):
                    continue
            elif not active_models:
                if not any(model in p.upper() for p in pats):
                    continue
        for pat in pats:
            if re.search(pat, draft_text, re.I):
                findings.append({
                    "claim_id": claim["id"],
                    "model": claim["model"],
                    "tier": claim["tier"],
                    "pattern": pat,
                    "reason": f"Draft asserts unsupported pattern {pat!r} on {claim['model']} ({claim['parameter']}).",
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
    p_val.add_argument("--require-source", action="store_true")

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
        warns = validate_claims_doc(doc, require_source=args.require_source)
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
