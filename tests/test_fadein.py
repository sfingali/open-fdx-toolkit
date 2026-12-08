"""Tests for the Fade In (.fadein / OSF) parser and builder."""

import io
import os
import xml.etree.ElementTree as ET
import zipfile

import pytest

from fadein_builder import build_fadein
from fadein_parser import parse_fadein_bytes
from fdx_parser import ParsedParagraph, ParsedScene, parse_file

SAMPLE_FADEIN = os.environ.get("SAMPLE_FADEIN", "")
SAMPLE_FDX = os.environ.get("SAMPLE_FDX", "")


def _scene(number, slugline, paragraphs):
    return ParsedScene(
        scene_number=number,
        scene_number_source="script",
        slugline=slugline,
        paragraphs=paragraphs,
    )


class TestParseFadeIn:
    def test_parse_real_sample_01(self, tmp_path):
        if SAMPLE_FADEIN and os.path.exists(SAMPLE_FADEIN):
            with open(SAMPLE_FADEIN, "rb") as f:
                data = f.read()
        else:
            fixture_path = tmp_path / "sample-01.fadein"
            fixture_path.write_bytes(
                _fadein_with_paras(
                    '<para><style basestylename="Scene Heading"/><text>EXT. LIBRARY - DAY</text></para>'
                    '<para><style basestylename="Action"/><text>A programmer works outside.</text></para>'
                    '<para><style basestylename="Character"/><text>PROGRAMMER</text></para>'
                    '<para><style basestylename="Parenthetical"/><text>excited</text></para>'
                    '<para><style basestylename="Dialogue"/><text>It works!</text></para>'
                    '<para><style basestylename="Transition"/><text>FADE TO BLACK.</text></para>'
                )
            )
            data = fixture_path.read_bytes()
        scenes = parse_fadein_bytes(data)

        assert len(scenes) == 1
        scene = scenes[0]
        assert scene.slugline == "EXT. LIBRARY - DAY"
        assert scene.scene_number == "1"
        assert scene.scene_number_source == "auto"

        types = [p.type for p in scene.paragraphs]
        assert types == ["Action", "Character", "Parenthetical", "Dialogue", "Transition"]
        assert scene.paragraphs[2].text == "(excited)"
        assert scene.paragraphs[1].text == "PROGRAMMER"
        assert scene.paragraphs[4].text == "FADE TO BLACK."

    def test_parse_rejects_empty_bytes(self):
        assert parse_fadein_bytes(b"") == []


class TestBuildFadeIn:
    def test_zip_contains_single_document_xml(self):
        data = build_fadein([_scene("1", "INT. ROOM - DAY", [])])
        with zipfile.ZipFile(io.BytesIO(data)) as zf:
            assert zf.namelist() == ["document.xml"]
            root = ET.fromstring(zf.read("document.xml"))

        assert root.get("type") == "Open Screenplay Format document"
        assert root.get("version") == "30"

        settings = root.find("settings")
        assert settings is not None
        assert settings.get("page_width")
        assert settings.get("page_height")

        styles = root.find("styles")
        assert styles is not None
        style_names = {s.get("name") for s in styles.findall("style")}
        assert {
            "Scene Heading",
            "Action",
            "Character",
            "Parenthetical",
            "Dialogue",
            "Transition",
        } <= style_names

    def test_scene_number_written_as_para_attribute(self):
        data = build_fadein([_scene("12", "INT. KITCHEN - DAY", [])])
        with zipfile.ZipFile(io.BytesIO(data)) as zf:
            root = ET.fromstring(zf.read("document.xml"))

        heading = root.find("paragraphs")[0]
        assert heading.find("style").get("basestylename") == "Scene Heading"
        assert heading.get("number") == "12"
        assert heading.find("text").text == "INT. KITCHEN - DAY"

        reparsed = parse_fadein_bytes(data)
        assert reparsed[0].scene_number == "12"
        assert reparsed[0].scene_number_source == "script"
        assert reparsed[0].slugline == "INT. KITCHEN - DAY"

    def test_title_page_bookmarks(self):
        data = build_fadein(
            [_scene("1", "INT. ROOM - DAY", [])],
            title_page={"title": "the sample script", "author": "Jane Doe"},
        )
        with zipfile.ZipFile(io.BytesIO(data)) as zf:
            root = ET.fromstring(zf.read("document.xml"))

        titlepage = root.find("titlepage")
        assert titlepage is not None
        paras = titlepage.findall("para")
        title_para = next(p for p in paras if p.get("bookmark") == "Title")
        author_para = next(p for p in paras if p.get("bookmark") == "Author")
        assert title_para.find("text").text == "the sample script"
        assert author_para.find("text").text == "Jane Doe"
        assert title_para.find("style").get("align") == "center"
        assert author_para.find("style").get("align") == "center"


