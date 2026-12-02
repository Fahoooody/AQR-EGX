# T-144 — Phase 2: statement extraction into PIT fundamentals, local Arabic/English sentiment, AAOIFI Shariah screen

Status: DONE (on task/T-144; not integrated, not pushed)
Writer: Claude Code / claude-opus-5-5 (lead), since 2026-12-02 Cairo
Worktree: C:/Users/mofah/Desktop/AQR-EGX-wt/T-144 (side branch task/T-144b merged)
Branch: task/T-144
Base: task/T-143c 732c8d1
Resources: test-home for checks; research venv `C:\Users\mofah\AppData\Local\egx-research-py312` (-Python);
lakehouse home `C:/Users/mofah/Documents/ChatGPT/AQR/outputs/lakehouse_v2` (append-only).

## Goal (owner prompt v2, 2026-12-02, Phase 2)

Extract EGX statements (Arabic/English) into PIT fundamentals, add zero-quota local sentiment for disclosures/news,
and a deterministic AAOIFI/EGX33-style Shariah screen with dividend purification. Master plan: T-143.

## What was built

- `src/egxlab/extract/statements.py`, `lakehouse/fundamentals_labels.py`, `lakehouse/fundamentals_build.py`: PyMuPDF
  word-coordinate extraction with a bilingual label dictionary, unit/period/consolidation detection, identity check
  (assets = liabilities + equity within 0.5%), refusals counted (ambiguous dates, note pages, unit conflicts, ...).
  Table `fundamentals` (schema `lakehouse/4`), `fundamentals_asof`. Worker B5 (Sonnet): 9e42f02, bb62ae4.
- `src/egxlab/research/shariah.py`: `ShariahRule("aaoifi-21/1")` (debt/mcap < 30%, cash+interest securities/mcap <
  30%, non-compliant income/revenue < 5%, sector exclusions), purification %, PIT inputs; missing input → UNSCREENED.
- `lakehouse/text_schema.py`, `lakehouse/sentiment_build.py`: CAMeLBERT-mix sentiment (Arabic) and FinBERT (English),
  models pinned by hub revision + file sha256 under `outputs/models/*/MODEL_MANIFEST.json`, loaded offline,
  deterministic. Table `text_sentiment`. Worker B6 (Sonnet): 894fcd2 (task/T-144b, merged 4a78c1c).
- `lakehouse/store.py`: append-only `exclusions.jsonl` — a flawed batch is withdrawn from every read, never deleted
  (lead, 8668c18).

## Results on the real data (2026-12-02)

- Fundamentals: 29 PDFs read; 3 documents yield 15 facts (Juhayna JUFO FY2024/FY2025 consolidated + standalone, and
  a JUFO FY2019/20 net income with ISIN unmatched). 0 balance-sheet identity checks possible (no document had total
  assets, liabilities and equity on one page). INFI (6 PDFs) and EFIG (81 image-only pages) gave nothing; the 17
  `statements*.pdf` in Downloads have garbled text layers. Docling not used: its table model needs a download that
  failed offline; no OCR. Two batches from B5's first extractor generation (`8345e26b50ff38fc6ae58d07`,
  `fb119a5f08ba9311a9e1cda4`) are excluded with reasons in `lakehouse_v2/exclusions.jsonl`.
- Sentiment: 429 disclosures (Arabic + English headings) and 13 English news posts; 869 rows; labels overwhelmingly
  neutral (CAMeLBERT 422/429, FinBERT 436/440). AraFinNews exists on the hub but is a summarisation corpus without
  sentiment labels: no benchmark possible. No aubmindlab sentiment checkpoint exists, so AraBERT is not used.
- Shariah: 221 securities, all UNSCREENED (no sector data in the lake; filing facts for 1 company). No EGX33 list on
  disk; no agreement with EGX33 is claimed.

## Checks

| When (UTC) | Verdict | Tested identity | Command line | Stamp |
| --- | --- | --- | --- | --- |
| 2026-12-02 04:38 | PASS | `4a78c1c3` + init registration (committed 41d4df4) | pytest lakehouse core/extras/macro/bars + statements + shariah + text_sentiment | [Stamp](<C:/Users/mofah/Documents/ChatGPT/AQR/outputs/tasks/T-144/runs/20261202T043839090Z_0ed55c_4a78c1c3/stamp.json>) |
| 2026-12-02 04:38 | PASS | `8668c181` | exclude the two flawed fundamentals batches (fundamentals view: 15 rows) | [Stamp](<C:/Users/mofah/Documents/ChatGPT/AQR/outputs/tasks/T-144/runs/20261202T043818367Z_dc6e95_8668c181/stamp.json>) |
| 2026-12-02 04:34 | PASS | `bb62ae4a` | fundamentals_build over Downloads and pilot folders | [Stamp](<C:/Users/mofah/Documents/ChatGPT/AQR/outputs/tasks/T-144/runs/20261202T043447398Z_c8c14a_bb62ae4a/stamp.json>) |
| 2026-12-02 01:13 | PASS | `732c8d15` (task/T-144b) | test_text_sentiment.py | [Stamp](<C:/Users/mofah/Documents/ChatGPT/AQR/outputs/tasks/T-144/runs/20261202T011326651Z_c4d9ba_732c8d15/stamp.json>) |

## Limitations

- Statement coverage is one company. More facts need either OCR (PaddleOCR won the earlier Arabic trial) or text-layer
  PDFs for more companies; both are follow-ups, not guesses.
- The Arabic extraction path is unit-tested on labels, digits and dates, not on a real Arabic filing.
- Sentiment labels are near-constant on short headings: useful as tags, weak as a signal.

## Next action

Independent review together with T-143 (egx-reviewer), then integration by the owner.
