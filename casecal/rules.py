"""The house rules the family agreed on, as the page shows them under «Regole».

They are written in a Word document the owner keeps in the private bucket, beside
the workbook of costs (see ``r2.py``): the one ``.docx`` file found there. Only its
first page is the rules; whatever follows the first page break (appendices,
pictures, extracts of spreadsheets) stays out of the page.

The text names the people of the family, so it never enters the repository: the
nightly job reads the document and publishes it inside the encrypted page, with
the calendar. What is kept of the document is its words and, within a paragraph,
what is bold, italic or underlined: no fonts, no colours, no pictures, no links.
"""

from __future__ import annotations

import re
import zipfile
from dataclasses import dataclass, field
from io import BytesIO
from typing import Any, Mapping
from xml.etree import ElementTree

MAX_SOURCE_BYTES = 10 * 1024 * 1024  # a Word file with a few pictures in its appendices
MAX_XML_BYTES = 8 * 1024 * 1024  # word/document.xml once unpacked
MAX_BLOCKS = 80
MAX_TEXT = 4000  # characters in one paragraph
FILE_ENDING = ".docx"

_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
_NUMBERED_RE = re.compile(r"^\s*(\d{1,2})\s*[.)]\s+")
_SPACES_RE = re.compile(r"[ \t ]{2,}")
KINDS = ("title", "subtitle", "text", "item")


class RulesError(ValueError):
    """The document cannot be made into the rules. The message is safe for a public log."""


@dataclass
class Block:
    """One paragraph: the title, the line under it, plain text, or a numbered rule."""

    kind: str
    spans: list[dict[str, Any]]  # {"t": text, and "b"/"i"/"u": True where so marked}
    n: int | None = None  # the rule's number, for an item

    @property
    def text(self) -> str:
        return "".join(span["t"] for span in self.spans)

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {"kind": self.kind, "spans": [dict(span) for span in self.spans]}
        if self.n is not None:
            out["n"] = self.n
        return out


@dataclass
class Rules:
    blocks: list[Block] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {"blocks": [block.to_dict() for block in self.blocks]}


def _on(props: ElementTree.Element | None, tag: str) -> bool:
    """Whether a run property (bold, italic) is switched on: present and not set to false."""
    if props is None:
        return False
    node = props.find(_W + tag)
    if node is None:
        return False
    return node.get(_W + "val", "true").lower() not in ("0", "false", "off", "none")


def _underlined(props: ElementTree.Element | None) -> bool:
    if props is None:
        return False
    node = props.find(_W + "u")
    return node is not None and node.get(_W + "val", "single").lower() != "none"


def _page_break(paragraph: ElementTree.Element) -> bool:
    props = paragraph.find(_W + "pPr")
    if props is not None and _on(props, "pageBreakBefore"):
        return True
    return any(br.get(_W + "type") == "page" for br in paragraph.iter(_W + "br"))


def _spans(paragraph: ElementTree.Element) -> list[dict[str, Any]]:
    """The paragraph's words, run by run, with neighbours of the same look joined."""
    spans: list[dict[str, Any]] = []
    for run in paragraph.iter(_W + "r"):
        props = run.find(_W + "rPr")
        look = {"b": _on(props, "b"), "i": _on(props, "i"), "u": _underlined(props)}
        text = ""
        for node in run:
            if node.tag == _W + "t":
                text += node.text or ""
            elif node.tag == _W + "tab":
                text += " "
            elif node.tag == _W + "br" and node.get(_W + "type") != "page":
                text += " "
        if not text:
            continue
        if spans and all(spans[-1].get(k, False) == v for k, v in look.items()):
            spans[-1]["t"] += text
        else:
            span: dict[str, Any] = {"t": text}
            span.update({k: True for k, v in look.items() if v})
            spans.append(span)
    return spans


