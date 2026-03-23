"""
7Q Thesis Scoring Engine — Pass 1 & Pass 2
============================================
Runs DT unit papers through the 7Q framework via OpenAI API.

Pass 1: Per-paper forward 7Q scoring with paper-type-aware normalization
Pass 2: Unit coherence assessment across all papers in a DT folder

Usage:
    python seven_q_engine.py --dt-folder "path/to/FP-004_THE_PHARISEE_FUNCTION"
    python seven_q_engine.py --dt-folder "path/to/FP-007" --pass 1
    python seven_q_engine.py --dt-folder "path/to/FP-007" --pass 2
    python seven_q_engine.py --paper "path/to/single_paper.md" --paper-type I
"""

import os
import sys
import json
import re
import argparse
import time
from pathlib import Path
from datetime import datetime

# ---------------------------------------------------------------------------
# Q-Signature Expectations per Paper Type
# ---------------------------------------------------------------------------
# Each paper type has an expected Q-dimension profile.
# Values are (expected_floor, expected_weight).
#   expected_floor: minimum healthy score for this Q in this paper type
#   expected_weight: how much this Q matters for THIS paper type's role
#
# A Paper II with Q1=0.1 is fine — identity was inherited from Paper I.
# A Paper I with Q7=0.1 is a red flag — the claim needs kill conditions.

Q_SIGNATURES = {
    "I": {
        "name": "Foundational Claim",
        "description": "Establishes the core claim, evidence, and dependencies",
        "expected": {
            "Q1_identity":      {"floor": 0.5, "weight": 1.0},   # Must declare what it is
            "Q2_domain":        {"floor": 0.3, "weight": 0.7},   # Should locate the claim
            "Q3_assertion":     {"floor": 0.6, "weight": 1.0},   # Must be precise
            "Q4_evidence":      {"floor": 0.5, "weight": 1.0},   # Must have evidence
            "Q5_foundation":    {"floor": 0.5, "weight": 0.9},   # Must trace dependencies
            "Q6_consequence":   {"floor": 0.3, "weight": 0.7},   # Should predict
            "Q7_falsifiability":{"floor": 0.3, "weight": 0.8},   # Must have kill conditions
        },
    },
    "II": {
        "name": "Adversarial Response",
        "description": "Steelmans the strongest objection, then responds",
        "expected": {
            "Q1_identity":      {"floor": 0.0, "weight": 0.3},   # Inherited from Paper I
            "Q2_domain":        {"floor": 0.1, "weight": 0.3},   # Inherited
            "Q3_assertion":     {"floor": 0.4, "weight": 0.7},   # Must state objection precisely
            "Q4_evidence":      {"floor": 0.4, "weight": 0.8},   # Must ground the collision
            "Q5_foundation":    {"floor": 0.3, "weight": 0.6},   # Should trace objector's priors
            "Q6_consequence":   {"floor": 0.3, "weight": 0.6},   # What breaks if objection holds
            "Q7_falsifiability":{"floor": 0.6, "weight": 1.0},   # THIS IS THE POINT — kill conditions for both sides
        },
    },
    "III": {
        "name": "Cross-Domain Application",
        "description": "Deploys Paper I's claim into an unexpected domain",
        "expected": {
            "Q1_identity":      {"floor": 0.2, "weight": 0.4},   # Restated from Paper I
            "Q2_domain":        {"floor": 0.6, "weight": 1.0},   # THIS IS THE POINT — cross-domain isomorphism
            "Q3_assertion":     {"floor": 0.4, "weight": 0.7},   # Must state the mapping
            "Q4_evidence":      {"floor": 0.4, "weight": 0.8},   # Must show it works in new domain
            "Q5_foundation":    {"floor": 0.2, "weight": 0.5},   # Inherited + domain-specific
            "Q6_consequence":   {"floor": 0.5, "weight": 1.0},   # THIS IS THE POINT — new predictions
            "Q7_falsifiability":{"floor": 0.3, "weight": 0.7},   # Isomorphism kill conditions
        },
    },
    "DM": {
        "name": "Destruction Manual",
        "description": "Aggregated kill conditions and vulnerability assessment",
        "expected": {
            "Q1_identity":      {"floor": 0.0, "weight": 0.1},   # Not its job
            "Q2_domain":        {"floor": 0.0, "weight": 0.1},   # Not its job
            "Q3_assertion":     {"floor": 0.2, "weight": 0.3},   # States what would kill it
            "Q4_evidence":      {"floor": 0.2, "weight": 0.4},   # Evidence for vulnerabilities
            "Q5_foundation":    {"floor": 0.3, "weight": 0.5},   # Where the chain is weakest
            "Q6_consequence":   {"floor": 0.3, "weight": 0.5},   # What breaks downstream
            "Q7_falsifiability":{"floor": 0.8, "weight": 1.0},   # THE WHOLE POINT
        },
    },
    "BX": {
        "name": "Biaxiosum",
        "description": "Bias declaration — not scored for content, scored for honesty",
        "expected": {
            "Q1_identity":      {"floor": 0.5, "weight": 0.8},   # Must declare who you are
            "Q2_domain":        {"floor": 0.1, "weight": 0.2},   # Minimal
            "Q3_assertion":     {"floor": 0.4, "weight": 0.6},   # Must be precise about priors
            "Q4_evidence":      {"floor": 0.0, "weight": 0.1},   # Not evidence-bearing
            "Q5_foundation":    {"floor": 0.6, "weight": 1.0},   # THE POINT — name your axioms
            "Q6_consequence":   {"floor": 0.1, "weight": 0.2},   # Minimal
            "Q7_falsifiability":{"floor": 0.2, "weight": 0.5},   # Should have off-ramps declared
        },
    },
}


