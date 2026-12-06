"""FDX builder — generate Final Draft XML from structured Python data.

Zero-dependency. Creates valid FDX XML suitable for import into Final Draft 8+,
Fade In, and other screenwriting applications that support the format.

Usage:
    from fdx_builder import FDXDocument, Scene, Paragraph

    doc = FDXDocument()
    doc.add_scene(Scene(
        heading="INT. KITCHEN - DAY",
        number="1",
        paragraphs=[Paragraph("Action", "A man cooks.")],
    ))
    xml = doc.to_xml()
"""

from __future__ import annotations

import xml.dom.minidom
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from typing import Any

__all__ = ["FDXDocument", "Paragraph", "Scene", "SceneProperties"]


@dataclass
class SceneProperties:
    """Scene-level metadata in FDX format."""

    length: str = "1/8"  # Page length in eighths: "2/8", "6/8"
    page: str = "1"       # Starting page number
    title: str = ""       # Optional scene title
    number: str = ""      # Scene number (empty = auto)


@dataclass
class Paragraph:
    """A single paragraph within a scene."""

    type: str  # "Scene Heading", "Action", "Character", "Dialogue", etc.
    text: str
    style: str = ""  # Optional: "Underline", "Bold", etc.

    def to_element(self) -> ET.Element:
        el = ET.Element("Paragraph", Type=self.type)
        if self.style:
            el.append(ET.Element("Text", Style=self.style))
            el[-1].text = self.text
        else:
            ET.SubElement(el, "Text").text = self.text
        return el


def _note_fields(note: Any) -> dict[str, str]:
    if isinstance(note, dict):
        return {
            "name": str(note.get("name", "") or ""),
            "text": str(note.get("text", "") or ""),
            "author": str(note.get("author", "") or ""),
            "date_time": str(note.get("date_time", "") or ""),
            "color": str(note.get("color", "") or ""),
        }
    return {
        "name": str(getattr(note, "name", "") or ""),
        "text": str(getattr(note, "text", "") or ""),
        "author": str(getattr(note, "author", "") or ""),
        "date_time": str(getattr(note, "date_time", "") or ""),
        "color": str(getattr(note, "color", "") or ""),
    }


def _dual_fields(pair: Any) -> tuple[str, str, str, str]:
    if isinstance(pair, dict):
        return (
            str(pair.get("character_a", "") or ""),
            str(pair.get("dialogue_a", "") or ""),
            str(pair.get("character_b", "") or ""),
            str(pair.get("dialogue_b", "") or ""),
        )
    return (
        str(getattr(pair, "character_a", "") or ""),
        str(getattr(pair, "dialogue_a", "") or ""),
        str(getattr(pair, "character_b", "") or ""),
        str(getattr(pair, "dialogue_b", "") or ""),
    )


@dataclass
class Scene:
    """A single scene: heading, optional paragraphs, and properties."""

    heading: str
    number: str = ""
    paragraphs: list[Paragraph] = field(default_factory=list)
    properties: SceneProperties | None = None
    synopsis: str = ""
    script_notes: list[Any] = field(default_factory=list)
    dual_dialogue_pairs: list[Any] = field(default_factory=list)

    def to_element(self) -> ET.Element:
        sp = self.properties or SceneProperties(number=self.number)
        scene_num = (sp.number or self.number).strip()
        attrib = {"Type": "Scene Heading"}
        if scene_num:
            attrib["Number"] = scene_num
        el = ET.Element("Paragraph", attrib)
        sp_el = ET.SubElement(
            el,
            "SceneProperties",
            Length=sp.length,
            Page=sp.page,
            Title=sp.title,
            Number=sp.number or self.number,
        )
        if self.synopsis:
            summary = ET.SubElement(sp_el, "Summary")
            summary_para = ET.SubElement(summary, "Paragraph")
            ET.SubElement(summary_para, "Text").text = self.synopsis
        ET.SubElement(el, "Text").text = self.heading
        return el


