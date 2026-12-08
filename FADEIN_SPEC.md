# Fade In (.fadein) Format Specification

Reverse-engineered reference for the Fade In screenplay package. There is no public
schema, no scripting dictionary and no command-line interface: the application is
the only faithful renderer. Everything below was established by reading real
production files and by editing copies in the app and diffing the saves.

Status tags follow `FDX_SPEC.md`:

- **[VERIFIED]** — confirmed by an edit-in-app-and-diff test or across a large file sample
- **[PROVISIONAL]** — consistently observed, not deliberately tested
- **[UNCONFIRMED]** — inferred; treat with care

Observed with Fade In 5.0.15 (`saved_with="5.0.15.1057"`), macOS. Sample: 161
production `.fadein` files plus controlled test saves (Nov 2026).

---

## 0. Toolkit Status

- `fadein_parser.py` parses `<paragraphs>` into `ParsedScene` dataclasses (with
  `omitted` detection for both `omitted="1"` and literal `OMITTED` headings, and
  `number=` prioritized ahead of trailing `#N#` fallback) and exposes
  `parse_fadein_metadata()` for `info`, `settings`, `titlepage`, `a_pages`,
  `revision_colors`, and per-paragraph revision runs / `<marks>`.
- `fadein_builder.py` builds fresh `.fadein` packages from `ParsedScene` objects
  (using OSF `basestylename` attributes).
- `fadein_splice.py` implements the non-destructive splice-editing (§9), subset
  extraction (§10), and 10-point package validator (§11) for editing existing
  `.fadein` files without breaking page locks, A-pages, or embedded images.

---

## 1. Package

A `.fadein` file is a **ZIP archive**. [VERIFIED]

| member | content |
|---|---|
| `document.xml` | the screenplay, settings, title page, lists |
| `<hash>` (other members) | embedded images, referenced by hash from `<image src="…">` (e.g. a title-page logo) |

Rules:

- **A raw text search of the `.fadein` matches nothing** — the XML is compressed.
  Search the extracted `document.xml`.
- When rewriting a package, copy every non-`document.xml` member **byte-identical**,
  preserving `compress_type`, `date_time`, `external_attr` and `create_system` (§9).
- Fade In holds **no file handle** on an open document (it loads the whole document
  into memory). `lsof` cannot tell you whether a file is open. Writing over a file
  the app has open means the app's next save overwrites your change. [VERIFIED]

---

## 2. document.xml Layout

Top-level order: [VERIFIED]

```xml
<info uuid="…" draft_uuid="…" pagecount="142"/>
<settings page_width="2159" page_height="2794" margin_top="…" …
          pages_locked="true" pages_combine="true" pagenumber_mode="1AB"
          page_header="#." number_continued="true"
          revision="3" revision_mode="true" show_revisions="current"/>
<fadein_settings saved_with="5.0.15.1057" saved_os="…" last_position="…"/>
<styles>
  <style name="Scene Heading" builtin="1" basestyle="Normal Text"
         numbering="true" number_locked="true" number_mode="1AB"
         omitted_text="OMITTED" allcaps="1" spacebefore="2.0"/>
  <style name="Dialogue" … leftindent="…" rightindent="…"/>
</styles>
<paragraphs>
  <para …>…</para>
  …
</paragraphs>
<titlepage>…</titlepage>
<a_pages><a_page page_number="11A" revision="3"/>…</a_pages>
<ab_pages/>                       <!-- present in some documents; copy it -->
<spelling/>
<lists>
  <transitions><transition name="CUT TO:"/>…</transitions>
  <revision_colors>
    <revision_color name="Pink"   index="2" color_name="Pink"   color_index="2" mark="*"/>
    <revision_color name="Yellow" index="3" color_name="Yellow" color_index="3" mark="*"/>
  </revision_colors>
  <entry word="flatbar"/>         <!-- document spell-check dictionary -->
</lists>
```

Points that catch people out:

- **`<titlepage>` comes after `</paragraphs>`**, not at the head.
- **`<revision_colors>` lives inside `<lists>`**, in the tail, alongside the
  spell-check entries.
- `<info pagecount>` is a **cache**; the app recomputes it on open.
- `<fadein_settings last_position>` changes on every save. Ignore it when diffing.

### 2.1 `<settings>` attributes

