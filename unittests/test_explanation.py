"""Tests for the extraction of the explanation text around an EBD."""

from types import SimpleNamespace

import pytest
from syrupy.extensions.single_file import SingleFileSnapshotExtension, WriteMode

from ebdamame import get_all_ebd_keys, get_ebd_explanation
from ebdamame.explanation import _normalize, _table_to_lines
from unittests import EBD_2025_04_04_V40B, EBD_V42


class PlainTextSnapshotExtension(SingleFileSnapshotExtension):
    """Stores each snapshot as a readable .txt file."""

    _write_mode = WriteMode.TEXT
    file_extension = "txt"


@pytest.fixture
def text_snapshot(snapshot):
    return snapshot.use_extension(PlainTextSnapshotExtension)


def test_e0594_contains_text_bullets_and_all_helper_tables():
    text = get_ebd_explanation(EBD_V42, "E_0594")
    assert text is not None
    lines = text.splitlines()
    assert text.startswith("Ablauf der Prüfung und Erstellen der Trefferlisten:")
    assert "• Es gibt genau einen Treffer" in lines
    for caption in (
        "Tabelle 1: Ersetzen von Umlauten und Zeichen",
        "Tabelle 2: Beispiele für Diakritische Zeichen",
        "Tabelle 3 Beispiele für Interpunktionszeichen:",
    ):
        assert caption in text
    assert any(line.startswith("Eingabe: | ") for line in lines)  # helper table 1
    assert any(
        line.startswith("Schrägstrich von links unten nach rechts oben über dem Buchstaben (umgekehrt zum Grave) | ")
        for line in lines
    )  # helper table 2
    assert "Prüfende Rolle" not in text  # decision table skipped


def test_no_decision_table_cells_leak_into_any_explanation():
    for ebd_key in get_all_ebd_keys(EBD_V42):
        text = get_ebd_explanation(EBD_V42, ebd_key) or ""
        assert "Prüfende Rolle" not in text, ebd_key
        assert "" not in text, ebd_key  # arrow glyph used in decision table step cells


@pytest.mark.parametrize("ebd_key", ["E_0200", "E_0220"])  # level-4 S_ heading / Zwischenüberschrift S_0074
def test_code_list_sections_are_not_part_of_the_explanation(ebd_key):
    assert get_ebd_explanation(EBD_V42, ebd_key) is None


def test_table_less_ebd_gets_its_sentence():
    assert get_ebd_explanation(EBD_V42, "E_0621") == (
        "Derzeit ist für diese Entscheidung kein Entscheidungsbaum notwendig, da keine Antwort gegeben wird."
    )


def test_last_ebd_in_document_does_not_raise():
    last_key = list(get_all_ebd_keys(EBD_V42))[-1]
    result = get_ebd_explanation(EBD_V42, last_key)
    assert result is None or isinstance(result, str)


def test_hyphens_are_kept_verbatim():
    # explicit decision: no hyphenation treatment
    assert "Fuzzy-String-Suche" in (get_ebd_explanation(EBD_V42, "E_0594") or "")


def test_unknown_key_returns_none():
    assert get_ebd_explanation(EBD_V42, "E_9999") is None


def test_invalid_key_raises_value_error():
    with pytest.raises(ValueError):
        get_ebd_explanation(EBD_V42, "E_12")


@pytest.mark.snapshot
@pytest.mark.parametrize("path", [pytest.param(EBD_V42, id="v4.2"), pytest.param(EBD_2025_04_04_V40B, id="v4.0b")])
def test_explanation_snapshots(path, subtests, text_snapshot):
    for ebd_key in get_all_ebd_keys(path):
        with subtests.test(ebd_key, key=ebd_key):
            actual = get_ebd_explanation(path, ebd_key)
            assert (actual if actual is not None else "<None>") == text_snapshot(name=ebd_key)


def test_table_to_lines_skips_rows_raising_index_error():
    class _BrokenRow:
        @property
        def cells(self):
            raise IndexError

    class _Cell:
        def __init__(self, text):
            self._tc = object()
            self.text = text

    table = SimpleNamespace(rows=[_BrokenRow(), SimpleNamespace(cells=[_Cell("A"), _Cell("B")])])
    assert _table_to_lines(table) == ["A | B"]  # type: ignore[arg-type]


@pytest.mark.parametrize(
    "raw,expected",
    [
        pytest.param("Grau: Prüfung auf Kopfebene ", "Grau: Prüfung auf Kopfebene", id="trailing space"),
        pytest.param("a b c d", "a b c d", id="unicode spaces become plain spaces"),
        pytest.param("a  b   c", "a b c", id="runs of spaces collapse"),
        pytest.param("Prüfung", "Prüfung", id="NFC composes umlauts"),
        pytest.param("ą č Ł Ç „x“ – € ≤", "ą č Ł Ç „x“ – € ≤", id="content characters are kept"),
        pytest.param("ge-nannten u-förmig", "ge-nannten u-förmig", id="hyphens are kept"),
        pytest.param("a\nb", "a\nb", id="line breaks are kept"),
    ],
)
def test_normalize(raw: str, expected: str) -> None:
    assert _normalize(raw) == expected