@dataclass
class FDXDocument:
    """Represents a complete FDX document.

    Build scenes, add paragraphs, and export to well-formed XML string.
    """

    scenes: list[Scene] = field(default_factory=list)
    document_type: str = "Script"
    template: str = "No"
    version: str = "2"
    title: str = ""

    def add_scene(self, scene: Scene) -> None:
        self.scenes.append(scene)

    def add_paragraph(self, scene_index: int, para: Paragraph) -> None:
        if 0 <= scene_index < len(self.scenes):
            self.scenes[scene_index].paragraphs.append(para)

    def to_element_tree(self) -> ET.Element:
        root = ET.Element(
            "FinalDraft",
            DocumentType=self.document_type,
            Template=self.template,
            Version=self.version,
        )
        if self.title:
            title_page = ET.SubElement(root, "TitlePage")
            tp_content = ET.SubElement(title_page, "Content")
            tp_para = ET.SubElement(tp_content, "Paragraph", Alignment="Center")
            ET.SubElement(tp_para, "Text").text = self.title

        content = ET.SubElement(root, "Content")

        for scene in self.scenes:
            content.append(scene.to_element())
            note_elements: list[ET.Element] = []
            for note in scene.script_notes:
                nf = _note_fields(note)
                if not nf["text"].strip():
                    continue
                sn_attrib: dict[str, str] = {"Name": nf["name"]}
                if nf["author"]:
                    sn_attrib["Author"] = nf["author"]
                if nf["date_time"]:
                    sn_attrib["DateTime"] = nf["date_time"]
                if nf["color"]:
                    sn_attrib["Color"] = nf["color"]
                sn_el = ET.Element("ScriptNote", sn_attrib)
                sn_para = ET.SubElement(sn_el, "Paragraph")
                ET.SubElement(sn_para, "Text").text = nf["text"]
                note_elements.append(sn_el)
            if note_elements:
                gen_para = ET.SubElement(content, "Paragraph", Type="General")
                for sn_el in note_elements:
                    gen_para.append(sn_el)

            for para in scene.paragraphs:
                content.append(para.to_element())

            for pair in scene.dual_dialogue_pairs:
                char_a, dial_a, char_b, dial_b = _dual_fields(pair)
                dd_outer = ET.SubElement(content, "Paragraph", Type="Character")
                dd_el = ET.SubElement(dd_outer, "DualDialogue")
                for c_name, d_text in ((char_a, dial_a), (char_b, dial_b)):
                    c_para = ET.SubElement(dd_el, "Paragraph", Type="Character")
                    ET.SubElement(c_para, "Text").text = c_name
                    d_para = ET.SubElement(dd_el, "Paragraph", Type="Dialogue")
                    ET.SubElement(d_para, "Text").text = d_text

        return root

    def to_xml(self, pretty: bool = True, declaration: bool = True) -> str:
        """Generate FDX XML string.

        Args:
            pretty: If True, pretty-print with indentation.
            declaration: If True, include XML declaration.

        Returns:
            Formatted FDX XML string.
        """
        raw = ET.tostring(self.to_element_tree(), encoding="unicode")
        if pretty:
            dom = xml.dom.minidom.parseString(raw)
            result = dom.toprettyxml(indent="  ")
            if not declaration:
                result = result.split("\n", 1)[1] if "\n" in result else result
            return result
        return raw


def scene_from_parsed(parsed_scene, paragraphs: list[Paragraph] | None = None) -> Scene:
    """Convert a ParsedScene (from fdx_parser) into a builder Scene.

    Useful for parse-edit-export workflows.
    """
    sp = SceneProperties(
        length=f"{parsed_scene.page_eighths}/8",
        number=parsed_scene.scene_number,
    )
    if paragraphs is not None:
        builder_paragraphs = paragraphs
    else:
        builder_paragraphs = [
            Paragraph(p.type, p.text, style="+".join(p.styles) if p.styles else "")
            for p in parsed_scene.paragraphs
        ]
        if not builder_paragraphs:
            builder_paragraphs = [
                Paragraph("Action", line)
                for line in parsed_scene.body_lines
            ]
    return Scene(
        heading=parsed_scene.slugline,
        number=parsed_scene.scene_number,
        paragraphs=builder_paragraphs,
        properties=sp,
        synopsis=getattr(parsed_scene, "synopsis", "") or "",
        script_notes=list(getattr(parsed_scene, "script_notes", None) or []),
        dual_dialogue_pairs=list(getattr(parsed_scene, "dual_dialogue_pairs", None) or []),
    )