| attribute | meaning |
|---|---|
| `page_width`, `page_height`, `margin_*` | page geometry, in tenths of a mm (2159 × 2794 = US Letter) [PROVISIONAL] |
| `pages_locked` | pagination frozen; overflow goes to A-pages (§7) |
| `pages_combine` | [UNCONFIRMED] combines short A-pages |
| `pagenumber_mode="1AB"` | A-page / revision scene naming scheme |
| `page_header` | page-number format string (`#.` → `12.`) |
| `number_continued` | [PROVISIONAL] CONTINUED headers on split scenes |
| `revision` | current revision level |
| `revision_mode` | revision tracking on |
| `show_revisions` | `current` = show only the current level's marks |

---

## 3. Paragraphs

### 3.1 Structure

```xml
<para number="6" page_number="3">
  <style basestyle="Scene Heading"/>
  <text>EXT. HOUSE - DAY</text>
</para>
<para page_number="7">
  <style basestyle="Dialogue"/>
  <text>I can do it. </text>
  <text revision="2">I'm cheap.</text>
  <marks>
    <mark at="0" revision="2"/>
  </marks>
</para>
```

Child order inside `<para>`: `<style>`, the `<text>` / `<image>` runs,
optional `<fadein_data>`, optional `<marks>`. [VERIFIED]

- **One `<para>` per writer's paragraph, not per printed line.** Multi-line action
  and broken speeches are a single paragraph with embedded newlines. Splitting them
  moves every page break that follows. [VERIFIED]
- **Parentheticals are stored bare** — `a beat`, not `(a beat)`. The app adds the
  brackets; storing them doubles them. [VERIFIED]
- **`(CONT'D)` is added at print time.** Don't store it on cues (the app doubles it).
  A Fountain export carries it, so strip it before comparing. A cue the writer
  typed with its own extension, e.g. `(cont'd, o.s.)`, is literal text — keep it.
- **Scene numbers live in `number=`, never in the text.** [VERIFIED across sample]
- `page_number` on a `<para>` is a **layout cache** written by the app. Copy it
  with the paragraph; never invent or strip it.
- Text inside runs is XML-escaped (`&amp;` `&lt;` `&gt;`) — always unescape when
  reading, and escape exactly those three when writing.

### 3.2 Attribute reference

| on `<para>` | on `<style>` | on `<text>` | on `<mark>` |
|---|---|---|---|
| `number="12A"` scene number | `basestyle="Scene Heading"` (or OSF `basestylename`) | `bold` / `italic` / `underline="1"` | `at="26"` |
| `page_number="62aA"` | `align="center"` | `revision="3"` | `revision="3"` |
| `edited_by="XX"` | `font="Arial"`, `size=` | `revision_by="XX"` | `edited_by="XX"` |
| `bookmark="Draft"` (title page) | full `name=… builtin=…` style on some blank paragraphs | `font=`, `bgcolor=` | |
| `page_break="true" break_at="65" break_onto="7"` | `allcaps="1"` | | |
| `synopsis=`, `synopsis_color=` | `omitted="1"` in some documents | | |
| `omitted="1"` in some documents | | | |

Notes:

- **`<style>` is usually `basestyle=` only**, but some blank paragraphs carry a full
  inline style (`<style name="…" builtin="…" …>`). A reader that assumes
  `basestyle` is the first attribute will crash on these. [VERIFIED]
- **`<fadein_data outline_level="1"/>`** records the navigator outline level. Keep
  it when rewriting a paragraph.
- **`edited_by` / `revision_by`** carry collaborator initials. In a Nov 2026 test
  save, Fade In's own edits added neither, so omitting them matches current app
  output. Never invent a value. [VERIFIED]
- **`page_break` / `break_at` / `break_onto`** record a forced break at a character
  offset. An edit before `break_at` moves where that break should fall — flag it
  rather than recomputing.
- **`<image src="<hash>" scale="0.356"/>`** stands in place of a `<text>` run.
- **Self-closing `<text/>` runs occur.** A naive `<text[^>]*>(.*?)</text>` regex
  swallows the following run. Use:

```python
RUN = re.compile(r"<text\b([^>]*?)(?:/>|>(.*?)</text>)", re.S)
```

### 3.3 Paragraph styles

Built-in style names seen in `basestyle`: `Scene Heading`, `Action`, `Character`,
`Parenthetical`, `Dialogue`, `Transition`, `Shot`, `Normal Text`. Centred action
is `Action` (or `Normal Text`) with `align="center"` — Fountain's `>text<`.

**A Fountain `>` line is not automatically a transition.** It is a transition only
when the text is CUT / FADE / BLACK / MATCH CUT / DISSOLVE; otherwise it is centred
action, often with its own `font=` that must survive.