def load_config(engine_dir: Path) -> dict:
    """Load API config from CALL/config.txt"""
    config_path = engine_dir / "CALL" / "config.txt"
    if not config_path.exists():
        print(f"ERROR: No config.txt found at {config_path}")
        print(f"       Copy config.example.txt to config.txt and add your API key.")
        sys.exit(1)

    config = {}
    for line in config_path.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if "=" in line:
            key, val = line.split("=", 1)
            config[key.strip()] = val.strip()
    return config


def load_prompt(engine_dir: Path, prompt_name: str = "prompt.txt") -> str:
    """Load prompt template from CALL/"""
    prompt_path = engine_dir / "CALL" / prompt_name
    if not prompt_path.exists():
        print(f"ERROR: Prompt not found at {prompt_path}")
        sys.exit(1)
    return prompt_path.read_text(encoding="utf-8")


def detect_paper_type(filename: str) -> str:
    """Detect paper type from filename convention."""
    name = filename.lower()
    # Skip non-content files first
    if any(x in name for x in ["overview", "asset_manifest", "readme", "index"]):
        return None
    if "biaxiosum" in name:
        return "BX"
    if "paper_i_" in name or name.startswith("01_"):
        return "I"
    if "paper_ii_" in name or name.startswith("02_"):
        return "II"
    if "paper_iii_" in name or name.startswith("03_"):
        return "III"
    if "destruction" in name or name.startswith("05_"):
        return "DM"
    # Skip landscape maps, public summaries, defense records, overviews, etc.
    if any(x in name for x in ["landscape", "public_summary", "defense_record",
                                "overview", "asset_manifest", "readme",
                                "dt_unit_overview", "index"]):
        return None
    # 04_ = landscape map, 06_ = public summary, 07_ = defense record
    if name.startswith(("04_", "06_", "07_")):
        return None
    return None


def detect_dt_papers(dt_folder: Path) -> list[dict]:
    """Scan a DT folder and return papers with their types."""
    papers = []
    for f in sorted(dt_folder.iterdir()):
        if not f.is_file():
            continue
        if f.suffix.lower() not in (".md", ".txt"):
            continue
        paper_type = detect_paper_type(f.name)
        if paper_type is None:
            continue
        papers.append({
            "path": f,
            "filename": f.name,
            "type": paper_type,
            "type_name": Q_SIGNATURES[paper_type]["name"],
        })
    return papers


