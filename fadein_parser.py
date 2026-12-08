"""Zero-dependency Fade In (.fadein / Open Screenplay Format) parser.

Parses the ``document.xml`` inside a ``.fadein`` ZIP archive into the same
``ParsedScene`` / ``ParsedParagraph`` / ``ScriptNote`` dataclasses used by
``fdx_parser``, plus optional metadata extraction (``info``, ``settings``,
``titlepage``, ``a_pages``, ``revision_colors``, and deletion ``<marks>``).

See ``FADEIN_SPEC.md`` for the reverse-engineered Fade In format specification.
"""

from __future__ import annotations

import io
import re
import xml.etree.ElementTree as ET
import zipfile
from dataclasses import dataclass, field

from fdx_parser import (
    ParsedParagraph,
    ParsedScene,
    _detect_narrative,
    _parse_slugline,
)

__all__ = [
    "MAX_UNCOMPRESSED_SIZE",
    "APage",
    "DeletionMark",
    "FadeInMetadata",
    "RevisionColor",
    "parse_fadein_bytes",
    "parse_fadein_metadata",
]

MAX_UNCOMPRESSED_SIZE = 50 * 1024 * 1024  # 50 MiB uncompressed XML cap

# Trailing Fountain/Fade In scene-number fallback: "SLUGLINE #N#".
_SCENE_NUMBER_RE = re.compile(
    r"^(?P<slug>.*?)\s*#(?P<number>[^#]+)#\s*$",
    re.DOTALL,
)


@dataclass
class RevisionColor:
    """An entry from ``<lists>/<revision_colors>``."""

    index: str
    name: str = ""
    color_name: str = ""
    color_index: str = ""
    mark: str = "*"


@dataclass
class APage:
    """An A-page entry from ``<a_pages>``."""

    page_number: str
    revision: str = ""


@dataclass
class DeletionMark:
    """A deletion ``<mark>`` inside a paragraph's ``<marks>`` block."""

    para_index: int
    at: int
    revision: str = ""
    edited_by: str = ""


@dataclass
class FadeInMetadata:
    """Document-level metadata extracted from a ``.fadein`` package."""

    info: dict[str, str] = field(default_factory=dict)
    settings: dict[str, str] = field(default_factory=dict)
    fadein_settings: dict[str, str] = field(default_factory=dict)
    titlepage: list[dict[str, str]] = field(default_factory=list)
    a_pages: list[APage] = field(default_factory=list)
    revision_colors: list[RevisionColor] = field(default_factory=list)
    revision_levels_used: set[str] = field(default_factory=set)
    marks: list[DeletionMark] = field(default_factory=list)
    omitted_convention: str = "none"  # "none" | "text" | "attribute" | "mixed"


def _split_scene_number(heading_text: str) -> tuple[str, str]:
    """Return (slugline, scene_number) for a scene-heading text.

    Scene numbers may be absent, in which case the caller auto-numbers.
    """
    match = _SCENE_NUMBER_RE.match(heading_text)
    if match:
        return match.group("slug").strip(), match.group("number").strip()
    return heading_text.strip(), ""


def _style_type(style: ET.Element | None) -> str:
    """Determine the FDX paragraph type for a Fade In ``<style>`` element."""
    if style is None:
        return ""

    base_style = style.get("basestylename") or style.get("basestyle") or ""
    style_name = style.get("name") or ""
    align = style.get("align")

    # Fade In stores centered body text as an Action/Normal Text paragraph
    # with align="center".  Fountain's Center type maps to this convention.
    if align == "center" and base_style in ("Action", "Normal Text", ""):
        return "Center"

    if base_style:
        return base_style
    if style_name:
        return style_name
    return ""


def _para_text(para: ET.Element) -> str:
    """Joined text of ALL of a paragraph's ``<text>`` runs.

    Fade In splits a paragraph into several ``<text>`` runs whenever the
    formatting or revision state changes mid-line (e.g. ``<text>INT. </text>
    <text revision="1">FORESTER (MOVING)</text><text> - DAY</text>``).
    Reading only the first run truncated such headings to ``INT.``.
    """
    return "".join("".join(t.itertext()) for t in para.findall("text")).strip()


def _is_omitted_heading(
    para: ET.Element,
    style: ET.Element | None,
    slugline: str,
) -> tuple[bool, str]:
    """Detect whether a Scene Heading paragraph is omitted.

    Returns ``(is_omitted, convention)`` where ``convention`` is
    ``"attribute"``, ``"text"``, or ``""`` (see ``FADEIN_SPEC.md`` §4.2).
    """
    if para.get("omitted") == "1" or (style is not None and style.get("omitted") == "1"):
        return True, "attribute"
    if slugline.strip().upper() == "OMITTED":
        return True, "text"
    return False, ""


