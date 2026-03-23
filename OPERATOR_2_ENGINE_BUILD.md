# OPERATOR 2: ENGINE BUILD + SCORING
## For: The AI building the scoring pipeline
## From: Opus (Infrastructure Session)
## Date: 2026-03-23

---

## THE ENGINE — v4 SPEC

### Architecture: 7 stages

```
Paper.md
  │
  ├─► STAGE A: PREFLIGHT (free, instant) ──► Excel Sheet 1
  │   17 structural checks + 5 strength metrics
  │   Script: FORMAL_PAPERS\tools\preflight.py (BUILT, TESTED)
  │   GATE: if core checks fail → stop
  │
  ├─► STAGE B: FRUITS + CHI (free, local SBERT) ──► Excel Sheet 2
  │   28 vars: 9 fruits + 9 anti-fruits + 10 chi variables
  │   Script: 01_ENGINE\04_FRUITS_CHI\fruits_chi_gui.py (EXISTS)
  │
  ├─► STAGE C: TRUTH COHERENCE (free, local) ──► Excel Sheet 3
  │   15 composite vars + claim breakdown
  │   Script: 01_ENGINE\03_TRUTH_COHERENCE\ (EXISTS)
  │
  ├─► STAGE D: 7Q+ JUDGE (LLM, ~$0.04) ──► Markdown template
  │   18 questions: 7Q forward + 4 prosecution attackers
  │   Needs: NEW OpenAI prompt built from v3 spec
  │
  ├─► STAGE E: ACADEMIC REVIEW (LLM, ~$0.03) ──► Markdown template
  │   13 questions: citations, math, logic, novelty
  │   Script: 01_ENGINE\06_ACADEMIC_CDCM\ (EXISTS, needs new prompt)
  │
  ├─► STAGE F: EXTRACTOR (LLM, ~$0.03) ──► Markdown template + Excel
  │   10 builder questions — THIS IS NEW, doesn't exist yet
  │   KEY FEATURES:
  │     - Axiom mapping (which of 188 does this paper use)
  │     - Missing citations (real DOIs/arXiv IDs to add)
  │     - Math upgrade path (specific method to make weakest claim provable)
  │     - FT cross-references (which papers depend/overlap/contradict)
  │     - Theory resonance (5 nearest, STRUCTURAL/ANALOGICAL/NOMINAL)
  │     - Novel implications (what nobody noticed)
  │     - Triple score (physicist 0-100, philosopher 0-100, editor 0-100)
  │     - Weakest paragraph rewrite
  │     >>> NEW: "What would make this structurally complete?" (OpenAI)
  │     >>> NEW: "Bring structures from other domains that are isomorphic" (OpenAI)
  │
  └─► STAGE G: SCOREBOARD (computed, free) ──► Excel Dashboard tab
      Leaderboard + axiom coverage matrix + gap detection
```

### OUTPUT FORMATS

| Stage | Format | Why |
|-------|--------|-----|
| A Preflight | Excel | Sort, filter, compare papers |
| B Fruits+Chi | Excel | 28 columns, conditional formatting |
| C Truth | Excel | Composites + claim counts |
| D 7Q+ Judge | Markdown | Prose judgment, not numbers |
| E Academic | Markdown | Failures + fixes = prose |
| F Extractor | Markdown + Excel | Prose answers + axiom IDs + triple score to Excel |
| G Scoreboard | Excel dashboard | Papers ranked, color-coded |

### INFERENCE LAYER (runs AFTER all stages)

The inference layer extracts knowledge from scored papers:

1. **ATOMS** — smallest validated claims. Promoted from Stage C claims that survive Stage D.
   Format: JSON + Obsidian note per atom
   
2. **NODES** — connections between atoms across domains.
   ISO tagged: STRUCTURAL / ANALOGICAL / NOMINAL
   Format: JSON + knowledge graph (Cytoscape/Neo4j)

3. **BREAKTHROUGHS** — unexpected findings:
   - High theory resonance with unintended domain
   - Undeclared cross-references found by Extractor
   - Two papers independently deriving same result
   Format: Flagged in Excel + vault note