def build_pass1_prompt(base_prompt: str, paper_text: str, paper_type: str) -> str:
    """Build the Pass 1 prompt with paper-type context injected."""
    sig = Q_SIGNATURES[paper_type]
    type_context = f"""
PAPER TYPE CONTEXT:
This is a {sig['name']} ({paper_type}) within a Dr. Thesis (DT) unit.
{sig['description']}.

SCORING NORMALIZATION RULE:
This paper type has expected Q-dimension concentrations. A lopsided score
is CORRECT BEHAVIOR for this paper type, not a deficiency. Specifically:
"""
    for q_name, spec in sig["expected"].items():
        label = q_name.replace("_", " ").upper()
        if spec["weight"] >= 0.9:
            type_context += f"  - {label}: PRIMARY dimension. Expected high. Weight={spec['weight']}\n"
        elif spec["weight"] >= 0.6:
            type_context += f"  - {label}: Important. Expected moderate-to-high. Weight={spec['weight']}\n"
        elif spec["weight"] >= 0.3:
            type_context += f"  - {label}: Secondary. May be low. Weight={spec['weight']}\n"
        else:
            type_context += f"  - {label}: Not this paper's job. Low score is fine. Weight={spec['weight']}\n"

    type_context += """
When scoring, provide RAW scores (unweighted) for each Q-dimension.
The normalization will be applied downstream using the weights above.
Do NOT penalize this paper for low scores in dimensions that aren't its job.

In the Knowledge Graph YAML output, tag each node with:
  paper_type: """ + paper_type + """
  thesis_unit: (extract from frontmatter if present)

"""
    # Insert type context before the claim
    full_prompt = base_prompt.rstrip()
    full_prompt += "\n\n" + type_context + "\n---\n\n" + paper_text
    return full_prompt


def build_pass2_prompt(paper_yamls: dict, dt_name: str) -> str:
    """Build the Pass 2 unit coherence prompt."""
    prompt = PASS2_PROMPT_TEMPLATE.replace("{{DT_NAME}}", dt_name)

    yaml_block = ""
    for ptype, yaml_content in paper_yamls.items():
        type_name = Q_SIGNATURES.get(ptype, {}).get("name", ptype)
        yaml_block += f"\n## {type_name} (Paper {ptype})\n"
        yaml_block += f"```yaml\n{yaml_content}\n```\n"

    prompt = prompt.replace("{{PAPER_YAMLS}}", yaml_block)
    return prompt


def call_openai(prompt: str, config: dict) -> str:
    """Make OpenAI API call. Returns response text."""
    try:
        from openai import OpenAI
    except ImportError:
        print("ERROR: openai package not installed. Run: pip install openai")
        sys.exit(1)

    client = OpenAI(api_key=config["OPENAI_API_KEY"])

    model = config.get("MODEL", "gpt-4o")
    max_tokens = int(config.get("MAX_TOKENS", "4096"))
    temperature = float(config.get("TEMPERATURE", "0.4"))

    print(f"  Calling {model} (max_tokens={max_tokens}, temp={temperature})...")
    start = time.time()

    response = client.chat.completions.create(
        model=model,
        max_tokens=max_tokens,
        temperature=temperature,
        messages=[
            {"role": "system", "content": "You are a rigorous epistemic analyst. You score claims using the 7Q adversarial framework. You are precise, restrained, and direct. You never dismiss unconventional claims for being unconventional — you test them structurally."},
            {"role": "user", "content": prompt},
        ],
    )

    elapsed = time.time() - start
    text = response.choices[0].message.content
    tokens_used = response.usage.total_tokens if response.usage else "?"
    print(f"  Done in {elapsed:.1f}s ({tokens_used} tokens)")
    return text


def extract_yaml_from_response(response_text: str) -> str:
    """Extract the Knowledge Graph YAML block from a response."""
    # Find ```yaml ... ``` blocks
    matches = re.findall(r"```yaml\s*\n(.*?)```", response_text, re.DOTALL)
    if matches:
        # Return the last YAML block (usually the knowledge graph)
        return matches[-1].strip()
    return ""


def compute_type_adjusted_score(raw_scores: dict, paper_type: str) -> dict:
    """Apply paper-type-aware normalization to raw Q scores."""
    sig = Q_SIGNATURES[paper_type]["expected"]
    adjusted = {}
    weighted_sum = 0.0
    weight_total = 0.0

    for q_name, spec in sig.items():
        raw = raw_scores.get(q_name, 0.0)
        weight = spec["weight"]

        # Flag if below floor for this paper type
        below_floor = raw < spec["floor"]

        adjusted[q_name] = {
            "raw": raw,
            "weight": weight,
            "weighted": raw * weight,
            "floor": spec["floor"],
            "below_floor": below_floor,
        }
        weighted_sum += raw * weight
        weight_total += weight

    composite = weighted_sum / weight_total if weight_total > 0 else 0.0

    return {
        "paper_type": paper_type,
        "type_name": Q_SIGNATURES[paper_type]["name"],
        "q_scores": adjusted,
        "composite": round(composite, 4),
        "flags": [q for q, v in adjusted.items() if v["below_floor"]],
    }