class TestRoundTrip:
    def test_synthetic_three_scene_script(self):
        scenes = [
            _scene(
                "1",
                "INT. KITCHEN - HOUSE - DAY",
                [
                    ParsedParagraph("Action", "A man cooks."),
                    ParsedParagraph("Character", "BEN"),
                    ParsedParagraph("Parenthetical", "(angry)"),
                    ParsedParagraph("Dialogue", "No."),
                    ParsedParagraph("Transition", "CUT TO:"),
                ],
            ),
            _scene(
                "2",
                "EXT. STREET - NIGHT",
                [
                    ParsedParagraph("Action", "Rain falls."),
                    ParsedParagraph("Center", "THE END"),
                ],
            ),
            _scene(
                "3",
                "INT. GARAGE - DAY",
                [
                    ParsedParagraph("Character", "ANNA"),
                    ParsedParagraph("Parenthetical", "(quiet)"),
                    ParsedParagraph("Dialogue", "It's late."),
                ],
            ),
        ]

        rebuilt = parse_fadein_bytes(build_fadein(scenes))

        assert len(rebuilt) == 3
        for original, parsed in zip(scenes, rebuilt):
            assert parsed.scene_number == original.scene_number
            assert parsed.slugline == original.slugline
            assert [(p.type, p.text) for p in parsed.paragraphs] == [
                (p.type, p.text) for p in original.paragraphs
            ]

    def test_parenthetical_uses_fade_in_text_convention(self):
        scenes = [
            _scene(
                "1",
                "INT. ROOM - DAY",
                [
                    ParsedParagraph("Character", "BEN"),
                    ParsedParagraph("Parenthetical", "(a beat too long)"),
                    ParsedParagraph("Dialogue", "Maybe not today."),
                ],
            )
        ]
        data = build_fadein(scenes)

        with zipfile.ZipFile(io.BytesIO(data)) as zf:
            root = ET.fromstring(zf.read("document.xml"))
        paras = root.find("paragraphs").findall("para")
        parenthetical = next(
            p for p in paras
            if p.find("style").get("basestylename") == "Parenthetical"
        )
        assert parenthetical.find("text").text == "a beat too long"

        rebuilt = parse_fadein_bytes(data)
        assert rebuilt[0].paragraphs[1].text == "(a beat too long)"

    def test_sample_fdx_to_fadein_roundtrip(self):
        if not os.path.exists(SAMPLE_FDX):
            pytest.skip("the sample script FDX draft not available")

        fdx_scenes = parse_file(SAMPLE_FDX)
        assert len(fdx_scenes) == 278

        rebuilt = parse_fadein_bytes(build_fadein(fdx_scenes))

        assert len(rebuilt) == 278
        assert [s.scene_number for s in rebuilt] == [s.scene_number for s in fdx_scenes]
        assert [s.slugline for s in rebuilt] == [s.slugline for s in fdx_scenes]

        # All structured body paragraphs survive the FDX -> Fade In -> parser
        # round-trip as the same type and text.
        for fdx_scene, fade_scene in zip(fdx_scenes, rebuilt):
            assert [(p.type, p.text) for p in fade_scene.paragraphs] == [
                (p.type, p.text) for p in fdx_scene.paragraphs
            ]


def _fadein_with_paras(paras_xml):
    """A minimal .fadein (zipped OSF document.xml) with the given <para>s."""
    doc = ('<?xml version="1.0" encoding="UTF-8"?>'
           '<document type="Open Screenplay Format document" version="30">'
           '<paragraphs>' + paras_xml + '</paragraphs></document>')
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("document.xml", doc)
    return buf.getvalue()


class TestSplitRuns:
    def test_heading_split_across_revision_runs_is_read_whole(self):
        data = _fadein_with_paras(
            '<para><style basestylename="Scene Heading"/>'
            '<text>INT. </text><text revision="1">FORESTER (MOVING)</text>'
            '<text> - DAY #10#</text></para>'
            '<para><style basestylename="Action"/>'
            '<text>Ben drives. </text><text revision="1" bold="1">Fast.</text></para>')
        scenes = parse_fadein_bytes(data)
        assert len(scenes) == 1
        assert scenes[0].slugline == "INT. FORESTER (MOVING) - DAY"
        assert (scenes[0].scene_number, scenes[0].scene_number_source) == ("10", "script")
        assert scenes[0].paragraphs[0].text == "Ben drives. Fast."

    def test_single_run_unchanged(self):
        data = _fadein_with_paras(
            '<para><style basestylename="Scene Heading"/><text>EXT. YARD - NIGHT</text></para>')
        scenes = parse_fadein_bytes(data)
        assert scenes[0].slugline == "EXT. YARD - NIGHT"
        assert scenes[0].scene_number_source == "auto"


