# EBD Explanation Text Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Extract the free text around each EBD from the EBD .docx as plain text and write it into the per-EBD JSON
as `metadata.explanation`.

**Architecture:** rebdhuhn gets an optional `explanation` field on `EbdTableMetaData`. ebdamame gets a new, isolated
module `explanation.py` with `get_ebd_explanation(path, key) -> str | None` that never touches the table extraction.
ebd_toolchain calls it per EBD, sets the field, and reports failures as a warning without failing the EBD.

**Tech Stack:** Python, python-docx, pydantic v2, pytest, syrupy 6.1.1 (single-file snapshots), pytest-subtests, uv.

**Spec:** `docs/plans/2026-12-07-ebd-explanation-text-design.md` (ebdamame repo)

## Global Constraints

- Plain text only. No Markdown or other markup in the extracted text or the snapshots.
- Do not modify `get_ebd_docx_tables`, `src/ebdamame/docxtableconverter.py`, or any function in
  `src/ebdamame/_docx_utils.py`. The only change to `src/ebdamame/__init__.py` is the new export.
- A failure in the text extraction must never fail or alter an EBD's table conversion in the toolchain.
- New rebdhuhn field: `explanation: str | None = None` on `EbdTableMetaData`. No other model changes.
- Accepted break: consumers with an older rebdhuhn reject the new JSON (`extra="forbid"`). Name it in the rebdhuhn
  PR/release notes and in the toolchain PR description. Do not change the MCP server.
- General document chapters are out of scope.
- Hyphenation: no treatment. Text is taken verbatim from `paragraph.text`; typed hyphens (real or manual line-break
  hyphens like "Prozessbeschrei-bungen") are kept, nothing is joined or repaired. State this in the module docstring.
- Each repo: work on a feature branch `feat/ebd-explanation-text`, one PR per repo. Commit messages end with
  `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`; PR bodies end with
  `🤖 Generated with [Claude Code](https://claude.com/claude-code)`.
- Repos: `/home/konstantin/rebdhuhn`, `/home/konstantin/ebdamame`, `/home/konstantin/ebd_toolchain`. Run tests with
  `uv run pytest` in each repo. Linting follows each repo's existing tox/pre-commit setup (black, isort, pylint, mypy).

## Review Focus

1. Continuation tables of a decision table separated by a text paragraph must not leak into the explanation as
   "helper table" rows → covered by the "no step-result cells" assertion in Task 2 and by snapshot review in Task 3.
2. EBD sections that hold only S_/G_ code lists (E_0200, E_0220) must yield `None`, not the code table → Task 2.
3. Table-less EBDs (E_0621) must still get their sentence as explanation → Task 2.
4. An EBD key appearing at the very end of the document (no following heading) must not raise → Task 2
   (last key from `get_all_ebd_keys`).
5. The toolchain must still write `E_xxxx.json` when `get_ebd_explanation` raises → Task 4.

---

### Task 1: rebdhuhn — `explanation` field

**Files:**
- Modify: `/home/konstantin/rebdhuhn/src/rebdhuhn/models/ebd_table.py` (class `EbdTableMetaData`, after `remark`)
- Test: `/home/konstantin/rebdhuhn/unittests/test_ebd_table_models.py`

**Interfaces:**
- Produces: `EbdTableMetaData.explanation: str | None = None`

- [ ] **Step 1: Create branch** `git switch -c feat/ebd-explanation-text` in the rebdhuhn repo.

- [ ] **Step 2: Write the failing tests**

```python
def test_metadata_explanation_defaults_to_none():
    md = EbdTableMetaData(ebd_code="E_0003", chapter="c", section="s", ebd_name="n", role="ÜNB")
    assert md.explanation is None

def test_metadata_explanation_round_trip():
    md = EbdTableMetaData(
        ebd_code="E_0003", chapter="c", section="s", ebd_name="n", role="ÜNB",
        explanation="Erste Zeile\n• Punkt\nA | B",
    )
    assert EbdTableMetaData.model_validate_json(md.model_dump_json()) == md

def test_metadata_json_without_explanation_still_valid():
    raw = '{"ebd_code":"E_0003","chapter":"c","section":"s","ebd_name":"n","role":"ÜNB"}'
    assert EbdTableMetaData.model_validate_json(raw).explanation is None
```

- [ ] **Step 3: Run** `uv run pytest unittests/test_ebd_table_models.py -k explanation -v` → FAIL (unexpected field /
  missing attribute).

