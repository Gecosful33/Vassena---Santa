"""The house rules: from the first page of a Word document to the paragraphs the page shows.

The documents here are written on the spot, with invented words: the owner's real
document names the family and never enters this public repository.
"""

import zipfile
from datetime import datetime, timezone
from io import BytesIO
from urllib.parse import unquote

import pytest

from casecal import r2
from casecal.config import Config, PropertyConfig
from casecal.model import Snapshot
from casecal.rules import Block, Rules, RulesError, parse_document, rules_from_payload
from casecal.sync import PreviousPage, rules_state

W = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
STORE = "https://0123456789abcdef0123456789abcdef.r2.cloudflarestorage.com"
BUCKET = dict(url=f"{STORE}/case-private/spese.xlsx", key_id="key-id-0123", secret="key-secret-4567")
CONFIG = Config(
    title="Calendario case",
    site_id="test/site",
    properties=(PropertyConfig(id="mare", label="Mare", env="MARE"),),
)


def run(text, *, b=False, i=False, u=False):
    look = ("<w:b/>" if b else "") + ("<w:i/>" if i else "") + ('<w:u w:val="single"/>' if u else "")
    return f'<w:r><w:rPr>{look}</w:rPr><w:t xml:space="preserve">{text}</w:t></w:r>'


def para(*runs, centred=False, before_break=False):
    props = '<w:pPr><w:jc w:val="center"/></w:pPr>' if centred else ""
    props = '<w:pPr><w:pageBreakBefore/></w:pPr>' if before_break else props
    return f"<w:p>{props}{''.join(runs)}</w:p>"


PAGE_BREAK = '<w:p><w:r><w:br w:type="page"/></w:r></w:p>'


def docx(*paragraphs, doctype=""):
    body = f'<?xml version="1.0" encoding="UTF-8"?>{doctype}<w:document {W}><w:body>{"".join(paragraphs)}</w:body></w:document>'
    out = BytesIO()
    with zipfile.ZipFile(out, "w") as archive:
        archive.writestr("[Content_Types].xml", "<Types/>")
        archive.writestr("word/document.xml", body)
    return out.getvalue()


RULES_DOC = docx(
    para(run("REGOLE", b=True), centred=True),
    para(run("per le case di prova", i=True), centred=True),
    para(),
    para(run("Le famiglie "), run("Rossi", b=True), run(" e Bianchi concordano.")),
    para(run("1.  ", b=True), run("Priorità. ", b=True), run("Chi usa la casa ha la precedenza.")),
    para(run("2. ", b=True), run(" ", b=True), run("Rotazione. ", b=True), run("Si fa a turno, "),
         run("sempre", u=True), run(".")),
    para(run("Accordo in buona fede.")),
    PAGE_BREAK,
    para(run("APPENDICE 1", b=True)),
    para(run("Testo che non deve comparire.")),
)


def test_the_first_page_is_read_as_title_subtitle_text_and_numbered_rules():
    rules = parse_document(RULES_DOC)
    assert [(block.kind, block.n) for block in rules.blocks] == [
        ("title", None), ("subtitle", None), ("text", None), ("item", 1), ("item", 2), ("text", None),
    ]
    assert rules.blocks[0].spans == [{"t": "REGOLE", "b": True}]
    assert rules.blocks[1].spans == [{"t": "per le case di prova", "i": True}]
    assert rules.blocks[2].spans == [{"t": "Le famiglie "}, {"t": "Rossi", "b": True}, {"t": " e Bianchi concordano."}]
    # The number becomes the rule's own; bold runs side by side are one.
    assert rules.blocks[3].spans == [{"t": "Priorità. ", "b": True}, {"t": "Chi usa la casa ha la precedenza."}]
    assert rules.blocks[4].spans == [
        {"t": "Rotazione. ", "b": True}, {"t": "Si fa a turno, "}, {"t": "sempre", "u": True}, {"t": "."},
    ]
    assert "APPENDICE" not in str(rules.to_dict()) and "comparire" not in str(rules.to_dict())


def test_a_paragraph_that_opens_the_next_page_stays_out():
    rules = parse_document(docx(para(run("Titolo")), para(run("Uno.")), para(run("Fuori"), before_break=True)))
    assert [block.text for block in rules.blocks] == ["Titolo", "Uno."]


