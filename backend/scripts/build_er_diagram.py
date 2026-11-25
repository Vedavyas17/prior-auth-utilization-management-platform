# ruff: noqa: E501
"""Generate docs/ER_DIAGRAM.md from the LIVE database schema (so it can never drift from the real tables).

make er-diagram            (from the repository root)

Reads tables, columns, primary keys, foreign keys and unique constraints through SQLAlchemy's inspector and writes Mermaid
`erDiagram` blocks: one overview (every table and relationship) and one detailed diagram per subject area (every column).
"""

import re
from pathlib import Path

from sqlalchemy import create_engine, inspect

from app.config import get_settings

OUT = Path(__file__).resolve().parents[2] / "docs" / "ER_DIAGRAM.md"  # repository root / docs

# Star-schema role of each table. FACT = what happened (events / measurements), DIM = descriptive reference data,
# BRIDGE = many-to-many link, WORKFLOW = approval requests, AUDIT = append-only history, META = tooling.
ROLE = {
    "cases": "FACT",
    "case_metadata": "FACT (central)",
    "case_procedures": "FACT",
    "eligibility_checks": "FACT",
    "letters": "FACT",
    "letter_releases": "FACT",
    "letter_deliveries": "FACT",
    "documents": "FACT",
    "audit_events": "AUDIT",
    "registry_events": "AUDIT",
    "submission_attempts": "AUDIT",
    "facilities": "DIM",
    "physicians": "DIM",
    "members": "DIM",
    "requesters": "DIM",
    "users": "DIM",
    "procedure_codes": "DIM",
    "diagnosis_codes": "DIM",
    "provider_enrollments": "DIM",
    "coverages": "DIM",
    "facility_physicians": "BRIDGE",
    "facility_patients": "BRIDGE",
    "office_staff": "BRIDGE",
    "reviewer_patient_relationships": "BRIDGE",
    "procedure_diagnosis_pairs": "BRIDGE",
    "facility_requests": "WORKFLOW",
    "alembic_version": "META",
}

AREAS = {
    "1. The case: the fact table and the dimensions around it": [
        "case_metadata",
        "cases",
        "case_procedures",
        "documents",
        "eligibility_checks",
        "facilities",
        "physicians",
        "members",
        "requesters",
        "provider_enrollments",
        "procedure_codes",
        "diagnosis_codes",
    ],
    "2. Letters, release and fax delivery": ["cases", "letters", "letter_releases", "letter_deliveries"],
    "3. Providers: facilities, physicians, staff, enrollment and approvals": [
        "facilities",
        "physicians",
        "facility_physicians",
        "provider_enrollments",
        "requesters",
        "office_staff",
        "facility_requests",
        "users",
    ],
    "4. Members: coverage, who approved them, reviewer conflicts": [
        "members",
        "coverages",
        "facility_patients",
        "facility_physicians",
        "facilities",
        "physicians",
        "users",
        "reviewer_patient_relationships",
    ],
    "5. Codes: CPT / HCPCS, ICD-10 and which diagnoses fit which procedure": [
        "procedure_codes",
        "diagnosis_codes",
        "procedure_diagnosis_pairs",
        "case_procedures",
        "case_metadata",
    ],
    "6. Audit, evidence and support": [
        "cases",
        "audit_events",
        "submission_attempts",
        "eligibility_checks",
        "registry_events",
        "facilities",
    ],
}

SHORT = {
    "character varying": "varchar",
    "timestamp with time zone": "timestamptz",
    "timestamp without time zone": "timestamp",
}


def mtype(col) -> str:
    t = str(col["type"]).lower()
    for long, short in SHORT.items():
        t = t.replace(long, short)
    return re.sub(r"[^a-z0-9_]", "", t.split("(")[0]) + (re.sub(r"[^0-9]", "", t.split("(")[1]) if "(" in t else "")


def load():
    insp = inspect(create_engine(get_settings().database_url))
    tables = {}
    for t in sorted(insp.get_table_names()):
        pk = insp.get_pk_constraint(t)["constrained_columns"]
        uniq = {c for u in insp.get_unique_constraints(t) for c in u["column_names"] if len(u["column_names"]) == 1}
        uniq |= {
            c
            for ix in insp.get_indexes(t)
            if ix.get("unique")
            for c in ix["column_names"]
            if len(ix["column_names"]) == 1 and not ix.get("dialect_options", {}).get("postgresql_where")
        }
        fks = insp.get_foreign_keys(t)
        fkcols = {c for fk in fks for c in fk["constrained_columns"]}
        tables[t] = {"cols": insp.get_columns(t), "pk": pk, "uniq": uniq, "fks": fks, "fkcols": fkcols}
    return tables


