"""`make new-claim`: scaffold one dev claim file for a GUIDE.md slot (P12).

Asks which slot of eval/claims/GUIDE.md you're filling, then writes eval/claims/dev/<id>.yaml
from the right template with:
- the next free id and the slot's expected_verdict;
- the tags and misleading rule GUIDE.md fixes for that slot (nothing else);
- a header naming the slot and listing every field's allowed values, generated from the code
  enums so they can't drift.
It never fills in claim text, numbers, places, periods or dimensions: those stay TODO. It
refuses to overwrite a file, only writes to eval/claims/dev/, and runs the validator on the
new file (expect TODO errors until you fill it in).
"""

import re
import sys
from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

from poneglyph.dimensions import ActivityMeasure, AgeGroup, Sector, Sex
from poneglyph.evaluation.claim_file import (
    DISABLED_RULES_V1,
    Constructed,
    ExpectedVerdict,
    MisleadingRule,
    Phrasing,
    Tag,
)
from poneglyph.evaluation.validate import DEFAULT_MANIFEST, load_manifest_paths, validate_file
from poneglyph.extract.claim import Comparison, Unit

CLAIMS_DIR = Path("eval/claims")
NUMERIC = "template-numeric.yaml"
MISLEADING = "template-misleading.yaml"
NOT_VERIFIABLE = "template-not-verifiable.yaml"


@dataclass(frozen=True)
class Slot:
    label: str  # e.g. "SUPPORTED 3", as GUIDE.md numbers it
    verdict: ExpectedVerdict
    template: str
    description: str  # a fragment quoted from GUIDE.md (a test checks it's there)
    tags: tuple[Tag, ...] = ()
    rule: MisleadingRule | None = None


V = ExpectedVerdict
GUIDE_SLOTS: tuple[Slot, ...] = (
    Slot("SUPPORTED 1", V.SUPPORTED, NUMERIC, "A State/UT headline figure"),
    Slot("SUPPORTED 2", V.SUPPORTED, NUMERIC, "The all-India headline figure"),
    Slot("SUPPORTED 3", V.SUPPORTED, NUMERIC, "A figure rounded within tolerance", (Tag.ROUNDING,)),
    Slot("SUPPORTED 4", V.SUPPORTED, NUMERIC, "with the age group **unstated**"),
    Slot("SUPPORTED 5", V.SUPPORTED, NUMERIC, "A CWS figure where the claim says"),
    Slot("SUPPORTED 6", V.SUPPORTED, NUMERIC, "A female (or male) figure"),
    Slot("SUPPORTED 7", V.SUPPORTED, NUMERIC, "An urban (or rural) figure"),
    Slot("SUPPORTED 8", V.SUPPORTED, NUMERIC, "education, social-group or religion tables"),
    Slot("CONTRADICTED 1", V.CONTRADICTED, NUMERIC, "A plainly wrong number"),
    Slot(
        "CONTRADICTED 2",
        V.CONTRADICTED,
        NUMERIC,
        "A figure from an earlier PLFS round presented as 2025",
        (Tag.OUTDATED,),
    ),
    Slot(
        "CONTRADICTED 3",
        V.CONTRADICTED,
        NUMERIC,
        "A number stated in the wrong unit",
        (Tag.UNIT_MIX,),
    ),
    Slot(
        "CONTRADICTED 4",
        V.CONTRADICTED,
        NUMERIC,
        "Two stated dimensions off at once",
        (Tag.SEX_MISMATCH, Tag.SECTOR_MISMATCH),
    ),
    Slot(
        "CONTRADICTED 5",
        V.CONTRADICTED,
        NUMERIC,
        "A State/UT's number presented as India's",
        (Tag.STATE_VS_NATIONAL,),
    ),
    Slot(
        "MISLEADING 1",
        V.MISLEADING_WITHOUT_CONTEXT,
        MISLEADING,
        "the youth (15-29) figure quoted",
        (Tag.AGE_GROUP_MISMATCH,),
        MisleadingRule.M3_AGE_GROUP,
    ),
    Slot(
        "MISLEADING 2",
        V.MISLEADING_WITHOUT_CONTEXT,
        MISLEADING,
        "the claim states the measure in words",
        (Tag.ACTIVITY_MEASURE_MISMATCH,),
        MisleadingRule.M2_ACTIVITY_MEASURE,
    ),
    Slot(
        "MISLEADING 3",
        V.MISLEADING_WITHOUT_CONTEXT,
        MISLEADING,
        "the urban figure quoted as a place's rate",
        (Tag.SECTOR_MISMATCH,),
        MisleadingRule.M4_SECTOR,
    ),
    Slot(
        "NOT_VERIFIABLE 1",
        V.NOT_VERIFIABLE,
        NOT_VERIFIABLE,
        "A change between a pre-2025 PLFS round and 2025",
        (Tag.DESIGN_CHANGE,),
    ),
    Slot(
        "NOT_VERIFIABLE 2",
        V.NOT_VERIFIABLE,
        NOT_VERIFIABLE,
        "whose rural cells are blank in the report",
    ),
    Slot(
        "NOT_VERIFIABLE 3",
        V.NOT_VERIFIABLE,
        NOT_VERIFIABLE,
        "A usual principal status (ps only) figure",
        (Tag.DEFINITION_MISMATCH,),
    ),
    Slot(
        "NOT_VERIFIABLE 4",
        V.NOT_VERIFIABLE,
        NOT_VERIFIABLE,
        "A claim about an indicator no stored dataset covers",
    ),
    Slot(
        "OUT_OF_SCOPE",
        V.OUT_OF_SCOPE,
        NOT_VERIFIABLE,
        "a claim about a person's character or conduct",
        (Tag.OUT_OF_SCOPE,),
    ),
    Slot(
        "NEEDS_CLARIFICATION",
        V.NEEDS_CLARIFICATION,
        NOT_VERIFIABLE,
        "a claim missing its metric, place or period",
        (Tag.AMBIGUOUS,),
    ),
)

