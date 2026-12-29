from __future__ import annotations

import json
import unittest
from pathlib import Path

from datasheet_claim_guard import (
    ClaimValidationError,
    audit_reply_draft,
    compile_jsonld_graph,
    compile_llms_txt,
    load_claims_doc,
    validate_claims_doc,
)
from datasheet_claim_guard import guard_compact

SAMPLE_PATH = Path(__file__).resolve().parent.parent / "examples" / "sample_claims.json"


class TestDatasheetClaimGuard(unittest.TestCase):
    def setUp(self) -> None:
        self.doc = load_claims_doc(SAMPLE_PATH)

    def test_validates_sample_and_require_source_mode(self) -> None:
        w1 = validate_claims_doc(self.doc)
        w2 = guard_compact.validate_claims_doc(self.doc)
        self.assertEqual(len(w1), len(w2))
        with self.assertRaises(ClaimValidationError):
            validate_claims_doc(self.doc, require_source=True)
        with self.assertRaises(ValueError):
            guard_compact.validate_claims_doc(self.doc, require_source=True)

    def test_rejects_invalid_tier(self) -> None:
        bad = json.loads(SAMPLE_PATH.read_text(encoding="utf-8"))
        bad["claims"][0]["tier"] = "GUESS"
        with self.assertRaises(ClaimValidationError):
            validate_claims_doc(bad)
        with self.assertRaises(ValueError):
            guard_compact.validate_claims_doc(bad)

    def test_blocks_unverified_connector_and_cross_sku_voltage_hallucination(self) -> None:
        bad_draft = "For DIST-100A, the mating plug is SUR0.8 and DIST-100A is 5 V tolerant on UART."
        hits1 = audit_reply_draft(bad_draft, self.doc)
        hits2 = guard_compact.audit_reply_draft(bad_draft, self.doc)
        self.assertGreaterEqual(len(hits1), 2)
        self.assertEqual([h["claim_id"] for h in hits1], [h["claim_id"] for h in hits2])

    def test_auto_synthesizes_u_tier_voltage_and_sleep_guards_without_custom_regex(self) -> None:
        manifest = {
            "topics": [
                {"id": "Q01", "en": "UART limits and stop behavior"},
            ],
            "claims": [
                {
                    "id": "C01", "topic": "Q01", "model": "MOD-N2", "parameter": "uart_logic",
                    "tier": "U", "en": "TX and RX voltages remain unconfirmed.",
                    "conditions": "Rev A", "revision": "KB", "source": "notes.md", "date": "2026-12-30",
                },
                {
                    "id": "C02", "topic": "Q01", "model": "MOD-22", "parameter": "stop",
                    "tier": "T1", "en": "The UART stop command stops measurement. It does not document a sleep mode.",
                    "conditions": "UART", "revision": "V3", "source": "manual.pdf", "date": "2026-12-30",
                },
                {
                    "id": "C03", "topic": "Q01", "model": "MOD-22", "parameter": "stop_current",
                    "tier": "U", "en": "Stopped current is unverified.",
                    "conditions": "Powered", "revision": "KB", "source": "notes.md", "date": "2026-12-30",
                },
            ],
        }
        for neg in (
            "MOD-N2 UART RX accepts 5 V.",
            "MOD-22 Stop Ranging switches off all power.",
            "MOD-N2 的串口可直接接 5 V。",
        ):
            self.assertGreaterEqual(len(audit_reply_draft(neg, manifest)), 1, neg)
            self.assertGreaterEqual(len(guard_compact.audit_reply_draft(neg, manifest)), 1, neg)

    def test_compiles_identical_jsonld_and_llms_across_both_versions(self) -> None:
        args = (self.doc, "ExampleOptics Corp", "https://example.org", "https://example.org/hardware-faq/", "Hardware Integration FAQ")
        g1 = compile_jsonld_graph(*args)
        g2 = guard_compact.compile_jsonld_graph(*args)
        self.assertEqual(g1, g2)
        l1 = compile_llms_txt(self.doc, "ExampleOptics", "Precision optical sensors.", "https://example.org/hardware-faq/", full=True)
        l2 = guard_compact.compile_llms_txt(self.doc, "ExampleOptics", "Precision optical sensors.", "https://example.org/hardware-faq/", full=True)
        self.assertEqual(l1, l2)


if __name__ == "__main__":
    unittest.main()
