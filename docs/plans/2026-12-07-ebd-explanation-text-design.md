# Design: Extract the explanatory text ("Begleittext") per EBD

Issue: Hochfrequenz/ebdamame#558 · Repos touched: rebdhuhn, ebdamame, ebd_toolchain

## Intent

A planned EBD MCP server (Hochfrequenz/entscheidungsbaumdiagramme#757) shall let AI agents read not only the decision
tables but also the free text that EDI@Energy writes around each EBD (e.g. the long explanation of address matching in
E_0594, or how head/position/sum parts of invoices are checked). Without this text an agent understands a decision tree
only halfway.

This work is **prep work on the toolchain side only**: the text is extracted, modelled and written into the
machine-readable JSON per format version. The MCP server is not changed.

## Goals

- ebdamame extracts, per EBD key, the free text of that EBD's section as plain text.
- rebdhuhn carries it as an optional field on the existing EBD metadata.
- ebd_toolchain fills the field, so it ends up in `machine-readable_entscheidungsbaumdiagramme`.
- Snapshot tests make every change of the extracted text visible as a readable diff.

## Non-goals

- The general, document-level chapters ("Vorwort", "Wie sind die EBD-Tabellen zu lesen?", "Umgang mit den
  Antwortcodes", …). Possibly later.
- Changes to the MCP server (see "Accepted break").
- Code lists and answer-code sections (S_xxxx, G_xxxx, GS_xxx) inside an EBD section.
- Markdown or any other markup. Images, character formatting, footnotes.

## Anti-goals

- **Any risk to the working table extraction.** Parsing free text is expected to be messy. The text parser must not
  change `get_ebd_docx_tables`, `docxtableconverter.py`, or existing helpers, and a failure in it must never fail or
  alter the conversion of an EBD table.
- A breaking change to ebdamame's public API.

## Accepted break (decided)

rebdhuhn's `EbdTableMetaData` uses `extra="forbid"`. Every consumer that reads the regenerated JSON with an older
rebdhuhn will reject it. Concretely, the MCP server in `entscheidungsbaumdiagramme/mcp` (rebdhuhn pinned in its
`uv.lock`) skips files that fail validation, so it would load no EBDs until it bumps rebdhuhn. **This break is
accepted.** It is not fixed in this work; it must be called out in the rebdhuhn release notes and in the toolchain PR so
consumers bump rebdhuhn before (or together with) picking up the regenerated data.

## Findings (EBD 4.2 test document)

- ~580 non-empty paragraphs outside tables. 447 are inside an EBD section before its table, 104 after it (mostly
  captions like "Tabelle 1: …" of small helper tables), ~30 belong to general chapters.
- List paragraphs (style `Listenabsatz`) are frequent.
- 92 level-4 headings exist; they introduce G_/GS_ code lists and, in 26 cases, S_xxxx answer-code sections (e.g. in
  E_0200, E_0201, E_0226–E_0231, E_0458), each followed by a "Code" table.
- E_0220 has an S_0074 heading in style `Zwischenberschrift`, which is not a heading level.
- In E_0594 the helper table before the caption "Tabelle 2: Beispiele für Diakritische Zeichen" passes
  `table_is_an_ebd_table` (it contains "à"), although it is not a decision table.

## Approaches considered

1. **Optional text field on the existing metadata** *(chosen)*. New isolated function in ebdamame, new optional
   field `explanation` on rebdhuhn's `EbdTableMetaData`, toolchain sets it. Smallest change; text lands in the per-EBD
   JSON that already exists. Cost: larger JSON files; every reader gets the text; consumers with an older rebdhuhn
   break (accepted, see above).
2. **Separate file per EBD** (e.g. `E_0594.md` or an own JSON model next to the table JSON). Would avoid the break,
   but rejected: one more file type and sync point, and no Markdown wanted.
3. **Return the text from `get_ebd_docx_tables`.** One pass over the document, but a breaking return-type change and
   it entangles text parsing with the table code — contradicts the anti-goal.

Chosen: **1**. The MCP server can later expose the field as its own resource without sending it along in tool answers.

## Design

### rebdhuhn

- `EbdTableMetaData` gets `explanation: str | None = None` with a docstring: plain free text from the EBD's section in
  the source document, excluding the decision table and code lists.
- Old JSON stays valid for the new rebdhuhn. Release notes name the break for older readers. Released first.

### ebdamame

- New module `src/ebdamame/explanation.py`, exported from `ebdamame/__init__.py`:
  `get_ebd_explanation(docx_file_path: Path, ebd_key: str) -> str | None`.
- It only *calls* read-only helpers from `_docx_utils` (`get_tables_and_paragraphs`, `table_is_first_ebd_table`,
  `table_is_an_ebd_table`). It does not modify them or anything in `__init__.py` besides the export. Anything else it
  needs (e.g. a heading check for levels 1–4) it defines itself.
- **Section start:** after the paragraph whose text starts with `ebd_key` (same rule as `get_ebd_docx_tables`).
- **Section end** *(my call)*: at the next paragraph that is either
  - a heading of any level (Überschrift 1–4), or
  - a paragraph (any style) whose text starts with a code-list/answer-code key: `S_`, `G_` or `GS_` followed by
    digits. This catches cases like the `Zwischenberschrift` in E_0220.
- **Which tables are skipped** *(my call)*: only the decision table and its continuation — the first table that
  passes `table_is_first_ebd_table` ("Prüfende Rolle"), plus every later table in the section that passes
  `table_is_an_ebd_table` (mirrors the collection rule in `get_ebd_docx_tables`, which also collects continuation
  tables across non-empty paragraphs; the rule is re-implemented in the new module on purpose). Every table *before*
  the decision table, and every later table that does not look like an EBD table, is a helper table and is kept. In
  E_0594 all three helper tables ("Tabelle 1"–"Tabelle 3") come before the decision table, so "Tabelle 2" is kept.
- **Plain-text rendering** *(my call)*:
  - Paragraphs: stripped text, one paragraph per line, joined with `\n` (same as the existing `remark`).
  - List paragraphs (`Listenabsatz`, `Aufzhlungszeichen`): prefixed with `• `.
  - Helper tables: one line per row, cells joined with ` | `, newlines inside cells replaced by spaces.
  - Captions are kept as normal paragraphs. Empty paragraphs, images and formatting are dropped.
- **Hyphenation: no treatment (decided, explicit).** Text is taken verbatim from python-docx's `paragraph.text`. A
  typed hyphen stays exactly as written, whether it is a real compound ("nicht-tranchiert" in E_0604) or a manual line
  break hyphen left in by the authors ("Prozessbeschrei-bungen"). We do not try to tell them apart: the affected terms
  are often domain terms missing from any German dictionary, so a repair would guess wrong. Word's own soft hyphens
  (`<w:softHyphen/>`, 120 in the v4.2 document) are invisible markup that python-docx already leaves out of `.text`;
  that is kept as is too. The module docstring of `explanation.py` states this decision.
- Returns `None` if the section has no text or the key is not found in the document; raises `ValueError` for
  malformed keys, like the existing function.
- EBDs without a table keep their `remark` exactly as today. Their `explanation` follows the new rules and may differ
  from `remark` (e.g. no S_ heading text). *(my call)*

### ebd_toolchain

- Next to the existing table conversion per EBD, call `get_ebd_explanation` and set `metadata.explanation`.
- Wrap the call in `try/except Exception`: on failure log a warning (and report it with the existing error
  reporting as a warning category), leave the field `None`, and continue. Text problems never fail an EBD.
- Bump rebdhuhn and ebdamame, regenerate the machine-readable output per FV. The PR description names the consumer
  break.

### Tests (ebdamame)

- New file `unittests/test_explanation.py`, separate from the table tests.
- Snapshot test with syrupy, marker `snapshot`, using a single-file text extension so every EBD gets its own `.txt`
  snapshot file (reviewable as a plain text diff in PRs). Covers all EBDs of the v4.2 and v4.0b test documents via
  `get_all_ebd_keys` + subtests, like `test_extraction`.
- Targeted unit tests:
  - E_0594 contains bullets and all three helper tables, including "Tabelle 2".
  - An EBD with an S_ level-4 section (e.g. E_0200) and E_0220 (`Zwischenberschrift`) stop before the code section.
  - The decision table is never part of the output.
  - Invalid key → `ValueError`; unknown key → `None`.

### Release order

rebdhuhn → ebdamame (depends on new rebdhuhn) → ebd_toolchain.

## Left to the builder

- Handling of merged cells in helper tables.
- Name of the syrupy single-file extension class and snapshot directory layout.
