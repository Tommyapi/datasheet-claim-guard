# datasheet-claim-guard

Zero-dependency Python library and CLI for hardware engineering teams to maintain provenance-tiered (`T1` / `T2` / `T3` / `U`) specification claims, block cross-SKU parameter hallucination in technical support replies, and compile server-rendered Schema.org `TechArticle` + `FAQPage` JSON-LD `@graph` alongside `/llms.txt` and `/llms-full.txt`.

## Why this exists

Hardware families often share footprints while differing in electrical limits across sibling SKUs or PCB revisions (for example, one revision runs fixed `3.3 V` TTL UART while a sibling tolerates `5 V`, or an enable pin flips polarity across firmware batches). General documentation or `llms.txt` generators flatten product copy without distinguishing what is guaranteed by a controlled datasheet versus what is unverified across sibling models.

`datasheet-claim-guard` enforces four explicit provenance tiers on every atomic engineering claim:

- **`T1` (Controlled Document)**: Published verbatim in that exact SKU's controlled datasheet, register map, or regulatory certificate.
- **`T2` (Factory Engineering Confirmation)**: Confirmed in writing by hardware engineering for the exact named SKU/harness only (never extrapolated to sibling SKUs).
- **`T3` (Platform / Industry Standard Method)**: Standard host integration or verification procedure (not an SKU-specific electrical guarantee).
- **`U` (Unverified Boundary)**: Not established in controlled files or varies by revision; carries regex `forbidden_assertions` so automated support drafts cannot guess part numbers, pin polarities, or voltage limits.

## How it differs from existing open-source tools

| Project | Focus | Hardware SKU Provenance (`T1/T2/T3/U`) & Cross-SKU Guard | Compiles `TechArticle` + `FAQPage` JSON-LD + `/llms-full.txt` |
|---|---|---|---|
| `AnswerDotAI/llms-txt` | `/llms.txt` specification & site index helpers | No | `/llms.txt` only |
| `AgriciDaniel/claude-seo` | General web SEO / GEO / Schema auditing | No | General audit prompts |
| **`datasheet-claim-guard`** | **Hardware datasheet anti-hallucination + structured technical Q&A publishing** | **Yes (`audit-draft` blocks `U`-tier & cross-SKU assertions)** | **Yes (zero external dependencies)** |

## Dual-version implementation

Both a full CLI/library implementation and a minimal single-screen core ship in `datasheet_claim_guard/` and are verified for 100% output equivalence in `tests/test_guard.py`:

| Version | Module | Lines | External Dependencies | Trade-off |
|---|---|---|---|---|
| Readable | `datasheet_claim_guard/guard.py` | 228 | 0 (Python stdlib) | Full typing, descriptive `ClaimValidationError` diagnostics, and 4-subcommand CLI |
| Compact | `datasheet_claim_guard/guard_compact.py` | 48 | 0 (Python stdlib) | Minimal embeddable validator & compiler with identical JSON-LD / `llms.txt` output |

## Install

```bash
pip install .
```

## Quick start

```bash
# 1. Validate a provenance claim database
datasheet-claim-guard validate examples/sample_claims.json

# 2. Audit an outgoing customer support draft (returns exit code 1 if it asserts U-tier or cross-SKU guesses)
datasheet-claim-guard audit-draft examples/sample_claims.json reply_draft.txt

# 3. Compile server-rendered Schema.org Organization + TechArticle + FAQPage JSON-LD @graph
datasheet-claim-guard compile-jsonld examples/sample_claims.json \
  --org-name "ExampleOptics Corp" \
  --org-url "https://example.org" \
  --page-url "https://example.org/hardware-faq/" \
  --headline "Hardware Integration Provenance FAQ"

# 4. Compile /llms.txt or /llms-full.txt for long-context technical RAG
datasheet-claim-guard compile-llms examples/sample_claims.json \
  --title "ExampleOptics Engineering Docs" \
  --summary "Optical distance sensors and integration notes." \
  --page-url "https://example.org/hardware-faq/" \
  --full
```

## Run tests

```bash
python -m unittest discover -s tests -v
```

## Support / 打赏

If this project saved you time, you can buy the author a coffee in crypto. Thank you!
如果这个项目帮到了你，欢迎用加密货币打赏支持，谢谢！

| Network | Asset | Address |
|---|---|---|
| TRON (TRC20) | USDT | `TNGdTwE6opH6rmUyoG1JUR7FSyEb4k273R` |
| Ethereum / BNB Chain / Polygon | USDT | `0x59c43144a862b351fa1086ae842d1327c9d91613` |
| Ethereum / Arbitrum / Base | ETH | `0x59c43144a862b351fa1086ae842d1327c9d91613` |
| Bitcoin | BTC | `1RS6tWXHregLfEsiPzVUCUBuhgDg5uTSV` |
| Solana | USDT | `HZguEXfTtLChNdJTxAYCbcGscaqikz8JYrEpUhEyeVd9` |

Please send only the listed asset on the listed network — other tokens or networks may be lost.
请按表中对应的网络转对应的币种，转错币种或网络可能无法找回。

Built by tommyapi.com

## License

MIT, see [LICENSE](LICENSE).
