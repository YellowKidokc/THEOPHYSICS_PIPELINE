#!/usr/bin/env python3
"""
ANNOTATION INJECTOR — Write %%{...}%% blocks into Theophysics papers
=====================================================================
Takes Stage D/E/F JSON output and injects invisible annotation blocks
into the source paper. These blocks are rendered by the Theophysics
Layers plugin in Obsidian (Reader/Physicist toggle).

Usage:
    python annotation_injector.py paper.md
    python annotation_injector.py paper.md --stage-d output_7Q_JUDGE.json
    python annotation_injector.py paper.md --stage-d D.json --stage-e E.json --stage-f F.json
    python annotation_injector.py paper.md --strip          # Remove all annotations
    python annotation_injector.py paper.md --dry-run        # Preview without writing
    python annotation_injector.py paper.md --no-overwrite   # Write to paper_ANNOTATED.md

Pipeline position:
    Stage D (7Q Judge) ──┐
    Stage E (Academic) ──┼──→ ANNOTATION INJECTOR → paper.md with %%{...}%% blocks
    Stage F (Extractor) ─┘
"""

import json
import re
import sys
import argparse
from pathlib import Path
from datetime import datetime


# ─── Annotation block patterns ───────────────────────────────────────────────

# Inline: %%{"law":["L01"],"axioms":["A1.1"],...}%%
RE_INLINE_ANNOTATION = re.compile(r'^%%\{.*?\}%%$', re.MULTILINE)

# Expansion: %%[id]\n...\n%%]
RE_EXPANSION_BLOCK = re.compile(r'^%%\[[\w-]+\]\n.*?\n%%\]$', re.MULTILINE | re.DOTALL)

# Semantic summary: %%semantic\n{...}\n%%
RE_SEMANTIC_BLOCK = re.compile(r'^%%semantic\n\{.*?\}\n%%$', re.MULTILINE | re.DOTALL)

# Any %% block (for stripping)
RE_ANY_ANNOTATION = re.compile(
    r'(^%%\{.*?\}%%$'           # inline
    r'|^%%\[[\w-]+\]\n.*?\n%%\]$'  # expansion
    r'|^%%semantic\n\{.*?\}\n%%$'   # semantic summary
    r')',
    re.MULTILINE | re.DOTALL,
)


# ─── Frontmatter handling ────────────────────────────────────────────────────

def parse_frontmatter(text):
    """Extract YAML frontmatter and body. No PyYAML dependency."""
    if not text.startswith("---"):
        return {}, text, ""
    end = text.find("\n---", 3)
    if end == -1:
        return {}, text, ""
    yaml_str = text[3:end].strip()
    body = text[end + 4:]

    fm = {}
    for line in yaml_str.split("\n"):
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if ":" in stripped and not stripped.startswith("-"):
            parts = stripped.split(":", 1)
            key = parts[0].strip()
            val = parts[1].strip().strip('"').strip("'")
            fm[key] = val if val else ""
    return fm, body, yaml_str


def update_frontmatter(yaml_str, updates):
    """Update specific keys in YAML frontmatter string. Add if missing."""
    lines = yaml_str.split("\n")
    existing_keys = set()
    new_lines = []

    for line in lines:
        key_match = re.match(r'^(\w[\w_-]*)\s*:', line)
        if key_match:
            key = key_match.group(1)
            existing_keys.add(key)
            if key in updates:
                val = updates[key]
                if isinstance(val, list):
                    new_lines.append(f"{key}: {json.dumps(val)}")
                elif isinstance(val, bool):
                    new_lines.append(f"{key}: {'true' if val else 'false'}")
                elif isinstance(val, (int, float)):
                    new_lines.append(f"{key}: {val}")
                else:
                    new_lines.append(f'{key}: "{val}"')
                continue
        new_lines.append(line)

    # Add keys that didn't exist
    for key, val in updates.items():
        if key not in existing_keys:
            if isinstance(val, list):
                new_lines.append(f"{key}: {json.dumps(val)}")
            elif isinstance(val, bool):
                new_lines.append(f"{key}: {'true' if val else 'false'}")
            elif isinstance(val, (int, float)):
                new_lines.append(f"{key}: {val}")
            else:
                new_lines.append(f'{key}: "{val}"')

    return "\n".join(new_lines)


def rebuild_file(yaml_str, body):
    """Rebuild markdown file from frontmatter and body."""
    return f"---\n{yaml_str}\n---{body}"