- [ ] **Step 4: Add the field** with docstring: plain free text from the EBD's section in the source document
  (paragraphs one per line, list items prefixed with `• `, helper-table rows with cells joined by ` | `), excluding the
  decision table and code lists; `None` if the section has no text or it was not extracted.

- [ ] **Step 5: Run** the full suite `uv run pytest` → PASS. Existing snapshot tests may now include
  `'explanation': None`; if so, run `uv run pytest --snapshot-update`, inspect the diff (only added `explanation` keys),
  and include it.

- [ ] **Step 6: Commit and open a PR.** PR body names the accepted break: readers pinned to an older rebdhuhn reject
  JSON containing `explanation` (e.g. the MCP server in entscheidungsbaumdiagramme); they must bump rebdhuhn before
  consuming regenerated data. A human releases rebdhuhn after merge.

---

### Task 2: ebdamame — `get_ebd_explanation`

**Files:**
- Create: `src/ebdamame/explanation.py`
- Modify: `src/ebdamame/__init__.py` (import + `__all__` entry `"get_ebd_explanation"` only)
- Test: `unittests/test_explanation.py`

**Interfaces:**
- Consumes (read-only, from `ebdamame._docx_utils`): `EBD_KEY_PATTERN`, `get_tables_and_paragraphs(document)`,
  `table_is_first_ebd_table(table)`, `table_is_an_ebd_table(table)`; from `ebdamame`: `get_document(path)`.
- Produces: `get_ebd_explanation(docx_file_path: Path, ebd_key: str) -> str | None`

Independent of Task 1 (returns `str`, no rebdhuhn change needed). Work on branch `feat/ebd-explanation-text` (exists).

- [ ] **Step 1: Write the failing tests** in `unittests/test_explanation.py` (constants from `unittests/__init__.py`):

```python
def test_e0594_contains_text_bullets_and_all_helper_tables():
    text = get_ebd_explanation(EBD_V42, "E_0594")
    assert text is not None
    assert text.startswith("Ablauf der Prüfung und Erstellen der Trefferlisten:")
    assert "• Es gibt genau einen Treffer" in text.splitlines()
    for caption in ("Tabelle 1: Ersetzen von Umlauten und Zeichen",
                    "Tabelle 2: Beispiele für Diakritische Zeichen",
                    "Tabelle 3 Beispiele für Interpunktionszeichen:"):
        assert caption in text
    assert any(line.startswith("Eingabe: | ") for line in text.splitlines())          # helper table 1
    assert any(line.startswith("Schrägstrich von links unten nach rechts | ") for line in text.splitlines())  # table 2
    assert "Prüfende Rolle" not in text                                               # decision table skipped

def test_no_decision_table_cells_leak_into_any_explanation():
    # review focus 1: no step-result cells like "ja  5" / "nein Ende" from a (continuation) decision table
    for ebd_key in get_all_ebd_keys(EBD_V42):
        text = get_ebd_explanation(EBD_V42, ebd_key) or ""
        assert "Prüfende Rolle" not in text, ebd_key
        assert "" not in text, ebd_key

@pytest.mark.parametrize("ebd_key", ["E_0200", "E_0220"])  # level-4 S_ heading / Zwischenberschrift S_0074
def test_code_list_sections_are_not_part_of_the_explanation(ebd_key):
    assert get_ebd_explanation(EBD_V42, ebd_key) is None

def test_table_less_ebd_gets_its_sentence():
    assert get_ebd_explanation(EBD_V42, "E_0621") == (
        "Derzeit ist für diese Entscheidung kein Entscheidungsbaum notwendig, da keine Antwort gegeben wird."
    )

def test_last_ebd_in_document_does_not_raise():
    last_key = list(get_all_ebd_keys(EBD_V42))[-1]
    get_ebd_explanation(EBD_V42, last_key)  # str or None, no exception

def test_hyphens_are_kept_verbatim():
    # explicit decision: no hyphenation treatment
    assert "nicht-tranchiert" in (get_ebd_explanation(EBD_V42, "E_0604") or "")

def test_unknown_key_returns_none():
    assert get_ebd_explanation(EBD_V42, "E_9999") is None

def test_invalid_key_raises_value_error():
    with pytest.raises(ValueError):
        get_ebd_explanation(EBD_V42, "E_12")
```

- [ ] **Step 2: Run** `uv run pytest unittests/test_explanation.py -v` → FAIL (ImportError).