4. **GAPS** — axiom coverage zeros, domain holes, analogy-only connections
   Format: Coverage matrix (axioms × papers)

5. **CONTRADICTIONS** — when two atoms conflict
   Format: Flagged pairs → falsification ledger

---

## OPENAI PROMPT REQUIREMENTS

### For Stage D (7Q+ Judge):
The prompt must ask all 18 questions in one call and return structured JSON with:
- Q0-Q7 scores (0.00-1.00 each)
- T-score and CKG composite
- Core claim (1 sentence)
- What survives / what dies
- Theory resonance (5 nearest, classify each)
- Decisive untested prediction
- 4 prosecution attacks (philosopher, physicist, theologian, blind-spot)

### For Stage E (Academic):
13 questions, return JSON with:
- Citations real? (bool + list of fakes)
- Math correct? (bool + errors)
- Logic valid? (bool + fallacies)
- Evidence vs claim strength match
- 3 closest existing frameworks + conceptual distance
- 3 critical failures with quotes
- 3 revisions ranked by impact

### For Stage F (Extractor) — THE NEW STUFF:
10 questions, return JSON with:
- axiom_ids: array of canonical IDs this paper depends on
- missing_citations: array of {doi, title, relevance}
- math_upgrade: string (specific method name)
- ft_cross_refs: array of {paper_id, relationship: depends|overlaps|contradicts}
- theory_resonance: array of {theory, domain, mapping: STRUCTURAL|ANALOGICAL|NOMINAL}
- domain_extension: {domain, reason}
- anchor: string (strongest thing, don't change)
- novel_implication: string
- structural_completion: string ("what would make this structurally complete?") ← NEW
- isomorphic_imports: array of {source_domain, structure, mapping_strength} ← NEW
- triple_score: {physicist: 0-100, philosopher: 0-100, editor: 0-100, justifications: {...}}
- weakest_rewrite: string (rewritten paragraph)

---

## FILES THAT ALREADY EXIST

| File | Location | Status |
|------|----------|--------|
| preflight.py | O:\_Theophysics_v4\04_THEOPYHISCS\FORMAL_PAPERS\tools\ | BUILT + TESTED |
| fruits_chi_gui.py | O:\_Theophysics_v4\00_SYSTEM\01_ENGINE\04_FRUITS_CHI\ | EXISTS |
| truth_coherence_scanner.py | O:\_Theophysics_v4\00_SYSTEM\01_ENGINE\ | EXISTS (1086 lines) |
| seven_question_scanner.py | O:\_Theophysics_v4\00_SYSTEM\01_ENGINE\ | EXISTS (682 lines) |
| academic_cdcm_gui.py | O:\_Theophysics_v4\00_SYSTEM\01_ENGINE\06_ACADEMIC_CDCM\ | EXISTS (needs new prompt) |
| unified_gui.py | O:\_Theophysics_v4\00_SYSTEM\01_ENGINE\00_MASTER_GUI\ | EXISTS (needs path fixes) |
| verify_coherence_collapse.py | (in Claude outputs) | BUILT, needs deployment to vault |
| SCORING_ENGINE_v3_FINAL.md | O:\_Theophysics_v4\04_THEOPYHISCS\FORMAL_PAPERS\ | SPEC COMPLETE |
| ENGINE_AUDIT_REPORT.md | uploaded | AUDIT COMPLETE |
| ENGINE_VARIABLE_INVENTORY.md | uploaded | 186 vars cataloged |

## KNOWN ISSUES TO FIX

1. **Hardcoded paths** in unified_gui.py — replace O:\ absolutes with __file__-relative
2. **Chi naming collision** — Stage 04 chi (10-var vector) vs Stage 05 chi (scalar). Rename Stage 05 to rubric_coherence
3. **Root scanner imports** — seven_question_scanner.py and truth_coherence_scanner.py should move into their stage folders
4. **Config** — replace plaintext config.txt with config.yaml (API keys, vault paths, output paths)

---

## COST ESTIMATE

| Per paper | All 172 staged files | All 188 axioms |
|-----------|---------------------|----------------|
| ~$0.10 | ~$17.20 | ~$18.80 |