# ─── Strip existing annotations ──────────────────────────────────────────────

def strip_annotations(text):
    """Remove all %%{...}%%, %%[id]...%%], and %%semantic...%% blocks."""
    # Remove blocks and any trailing blank line they left
    text = RE_ANY_ANNOTATION.sub("", text)
    # Clean up double+ blank lines left behind
    text = re.sub(r'\n{3,}', '\n\n', text)
    return text


# ─── Build annotations from Stage D/E/F output ──────────────────────────────

def load_json(path):
    """Load JSON, handling ```json wrapper."""
    if path is None or not Path(path).exists():
        return {}
    raw = Path(path).read_text(encoding="utf-8")
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        if "```json" in raw:
            block = raw.split("```json")[1].split("```")[0].strip()
            return json.loads(block)
        return {}


def extract_laws_from_resonance(stage_d, stage_f):
    """Pull law references from theory resonance across D and F."""
    laws = set()
    axioms = set()

    # Stage F axiom mapping
    if "axiom_mapping" in stage_f:
        for ref in stage_f["axiom_mapping"].get("referenced", []):
            axiom_id = ref.get("axiom_id", "")
            if axiom_id:
                axioms.add(axiom_id)

    # Stage F theory resonance
    for tr in stage_f.get("theory_resonance", []):
        # Extract any law references from the mapping
        claim = tr.get("claim_maps_to", "")
        for m in re.findall(r'L\d{2}', claim):
            laws.add(m)

    # Stage D theory resonance
    for tr in stage_d.get("theory_resonance", []):
        claim = tr.get("claim_maps_to", "")
        for m in re.findall(r'L\d{2}', claim):
            laws.add(m)

    # Stage D scores for direction inference
    scores = stage_d.get("scores", {})

    return sorted(laws), sorted(axioms), scores


def build_inline_annotation(laws, axioms, direction, note):
    """Build a single %%{...}%% inline block."""
    obj = {}
    if laws:
        obj["law"] = laws
    if axioms:
        obj["axioms"] = axioms
    if direction:
        obj["direction"] = direction
    if note:
        obj["note"] = note
    return f"%%{json.dumps(obj, ensure_ascii=False)}%%"


def build_expansion_blocks(stage_d, stage_f):
    """Build %%[id]...%%] expansion blocks from theory resonance."""
    blocks = []
    seen = set()

    sources = []
    for tr in stage_d.get("theory_resonance", []):
        sources.append(("D", tr))
    for tr in stage_f.get("theory_resonance", []):
        sources.append(("F", tr))

    for source, tr in sources:
        theory = tr.get("theory", "")
        if not theory or theory in seen:
            continue
        seen.add(theory)

        # Build a slug ID
        slug = re.sub(r'[^a-z0-9]+', '-', theory.lower()).strip('-')
        ref_id = f"theory-{slug}"

        domain = tr.get("source_domain", tr.get("domain", ""))
        mapping = tr.get("mapping", "ANALOGICAL")
        claim = tr.get("claim_maps_to", "")
        free_preds = tr.get("free_predictions", "")
        upgrade = tr.get("upgrade_path", "")
        independent = tr.get("independent_arrival", False)
        indep_expl = tr.get("independent_arrival_explanation", "")

        lines = [f"%%[{ref_id}]"]
        lines.append(f"**{theory}** ({domain})")
        if claim:
            lines.append(f"- Maps to: {claim}")
        lines.append(f"- Mapping: {mapping}")
        if mapping == "STRUCTURAL" and free_preds:
            lines.append(f"- Free predictions: {free_preds}")
        if mapping == "ANALOGICAL" and upgrade:
            lines.append(f"- Upgrade path: {upgrade}")
        if independent:
            lines.append(f"- Independent arrival: Yes" +
                         (f" — {indep_expl}" if indep_expl else ""))
        lines.append("%%]")

        blocks.append("\n".join(lines))

    return blocks


def build_ref_annotations(stage_d, stage_f):
    """Build %%{"ref":"..."}%% inline references for each theory resonance."""
    refs = []
    seen = set()

    sources = []
    for tr in stage_d.get("theory_resonance", []):
        sources.append(tr)
    for tr in stage_f.get("theory_resonance", []):
        sources.append(tr)

    for tr in sources:
        theory = tr.get("theory", "")
        if not theory or theory in seen:
            continue
        seen.add(theory)

        slug = re.sub(r'[^a-z0-9]+', '-', theory.lower()).strip('-')
        ref_id = f"theory-{slug}"
        mapping = tr.get("mapping", "ANALOGICAL")

        obj = {"ref": ref_id, "label": theory, "type": mapping.lower()}
        refs.append(f"%%{json.dumps(obj, ensure_ascii=False)}%%")

    return refs


