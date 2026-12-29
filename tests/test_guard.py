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

    def test_validates_sample_and_compact_equivalence(self) -> None:
        w1 = validate_claims_doc(self.doc)
        w2 = guard_compact.validate_claims_doc(self.doc)
        self.assertEqual(w1, [])
        self.assertEqual(w2, [])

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
        self.assertEqual(len(hits1), 2)
        self.assertEqual([h["claim_id"] for h in hits1], [h["claim_id"] for h in hits2])

        clean_draft = (
            "DIST-100A uses fixed 3.3 V TTL UART logic and ships with a pre-crimped 6-pin 0.8 mm harness; "
            "the exact connector vendor series is not yet verified in controlled files."
        )
        self.assertEqual(audit_reply_draft(clean_draft, self.doc), [])
        self.assertEqual(guard_compact.audit_reply_draft(clean_draft, self.doc), [])

    def test_compiles_identical_jsonld_and_llms_across_both_versions(self) -> None:
        args = (self.doc, "ExampleOptics Corp", "https://example.org", "https://example.org/hardware-faq/", "Hardware Integration FAQ")
        g1 = compile_jsonld_graph(*args)
        g2 = guard_compact.compile_jsonld_graph(*args)
        self.assertEqual(g1, g2)
        self.assertEqual(len(g1["@graph"]), 3)
        self.assertEqual(g1["@graph"][2]["@type"], "FAQPage")
        self.assertEqual(len(g1["@graph"][2]["mainEntity"]), 2)

        l1 = compile_llms_txt(self.doc, "ExampleOptics", "Precision optical sensors.", "https://example.org/hardware-faq/", full=True)
        l2 = guard_compact.compile_llms_txt(self.doc, "ExampleOptics", "Precision optical sensors.", "https://example.org/hardware-faq/", full=True)
        self.assertEqual(l1, l2)
        self.assertIn("[C001 | T1 | DIST-100A | uart_logic_level]", l1)


if __name__ == "__main__":
    unittest.main()