- [ ] **Step 3: Implement `get_ebd_explanation(docx_file_path: Path, ebd_key: str) -> str | None`** in
  `src/ebdamame/explanation.py`. Rules, all pinned by the spec:
  - `ValueError` if `EBD_KEY_PATTERN` does not match (same message style as `get_ebd_docx_tables`).
  - Walk `get_tables_and_paragraphs(get_document(path))`. Start after the first paragraph whose `text` starts with
    `ebd_key`. Not found → `None`.
  - End at a paragraph whose `style.style_id` is one of `berschrift1`–`berschrift4`, or whose stripped text matches
    `^(S|G|GS)_\d` (any style). Define both checks privately in this module.
  - Tables: once a table passes `table_is_first_ebd_table`, skip it and every later table in the section that passes
    `table_is_an_ebd_table`. All other tables are helper tables: one line per row, `" | ".join(cell texts)`, cell
    newlines replaced by spaces, cells stripped. python-docx repeats merged cells per row; collapse consecutive
    identical `_tc` elements so a merged cell appears once.
  - Paragraphs: skip empty (after strip). Style id `Listenabsatz` or `Aufzhlungszeichen` → prefix `"• "`. Everything
    else (incl. `Beschriftung` captions) as is.
  - Join lines with `"\n"`; return `None` if no line was produced.
  - No hyphenation treatment: use `paragraph.text` / `cell.text` verbatim (besides strip and the newline replacement in
    cells). The module docstring says so and why (domain terms are often not in a German dictionary).
  - Trigger `gc.collect()` after use under the same Python-3.14 condition as `__init__.py` does (copy the flag, do not
    import private state from `__init__`).
  - Export via `from .explanation import get_ebd_explanation` and `__all__` in `__init__.py`.

- [ ] **Step 4: Run** `uv run pytest unittests/test_explanation.py -v` → PASS. Then the full suite `uv run pytest` →
  PASS with no snapshot changes in `unittests/__snapshots__/test_highlevel.ambr` (proves the table path is untouched).

- [ ] **Step 5: Lint** with the repo's setup (`uv run tox -e linting,type_check` or the commands in `tox.ini`) → clean.

- [ ] **Step 6: Commit** `feat: extract EBD explanation text (#558)` incl. the design doc and this plan.

---

### Task 3: ebdamame — snapshot tests for all EBDs

**Files:**
- Modify: `unittests/test_explanation.py`
- Create: `unittests/__snapshots__/test_explanation/…/*.txt` (generated)

**Interfaces:**
- Consumes: `get_ebd_explanation` (Task 2), `get_all_ebd_keys`.

- [ ] **Step 1: Add the extension and test**

```python
class PlainTextSnapshotExtension(SingleFileSnapshotExtension):
    _write_mode = WriteMode.TEXT
    _file_extension = "txt"

@pytest.fixture
def text_snapshot(snapshot):
    return snapshot.use_extension(PlainTextSnapshotExtension)

@pytest.mark.snapshot
@pytest.mark.parametrize("path", [pytest.param(EBD_V42, id="v4.2"), pytest.param(EBD_2025_04_04_V40B, id="v4.0b")])
def test_explanation_snapshots(path, subtests, text_snapshot):
    for ebd_key in get_all_ebd_keys(path):
        with subtests.test(ebd_key, key=ebd_key):
            actual = get_ebd_explanation(path, ebd_key)
            assert (actual if actual is not None else "<None>") == text_snapshot(name=ebd_key)
```

- [ ] **Step 2: Run** `uv run pytest unittests/test_explanation.py -k snapshots` → FAIL (snapshots missing).

- [ ] **Step 3: Generate** with `uv run pytest unittests/test_explanation.py -k snapshots --snapshot-update`. One `.txt`
  per EBD per document must appear.

- [ ] **Step 4: Review the snapshots.** Read at least E_0594, E_0200, E_0220, E_0621, and five of the largest files
  (`ls -S | head`). Look for: decision-table rows (step numbers + `ja`/`nein` + codes), S_/G_ code tables, text of the
  next EBD. Any finding → fix in `explanation.py` with a targeted test in Task 2's style, then regenerate.

- [ ] **Step 5: Run** `uv run pytest` → PASS (all snapshots match, none unused).