ALLOWED_VALUES: tuple[tuple[str, type[StrEnum]], ...] = (
    ("expected_verdict", ExpectedVerdict),
    ("comparison", Comparison),
    ("unit", Unit),
    ("sex", Sex),
    ("sector", Sector),
    ("activity_measure", ActivityMeasure),
    ("age_group", AgeGroup),
    ("tags", Tag),
    ("expected_misleading_rule", MisleadingRule),
    ("phrasing", Phrasing),
    ("constructed", Constructed),
)


def allowed_values_comment() -> list[str]:
    lines = ["# Allowed values (generated from the code enums):"]
    for field, enum in ALLOWED_VALUES:
        values = [member.value for member in enum]
        if enum is MisleadingRule:
            values = [v for v in values if MisleadingRule(v) not in DISABLED_RULES_V1]
        lines.append(f"#   {field}: {' | '.join(values)}")
    lines.append("#   approximate, out_of_scope: true | false")
    return lines


def next_free_id(dev_dir: Path) -> str:
    numbers = [
        int(match.group(1))
        for path in dev_dir.glob("dev-*.y*ml")
        if (match := re.fullmatch(r"dev-(\d{4})", path.stem))
    ]
    return f"dev-{max(numbers, default=0) + 1:04d}"


def _replace_value(line: str, key: str, value: str) -> str:
    """Replace `key: <old>` with `key: <value>`, keeping the line's comment."""
    match = re.match(rf"^({re.escape(key)}:\s*)(\S+(?: \S+)*?)(\s+#.*)?$", line)
    if match is None:
        return line
    comment = match.group(3) or ""
    return f"{match.group(1)}{value}{comment}"


def render_claim_file(slot: Slot, claim_id: str, templates_dir: Path) -> str:
    template = (templates_dir / slot.template).read_text(encoding="utf-8")
    body: list[str] = []
    for line in template.splitlines():
        if line.startswith(("# TEMPLATE", "# Copy to", "# needs clarification", "# Quote every")):
            continue
        if line.startswith("id:"):
            line = _replace_value(line, "id", claim_id)
        elif line.startswith("expected_verdict:"):
            line = _replace_value(line, "expected_verdict", slot.verdict.value)
        elif line.startswith("tags:") and slot.tags:
            line = f"tags: [{', '.join(tag.value for tag in slot.tags)}]   # fixed by GUIDE.md"
        elif line.startswith("expected_misleading_rule:") and slot.rule is not None:
            line = f"expected_misleading_rule: {slot.rule.value}   # fixed by GUIDE.md"
        body.append(line)
    header = [
        f"# {claim_id}: GUIDE.md slot {slot.label} ({slot.verdict.value})",
        f'# Slot: "...{slot.description}..." (eval/claims/GUIDE.md)',
        "# Replace every TODO with what the claim and the report say. Look up every number",
        "# yourself; this file was scaffolded with no claim text, numbers, places or periods.",
        *allowed_values_comment(),
        "",
    ]
    return "\n".join(header + body) + "\n"


def create_claim_file(slot: Slot, claims_dir: Path, claim_id: str) -> Path:
    dev_dir = claims_dir / "dev"
    path = dev_dir / f"{claim_id}.yaml"
    if path.exists():
        raise FileExistsError(f"{path} already exists; not overwritten")
    dev_dir.mkdir(parents=True, exist_ok=True)
    path.write_text(render_claim_file(slot, claim_id, claims_dir / "templates"), encoding="utf-8")
    return path


def main(
    ask: Callable[[str], str] = input,
    claims_dir: Path = CLAIMS_DIR,
    manifest: Path = DEFAULT_MANIFEST,
) -> int:
    print("Which GUIDE.md slot are you filling? (eval/claims/GUIDE.md, 'Suggested slots')")
    for number, slot in enumerate(GUIDE_SLOTS, start=1):
        print(f"  {number:2d}. {slot.label}: ...{slot.description}...")
    answer = ask("Slot number: ").strip()
    if not answer.isdigit() or not 1 <= int(answer) <= len(GUIDE_SLOTS):
        print(f"not a slot number: {answer!r}")
        return 1
    slot = GUIDE_SLOTS[int(answer) - 1]
    claim_id = next_free_id(claims_dir / "dev")
    if ask(f"Create eval/claims/dev/{claim_id}.yaml for {slot.label}? [y/N] ").strip() != "y":
        print("nothing written")
        return 1
    try:
        path = create_claim_file(slot, claims_dir, claim_id)
    except FileExistsError as exc:
        print(exc)
        return 1
    print(f"written {path}")
    _, errors = validate_file(path, load_manifest_paths(manifest))
    print(f"validator: {len(errors)} error(s) (expected: the TODOs you still have to fill)")
    for error in errors:
        print(f"  {error}")
    print("Fill in the TODOs, then run `make validate-claims`.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