def _tidy(spans: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Runs of blanks made one, the paragraph trimmed at both ends, empty spans dropped."""
    for span in spans:
        span["t"] = _SPACES_RE.sub(" ", span["t"])
    while spans and not spans[0]["t"].strip():
        spans.pop(0)
    while spans and not spans[-1]["t"].strip():
        spans.pop()
    if spans:
        spans[0]["t"] = spans[0]["t"].lstrip()
        spans[-1]["t"] = spans[-1]["t"].rstrip()
    out: list[dict[str, Any]] = []
    for span in spans:
        if not span["t"]:
            continue
        if out and out[-1]["t"].endswith(" ") and span["t"].startswith(" "):
            span["t"] = span["t"][1:]
        out.append(span)
    return out


def _numbered(spans: list[dict[str, Any]]) -> tuple[int | None, list[dict[str, Any]]]:
    """The number a rule is written with ("1.", "2)"), and its words without it."""
    match = _NUMBERED_RE.match("".join(span["t"] for span in spans))
    if not match:
        return None, spans
    cut = match.end()
    rest: list[dict[str, Any]] = []
    for span in spans:
        if cut >= len(span["t"]):
            cut -= len(span["t"])
            continue
        rest.append({**span, "t": span["t"][cut:]})
        cut = 0
    return int(match.group(1)), _tidy(rest)


def _centred(paragraph: ElementTree.Element) -> bool:
    props = paragraph.find(_W + "pPr")
    jc = props.find(_W + "jc") if props is not None else None
    return jc is not None and jc.get(_W + "val") == "center"


def _document_xml(data: bytes) -> bytes:
    try:
        archive = zipfile.ZipFile(BytesIO(data))
    except zipfile.BadZipFile as exc:
        raise RulesError("il file delle regole non è un documento Word (.docx)") from exc
    with archive:
        try:
            info = archive.getinfo("word/document.xml")
        except KeyError as exc:
            raise RulesError("il file delle regole non è un documento Word (.docx)") from exc
        if info.file_size > MAX_XML_BYTES:
            raise RulesError("il documento delle regole è troppo lungo")
        return archive.read(info)


def parse_document(data: bytes) -> Rules:
    """The rules written on the first page of a Word document."""
    if len(data) > MAX_SOURCE_BYTES:
        raise RulesError("il documento delle regole supera i 10 MB")
    xml = _document_xml(data)
    if b"<!DOCTYPE" in xml or b"<!ENTITY" in xml:
        raise RulesError("il documento delle regole contiene dichiarazioni XML non ammesse")
    try:
        root = ElementTree.fromstring(xml)
    except ElementTree.ParseError as exc:
        raise RulesError("il documento delle regole è danneggiato") from exc
    body = root.find(_W + "body")
    if body is None:
        raise RulesError("il documento delle regole è vuoto")

    blocks: list[Block] = []
    for paragraph in body.iter(_W + "p"):
        spans = _tidy(_spans(paragraph))
        broken = _page_break(paragraph)
        # A break that opens the paragraph leaves its words on the next page.
        if broken and (_on(paragraph.find(_W + "pPr"), "pageBreakBefore") or not spans):
            break
        if spans:
            n, rest = _numbered(spans)
            if n is not None and rest:
                blocks.append(Block("item", rest, n))
            elif not blocks:
                blocks.append(Block("title", spans))
            elif _centred(paragraph) and all(b.kind in ("title", "subtitle") for b in blocks):
                blocks.append(Block("subtitle", spans))
            else:
                blocks.append(Block("text", spans))
            for span in blocks[-1].spans:
                if len(span["t"]) > MAX_TEXT:
                    raise RulesError("un paragrafo del documento delle regole è troppo lungo")
            if len(blocks) > MAX_BLOCKS:
                raise RulesError(f"la prima pagina del documento delle regole ha più di {MAX_BLOCKS} paragrafi")
        if broken:
            break
    if not any(block.kind in ("text", "item") for block in blocks):
        raise RulesError("la prima pagina del documento delle regole non ha testo")
    return Rules(blocks)


def rules_from_payload(raw: Any) -> Rules | None:
    """The rules a published page carries; None for none, or for something not to be trusted."""
    if not isinstance(raw, Mapping) or not isinstance(raw.get("blocks"), list):
        return None
    blocks: list[Block] = []
    for item in raw["blocks"][:MAX_BLOCKS]:
        if not isinstance(item, Mapping) or item.get("kind") not in KINDS or not isinstance(item.get("spans"), list):
            return None
        spans = []
        for span in item["spans"]:
            if not isinstance(span, Mapping) or not isinstance(span.get("t"), str):
                return None
            spans.append({"t": span["t"], **{k: True for k in ("b", "i", "u") if span.get(k) is True}})
        n = item.get("n")
        blocks.append(Block(item["kind"], spans, n if isinstance(n, int) and not isinstance(n, bool) else None))
    return Rules(blocks) if blocks else None
