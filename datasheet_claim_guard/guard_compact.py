"""datasheet-claim-guard (Compact Version): semantically equivalent minimal core."""
from __future__ import annotations
import re
from .guard import AUTO_U_PATTERNS

TIERS, REQ, GEN = ("T1", "T2", "T3", "U"), ("id", "topic", "model", "parameter", "tier", "en", "conditions", "revision", "date"), {"ALL", "GENERAL", "CATALOG"}

def _pats(c: dict) -> list[str]:
    ps = list(c.get("forbidden_assertions", []))
    if c.get("tier") == "U" or (c.get("tier") == "T1" and "does not document a sleep mode" in str(c.get("en", "")).lower()):
        for pre, rs in AUTO_U_PATTERNS:
            if re.search(pre, str(c.get("parameter", "")), re.I):
                ps.extend(r for r in rs if r not in ps)
    return ps

def validate_claims_doc(doc: dict, require_source: bool = False) -> list[str]:
    if not isinstance(doc, dict) or not doc.get("topics") or not doc.get("claims"): raise ValueError("Invalid claims root")
    tids, cids, warns = set(), set(), []
    for t in doc["topics"]:
        if not t.get("id") or t["id"] in tids or not t.get("en"): raise ValueError(f"Bad topic {t}")
        tids.add(t["id"])
    for c in doc["claims"]:
        if any(not str(c.get(k, "")).strip() for k in REQ) or c["id"] in cids or c["topic"] not in tids or c["tier"] not in TIERS:
            raise ValueError(f"Bad claim {c.get('id')}")
        if require_source and not str(c.get("source", "")).strip(): raise ValueError(f"Missing source {c['id']}")
        cids.add(c["id"])
        if not str(c.get("source", "")).strip() and c["tier"] in ("T1", "T2"): warns.append(c["id"])
    return warns

def audit_reply_draft(text: str, doc: dict, mentioned_models: list[str] | None = None) -> list[dict]:
    validate_claims_doc(doc)
    mods = {m.upper() for m in (mentioned_models or [])} or {c["model"].upper() for c in doc["claims"] if c["model"].upper() not in GEN and re.search(r"\b" + re.escape(c["model"]) + r"\b", text, re.I)}
    out = []
    for c in doc["claims"]:
        m, ps = c["model"].upper(), _pats(c)
        if m not in GEN and ((mods and m not in mods and not any(any(x in p.upper() for x in mods) for p in ps)) or (not mods and not any(m in p.upper() for p in ps))):
            continue
        out.extend({"claim_id": c["id"], "model": c["model"], "tier": c["tier"], "pattern": p, "reason": c["parameter"]} for p in ps if re.search(p, text, re.I))
    return out

def compile_jsonld_graph(doc: dict, org_name: str, org_url: str, page_url: str, headline: str, lang: str = "en") -> dict:
    validate_claims_doc(doc)
    oid, by_t = org_url.rstrip("/") + "/#organization", {}
    for c in doc["claims"]: by_t.setdefault(c["topic"], []).append(c)
    qs = [{"@type": "Question", "name": f"{t['id']}: {t.get(lang) or t['en']}",
           "acceptedAnswer": {"@type": "Answer", "text": " ".join(f"[{c['tier']} {c['model']} {c['parameter']}] {(c.get(lang) or c['en'])} (Scope: {c['conditions']}; Rev: {c['revision']})" for c in by_t.get(t["id"], []))}} for t in doc["topics"]]
    return {"@context": "https://schema.org", "@graph": [
        {"@type": "Organization", "@id": oid, "name": org_name, "url": org_url},
        {"@type": "TechArticle", "@id": page_url.rstrip("/") + "/#article", "headline": headline, "url": page_url, "inLanguage": lang, "author": {"@id": oid}, "publisher": {"@id": oid}},
        {"@type": "FAQPage", "@id": page_url.rstrip("/") + "/#faq", "mainEntity": qs}]}

def compile_llms_txt(doc: dict, site_title: str, summary: str, page_url: str, full: bool = False) -> str:
    validate_claims_doc(doc)
    out = [f"# {site_title}\n\n> {summary}\n\n## Hardware Provenance Index\n\n- [Hardware Integration Provenance FAQ]({page_url}): {len(doc['topics'])} engineering topics and {len(doc['claims'])} T1/T2/T3/U provenance-tagged specification claims."]
    if full:
        out.append("\n## Atomic Provenance Claims\n")
        for t in doc["topics"]:
            out.append(f"### {t['id']}: {t['en']}")
            out.extend(f"- [{c['id']} | {c['tier']} | {c['model']} | {c['parameter']}] {c['en']} (Scope: {c['conditions']}; Rev: {c['revision']})" for c in doc["claims"] if c["topic"] == t["id"])
            out.append("")
    return "\n".join(out).rstrip() + "\n"