class TestNumberAttribute:
    """Real Fade In files store scene numbers as <para number="N">."""

    def test_para_number_attribute_is_the_scene_number(self):
        data = _fadein_with_paras(
            '<para edited_by="SF" number="11"><style basestyle="Scene Heading"/>'
            '<text>int. motel room - day</text></para>'
            '<para><style basestyle="Action"/><text>Ben wakes.</text></para>'
            '<para edited_by="SF"><style basestyle="Scene Heading"/>'
            '<text>INT. BATHROOM - DAY</text></para>'
            '<para number="12A"><style basestyle="Scene Heading"/>'
            '<text>EXT. MOTEL - NIGHT</text></para>')
        scenes = parse_fadein_bytes(data)
        assert [(s.scene_number, s.scene_number_source) for s in scenes] == [
            ("11", "script"), ("2", "auto"), ("12A", "script")]
        assert scenes[0].slugline == "int. motel room - day"

    def test_attribute_wins_over_text_suffix(self):
        data = _fadein_with_paras(
            '<para number="7"><style basestylename="Scene Heading"/>'
            '<text>INT. A - DAY #99#</text></para>')
        scenes = parse_fadein_bytes(data)
        assert scenes[0].scene_number == "7" and scenes[0].slugline == "INT. A - DAY"


class TestSecurityGuards:
    def test_rejects_doctype_declaration(self):
        doc = (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<!DOCTYPE document [<!ENTITY xxe "boom">]>'
            '<document><paragraphs/></document>'
        )
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as zf:
            zf.writestr("document.xml", doc)
        with pytest.raises(ValueError, match=r"DOCTYPE|ENTITY"):
            parse_fadein_bytes(buf.getvalue())

    def test_rejects_entity_declaration(self):
        doc = (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<!ENTITY secret "leak">'
            '<document><paragraphs/></document>'
        )
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as zf:
            zf.writestr("document.xml", doc)
        with pytest.raises(ValueError, match=r"DOCTYPE|ENTITY"):
            parse_fadein_bytes(buf.getvalue())

    def test_rejects_oversized_uncompressed_zip(self, monkeypatch):
        import fadein_parser

        data = _fadein_with_paras(
            '<para><style basestylename="Scene Heading"/><text>INT. ROOM - DAY</text></para>'
        )
        monkeypatch.setattr(fadein_parser, "MAX_UNCOMPRESSED_SIZE", 32)
        with pytest.raises(ValueError, match="exceeds"):
            parse_fadein_bytes(data)