- [ ] **Step 6: Commit** `test: snapshot EBD explanation texts`; push branch, open the ebdamame PR (references #558).
  A human releases ebdamame after merge.

---

### Task 4: ebd_toolchain — fill `explanation`, report failures as warning

**Gate:** needs released rebdhuhn (Task 1) and ebdamame (Tasks 2–3). Until then develop against local checkouts with
`uv pip install -e ../rebdhuhn -e ../ebdamame` (not committed); before the PR bump the lower bounds in
`pyproject.toml` (`ebdamame>=<new>`, `rebdhuhn>=<new>`) and `uv lock`.

**Files:**
- Modify: `src/ebd_toolchain/main.py` (import, `ErrorCategory`, `_ISSUE_CLASSIFICATION`, per-EBD loop)
- Modify: `src/ebd_toolchain/discovery.py` (`EbdExportStage` literal)
- Modify: `unittests/conftest.py` (stub `get_ebd_explanation` in `patched_scraping`)
- Test: `unittests/test_export_report.py` (uses its `_main`, `_JSON_AND_DOT`, `_read_report`)

**Interfaces:**
- Consumes: `ebdamame.get_ebd_explanation(docx_file_path: Path, ebd_key: str) -> str | None`;
  `EbdTableMetaData.explanation`.
- Produces: `ErrorCategory.EXPLANATION = "WARNING:explanation"`; stage `"explanation"` with severity `"warning"`,
  ordered between `"scraping"` and `"graph_conversion"` in `_ISSUE_CLASSIFICATION` and in the `EbdExportStage` literal.

- [ ] **Step 1: Create branch** `feat/ebd-explanation-text`.

- [ ] **Step 2: Stub it in `patched_scraping`:** `monkeypatch.setattr(ebd_toolchain.main, "get_ebd_explanation",
  lambda docx_file_path, ebd_key: f"Begleittext {ebd_key}")`.

- [ ] **Step 3: Write the failing tests**

```python
def test_explanation_is_written_to_json(patched_scraping):
    _main(Path("unused.docx"), patched_scraping, _JSON_AND_DOT)  # as the other tests in this file
    for key in (WITH_TABLE, WITHOUT_TABLE):
        data = json.loads((patched_scraping / f"{key}.json").read_text(encoding="utf-8"))
        assert data["metadata"]["explanation"] == f"Begleittext {key}"

def test_failing_explanation_is_a_warning_and_json_is_still_written(patched_scraping, monkeypatch):
    def _boom(docx_file_path, ebd_key):
        raise RuntimeError("kaputt")
    monkeypatch.setattr(ebd_toolchain.main, "get_ebd_explanation", _boom)
    _main(Path("unused.docx"), patched_scraping, _JSON_AND_DOT)
    data = json.loads((patched_scraping / f"{WITH_TABLE}.json").read_text(encoding="utf-8"))
    assert data["metadata"]["explanation"] is None
    assert len(data["rows"]) == 2
    issues = _read_report(patched_scraping).issues
    assert [(i.ebd_code, i.stage, i.severity, i.error_type) for i in issues] == [
        (WITH_TABLE, "explanation", "warning", "RuntimeError"),
        (WITHOUT_TABLE, "explanation", "warning", "RuntimeError"),
    ]
    assert all(i.missing_files == [] for i in issues)
```

- [ ] **Step 4: Run** `uv run pytest -k explanation -v` → FAIL.

- [ ] **Step 5: Implement.** In the per-EBD loop of `main.py`, after the `try` that builds `ebd_table` succeeded and
  before `_md = ebd_table.metadata`: a separate `try: ebd_table.metadata.explanation =
  get_ebd_explanation(docx_file_path=input_path, ebd_key=ebd_key)` with
  `except Exception as explanation_error:  # pylint:disable=broad-exception-caught` →
  `handle_known_error(explanation_error, ebd_key, ErrorCategory.EXPLANATION, ebd_name)` and no `continue`. Add the
  category, its classification and the stage literal. The report schema is generated from the model at runtime, so no
  schema file needs updating.

- [ ] **Step 6: Run** `uv run pytest` → PASS (incl. `test_every_error_category_yields_a_valid_issue`). Lint/type-check
  clean.

- [ ] **Step 7: Smoke test on a real document:** run the toolchain locally on
  `/home/konstantin/ebdamame/unittests/test_data/EBD_4.2_20260401_99991231_20251211_oxox_12000.docx` with `-t json`
  into the scratchpad; check `E_0594.json` has a non-empty `metadata.explanation` and `export_report.json` lists no
  `explanation` issues.

- [ ] **Step 8: Commit, push, open the PR.** PR body names the accepted consumer break (older rebdhuhn rejects the
  regenerated JSON; MCP server must bump rebdhuhn) and that regenerating `machine-readable_entscheidungsbaumdiagramme`
  happens through the existing pipeline after merge.