def build_semantic_block(stage_d, stage_e, stage_f, paper_name):
    """Build the %%semantic{...}%% summary block for bottom of paper."""
    laws, axioms, scores = extract_laws_from_resonance(stage_d, stage_f)

    # Laws coverage from Stage F
    laws_coverage = {}
    for i in range(1, 11):
        lid = f"L{i:02d}"
        laws_coverage[lid] = {
            "active": lid in laws,
            "physical": False,
            "spiritual": False,
            "direction": None,
            "sections": [],
            "grade": None,
        }

    # Triple score from Stage F
    triple = stage_f.get("triple_score", {})
    physicist_score = triple.get("physicist", {})
    philosopher_score = triple.get("philosopher", {})
    editor_score = triple.get("editor", {})

    # T-score from Stage D
    t_score = stage_d.get("T_score", 0)

    # Publication readiness from Stage E
    pub = stage_e.get("publication_readiness", {})
    pub_ready = pub.get("ready", False)

    # Gaps from Stage F structural completion
    completion = stage_f.get("structural_completion", {})
    gaps = (
        completion.get("missing_axioms", []) +
        completion.get("skipped_derivations", []) +
        completion.get("missing_conditions", [])
    )

    # Predictions from Stage D
    decisive = stage_d.get("decisive_untested_prediction", {})
    predictions = []
    if decisive.get("test"):
        predictions.append(decisive["test"])

    # Novelty from Stage E
    novelty = stage_e.get("novelty_framing", {})
    classifications = []
    if novelty.get("novelty_level"):
        classifications.append(novelty["novelty_level"])
    claim_type = stage_d.get("type", "")
    if claim_type:
        classifications.append(claim_type)

    # Structural echo counts
    structural_count = sum(
        1 for tr in stage_d.get("theory_resonance", [])
        if tr.get("mapping") == "STRUCTURAL"
    ) + sum(
        1 for tr in stage_f.get("theory_resonance", [])
        if tr.get("mapping") == "STRUCTURAL"
    )

    semantic = {
        "paper": Path(paper_name).stem,
        "title": stage_f.get("anchor", {}).get("element", Path(paper_name).stem),
        "version": datetime.now().strftime("%Y-%m-%d"),
        "analyzer": "annotation-injector-v1",
        "laws_coverage": laws_coverage,
        "axioms_invoked": axioms,
        "axioms_missing": [
            a.get("axiom_id", a.get("reason", ""))
            for a in stage_f.get("axiom_mapping", {}).get("missing", [])
        ],
        "t_score": t_score,
        "triple_score": {
            "physicist": physicist_score.get("score", 0) if isinstance(physicist_score, dict) else physicist_score,
            "philosopher": philosopher_score.get("score", 0) if isinstance(philosopher_score, dict) else philosopher_score,
            "editor": editor_score.get("score", 0) if isinstance(editor_score, dict) else editor_score,
        },
        "publication_ready": pub_ready,
        "structural_echo_count": structural_count,
        "classifications": classifications,
        "gaps": gaps[:10],  # Cap at 10
        "predictions_generated": predictions,
    }

    return f"%%semantic\n{json.dumps(semantic, indent=2, ensure_ascii=False)}\n%%"


# ─── Main injection logic ────────────────────────────────────────────────────

def find_best_paragraph(paragraphs, search_text, min_overlap=3):
    """Find the paragraph index that best matches a claim/quote from the JSON."""
    if not search_text:
        return -1
    search_words = set(search_text.lower().split())
    best_idx = -1
    best_score = 0
    for i, para in enumerate(paragraphs):
        para_words = set(para.lower().split())
        overlap = len(search_words & para_words)
        if overlap > best_score and overlap >= min_overlap:
            best_score = overlap
            best_idx = i
    return best_idx