def run_pass1(dt_folder: Path, engine_dir: Path, config: dict,
              output_dir: Path) -> dict:
    """Run Pass 1: score each paper individually."""
    papers = detect_dt_papers(dt_folder)
    if not papers:
        print(f"No scorable papers found in {dt_folder}")
        return {}

    base_prompt = load_prompt(engine_dir, "prompt.txt")

    print(f"\n{'='*60}")
    print(f"PASS 1 — Per-Paper 7Q Scoring")
    print(f"DT Folder: {dt_folder.name}")
    print(f"Papers found: {len(papers)}")
    for p in papers:
        print(f"  [{p['type']}] {p['filename']}")
    print(f"{'='*60}\n")

    results = {}
    for paper in papers:
        print(f"\n--- Scoring [{paper['type']}] {paper['filename']} ---")
        paper_text = paper["path"].read_text(encoding="utf-8")

        # Truncate if absurdly long (API limits)
        if len(paper_text) > 50000:
            print(f"  WARNING: Paper is {len(paper_text)} chars, truncating to 50000")
            paper_text = paper_text[:50000] + "\n\n[TRUNCATED]"

        prompt = build_pass1_prompt(base_prompt, paper_text, paper["type"])
        response = call_openai(prompt, config)

        # Save raw response
        out_file = output_dir / f"pass1_{paper['type']}_{paper['filename']}.md"
        out_file.write_text(response, encoding="utf-8")
        print(f"  Saved: {out_file.name}")

        # Extract YAML
        yaml_content = extract_yaml_from_response(response)
        if yaml_content:
            yaml_file = output_dir / f"pass1_{paper['type']}_{paper['filename']}.yaml"
            yaml_file.write_text(yaml_content, encoding="utf-8")

        results[paper["type"]] = {
            "filename": paper["filename"],
            "response_file": str(out_file),
            "yaml": yaml_content,
            "full_response": response,
        }

    return results


def run_pass2(pass1_results: dict, dt_folder: Path, engine_dir: Path,
              config: dict, output_dir: Path) -> str:
    """Run Pass 2: unit coherence assessment."""
    # Collect YAML from all Pass 1 results
    paper_yamls = {}
    for ptype, result in pass1_results.items():
        if result.get("yaml"):
            paper_yamls[ptype] = result["yaml"]

    if len(paper_yamls) < 2:
        print("WARNING: Need at least 2 papers with YAML output for Pass 2")
        print("         Skipping unit coherence assessment.")
        return ""

    dt_name = dt_folder.name
    prompt = build_pass2_prompt(paper_yamls, dt_name)

    print(f"\n{'='*60}")
    print(f"PASS 2 — Unit Coherence Assessment")
    print(f"Papers with YAML: {list(paper_yamls.keys())}")
    print(f"{'='*60}\n")

    response = call_openai(prompt, config)

    out_file = output_dir / f"pass2_unit_coherence_{dt_name}.md"
    out_file.write_text(response, encoding="utf-8")
    print(f"  Saved: {out_file.name}")

    return response


