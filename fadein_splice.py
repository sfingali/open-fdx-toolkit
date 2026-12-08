"""Non-destructive Fade In (.fadein) splice editing, subset extraction, and validation.

Implements the splice editing model, subset (sides) extraction, and post-write
validation rules documented in ``FADEIN_SPEC.md`` (§9-§11).

Parsing a ``.fadein`` file with ElementTree and re-serialising loses per-paragraph
attributes, reflows whitespace, and shifts page breaks. This module preserves
``<settings>``, ``<styles>``, ``<titlepage>``, ``<a_pages>``, ``<lists>``,
untouched ``<para>`` blocks, and all non-``document.xml`` ZIP members (such as
embedded title-page logos) byte-for-byte.
"""

from __future__ import annotations

import html
import io
import os
import re
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

from fadein_parser import MAX_UNCOMPRESSED_SIZE

__all__ = [
    "RUN_RE",
    "body_spans",
    "extract_subset",
    "pnum",
    "pstyle",
    "ptext",
    "splice_package",
    "split_document",
    "validate_package",
]

# Matches both normal <text ...>...</text> and self-closing <text .../> runs (§3.2).
RUN_RE = re.compile(r"<text\b([^>]*?)(?:/>|>(.*?)</text>)", re.S)
_PARA_RE = re.compile(r"<para\b.*?</para>", re.S)
_DOUBLE_ESC_RE = re.compile(r"&amp;(?:amp|lt|gt);")
_FOUNTAIN_NOTE_RE = re.compile(r"\[\[.*?\]\]", re.S)
_CONTD_SUFFIX_RE = re.compile(r"\s*\(CONT['\u2019]?D\)\s*$", re.I)


def ptext(para_xml: str) -> str:
    """Return the unescaped text of all ``<text>`` runs inside a ``<para>``."""
    return html.unescape("".join(txt or "" for _, txt in RUN_RE.findall(para_xml)))


def pstyle(para_xml: str) -> str | None:
    """Return the style name from a ``<para>``'s ``<style>`` tag."""
    m = (
        re.search(r'<style\b[^>]*?\bbasestyle="([^"]*)"', para_xml)
        or re.search(r'<style\b[^>]*?\bbasestylename="([^"]*)"', para_xml)
        or re.search(r'<style\b[^>]*?\bname="([^"]*)"', para_xml)
    )
    return m.group(1) if m else None


def pnum(para_xml: str) -> str | None:
    """Return the ``number=`` attribute from a ``<para>`` tag, if present."""
    m = re.search(r'<para\b[^>]*?\bnumber="([^"]*)"', para_xml)
    return m.group(1) if m else None


def split_document(doc_xml: str) -> tuple[str, str, str]:
    """Split ``document.xml`` into ``(head, body, tail)`` around ``<paragraphs>``."""
    start_tag = "<paragraphs>"
    end_tag = "</paragraphs>"
    i = doc_xml.index(start_tag) + len(start_tag)
    j = doc_xml.index(end_tag, i)
    return doc_xml[:i], doc_xml[i:j], doc_xml[j:]


def body_spans(body: str) -> tuple[list[str], str, str, str]:
    """Extract raw ``<para>...</para>`` substrings and exact surrounding whitespace.

    Returns ``(paras, prefix, sep, suffix)`` such that
    ``prefix + sep.join(paras) + suffix == body`` when ``len(paras) >= 2``.
    """
    spans = [(m.start(), m.end()) for m in _PARA_RE.finditer(body)]
    if not spans:
        return [], body, "\n", ""
    paras = [body[s:e] for s, e in spans]
    prefix = body[: spans[0][0]]
    sep = body[spans[0][1] : spans[1][0]] if len(spans) >= 2 else "\n"
    suffix = body[spans[-1][1] :]
    return paras, prefix, sep, suffix