def test_words_before_a_break_in_the_same_paragraph_are_kept():
    breaking = '<w:p><w:r><w:t>Ultima riga.</w:t></w:r><w:r><w:br w:type="page"/></w:r></w:p>'
    rules = parse_document(docx(para(run("Titolo")), breaking, para(run("Fuori"))))
    assert [block.text for block in rules.blocks] == ["Titolo", "Ultima riga."]


@pytest.mark.parametrize("data, words", [
    (b"not a zip", "non è un documento Word"),
    (docx(para(run("Solo il titolo"))), "non ha testo"),
    (docx(para(run("x")), doctype='<!DOCTYPE d [<!ENTITY a "aaaa">]>'), "dichiarazioni XML"),
])
def test_a_document_that_cannot_be_the_rules_is_refused_with_public_words(data, words):
    with pytest.raises(RulesError, match=words):
        parse_document(data)


def test_the_rules_travel_with_the_calendar_and_come_back_from_the_published_page():
    rules = parse_document(RULES_DOC)
    snapshot = Snapshot(generated_at=datetime(2026, 12, 11, tzinfo=timezone.utc), properties=[], rules=rules)
    payload = snapshot.family_payload()
    assert payload["rules"] == rules.to_dict()
    assert "rules" not in snapshot.owner_payload()
    assert rules_from_payload(payload["rules"]) == rules
    assert Snapshot(generated_at=snapshot.generated_at, properties=[]).family_payload()["rules"] is None


@pytest.mark.parametrize("raw", [None, {}, {"blocks": []}, {"blocks": [{"kind": "script", "spans": []}]},
                                 {"blocks": [{"kind": "text", "spans": [{"t": 3}]}]}])
def test_rules_that_cannot_be_trusted_are_not_carried_over(raw):
    assert rules_from_payload(raw) is None


def bucket(files):
    asked = []

    def fetch(url, key_id, secret, *, max_bytes):
        asked.append(unquote(url.rsplit("/", 1)[1]))
        return files[unquote(url.rsplit("/", 1)[1])]

    def listing(url, key_id, secret):
        return [r2.Entry(name, len(data)) for name, data in files.items()]

    fetch.asked, fetch.listing = asked, listing
    return fetch


PUBLISHED = Rules([Block("title", [{"t": "Vecchie"}]), Block("text", [{"t": "Regole già pubblicate."}])])


def published():
    return PreviousPage(rules=PUBLISHED)


def nothing():
    return PreviousPage()


def test_the_one_word_document_beside_the_workbook_is_read():
    held = bucket({"spese.xlsx": b"x", "santa.jpg": b"x", "Gentlemens Agreement.docx": RULES_DOC})
    state = rules_state(CONFIG, **BUCKET, load_previous=nothing, fetch=held, listing=held.listing)
    assert state.fresh and state.warnings == []
    assert held.asked == ["Gentlemens Agreement.docx"]
    assert state.rules == parse_document(RULES_DOC)


def test_without_a_word_document_there_are_no_rules_and_nothing_to_report():
    held = bucket({"spese.xlsx": b"x", "~$regole.docx": b"lock"})
    state = rules_state(CONFIG, **BUCKET, load_previous=published, fetch=held, listing=held.listing)
    assert state.rules is None and state.warnings == [] and held.asked == []


def test_without_the_buckets_settings_nothing_is_asked():
    state = rules_state(CONFIG, url=None, key_id=None, secret=None, load_previous=published)
    assert state.rules is None and state.warnings == []


@pytest.mark.parametrize("files, words", [
    ({"a.docx": RULES_DOC, "b.docx": RULES_DOC}, "più documenti Word"),
    ({"regole.docx": b""}, "vuoto"),
    ({"regole.docx": b"broken"}, "non è un documento Word"),
])
def test_a_document_that_cannot_be_read_keeps_the_published_rules(files, words):
    held = bucket(files)
    state = rules_state(CONFIG, **BUCKET, load_previous=published, fetch=held, listing=held.listing)
    assert state.rules == PUBLISHED and not state.fresh
    assert len(state.warnings) == 1 and words in state.warnings[0]
    assert "Regole già pubblicate" not in state.warnings[0]