def inject_annotations(paper_path, stage_d_path=None, stage_e_path=None,
                       stage_f_path=None, dry_run=False, no_overwrite=False,
                       verbose=False):
    """Main injection function. Reads paper, builds annotations, writes back."""

    paper_path = Path(paper_path)
    if not paper_path.exists():
        print(f"[ERROR] Paper not found: {paper_path}")
        return False

    text = paper_path.read_text(encoding="utf-8")

    # Strip existing annotations first (idempotent)
    text = strip_annotations(text)

    # Load stage outputs
    stage_d = load_json(stage_d_path)
    stage_e = load_json(stage_e_path)
    stage_f = load_json(stage_f_path)

    if not stage_d and not stage_e and not stage_f:
        print("[WARN] No stage JSON provided or found. Nothing to inject.")
        return False

    # Parse frontmatter
    fm, body, yaml_str = parse_frontmatter(text)

    # Split body into paragraphs
    paragraphs = body.split("\n\n")

    # ── 1. Build inline annotations for key claims ──

    # From Stage D: place annotations near claims referenced in prosecutors/decomposition
    laws, axioms, scores = extract_laws_from_resonance(stage_d, stage_f)
    annotations_placed = {}  # paragraph_index -> annotation string

    # Place annotations from claim decomposition
    for sub in stage_d.get("claim_decomposition", []):
        statement = sub.get("statement", "")
        idx = find_best_paragraph(paragraphs, statement)
        if idx >= 0 and idx not in annotations_placed:
            note = f"Sub-claim: {sub.get('id', '?')} — Kill: {sub.get('kill_condition', 'unknown')}"
            anno = build_inline_annotation(laws[:3], axioms[:5], None, note)
            annotations_placed[idx] = anno
            if verbose:
                print(f"  [INLINE] Para {idx}: {note[:60]}...")

    # From Stage F: place annotations near the anchor
    anchor = stage_f.get("anchor", {})
    if anchor.get("element"):
        idx = find_best_paragraph(paragraphs, anchor["element"])
        if idx >= 0 and idx not in annotations_placed:
            note = f"ANCHOR: {anchor.get('why_strongest', '')[:80]}"
            anno = build_inline_annotation(laws, axioms[:5], "P\u2194S", note)
            annotations_placed[idx] = anno
            if verbose:
                print(f"  [ANCHOR] Para {idx}: {note[:60]}...")

    # From Stage E: place annotation near weakest paragraph
    weakest = stage_e.get("weakest_paragraph", {})
    if weakest.get("original"):
        idx = find_best_paragraph(paragraphs, weakest["original"][:200])
        if idx >= 0 and idx not in annotations_placed:
            note = f"WEAKEST: {weakest.get('diagnosis', '')[:80]}"
            anno = build_inline_annotation([], [], None, note)
            annotations_placed[idx] = anno
            if verbose:
                print(f"  [WEAK] Para {idx}: {note[:60]}...")

    # ── 2. Build theory resonance ref annotations + expansion blocks ──

    ref_annotations = build_ref_annotations(stage_d, stage_f)
    expansion_blocks = build_expansion_blocks(stage_d, stage_f)

    # ── 3. Build semantic summary block ──

    semantic_block = build_semantic_block(stage_d, stage_e, stage_f, paper_path.name)

    # ── 4. Reassemble the paper ──

    new_paragraphs = []
    for i, para in enumerate(paragraphs):
        new_paragraphs.append(para)
        if i in annotations_placed:
            new_paragraphs.append(annotations_placed[i])

    new_body = "\n\n".join(new_paragraphs)

    # Add theory resonance refs after the last heading before kill conditions
    # (or at the end of the main content)
    if ref_annotations:
        ref_section = "\n\n".join(ref_annotations)
        # Try to place before ## [S] SNAP or ## Kill Conditions
        snap_match = re.search(r'\n(## \[S\]|## .*[Kk]ill|## .*[Ff]alsif)', new_body)
        if snap_match:
            insert_pos = snap_match.start()
            new_body = (new_body[:insert_pos] +
                       "\n\n" + ref_section + "\n" +
                       new_body[insert_pos:])
        else:
            new_body += "\n\n" + ref_section

    # Add expansion blocks at end of body (before semantic block)
    if expansion_blocks:
        new_body += "\n\n" + "\n\n".join(expansion_blocks)

    # Add semantic summary block at very end
    new_body += "\n\n" + semantic_block + "\n"

    # ── 5. Update frontmatter ──

    fm_updates = {}
    if laws:
        fm_updates["laws"] = laws
    if axioms:
        fm_updates["axioms"] = axioms
    if stage_d.get("T_score"):
        fm_updates["t_score"] = round(stage_d["T_score"], 3)
    if stage_d.get("confidence"):
        fm_updates["confidence"] = stage_d["confidence"]

    if yaml_str and fm_updates:
        yaml_str = update_frontmatter(yaml_str, fm_updates)
        full_text = rebuild_file(yaml_str, new_body)
    elif yaml_str:
        full_text = rebuild_file(yaml_str, new_body)
    else:
        full_text = new_body

    # ── 6. Report ──

    inline_count = len(annotations_placed)
    ref_count = len(ref_annotations)
    expansion_count = len(expansion_blocks)

    print(f"\n[INJECTOR] {paper_path.name}")
    print(f"  Inline annotations:  {inline_count}")
    print(f"  Theory refs:         {ref_count}")
    print(f"  Expansion blocks:    {expansion_count}")
    print(f"  Semantic summary:    1")
    print(f"  Frontmatter updates: {len(fm_updates)} keys")

    if dry_run:
        print(f"\n  [DRY RUN] Would write {len(full_text):,} chars. No file modified.")
        return True

    # ── 7. Write ──

    if no_overwrite:
        out_path = paper_path.parent / f"{paper_path.stem}_ANNOTATED{paper_path.suffix}"
    else:
        out_path = paper_path

    out_path.write_text(full_text, encoding="utf-8")
    print(f"  [WROTE] {out_path}")
    return True