def relationship(child, fk, tables):
    """Parent ||--o{ child. Parent side is optional (|o) when the FK column can be NULL; the child side is one (|o) when the FK column is itself unique / the whole PK."""
    info = tables[child]
    cols = fk["constrained_columns"]
    nullable = any(c["nullable"] for c in info["cols"] if c["name"] in cols)
    one_to_one = (set(cols) == set(info["pk"])) or (len(cols) == 1 and cols[0] in info["uniq"])
    left = "|o" if nullable else "||"
    right = "o|" if one_to_one else "o{"
    return f'    {fk["referred_table"]} {left}--{right} {child} : "{", ".join(cols)}"'


def entity(name, info, *, keys_only=False):
    lines = [f'    {name}["{name} · {ROLE.get(name, "")}"] {{']
    for c in info["cols"]:
        n = c["name"]
        marks = [
            m
            for m, on in (
                ("PK", n in info["pk"]),
                ("FK", n in info["fkcols"]),
                ("UK", n in info["uniq"] and n not in info["pk"]),
            )
            if on
        ]
        if keys_only and not marks:
            continue
        comment = ' "null"' if c["nullable"] and n not in info["pk"] else ""
        lines.append(f"        {mtype(c)} {n}{(' ' + ','.join(marks)) if marks else ''}{comment}")
    lines.append("    }")
    return "\n".join(lines)


def diagram(tables, names, *, keys_only=False, entities=True):
    out = ["```mermaid", "erDiagram"]
    if entities:
        out += [entity(n, tables[n], keys_only=keys_only) for n in names]
    rels = []
    for child in names:
        for fk in tables[child]["fks"]:
            if fk["referred_table"] in names and fk["referred_table"] != child:
                rels.append(relationship(child, fk, tables))
            elif fk["referred_table"] == child:
                rels.append(relationship(child, fk, tables))
    out += sorted(set(rels))
    out.append("```")
    return "\n".join(out)


CLASS = {"FACT": "fact", "DIM": "dim", "BRIDGE": "bridge", "AUDIT": "audit", "WORKFLOW": "flow", "META": "meta"}


CORE = [
    "case_metadata",
    "cases",
    "case_procedures",
    "documents",
    "eligibility_checks",
    "facilities",
    "physicians",
    "members",
    "requesters",
    "provider_enrollments",
    "procedure_codes",
]
SUPPORT = [
    "facilities",
    "physicians",
    "members",
    "procedure_codes",
    "diagnosis_codes",
    "cases",
    "coverages",
    "provider_enrollments",
    "facility_physicians",
    "facility_patients",
    "office_staff",
    "reviewer_patient_relationships",
    "procedure_diagnosis_pairs",
    "letters",
    "letter_releases",
    "letter_deliveries",
    "audit_events",
    "submission_attempts",
    "registry_events",
    "facility_requests",
]


def flow_overview(tables, members, direction="TB") -> str:
    """A colour-coded view of some tables. Edges run child -> parent and are labelled with the foreign-key column.
    Links to `users` (who did it) are left out because nearly every table has one; see the foreign-key table below."""
    out = ["```mermaid", f"flowchart {direction}"]
    for t in members:
        info = tables[t]
        role = ROLE[t].split(" ")[0]
        pk = ", ".join(info["pk"]) or "-"
        out.append(
            f'  {t}["<b>{t}</b><br/>{role}{" (central)" if t == "case_metadata" else ""}<br/>PK {pk}"]:::{CLASS[role]}'
        )
    seen = set()
    for child in members:
        for fk in tables[child]["fks"]:
            parent = fk["referred_table"]
            if parent == "users" or parent == child or parent not in members:
                continue
            key = (child, parent, tuple(fk["constrained_columns"]))
            if key not in seen:
                seen.add(key)
                out.append(f'  {child} -->|"{", ".join(fk["constrained_columns"])}"| {parent}')
    out += [
        "  classDef fact fill:#fde68a,stroke:#b45309,color:#1f2937",
        "  classDef dim fill:#bfdbfe,stroke:#1d4ed8,color:#1f2937",
        "  classDef bridge fill:#e9d5ff,stroke:#7e22ce,color:#1f2937",
        "  classDef audit fill:#e5e7eb,stroke:#4b5563,color:#1f2937",
        "  classDef flow fill:#bbf7d0,stroke:#15803d,color:#1f2937",
        "```",
    ]
    return "\n".join(out)