Styles with `allcaps="1"` (Character, Scene Heading, Transition, Shot) print
uppercase whatever the stored case, so `ben` and `BEN` are the same printed text.
Compare them case-insensitively.

---

## 4. Scene Numbers and Omitted Scenes

### 4.1 Numbers

- `number=` is authoritative when present. Headings without it are **auto-numbered
  by the app** at export under `pagenumber_mode`. A document can legitimately mix
  pinned and unpinned headings. [VERIFIED]
- Lettered numbers (`12A`, `62aA`) are **revision scene numbers** inserted between
  locked ones. `12A` can also be a page number — the attribute it sits on decides.
- Gaps are normal: cut scenes, or scenes belonging to another subset. Never
  renumber unless asked.

### 4.2 Omitted scenes

Two encodings occur, and **documents are not consistent**: [VERIFIED across sample]

1. a Scene Heading whose **text is literally `OMITTED`**, with `number=` kept
   (common; matches the `omitted_text="OMITTED"` style setting);
2. an `omitted="1"` attribute on `<para>` or `<style>` (the app's native omit).

Searching for `omitted=` can return zero hits in a hundred real files. Detect the
convention a document already uses and never mix the two in one file.

---

## 5. Title Page

`<titlepage>` holds a run of `<para>` blocks — `Normal Text`, `align="center"` —
with the logo as `<image>`, spacer paragraphs and labels:

```xml
<para bookmark="Draft">
  <style basestyle="Normal Text" align="center"/>
  <text bold="1">     YELLOW PAGES (XX):        </text>
  <text bold="1" underline="1">11-23-26</text>
</para>
```

- **Draft labels are literal text**, not filled from `revision_colors`. Change the
  round's colour and the title page still prints the old label until the text is
  edited. [VERIFIED]
- The label list doubles as the **issue history**: each colour round with its date.

---

## 6. Revisions

Revision tracking is **round-based**: an integer level, a colour per level, and
marks on text.

### 6.1 What the app writes [VERIFIED — edit in app, diff the save]

| edit made in the app | `<text>` runs | `<marks>` |
|---|---|---|
| insert words | new words in `<text revision="N">` | **none** |
| delete words | unchanged | `<mark at="<offset of deletion>" revision="N"/>` |
| replace a word | new word in `<text revision="N">` | one mark at the **end** of the new run |

- **`revision=` on a run = inserted text. `<mark>` = a deletion point.**
- `at=` is a character offset into the paragraph's full **unescaped** text.
- Either one flags the page: a paragraph with only a deletion mark still gets the
  margin asterisk and colours its page. There is no page-level revision field.
- Across the 161-file sample, 57% of marks sit at the end of a revised run, and half
  of all paragraphs with revised text have no mark. Both are normal.
- On save the app may drop an older-level mark carried over in a rebuilt paragraph;
  text and layout are unaffected.
- Documents carry marks from earlier rounds. Preserve them exactly.

### 6.2 Level → colour

`<settings revision="N">` is the current level. `<lists>/<revision_colors>` maps
each level (`index`) to a colour (`name`, `color_name`, `color_index`) and margin
character (`mark`).

- **Printed headers read `name`, not the swatch.** Recolour without renaming and
  pages still print `PINK REVISIONS`.
- Two levels may share a colour (legal; merges the rounds visually).
- **Every `revision=` in use must reference an existing `index`.** Deleting or
  reordering entries orphans marks; the app warns, a hand edit doesn't.

### 6.3 Generating marks programmatically

1. A diff region whose **word sequence is unchanged** is not a revision — this covers
   merged or split paragraphs and moved line breaks. Leave it unmarked.
2. Inside a changed paragraph, mark **the changed span only**: split runs at the
   change, put new words in a `revision="N"` run, and add a `<mark>` only where old
   words were removed (end of a replacement's new run, or the point of a pure
   deletion). Pure insertions get no mark. Put `<marks>` after the runs and after
   any `<fadein_data>`.
3. Marking adds attributes, never characters: assert the paragraph's text is
   unchanged by marking.

Tested approach for narrowing an over-marked draft: diff word by word against the
reference, with a sentinel token at paragraph breaks so merges and splits cost
nothing; absorb whitespace and short words (≤ 4 chars) sitting between two changes;
coalesce adjacent changes into one span. [VERIFIED]

### 6.4 The reference for a colour round

A round shows what changed since the **last issued** round, not since the latest
draft in the folder. Intermediate drafts can hold unissued edits; diffing against
one marks text that matches what was issued and misses reverts.

Take every paragraph unchanged since the issue byte-for-byte from the issued file
(this keeps its runs, older marks and page caches) and rebuild only the paragraphs
whose words changed.

### 6.5 Deliverables

A round is typically issued as **clean**, **marked for screen** (revised pages
tinted), **marked for print** (white pages, colour in text and margin marks) and
**colour pages only**. Screen and print have identical text and marks; only the
page background differs. Only the app produces the tint and margin marks.

---

## 7. Page Locks and A-Pages

`pages_locked="true"` freezes pagination: edits don't renumber, and overflow goes
onto **A-pages**, recorded in the tail: [VERIFIED]

```xml
<a_pages><a_page page_number="11A" revision="3"/>…</a_pages>
```

Names follow `pagenumber_mode="1AB"` — `11A`, then `62aA` when `62A` already
exists. **Total sheets = numbered pages + A-pages.**

- `<a_pages>` **order means nothing**; the app rewrites it on save. Compare as a set.
- Reading the ledger:

| observation | meaning |
|---|---|
| count steady, new A-pages carry the new level | locks held, overflow correct |
| an A-page vanished | text above it shrank — confirm it was deliberate (crew paperwork cites A-page numbers) |
| count fell a lot, A-pages gone | the app reflowed — fine if unlocked deliberately, a bug if not |
| count rose, pages half-empty | locks kept through a structural cut |

- **Locks and structural cuts don't mix.** For a rewrite cutting whole scenes or
  more than ~10% of paragraphs, locks leave half-empty pages and orphaned A-pages.
  Unlock, reflow, relock if needed.
- **Spurious A-pages** can appear in a locked script with no text change (holding
  only the last line or two of the page above). Diagnose by comparing paragraph
  `page_number` caches and the ledger against the issued file; fix by taking
  unchanged paragraphs and the ledger from the issued file, then opening and saving
  in the app, which keeps only the A-pages the new text needs. [VERIFIED]
- On changing revision level, the app asks *"Would you like to relock pages before
  changing the revision level?"*

**PDF renderers are not lock-aware.** A calibrated renderer may report ~100 pages
for a document the app calls 169 (99 numbered + 70 A-pages).

---

## 8. Lists

- `<transitions>` — the document's transition vocabulary.
- `<revision_colors>` — §6.2.
- `<entry word="…"/>` — the **document's own spell-check dictionary**. A misspelling
  the writer added here passes spell-check. When a word leaves the prose, remove
  its entry. Count spelling hits inside `<para>` blocks only.

---

## 9. Editing Model: Splice, Never Re-serialise

Parsing with ElementTree and re-emitting loses per-paragraph attributes, reflows
whitespace and moves page breaks. Keep the original string and replace only the
`<para>` substrings being changed.

```python
import html, re, zipfile

def split_package(path):
    z   = zipfile.ZipFile(path)
    doc = z.read("document.xml").decode("utf-8")
    i   = doc.index("<paragraphs>") + len("<paragraphs>")
    j   = doc.index("</paragraphs>")
    return z, doc[:i], doc[i:j], doc[j:]           # head, body, tail

def body_spans(body):
    spans  = [(m.start(), m.end()) for m in re.finditer(r"<para\b.*?</para>", body, re.S)]
    if len(spans) < 2:
        raise ValueError("fewer than two paragraphs")
    paras  = [body[s:e] for s, e in spans]
    prefix = body[:spans[0][0]]
    sep    = body[spans[0][1]:spans[1][0]]
    suffix = body[spans[-1][1]:]
    assert prefix + sep.join(paras) + suffix == body
    return paras, prefix, sep, suffix
```

Note: the `<para\b.*?</para>` span only works on the `<paragraphs>` body —
`<titlepage>` has its own `<para>` blocks and must be handled separately.

Writing the package back:

```python
with zipfile.ZipFile(src_path) as s, zipfile.ZipFile(tmp, "w") as d:
    for item in s.infolist():
        data = s.read(item.filename)
        if item.filename == "document.xml":
            data = new_doc.encode("utf-8")
        zi = zipfile.ZipInfo(item.filename, date_time=item.date_time)
        zi.compress_type = item.compress_type
        zi.external_attr = item.external_attr
        zi.create_system = item.create_system
        d.writestr(zi, data)
```

Reading helpers:

```python
def ptext(p):
    return html.unescape("".join(txt for _, txt in RUN.findall(p)))

def pstyle(p):
    m = (re.search(r'<style\b[^>]*?\bname="([^"]*)"', p)
         or re.search(r'<style\b[^>]*?\bbasestyle="([^"]*)"', p))
    return m.group(1) if m else None

def pnum(p):
    m = re.search(r'<para[^>]*\bnumber="([^"]*)"', p)
    return m.group(1) if m else None
```

Editing rules:

- **Whole-paragraph change:** rewrite the runs; keep `<style>`, `<fadein_data>`, `<marks>`.
- **Word/phrase change:** split runs at the change and keep every run attribute
  (`bold`, `italic`, `underline`, `font`, `revision`) on surviving characters.
- **Anchor replacements on surrounding words** — "here" is inside "there".
- **New paragraph:** match the document's indentation exactly; let `sep.join()`
  handle whitespace.
- Don't touch `<styles>` unless the task is changing the stylesheet.

---

## 10. Subsets (Sides, Character / Location Extracts)

Rebuild rather than edit: head up to `<paragraphs>`, the selected `<para>` blocks in
master order, tail from `</paragraphs>`, other zip members unchanged.

- Never renumber; **pin every heading** (`number=`) or the app renumbers survivors.
- Selected paragraphs stay byte-identical.
- Excerpts start at a scene top; never open on a Dialogue or Parenthetical without
  its cue.
- Page numbers restart at 1; page one is unnumbered.

---

## 11. Validation Rules

After any write:

1. `zipfile.testzip()` is clean; `document.xml` parses with ElementTree.
2. `<settings>`, `<styles>`, `<revision_colors>` byte-identical to the source unless
   deliberately changed.
3. Every untouched paragraph exists byte-identically in the source.
4. Every `revision=` level in use exists in `<revision_colors>`.
5. No `<mark at>` beyond the end of its paragraph's unescaped text.
6. Marking did not change paragraph text.
7. No duplicate pinned scene numbers.
8. No source markup left in text (`[[ ]]`, `*`, `_`), no double-escaping (`&amp;amp;`).
9. Parentheticals stored without brackets; cues without `(CONT'D)`.
10. Title page says what you expect.

Then verify in the app. Fade In exposes no AppleScript document interface; drive it
by opening a **throwaway copy** and by keystrokes (macOS terminal, Accessibility
permission needed):

```bash
cp "/path/master.fadein" /tmp/check.fadein
open -a "Fade In" /tmp/check.fadein
sleep 3
osascript -e 'tell application "Fade In" to activate'
osascript -e 'tell application "System Events" to tell process "Fade In" to return ¬
  value of every static text of every window' | tr ',' '\n' | grep Page
osascript -e 'tell application "System Events" to keystroke "s" using command down'
unzip -p /tmp/check.fadein document.xml | grep -o 'pagecount="[0-9]*"'
unzip -p /tmp/check.fadein document.xml | grep -o '<a_page [^>]*>'
```

⌘S rewrites the file even when nothing changed, so it works as "recompute and save".
Compare the multiset of paragraph texts before and after the app's save: page numbers
may change, words must not. The canvas exposes no accessibility text — the status
bar's `Page N of M` is all that can be read.

If Fade In shows *"The document … has been changed on disk. Would you like to
reload?"*, answer **Yes** (safe if nothing was typed). **No** keeps the stale copy,
and the next save overwrites the change on disk.

---

## 12. Known Gaps

| item | status |
|---|---|
| `fadein_parser.py` `_split_scene_number()` fallback for trailing `#N#` | `para.get("number")` is already primary; trailing `#N#` is kept only as a fallback (not seen in the 161-file sample) |
| `fadein_builder.py` writes OSF `basestylename=` vs Fade In 5 `basestyle=` | `fadein_parser.py` and `fadein_splice.py` read both; builder retains `basestylename=` for OSF v30 compatibility |
| `fadein_parser.py` skips unrecognised custom paragraph styles | `style.get("name")` is already checked as fallback when `basestyle`/`basestylename` is absent; unknown custom style names are still skipped |
| `pages_combine`, `number_continued` exact semantics | [UNCONFIRMED] |
| `<ab_pages>` contents | only seen empty |
| `<spelling/>` contents | only seen empty |
| units of `page_width` / margins | [PROVISIONAL] tenths of a mm |
| Windows/Linux builds of Fade In | untested |

---

## 13. See Also

- `FDX_SPEC.md` — Final Draft XML, including §0.2 Final Draft vs Fade In output comparison
- Open Screenplay Format — the XML lineage `document.xml` descends from