def splice_package(
    src: bytes | str | Path,
    new_doc_xml: str,
    dst_path: str | Path | None = None,
) -> bytes:
    """Write a modified ``document.xml`` back into a ``.fadein`` ZIP package.

    Every non-``document.xml`` member (e.g. embedded logo images) is copied
    byte-identically, preserving ``compress_type``, ``date_time``,
    ``external_attr``, and ``create_system`` (§9).

    If ``dst_path`` is provided, writes atomically via a temporary sibling file
    and ``os.replace``. Always returns the resulting ZIP bytes.
    """
    src_bytes = src if isinstance(src, (bytes, bytearray)) else Path(src).read_bytes()
    out = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(src_bytes), "r") as s, zipfile.ZipFile(out, "w") as d:
        for item in s.infolist():
            data = (
                new_doc_xml.encode("utf-8")
                if item.filename == "document.xml"
                else s.read(item.filename)
            )
            zi = zipfile.ZipInfo(item.filename, date_time=item.date_time)
            zi.compress_type = item.compress_type
            zi.external_attr = item.external_attr
            zi.create_system = item.create_system
            d.writestr(zi, data)

    result = out.getvalue()
    if dst_path is not None:
        target = Path(dst_path)
        tmp = target.with_suffix(target.suffix + ".tmp")
        tmp.write_bytes(result)
        os.replace(tmp, target)
    return result


def extract_subset(
    src: bytes | str | Path,
    scene_numbers: set[str] | list[str] | tuple[str, ...],
) -> bytes:
    """Build a sides/subset ``.fadein`` containing only the requested scenes (§10).

    Selected ``<para>`` blocks are kept byte-identical in master order, with
    unpinned headings pinned to their auto-number so Fade In does not renumber
    survivors. All non-``document.xml`` ZIP members are preserved verbatim.
    """
    wanted = {str(n).strip() for n in scene_numbers if str(n).strip()}
    src_bytes = src if isinstance(src, (bytes, bytearray)) else Path(src).read_bytes()
    with zipfile.ZipFile(io.BytesIO(src_bytes), "r") as zf:
        doc_xml = zf.read("document.xml").decode("utf-8")

    head, body, tail = split_document(doc_xml)
    paras, prefix, sep, suffix = body_spans(body)

    selected: list[str] = []
    keep_current = False
    auto_num = 0

    for para in paras:
        style = pstyle(para)
        if style == "Scene Heading":
            auto_num += 1
            num = pnum(para)
            effective_num = num if num else str(auto_num)
            keep_current = effective_num in wanted
            if keep_current:
                if not num:
                    para = re.sub(
                        r"^<para\b",
                        f'<para number="{html.escape(effective_num, quote=True)}"',
                        para,
                        count=1,
                    )
                selected.append(para)
        elif keep_current:
            selected.append(para)

    new_body = (prefix + sep.join(selected) + suffix) if selected else ""
    new_doc = head + new_body + tail
    return splice_package(src_bytes, new_doc)


def _extract_section(doc_xml: str, tag: str) -> str | None:
    """Return raw XML substring for a top-level or nested tag, or None."""
    m = re.search(rf"<{tag}\b[^>]*/>|<{tag}\b[^>]*>.*?</{tag}>", doc_xml, re.S)
    return m.group(0) if m else None