# ─── Auto-discover stage output files ────────────────────────────────────────

def auto_discover(paper_path):
    """Look for Stage D/E/F JSON files in OpenAI_DATA or same directory."""
    paper_path = Path(paper_path)
    stem = paper_path.stem

    candidates = [
        paper_path.parent / "OpenAI_DATA",
        paper_path.parent,
    ]

    found = {"d": None, "e": None, "f": None}
    suffixes = {
        "d": "_7Q_JUDGE.json",
        "e": "_ACADEMIC.json",
        "f": "_EXTRACTOR.json",
    }

    for folder in candidates:
        if not folder.is_dir():
            continue
        for stage, suffix in suffixes.items():
            if found[stage]:
                continue
            candidate = folder / f"{stem}{suffix}"
            if candidate.exists():
                found[stage] = str(candidate)

    return found


# ─── CLI ──────────────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(
        description="Inject %%{...}%% annotation blocks into Theophysics papers"
    )
    parser.add_argument("paper", help="Path to paper markdown file")
    parser.add_argument("--stage-d", help="Stage D (7Q Judge) JSON output")
    parser.add_argument("--stage-e", help="Stage E (Academic Review) JSON output")
    parser.add_argument("--stage-f", help="Stage F (Extractor) JSON output")
    parser.add_argument("--strip", action="store_true",
                        help="Strip all existing annotations and exit")
    parser.add_argument("--dry-run", action="store_true",
                        help="Preview annotations without writing")
    parser.add_argument("--no-overwrite", action="store_true",
                        help="Write to paper_ANNOTATED.md instead of modifying original")
    parser.add_argument("--verbose", action="store_true",
                        help="Print each annotation as placed")
    parser.add_argument("--auto", action="store_true",
                        help="Auto-discover stage JSON files by naming convention")

    args = parser.parse_args()

    paper_path = Path(args.paper)
    if not paper_path.exists():
        print(f"[ERROR] Paper not found: {paper_path}")
        sys.exit(1)

    # Strip mode
    if args.strip:
        text = paper_path.read_text(encoding="utf-8")
        cleaned = strip_annotations(text)
        if args.dry_run:
            removed = len(text) - len(cleaned)
            print(f"[DRY RUN] Would remove {removed} chars of annotations from {paper_path.name}")
        else:
            paper_path.write_text(cleaned, encoding="utf-8")
            print(f"[STRIPPED] Removed annotations from {paper_path.name}")
        return

    # Auto-discover stage files if not specified
    d_path = args.stage_d
    e_path = args.stage_e
    f_path = args.stage_f

    if args.auto or (not d_path and not e_path and not f_path):
        found = auto_discover(paper_path)
        d_path = d_path or found["d"]
        e_path = e_path or found["e"]
        f_path = f_path or found["f"]

        if args.auto:
            print(f"[AUTO] Stage D: {d_path or 'not found'}")
            print(f"[AUTO] Stage E: {e_path or 'not found'}")
            print(f"[AUTO] Stage F: {f_path or 'not found'}")

    inject_annotations(
        paper_path=paper_path,
        stage_d_path=d_path,
        stage_e_path=e_path,
        stage_f_path=f_path,
        dry_run=args.dry_run,
        no_overwrite=args.no_overwrite,
        verbose=args.verbose,
    )


if __name__ == "__main__":
    main()