def main() -> None:
    tables = load()
    names = list(tables)
    n_fk = sum(len(t["fks"]) for t in tables.values())
    n_cols = sum(len(t["cols"]) for t in tables.values())
    md = [
        "# Entity-relationship diagrams\n",
        f"Generated from the live database by `make er-diagram`: **{len(tables)} tables, {n_cols} columns, {n_fk} foreign keys**. Do not edit by hand; re-run the script after a migration.\n",
        "## How to read it\n",
        "* **FACT** tables record *what happened* (a case, its procedure lines, an eligibility check, a letter). **`case_metadata` is the central fact table**: one row per case with one foreign key to every dimension around it.",
        "* **DIM** (dimension) tables describe *who and what* (facilities, physicians, members, codes, users, enrollments, coverages).",
        "* **BRIDGE** tables link dimensions many-to-many (a physician works at several facilities, a patient belongs to several facilities).",
        "* **AUDIT** tables are append-only history (database triggers refuse any update or delete). **WORKFLOW** holds approval requests.",
        "* `PK` primary key · `FK` foreign key · `UK` unique · `null` = the column may be empty.",
        "* Lines: `||` exactly one, `|o` zero or one, `o{` zero or many, `o|` zero or one (the foreign key is itself unique or the whole primary key, a one-to-one). A parent drawn with `|o` is *optional* (its foreign key is nullable).\n",
        "| Role | Tables |",
        "|---|---|",
    ]
    by_role: dict[str, list[str]] = {}
    for n in names:
        by_role.setdefault(ROLE.get(n, "?").split(" ")[0], []).append(n)
    for role in ("FACT", "DIM", "BRIDGE", "AUDIT", "WORKFLOW", "META"):
        md.append(f"| **{role}** | {', '.join(f'`{n}`' for n in by_role.get(role, []))} |")
    md += [
        "",
        "## Overview A: the star schema (the case fact and its dimensions)\n",
        "Arrows run **child → parent** (the child holds the foreign key) and are labelled with the foreign-key column. **Yellow = facts, blue = dimensions, purple = bridges, grey = audit, green = workflow.**",
        "`case_metadata` is the fact table: one row per case, one foreign key to each dimension. Links to `users` (who submitted / assigned / decided / released / approved) are not drawn because almost every table has one; they are all listed in the foreign-key table at the end.\n",
        flow_overview(tables, CORE),
        "",
        "## Overview B: everything around the case (bridges, letters, audit, approvals)\n",
        "The supporting tables and how they hang off the dimensions and `cases`.\n",
        flow_overview(tables, SUPPORT, "LR"),
        "",
    ]
    md += [
        "The detailed diagrams below show **every column**. Where a diagram has no `users` box, its `*_by` / `actor` columns point to `users.id` (see the foreign-key table).\n"
    ]
    for title, members in AREAS.items():
        md += [f"## {title}\n", diagram(tables, members), ""]
    md += [
        "## Data dictionary: foreign keys\n",
        "| Child table | Column(s) | References | Nullable | Cardinality |",
        "|---|---|---|---|---|",
    ]
    for child in names:
        for fk in tables[child]["fks"]:
            cols = fk["constrained_columns"]
            nullable = any(c["nullable"] for c in tables[child]["cols"] if c["name"] in cols)
            one = set(cols) == set(tables[child]["pk"]) or (len(cols) == 1 and cols[0] in tables[child]["uniq"])
            md.append(
                f"| `{child}` | `{', '.join(cols)}` | `{fk['referred_table']}({', '.join(fk['referred_columns'])})` | {'yes' if nullable else 'no'} | {'one-to-one' if one else 'many-to-one'} |"
            )
    OUT.write_text("\n".join(md) + "\n")
    print(f"wrote {OUT} ({len(tables)} tables, {n_cols} columns, {n_fk} foreign keys)")


if __name__ == "__main__":
    main()