def _read_document_xml_bytes(data: bytes) -> bytes:
    """Extract and validate ``document.xml`` bytes from a ``.fadein`` ZIP."""
    with zipfile.ZipFile(io.BytesIO(data)) as zf:
        names = zf.namelist()
        if not names:
            return b""
        if "document.xml" in names:
            document_name = "document.xml"
        else:
            document_name = next(
                (name for name in names if name.lower().endswith(".xml")),
                names[0],
            )
        total_uncompressed = sum(info.file_size for info in zf.infolist())
        if total_uncompressed > MAX_UNCOMPRESSED_SIZE:
            raise ValueError("Fade In archive uncompressed size exceeds limit")
        doc_info = zf.getinfo(document_name)
        if doc_info.file_size > MAX_UNCOMPRESSED_SIZE:
            raise ValueError("Fade In document.xml exceeds uncompressed size limit")
        with zf.open(doc_info) as doc_stream:
            xml_bytes = doc_stream.read(MAX_UNCOMPRESSED_SIZE + 1)
        if len(xml_bytes) > MAX_UNCOMPRESSED_SIZE:
            raise ValueError("Fade In document.xml exceeds uncompressed size limit")

    upper_bytes = xml_bytes.replace(b"\x00", b"").upper()
    if b"<!DOCTYPE" in upper_bytes or b"<!ENTITY" in upper_bytes:
        raise ValueError("Fade In XML containing DOCTYPE or ENTITY declarations is not allowed")

    return xml_bytes


def _append_scene(
    scenes: list[ParsedScene],
    slugline: str,
    scene_number: str,
    body_lines: list[str],
    characters: list[str],
    paragraphs: list[ParsedParagraph],
    auto_num: int,
    omitted: bool = False,
) -> None:
    """Build and append a ParsedScene using fdx_parser's slugline parsing."""
    parsed = _parse_slugline(slugline)
    scenes.append(
        ParsedScene(
            scene_number=scene_number or str(auto_num),
            scene_number_source="script" if scene_number else "auto",
            slugline=slugline,
            interior_exterior=parsed["interior_exterior"],
            location=parsed["location"],
            set_name=parsed["set_name"],
            time_of_day=parsed["time_of_day"],
            body_lines=body_lines.copy(),
            characters=list(dict.fromkeys(characters)),
            paragraphs=paragraphs.copy(),
            narrative_position_hint=_detect_narrative(slugline),
            omitted=omitted,
        )
    )


def parse_fadein_bytes(data: bytes) -> list[ParsedScene]:
    """Parse a ``.fadein`` ZIP archive's ``document.xml`` into scenes.

    Args:
        data: Raw bytes of a Fade In ``.fadein`` file (a ZIP archive
            containing ``document.xml``).

    Returns:
        List of ``ParsedScene`` dataclasses, one per scene, in script order.
    """
    if not data:
        return []

    xml_bytes = _read_document_xml_bytes(data)
    if not xml_bytes:
        return []

    root = ET.fromstring(xml_bytes)
    paragraphs_el = root.find("paragraphs")
    if paragraphs_el is None:
        return []

    scenes: list[ParsedScene] = []
    current_slugline: str | None = None
    current_body: list[str] = []
    current_chars: list[str] = []
    current_paragraphs: list[ParsedParagraph] = []
    current_scene_num = ""
    current_omitted = False
    auto_num = 0

    for para in paragraphs_el.findall("para"):
        style_el = para.find("style")
        ptype = _style_type(style_el)
        text = _para_text(para)

        if ptype == "Scene Heading":
            slugline, scene_num = _split_scene_number(text)
            # Fade In stores (locked) scene numbers as <para number="12">;
            # the trailing "#12#" text form is only a fallback.
            scene_num = (para.get("number") or "").strip() or scene_num
            is_omitted, _ = _is_omitted_heading(para, style_el, slugline)
            if not slugline and not is_omitted:
                continue

            if current_slugline is not None:
                auto_num += 1
                _append_scene(
                    scenes,
                    current_slugline,
                    current_scene_num,
                    current_body,
                    current_chars,
                    current_paragraphs,
                    auto_num,
                    omitted=current_omitted,
                )

            current_slugline = slugline or "OMITTED"
            current_scene_num = scene_num
            current_omitted = is_omitted
            current_body = []
            current_chars = []
            current_paragraphs = []
            continue

        if not text:
            continue
        if current_slugline is None:
            # Like fdx_parser, paragraphs before the first scene heading are
            # not attached to a scene.
            continue

        if ptype == "Character":
            pp = ParsedParagraph(type=ptype, text=text)
            current_chars.append(text)
            current_body.append(text)
            current_paragraphs.append(pp)
        elif ptype == "Dialogue":
            pp = ParsedParagraph(type=ptype, text=text)
            current_body.append(text)
            current_paragraphs.append(pp)
        elif ptype == "Parenthetical":
            wrapped = text if text.startswith("(") else f"({text})"
            pp = ParsedParagraph(type="Parenthetical", text=wrapped)
            current_body.append(wrapped)
            current_paragraphs.append(pp)
        elif ptype in (
            "Action",
            "General",
            "Transition",
            "Shot",
            "Beat",
            "Cast List",
            "Center",
            "Last Revised",
            "Page #",
            "Right",
            "Script",
            "StoryMap",
            "Normal Text",
        ):
            pp = ParsedParagraph(type=ptype, text=text)
            current_body.append(text)
            current_paragraphs.append(pp)
        # Unknown paragraph styles are intentionally ignored to avoid
        # polluting the scene body.

    if current_slugline is not None:
        auto_num += 1
        _append_scene(
            scenes,
            current_slugline,
            current_scene_num,
            current_body,
            current_chars,
            current_paragraphs,
            auto_num,
            omitted=current_omitted,
        )

    return scenes


