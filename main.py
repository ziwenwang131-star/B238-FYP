"""
Polymaker materials filter — guided questionnaire.

Each prompt asks one field in plain English.
Press Enter on any prompt to skip that field.
Chemical-tolerance prompts accept Good / Fair / Poor
(meaning "at least this level").
"""

import csv
from typing import Dict, List, Any, Optional


CSV_PATH = "polymaker_materials_full.csv"
OUTPUT_PATH = "filtered_materials.csv"

NUMERIC_FIELDS = {
    "tensile_strength_xy_mpa", "tensile_strength_z_mpa",
    "z_xy_tensile_ratio",
    "hdt_045_mpa_c", "hdt_18_mpa_c", "hdt_margin_at_80c",
    "hdt_045_mpa_c_annealed", "hdt_18_mpa_c_annealed",
    "tg_c", "vicat_c",
    "youngs_modulus_xy_mpa", "youngs_modulus_z_mpa",
    "flexural_modulus_xy_mpa", "flexural_strength_xy_mpa",
    "charpy_notched_xy_kj_m2",
    "density_g_cm3",
}

DISPLAY_FIELDS = [
    "material",
    "tensile_strength_xy_mpa", "tensile_strength_z_mpa", "z_xy_tensile_ratio",
    "hdt_045_mpa_c", "tg_c", "vicat_c",
    "charpy_notched_xy_kj_m2",
    "chem_weak_acid", "chem_strong_acid",
    "density_g_cm3",
    "data_quality_flag",
]

GRADE_ALLOWED = {
    "Good": ["Good"],
    "Fair": ["Good", "Fair"],
    "Poor": ["Good", "Fair", "Poor", "Not resistant"],
}


# ------------------------------------------------------------------
# CSV loading
# ------------------------------------------------------------------
def load_csv(path: str = CSV_PATH) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
    with open(path, "r", encoding="utf-8-sig", newline="") as f:
        for raw in csv.DictReader(f):
            row: Dict[str, Any] = {}
            for k, v in raw.items():
                if v is None or str(v).strip() == "":
                    row[k] = None
                elif k in NUMERIC_FIELDS:
                    try:
                        row[k] = float(v)
                    except ValueError:
                        row[k] = None
                else:
                    row[k] = str(v).strip()
            rows.append(row)
    return rows


# ------------------------------------------------------------------
# Matching engine
# ------------------------------------------------------------------
def _to_float(v) -> Optional[float]:
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _apply_op(val, op: str, target) -> bool:
    if op == "min":
        f = _to_float(val)
        return f is not None and f >= float(target)
    if op == "max":
        f = _to_float(val)
        return f is not None and f <= float(target)
    if op == "in":
        return str(val) in [str(t) for t in target]
    if op == "contains":
        return str(target).lower() in str(val).lower()
    raise ValueError(f"Unsupported operator: {op!r}")


def _match(row: Dict[str, Any], field: str, cond: Dict[str, Any]) -> bool:
    val = row.get(field)
    if val is None:
        return False
    return all(_apply_op(val, op, target) for op, target in cond.items())


def filter_materials(
    rows: List[Dict[str, Any]],
    filters: Dict[str, Dict[str, Any]],
) -> List[Dict[str, Any]]:
    return [
        r for r in rows
        if all(_match(r, f, c) for f, c in filters.items())
    ]


# ------------------------------------------------------------------
# Input helpers
# ------------------------------------------------------------------
def ask_number(prompt: str) -> Optional[float]:
    while True:
        try:
            raw = input(prompt).strip()
        except (EOFError, KeyboardInterrupt):
            raise SystemExit(0)
        if not raw:
            return None
        try:
            return float(raw)
        except ValueError:
            print("  Please enter a number, or press Enter to skip.\n")


def ask_text(prompt: str) -> Optional[str]:
    try:
        raw = input(prompt).strip()
    except (EOFError, KeyboardInterrupt):
        raise SystemExit(0)
    return raw if raw else None


def ask_grade(prompt: str) -> Optional[str]:
    while True:
        try:
            raw = input(prompt).strip().lower()
        except (EOFError, KeyboardInterrupt):
            raise SystemExit(0)
        if not raw:
            return None
        if raw in ("good", "g"):
            return "Good"
        if raw in ("fair", "f"):
            return "Fair"
        if raw in ("poor", "p"):
            return "Poor"
        print("  Please enter Good / Fair / Poor, or press Enter to skip.\n")