class TestFadeInSpecFeatures:
    """Tests for omitted scenes, metadata extraction, and splice/subset/validation."""

    def _rich_package(self) -> bytes:
        doc = (
            '<?xml version="1.0" encoding="UTF-8"?>\n'
            '<document type="Open Screenplay Format document" version="30">\n'
            '<info uuid="u-1" draft_uuid="d-1" pagecount="12"/>\n'
            '<settings page_width="2159" page_height="2794" pages_locked="true" '
            'revision="3" revision_mode="true"/>\n'
            '<fadein_settings saved_with="5.0.15.1057" last_position="42"/>\n'
            '<styles><style name="Scene Heading" builtin="1" basestyle="Normal Text"/></styles>\n'
            '<paragraphs>\n'
            '<para number="1" page_number="1"><style basestyle="Scene Heading"/>'
            '<text>INT. OFFICE - DAY</text></para>\n'
            '<para page_number="1"><style basestyle="Action"/>'
            '<text>Alex types. </text><text revision="2">Fast.</text>'
            '<marks><mark at="16" revision="2"/></marks></para>\n'
            '<para number="2" omitted="1"><style basestyle="Scene Heading"/>'
            '<text>EXT. STREET - NIGHT</text></para>\n'
            '<para number="3"><style basestyle="Scene Heading"/>'
            '<text>OMITTED</text></para>\n'
            '<para><style basestyle="Scene Heading"/>'
            '<text>INT. ROOF - NIGHT</text></para>\n'
            '<para><style basestyle="Character"/><text>ALEX</text></para>\n'
            '<para><style basestyle="Parenthetical"/><text>quietly</text></para>\n'
            '<para><style basestyle="Dialogue"/><text>Done.</text><text/></para>\n'
            '</paragraphs>\n'
            '<titlepage>\n'
            '<para bookmark="Draft"><style basestyle="Normal Text" align="center"/>'
            '<text bold="1">YELLOW PAGES (XX): 11-23-26</text></para>\n'
            '</titlepage>\n'
            '<a_pages><a_page page_number="11A" revision="3"/></a_pages>\n'
            '<lists>\n'
            '<revision_colors>\n'
            '<revision_color name="Pink" index="2" color_name="Pink" color_index="2" mark="*"/>\n'
            '<revision_color name="Yellow" index="3" color_name="Yellow" color_index="3" mark="*"/>\n'
            '</revision_colors>\n'
            '</lists>\n'
            '</document>\n'
        )
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("document.xml", doc)
            zf.writestr("logo_hash_abc", b"\x89PNG\r\n\x1a\nFAKE_LOGO_BYTES")
        return buf.getvalue()

    def test_omitted_scene_detection_both_conventions(self):
        scenes = parse_fadein_bytes(self._rich_package())
        assert [(s.scene_number, s.omitted) for s in scenes] == [
            ("1", False),
            ("2", True),
            ("3", True),
            ("4", False),
        ]
        assert scenes[1].to_dict()["omitted"] is True

    def test_parse_fadein_metadata(self):
        from fadein_parser import parse_fadein_metadata

        meta = parse_fadein_metadata(self._rich_package())
        assert meta.info["pagecount"] == "12"
        assert meta.settings["pages_locked"] == "true"
        assert meta.fadein_settings["saved_with"] == "5.0.15.1057"
        assert len(meta.titlepage) == 1
        assert meta.titlepage[0]["bookmark"] == "Draft"
        assert "YELLOW PAGES" in meta.titlepage[0]["text"]
        assert [(a.page_number, a.revision) for a in meta.a_pages] == [("11A", "3")]
        assert [rc.name for rc in meta.revision_colors] == ["Pink", "Yellow"]
        assert meta.revision_levels_used == {"2"}
        assert len(meta.marks) == 1
        assert meta.marks[0].at == 16 and meta.marks[0].revision == "2"
        assert meta.omitted_convention == "mixed"

    def test_splice_preserves_binary_members_and_validates(self, tmp_path):
        from fadein_splice import (
            body_spans,
            pnum,
            pstyle,
            ptext,
            splice_package,
            split_document,
            validate_package,
        )

        src = self._rich_package()
        assert validate_package(src) == []

        with zipfile.ZipFile(io.BytesIO(src)) as zf:
            doc = zf.read("document.xml").decode("utf-8")

        head, body, tail = split_document(doc)
        paras, prefix, sep, suffix = body_spans(body)
        assert prefix + sep.join(paras) + suffix == body
        assert pstyle(paras[0]) == "Scene Heading"
        assert pnum(paras[0]) == "1"
        assert ptext(paras[7]) == "Done."  # handles self-closing <text/>

        paras[7] = paras[7].replace("Done.", "All done.")
        new_doc = head + prefix + sep.join(paras) + suffix + tail
        out_path = tmp_path / "edited.fadein"
        out_bytes = splice_package(src, new_doc, dst_path=out_path)

        assert out_path.read_bytes() == out_bytes
        assert validate_package(out_bytes, source_data=src) == []
        with zipfile.ZipFile(io.BytesIO(out_bytes)) as zf:
            assert zf.read("logo_hash_abc") == b"\x89PNG\r\n\x1a\nFAKE_LOGO_BYTES"

    def test_extract_subset_pins_headings_and_keeps_members(self):
        from fadein_splice import extract_subset, validate_package

        src = self._rich_package()
        subset = extract_subset(src, {"4"})
        assert validate_package(subset, source_data=src) == []

        scenes = parse_fadein_bytes(subset)
        assert len(scenes) == 1
        assert scenes[0].scene_number == "4"
        assert scenes[0].scene_number_source == "script"
        assert scenes[0].slugline == "INT. ROOF - NIGHT"
        with zipfile.ZipFile(io.BytesIO(subset)) as zf:
            assert zf.read("logo_hash_abc") == b"\x89PNG\r\n\x1a\nFAKE_LOGO_BYTES"

    def test_validate_package_catches_spec_violations(self):
        from fadein_splice import splice_package, validate_package

        src = self._rich_package()
        with zipfile.ZipFile(io.BytesIO(src)) as zf:
            doc = zf.read("document.xml").decode("utf-8")

        bad_doc = (
            doc.replace('revision="2"', 'revision="99"')
            .replace('at="16"', 'at="999"')
            .replace('<text>quietly</text>', '<text>(quietly)</text>')
            .replace('<text>ALEX</text>', '<text>ALEX (CONT\'D)</text>')
            .replace('number="3"', 'number="1"')
        )
        bad_pkg = splice_package(src, bad_doc)
        errs = validate_package(bad_pkg, source_data=src)
        joined = "\n".join(errs)
        assert "not in <revision_colors>" in joined
        assert "out of bounds" in joined
        assert "Duplicate pinned scene number: 1" in joined
        assert "outer parentheses" in joined
        assert "(CONT'D)" in joined