def validate_package(
    data: bytes,
    source_data: bytes | None = None,
    *,
    allow_settings_change: bool = False,
) -> list[str]:
    """Validate a ``.fadein`` package against the rules in ``FADEIN_SPEC.md`` §11.

    Returns a list of human-readable error strings (empty list means valid).
    """
    errors: list[str] = []
    try:
        with zipfile.ZipFile(io.BytesIO(data), "r") as zf:
            bad = zf.testzip()
            if bad is not None:
                errors.append(f"Corrupt ZIP member: {bad}")
                return errors
            if "document.xml" not in zf.namelist():
                errors.append("Missing document.xml in .fadein ZIP archive")
                return errors
            info = zf.getinfo("document.xml")
            if info.file_size > MAX_UNCOMPRESSED_SIZE:
                errors.append("document.xml exceeds uncompressed size limit")
                return errors
            xml_bytes = zf.read("document.xml")
    except zipfile.BadZipFile as exc:
        return [f"Invalid ZIP archive: {exc}"]

    upper_bytes = xml_bytes.replace(b"\x00", b"").upper()
    if b"<!DOCTYPE" in upper_bytes or b"<!ENTITY" in upper_bytes:
        return ["document.xml contains disallowed DOCTYPE/ENTITY declaration"]

    doc_xml = xml_bytes.decode("utf-8", errors="replace")
    try:
        root = ET.fromstring(xml_bytes)
    except ET.ParseError as exc:
        return [f"XML parse error in document.xml: {exc}"]

    # Rule 2: <settings>, <styles>, <revision_colors> byte-identical unless allowed
    if source_data is not None and not allow_settings_change:
        try:
            with zipfile.ZipFile(io.BytesIO(source_data), "r") as szf:
                src_xml = szf.read("document.xml").decode("utf-8", errors="replace")
            for tag in ("settings", "styles", "revision_colors"):
                if _extract_section(doc_xml, tag) != _extract_section(src_xml, tag):
                    errors.append(f"<{tag}> differs from source package")
        except (zipfile.BadZipFile, KeyError) as exc:
            errors.append(f"Could not read source package for comparison: {exc}")

    # Collect defined revision_color indices
    defined_revisions: set[str] = set()
    rc_el = root.find("./lists/revision_colors")
    if rc_el is not None:
        for rc in rc_el.findall("revision_color"):
            idx = rc.get("index")
            if idx:
                defined_revisions.add(idx)

    paragraphs_el = root.find("paragraphs")
    if paragraphs_el is None:
        errors.append("Missing <paragraphs> element in document.xml")
        return errors

    seen_scene_nums: set[str] = set()
    for p_idx, para in enumerate(paragraphs_el.findall("para")):
        style_el = para.find("style")
        style_name = ""
        if style_el is not None:
            style_name = (
                style_el.get("basestyle")
                or style_el.get("basestylename")
                or style_el.get("name")
                or ""
            )
        full_text = "".join("".join(t.itertext()) for t in para.findall("text"))

        # Rule 7: duplicate pinned scene numbers
        if style_name == "Scene Heading":
            num = (para.get("number") or "").strip()
            if num:
                if num in seen_scene_nums:
                    errors.append(f"Duplicate pinned scene number: {num}")
                seen_scene_nums.add(num)

        # Rule 4: revision levels exist in <revision_colors>
        for t in para.findall("text"):
            rev = t.get("revision")
            if rev and defined_revisions and rev not in defined_revisions:
                errors.append(
                    f"Paragraph {p_idx}: text revision={rev!r} not in <revision_colors>"
                )

        # Rule 5: <mark at> within unescaped text bounds
        marks_el = para.find("marks")
        if marks_el is not None:
            for mark in marks_el.findall("mark"):
                rev = mark.get("revision")
                if rev and defined_revisions and rev not in defined_revisions:
                    errors.append(
                        f"Paragraph {p_idx}: mark revision={rev!r} not in <revision_colors>"
                    )
                at_raw = mark.get("at")
                try:
                    at_val = int(at_raw or "")
                except ValueError:
                    errors.append(f"Paragraph {p_idx}: non-integer mark at={at_raw!r}")
                    continue
                if at_val < 0 or at_val > len(full_text):
                    errors.append(
                        f"Paragraph {p_idx}: mark at={at_val} out of bounds (len={len(full_text)})"
                    )

        # Rule 8: no Fountain notes or double-escaping in text
        if _FOUNTAIN_NOTE_RE.search(full_text):
            errors.append(f"Paragraph {p_idx}: raw Fountain note markup [[...]] in text")

        # Rule 9: parentheticals bare; cues without print-time (CONT'D)
        stripped = full_text.strip()
        if style_name == "Parenthetical" and stripped.startswith("(") and stripped.endswith(")"):
            errors.append(
                f"Paragraph {p_idx}: parenthetical stored with outer parentheses: {stripped!r}"
            )
        if style_name == "Character" and _CONTD_SUFFIX_RE.search(stripped):
            errors.append(
                f"Paragraph {p_idx}: character cue contains print-time (CONT'D): {stripped!r}"
            )

    if _DOUBLE_ESC_RE.search(doc_xml):
        errors.append("Double-escaped XML entity (&amp;amp;/&amp;lt;/&amp;gt;) found in document.xml")

    return errors