# ------------------------------------------------------------------
# Questionnaire
# ------------------------------------------------------------------
def build_filters_interactive() -> Dict[str, Dict[str, Any]]:
    filters: Dict[str, Dict[str, Any]] = {}

    print("=" * 60)
    print("Material Filter Wizard  —  press Enter on any prompt to skip")
    print("=" * 60)
    print()

    # ---------- Material / series ----------
    print("[ Material / Series ]")
    v = ask_text(
        "1) Keyword in material name (e.g. PLA, Fiberon; Enter to skip): "
    )
    if v:
        filters["material"] = {"contains": v}

    v = ask_text(
        "2) Keyword in series name (e.g. Functional PLA, PET/PETG; Enter to skip): "
    )
    if v:
        filters["series"] = {"contains": v}

    # ---------- Thermal ----------
    print("\n[ Thermal properties ]")
    v = ask_number(
        "3) Minimum glass transition temperature Tg (°C)? "
        "(above this, the material starts to soften; Enter to skip): "
    )
    if v is not None:
        filters["tg_c"] = {"min": v}

    v = ask_number(
        "4) Minimum HDT at 0.45 MPa (°C)? "
        "(low-load heat deflection temperature; Enter to skip): "
    )
    if v is not None:
        filters["hdt_045_mpa_c"] = {"min": v}

    v = ask_number(
        "5) Minimum HDT at 1.8 MPa (°C)? "
        "(high-load heat deflection temperature; Enter to skip): "
    )
    if v is not None:
        filters["hdt_18_mpa_c"] = {"min": v}

    v = ask_number(
        "6) Minimum Vicat softening temperature (°C)? "
        "(surface load softening point; Enter to skip): "
    )
    if v is not None:
        filters["vicat_c"] = {"min": v}

    v = ask_number(
        "7) Minimum HDT margin at 80°C (°C)? "
        "(0 means you want no deformation at 80°C; Enter to skip): "
    )
    if v is not None:
        filters["hdt_margin_at_80c"] = {"min": v}

    # ---------- Mechanical ----------
    print("\n[ Mechanical strength ]")
    v = ask_number(
        "8) Minimum XY (in-layer) tensile strength (MPa)? Enter to skip: "
    )
    if v is not None:
        filters["tensile_strength_xy_mpa"] = {"min": v}

    v = ask_number(
        "9) Minimum Z (layer-to-layer) tensile strength (MPa)? Enter to skip: "
    )
    if v is not None:
        filters["tensile_strength_z_mpa"] = {"min": v}

    v = ask_number(
        "10) Minimum Z/XY tensile strength ratio? "
        "(closer to 1 means stronger layer bonding; ~0.6+ is balanced; Enter to skip): "
    )
    if v is not None:
        filters["z_xy_tensile_ratio"] = {"min": v}

    v = ask_number(
        "11) Minimum flexural strength (MPa)? Enter to skip: "
    )
    if v is not None:
        filters["flexural_strength_xy_mpa"] = {"min": v}

    v = ask_number(
        "12) Minimum XY notched impact strength (kJ/m²)? Enter to skip: "
    )
    if v is not None:
        filters["charpy_notched_xy_kj_m2"] = {"min": v}

    # ---------- Chemical ----------
    print("\n[ Chemical resistance — enter Good / Fair / Poor (at least this grade) ]")
    for label, field in [
        ("Weak acid", "chem_weak_acid"),
        ("Strong acid", "chem_strong_acid"),
        ("Weak base", "chem_weak_base"),
        ("Strong base", "chem_strong_base"),
        ("Oils and grease", "chem_oils_grease"),
    ]:
        g = ask_grade(
            f"Minimum {label} resistance? (Good / Fair / Poor, Enter to skip): "
        )
        if g:
            filters[field] = {"in": GRADE_ALLOWED[g]}

    # ---------- Physical ----------
    print("\n[ Physical ]")
    v = ask_number(
        "Maximum density (g/cm³)? (lighter = cheaper per part; Enter to skip): "
    )
    if v is not None:
        filters["density_g_cm3"] = {"max": v}

    return filters


# ------------------------------------------------------------------
# Output
# ------------------------------------------------------------------
def _fmt(v) -> str:
    if v is None:
        return "-"
    if isinstance(v, float):
        return f"{v:g}"
    return str(v)


def print_table(rows: List[Dict[str, Any]], fields: List[str] = DISPLAY_FIELDS) -> None:
    if not rows:
        print("  (no matching materials)")
        return
    fields = [f for f in fields if any(r.get(f) is not None for r in rows)]
    widths = {
        f: max(len(f), min(30, max(len(_fmt(r.get(f))) for r in rows)))
        for f in fields
    }
    header = " | ".join(f[: widths[f]].ljust(widths[f]) for f in fields)
    print(header)
    print("-" * len(header))
    for r in rows:
        print(" | ".join(
            _fmt(r.get(f))[: widths[f]].ljust(widths[f]) for f in fields
        ))


def save_csv(rows: List[Dict[str, Any]], path: str) -> None:
    fields = list(rows[0].keys())
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)
    print(f"Saved {len(rows)} rows to {path}")


# ------------------------------------------------------------------
# Main
# ------------------------------------------------------------------
def main() -> None:
    rows = load_csv()
    print(f"Loaded {len(rows)} materials.\n")

    filters = build_filters_interactive()

    if not filters:
        print("\nNo filters were set. Nothing to do.")
        return

    print("\n" + "=" * 60)
    print("Filtering...\n")
    matched = filter_materials(rows, filters)
    print(f"Matched {len(matched)} / {len(rows)} materials\n")
    print_table(matched)

    if matched:
        try:
            ans = input(
                f"\nSave results to '{OUTPUT_PATH}'? (y/N): "
            ).strip().lower()
        except (EOFError, KeyboardInterrupt):
            return
        if ans == "y":
            save_csv(matched, OUTPUT_PATH)


if __name__ == "__main__":
    main()