# ---------------------------------------------------------------------------
# Pass 2 Prompt Template
# ---------------------------------------------------------------------------
PASS2_PROMPT_TEMPLATE = """You are assessing the UNIT COHERENCE of a Dr. Thesis (DT) unit: {{DT_NAME}}.

A DT unit is NOT a collection of independent papers. It is ONE ARGUMENT presented in four voices:
- **Biaxiosum (BX)**: Declares the author's biases and axioms upfront
- **Paper I**: The foundational claim — evidence, dependencies, predictions
- **Paper II**: The adversarial response — steelmans the strongest objection, then lets the idea respond
- **Paper III**: The cross-domain application — deploys the claim into an unexpected domain
- **Destruction Manual (DM)**: Aggregated kill conditions and honest vulnerability assessment

Each paper's 7Q scores will be LOPSIDED BY DESIGN:
- Paper I concentrates on Q3 (assertion), Q4 (evidence), Q5 (foundation)
- Paper II concentrates on Q7 (falsifiability) — it IS the adversarial test
- Paper III concentrates on Q2 (cross-domain) and Q6 (consequences)
- DM concentrates on Q7 across the board

A paper scoring evenly across all Q's is SUSPICIOUS, not ideal.

Below are the Knowledge Graph YAML outputs from Pass 1 (per-paper 7Q analysis):

{{PAPER_YAMLS}}

---

# YOUR TASK: Unit Coherence Assessment

Analyze these papers AS A UNIT. Answer each question with specific evidence from the YAML:

## 1. Claim-Objection Survival
Does Paper I's core claim survive Paper II's strongest objection?
- What is Paper I's central claim node?
- What is Paper II's strongest attack node?
- Is there an edge showing the attack was addressed, or does it remain open?
- VERDICT: Survived / Partially survived / Unaddressed

## 2. Hidden Kill Conditions
Does Paper II's concession list create kill conditions that Paper I didn't declare?
- List any concessions in Paper II that function as kill conditions
- Check: are these present in Paper I's kill condition list?
- VERDICT: All accounted for / N gaps found

## 3. Isomorphism Integrity (Paper III)
Does Paper III's cross-domain application preserve structural relationships from Paper I, or is it analogy dressed as isomorphism?
- What structural elements from Paper I appear in Paper III?
- Do the edges preserve the SAME relations (not just similar labels)?
- Does Paper III generate genuinely NEW predictions in the application domain?
- VERDICT: Structural isomorphism / Partial isomorphism / Analogy only

## 4. Destruction Manual Coverage
Does the Destruction Manual contain attacks that neither Paper I nor Paper II addressed?
- List DM attack nodes not connected to defense nodes from Papers I/II
- Are any of these attacks CRITICAL severity?
- VERDICT: Fully covered / N unaddressed attacks (M critical)

## 5. Dependency Convergence
Do the dependency chains from all papers converge on the same axioms, or terminate at different unexamined assumptions?
- List the terminal dependency nodes from each paper
- Do they converge? (strength)
- Or do they terminate at different, unexamined assumptions? (fragility)
- VERDICT: Convergent on N axioms / Divergent (N distinct terminals)

## 6. Evidence Chain Completeness
Across the full unit, is the evidence chain:
- Grounded (terminates in empirical data or proven theorems)?
- Hanging (terminates in unverified assumptions)?
- Circular (loops back to the claim)?
- VERDICT: Grounded / Partially grounded / Hanging / Circular

---

# UNIT COHERENCE SCORE

Based on the six assessments above, provide:

```yaml
unit_coherence:
  thesis_unit: "{{DT_NAME}}"
  timestamp: "YYYY-MM-DDTHH:MM:SS"

  scores:
    claim_survival:         # 0.0-1.0
    hidden_kill_coverage:   # 0.0-1.0 (1.0 = all accounted for)
    isomorphism_integrity:  # 0.0-1.0 (1.0 = structural, 0.0 = analogy only)
    destruction_coverage:   # 0.0-1.0 (1.0 = fully covered)
    dependency_convergence: # 0.0-1.0 (1.0 = all converge on same axioms)
    evidence_grounding:     # 0.0-1.0 (1.0 = fully grounded)

  composite: # weighted mean — claim_survival and evidence_grounding weighted 2x

  verdict: # COHERENT | PARTIALLY COHERENT | INCOHERENT

  critical_gaps:
    - description: ""
      severity: "critical | serious | minor"
      affects: "which papers"

  strongest_link: "" # what holds the unit together most powerfully
  weakest_link: ""   # where the unit is most vulnerable

  cross_unit_dependencies:
    - target_unit: "" # e.g., FP-001, FP-004
      relation: ""    # depends_on | extends | contradicts
      via_axiom: ""   # which shared axiom
```

Rules:
- Be precise. Cite specific nodes and edges from the YAML.
- "Partially coherent" is not a failure — it means work remains.
- Separate "incomplete" from "incoherent." A gap is not a contradiction.
- If Paper III is missing, score isomorphism_integrity as null and note it.
- If the DM is missing, score destruction_coverage as null and note it.
"""


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------
def main():
    parser = argparse.ArgumentParser(
        description="7Q Thesis Scoring Engine — Pass 1 & Pass 2"
    )
    parser.add_argument("--dt-folder", type=str,
                        help="Path to a DT unit folder (e.g., FP-004_THE_PHARISEE_FUNCTION)")
    parser.add_argument("--paper", type=str,
                        help="Path to a single paper (for standalone Pass 1)")
    parser.add_argument("--paper-type", type=str, choices=["I", "II", "III", "DM", "BX"],
                        help="Paper type (required with --paper)")
    parser.add_argument("--pass", type=int, dest="run_pass", default=0,
                        help="Run only Pass 1 or Pass 2 (default: both)")
    parser.add_argument("--output", type=str, default=None,
                        help="Output directory (default: CLASSIFY/output in engine dir)")
    parser.add_argument("--dry-run", action="store_true",
                        help="Show what would be scored without calling the API")

    args = parser.parse_args()

    # Find engine directory (where this script lives)
    engine_dir = Path(__file__).parent.resolve()

    # Output directory
    if args.output:
        output_dir = Path(args.output)
    else:
        output_dir = engine_dir / "CLASSIFY" / "output"
    output_dir.mkdir(parents=True, exist_ok=True)

    # Timestamp for this run
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")

    if args.paper:
        # Single paper mode
        if not args.paper_type:
            print("ERROR: --paper-type is required when scoring a single paper")
            sys.exit(1)
        paper_path = Path(args.paper)
        if not paper_path.exists():
            print(f"ERROR: Paper not found: {paper_path}")
            sys.exit(1)

        print(f"Single paper mode: [{args.paper_type}] {paper_path.name}")
        if args.dry_run:
            print("DRY RUN — would call OpenAI here")
            return

        config = load_config(engine_dir)
        base_prompt = load_prompt(engine_dir, "prompt.txt")
        paper_text = paper_path.read_text(encoding="utf-8")
        prompt = build_pass1_prompt(base_prompt, paper_text, args.paper_type)
        response = call_openai(prompt, config)

        out_file = output_dir / f"pass1_{args.paper_type}_{ts}_{paper_path.stem}.md"
        out_file.write_text(response, encoding="utf-8")
        print(f"\nSaved: {out_file}")
        return

    if args.dt_folder:
        dt_folder = Path(args.dt_folder)
        if not dt_folder.exists():
            print(f"ERROR: DT folder not found: {dt_folder}")
            sys.exit(1)

        # Create timestamped output subfolder for this run
        run_dir = output_dir / f"{dt_folder.name}_{ts}"
        run_dir.mkdir(parents=True, exist_ok=True)

        if args.dry_run:
            papers = detect_dt_papers(dt_folder)
            print(f"\nDRY RUN — DT Folder: {dt_folder.name}")
            print(f"Papers to score:")
            for p in papers:
                sig = Q_SIGNATURES[p['type']]
                primary = [q for q, s in sig['expected'].items() if s['weight'] >= 0.9]
                print(f"  [{p['type']}] {p['filename']}")
                print(f"        Primary Q's: {', '.join(primary)}")
            print(f"\nOutput would go to: {run_dir}")
            return

        config = load_config(engine_dir)

        # Pass 1
        if args.run_pass in (0, 1):
            pass1_results = run_pass1(dt_folder, engine_dir, config, run_dir)

            # Save summary
            summary = {
                "dt_folder": str(dt_folder),
                "timestamp": ts,
                "papers_scored": {
                    k: {"filename": v["filename"], "response_file": v["response_file"]}
                    for k, v in pass1_results.items()
                },
            }
            summary_file = run_dir / "pass1_summary.json"
            summary_file.write_text(json.dumps(summary, indent=2), encoding="utf-8")

        # Pass 2
        if args.run_pass in (0, 2):
            if args.run_pass == 2:
                # Load Pass 1 results from previous run
                # Look for the most recent run dir for this DT folder
                existing_runs = sorted(output_dir.glob(f"{dt_folder.name}_*"))
                if not existing_runs:
                    print("ERROR: No Pass 1 results found. Run Pass 1 first.")
                    sys.exit(1)
                prev_run = existing_runs[-1]
                print(f"Loading Pass 1 results from: {prev_run}")
                pass1_results = {}
                for yaml_file in prev_run.glob("pass1_*.yaml"):
                    # Extract paper type from filename: pass1_TYPE_filename.yaml
                    parts = yaml_file.stem.split("_", 2)
                    if len(parts) >= 2:
                        ptype = parts[1]
                        pass1_results[ptype] = {
                            "filename": yaml_file.name,
                            "yaml": yaml_file.read_text(encoding="utf-8"),
                        }
                run_dir = prev_run  # Write Pass 2 into same run dir

            run_pass2(pass1_results, dt_folder, engine_dir, config, run_dir)

        print(f"\n{'='*60}")
        print(f"COMPLETE — Results in: {run_dir}")
        print(f"{'='*60}")
        return

    parser.print_help()


if __name__ == "__main__":
    main()