def parse_fadein_metadata(data: bytes) -> FadeInMetadata:
    """Extract document-level metadata from a ``.fadein`` ZIP archive.

    Reads ``<info>``, ``<settings>``, ``<fadein_settings>``, ``<titlepage>``
    (located after ``</paragraphs>``), ``<a_pages>``, ``<lists>/<revision_colors>``,
    per-paragraph ``revision=`` levels, ``<marks>``, and omitted-scene convention.
    """
    meta = FadeInMetadata()
    if not data:
        return meta

    xml_bytes = _read_document_xml_bytes(data)
    if not xml_bytes:
        return meta

    root = ET.fromstring(xml_bytes)

    info_el = root.find("info")
    if info_el is not None:
        meta.info = dict(info_el.attrib)

    settings_el = root.find("settings")
    if settings_el is not None:
        meta.settings = dict(settings_el.attrib)

    fi_settings_el = root.find("fadein_settings")
    if fi_settings_el is not None:
        meta.fadein_settings = dict(fi_settings_el.attrib)

    titlepage_el = root.find("titlepage")
    if titlepage_el is not None:
        for para in titlepage_el.findall("para"):
            text = _para_text(para)
            bookmark = para.get("bookmark") or ""
            if text or bookmark:
                meta.titlepage.append(
                    {
                        "bookmark": bookmark,
                        "style": _style_type(para.find("style")),
                        "text": text,
                    }
                )

    a_pages_el = root.find("a_pages")
    if a_pages_el is not None:
        for ap in a_pages_el.findall("a_page"):
            page_num = ap.get("page_number") or ""
            if page_num:
                meta.a_pages.append(
                    APage(page_number=page_num, revision=ap.get("revision") or "")
                )

    lists_el = root.find("lists")
    if lists_el is not None:
        rc_el = lists_el.find("revision_colors")
        if rc_el is not None:
            for rc in rc_el.findall("revision_color"):
                meta.revision_colors.append(
                    RevisionColor(
                        index=rc.get("index") or "",
                        name=rc.get("name") or "",
                        color_name=rc.get("color_name") or "",
                        color_index=rc.get("color_index") or "",
                        mark=rc.get("mark") or "*",
                    )
                )

    paragraphs_el = root.find("paragraphs")
    omitted_conventions: set[str] = set()
    if paragraphs_el is not None:
        for idx, para in enumerate(paragraphs_el.findall("para")):
            style_el = para.find("style")
            if _style_type(style_el) == "Scene Heading":
                slugline, _ = _split_scene_number(_para_text(para))
                is_omitted, conv = _is_omitted_heading(para, style_el, slugline)
                if is_omitted and conv:
                    omitted_conventions.add(conv)

            for text_el in para.findall("text"):
                rev = text_el.get("revision")
                if rev:
                    meta.revision_levels_used.add(rev)

            marks_el = para.find("marks")
            if marks_el is not None:
                for mark_el in marks_el.findall("mark"):
                    rev = mark_el.get("revision") or ""
                    if rev:
                        meta.revision_levels_used.add(rev)
                    try:
                        at_val = int(mark_el.get("at") or "0")
                    except ValueError:
                        at_val = -1
                    meta.marks.append(
                        DeletionMark(
                            para_index=idx,
                            at=at_val,
                            revision=rev,
                            edited_by=mark_el.get("edited_by") or "",
                        )
                    )

    if len(omitted_conventions) == 1:
        meta.omitted_convention = next(iter(omitted_conventions))
    elif len(omitted_conventions) > 1:
        meta.omitted_convention = "mixed"

    return meta
