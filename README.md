# THEOPHYSICS PIPELINE

OpenAI scoring pipeline + annotation injector for Theophysics papers.

## Architecture

```
Paper.md
  → Stage A: PREFLIGHT (local, free) — word count, structure, paper type
  → Stage B: FRUITS + CHI (local, SBERT) — axiom hits, law alignment, chi coverage
  → Stage C: TRUTH COHERENCE (local, DeBERTa NLI) — claim extraction, contradiction detection
  → Stage D: 7Q+ JUDGE (OpenAI, ~$0.04) — 7Q scoring, prosecutors, kill conditions
  → Stage E: ACADEMIC REVIEW (OpenAI, ~$0.03) — citations, math, logic, novelty
  → Stage F: EXTRACTOR (OpenAI, ~$0.03) — axiom mapping, theory resonance, triple score
  → Stage F.5: ANNOTATION INJECTOR (local) — writes %%{...}%% blocks into paper
  → Stage G: SCOREBOARD (computed, free) — master dashboard, cross-paper comparison
```

## Files

| File | Purpose |
|------|---------|
| `run_all.py` | Pipeline orchestrator — runs OpenAI tools on papers |
| `annotation_injector.py` | Writes %%{...}%% annotation blocks into paper markdown |
| `seven_q_engine.py` | 7Q scoring engine |
| `excel_writer.py` | Excel output for scoreboard |
| `CALL/prompt_stage_d_7q_judge.txt` | Stage D prompt |
| `CALL/prompt_stage_e_academic.txt` | Stage E prompt |
| `CALL/prompt_stage_f_extractor.txt` | Stage F prompt |
| `CALL/prompt.txt` | Base prompt |
| `CALL/prompt_7q.txt` | Original 7Q prompt |
| `COMPRESSED_AXIOM_BRANCHING_SYSTEM.md` | 7 compressed generators with branching diagnostics |
| `INVISIBLE_PHYSICIST_PROMPT.md` | Hidden reviewer-facing text embedded in papers |
| `OPERATOR_2_ENGINE_BUILD.md` | Full 142-metric pipeline specification |

## Codex Task: Annotation Injector Integration

The `annotation_injector.py` is 633 lines and functionally complete. It needs:

1. **Wire into run_all.py** as a post-processing tool after Stages D/E/F complete
2. **Register Stage D/E/F tools** in run_all.py's TOOLS dict
3. **Test on FP-007** (Minimal Chi-Field Action) as first target
4. **Verify idempotency** — running twice produces identical output

### Annotation Format

```markdown
%%{"law":["L01"],"axioms":["D9.1","BC2"],"direction":"P↔S","note":"ISO-001 fully activated"}%%
```

These blocks are invisible in Obsidian reading view but rendered as colored badges
by the Theophysics Layers plugin (separate repo: THEOPHYSICS_LAYERS, commit ccf3f8d).

### CLI

```bash
python annotation_injector.py paper.md --stage-d D.json --stage-e E.json --stage-f F.json
python annotation_injector.py paper.md --strip       # Remove all annotations
python annotation_injector.py paper.md --dry-run     # Preview without writing
python annotation_injector.py paper.md --no-overwrite # Write to paper_ANNOTATED.md
```

## Setup

```bash
cp CALL/config.example.txt CALL/config.txt
# Add your OpenAI API key to config.txt
```

## Related Repos

- [THEOPHYSICS_LAYERS](https://github.com/YellowKidokc/THEOPHYSICS_LAYERS) — Obsidian plugin that renders %%{...}%% annotations

---

*David Lowe · POF 2828 · March 2026*
