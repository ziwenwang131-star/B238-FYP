"""
Oxa post-processor v2.

Reads filtered_materials.csv, appends 5 fields:
  - oxa_assigned_printer
  - uv_stability_score   (0-100)
  - failure_mode
  - recommended_tests

Writes filtered_materials_oxa.csv and prints a compact table.
"""

import argparse
import csv
import os
from typing import Any, Dict, List


DEFAULT_INPUT = "filtered_materials.csv"
DEFAULT_OUTPUT = "filtered_materials_oxa.csv"

NUMERIC_FIELDS = {
    "tensile_strength_xy_mpa", "tensile_strength_z_mpa",
    "z_xy_tensile_ratio",
    "hdt_045_mpa_c", "hdt_18_mpa_c", "hdt_margin_at_80c",
    "hdt_045_mpa_c_annealed", "hdt_18_mpa_c_annealed",
    "tg_c", "vicat_c", "vicat_c_annealed",
    "youngs_modulus_xy_mpa", "youngs_modulus_z_mpa",
    "flexural_modulus_xy_mpa", "flexural_strength_xy_mpa",
    "charpy_notched_xy_kj_m2", "charpy_notched_z_kj_m2",
    "density_g_cm3",
}


# ============================================================
# IO
# ============================================================
def load_csv(path: str) -> List[Dict[str, Any]]:
    rows = []
    with open(path, "r", encoding="utf-8-sig", newline="") as f:
        for raw in csv.DictReader(f):
            row = {}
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


# ============================================================
# Printer assignment
# ============================================================
def assign_printer(row: Dict[str, Any]) -> str:
    m = (row.get("material") or "").upper()

    if "ONYX" in m and "POLY" not in m:
        return "Onyx One"

    h2_triggers = ["PPS-CF", "PPS-GF",
                   "PA6-CF", "PA612-CF", "PA12-CF", "PET-CF",
                   "PAHT-CF", "PPA-CF", "PA6-GF"]
    if any(k in m for k in h2_triggers):
        return "H2S / H2D"

    if "PC" in m and "PC-ABS" not in m and "PC-PBT" not in m:
        return "H2S / H2D"

    if "ASA" in m and "CF" in m:
        return "H2S / H2D (primary) / X2D (fallback)"

    if any(k in m for k in ["ABS", "ASA", "PC-ABS", "PC-PBT"]):
        return "X2D"
    if any(k in m for k in ["PA", "NYLON", "COPA"]) and "CF" not in m and "GF" not in m:
        return "X2D"

    if any(k in m for k in ["PLA", "PETG", "TPU", "POLYSMOOTH", "POLYCAST"]):
        return "P1S"

    if "PA" in m or "NYLON" in m:
        return "H2S / H2D"

    return "H2S / H2D (default)"


# ============================================================
# UV retention baseline -> score
# ============================================================
def _uv_retention(row: Dict[str, Any]) -> float:
    m = (row.get("material") or "").upper()

    if "ASA" in m:
        return 0.90
    if "PC" in m and "PC-ABS" not in m and "PC-PBT" not in m:
        return 0.80
    if any(k in m for k in ["PC-ABS", "PC-PBT"]):
        return 0.76
    if "ONYX" in m:
        return 0.72
    if "PA612" in m or "PA12" in m:
        return 0.70
    if any(k in m for k in ["PA6", "PPA", "PAHT", "COPA", "NYLON"]):
        return 0.68
    if "PPS" in m:
        return 0.65
    if "PET" in m and "PETG" not in m:
        return 0.63
    if "PETG" in m:
        return 0.61
    if "PLA" in m:
        return 0.57
    if "TPU" in m:
        return 0.54
    if any(k in m for k in ["POLYSMOOTH", "POLYCAST"]):
        return 0.50
    return 0.60


def uv_score(row: Dict[str, Any]) -> int:
    retention_pct = _uv_retention(row) * 100.0
    raw = (retention_pct - 20.0) / (95.0 - 20.0) * 100.0
    return int(round(max(0.0, min(100.0, raw))))


# ============================================================
# Failure mode
# ============================================================
def assign_failure_mode(row: Dict[str, Any]) -> str:
    """
    Output format:  "<primary> | <secondary> | <basis>"
    Data-driven first; category fallback when Z/XY missing.
    """
    m = (row.get("material") or "").upper()
    ratio = row.get("z_xy_tensile_ratio")
    charpy = row.get("charpy_notched_xy_kj_m2")

    # --- Special cases override generic rules ---
    if "TPU" in m:
        return ("Elastic deformation | surface cracking under UV "
                "| elastomer, no Z/XY data")
    if "ONYX" in m:
        return ("Brittle fracture | UV-driven nylon embrittlement "
                "| category-based (nylon + short CF)")

    # --- Data-driven path (Z/XY ratio available) ---
    if isinstance(ratio, (int, float)):
        if ratio < 0.45:
            primary = "Severe interlayer delamination"
        elif ratio < 0.60:
            primary = "Moderate interlayer delamination"
        elif ratio < 0.75:
            primary = "Balanced (mixed-mode)"
        else:
            primary = "Matrix-dominated fracture"

        if isinstance(charpy, (int, float)):
            if charpy < 5:
                secondary = "brittle fracture"
            elif charpy < 15:
                secondary = "mixed fracture"
            else:
                secondary = "ductile tearing"
            basis = f"Z/XY={ratio:.2f}, Charpy={charpy:.1f} kJ/m²"
        else:
            secondary = "toughness unspecified"
            basis = f"Z/XY={ratio:.2f}"

        return f"{primary} | {secondary} | {basis}"

    # --- Category fallback (no Z/XY) ---
    if "PPS" in m:
        return ("Brittle fracture | UV cross-linking embrittlement "
                "| category-based")
    if "PLA" in m:
        return ("Brittle fracture | weak layer adhesion "
                "| category-based (PLA)")
    if "PC" in m:
        return ("Matrix yield | moderate layer adhesion "
                "| category-based (PC)")
    if any(k in m for k in ["PA", "NYLON", "COPA"]):
        return ("Mixed delamination + brittle fracture "
                "| category-based (nylon)")
    if "PETG" in m or "PET" in m:
        return ("Matrix yield | moderate ductility "
                "| category-based (polyester)")

    return "Unknown | verify via ISO 527 Z-axis | no data"


# ============================================================
# Recommended testing method (tiered)
# ============================================================
def assign_tests(row: Dict[str, Any]) -> str:
    """
    Tiered test plan — only adds tiers that matter for this material.
    Output: pipe-separated test list.
    """
    m = (row.get("material") or "").upper()
    tests = []

    # T1: baseline (all FDM)
    tests.append("ISO 527-2 (XY+Z tensile)")
    tests.append("ISO 179-1 (XY+Z notched Charpy)")

    # T2: thermal — for any engineering material with HDT-sensitive use
    if any(k in m for k in ["PC", "PA", "NYLON", "PPS", "PPA", "PET", "COPA"]):
        tests.append("ISO 75-1/2 (HDT @ 0.45 & 1.8 MPa)")

    # T3: UV — outdoor-capable categories
    if any(k in m for k in ["ASA", "PA", "NYLON", "PPS", "PC", "ONYX"]):
        tests.append("ASTM G154 / ISO 4892-2 (1000 h)")

    # T4: moisture — nylon-family water uptake
    if any(k in m for k in ["PA", "NYLON", "COPA", "ONYX"]):
        tests.append("ISO 62 (water absorption)")

    # T5: flexural — beam / bending parts common in PLA/PETG/ABS/ASA
    if any(k in m for k in ["PLA", "PETG", "ABS", "ASA"]):
        tests.append("ISO 178 (flexural)")

    # T6: fracture strain retention — brittle-prone systems
    if any(k in m for k in ["PLA-CF", "PA612-CF", "PPS-CF", "ONYX"]):
        tests.append("ISO 527 fracture strain retention (post-ageing)")

    return " | ".join(tests)


# ============================================================
# Post-process
# ============================================================
def postprocess(rows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    out = []
    for r in rows:
        out.append({
            "material": r.get("material") or "-",
            "oxa_assigned_printer": assign_printer(r),
            "uv_stability_score": uv_score(r),
            "failure_mode": assign_failure_mode(r),
            "recommended_tests": assign_tests(r),
        })
    return out


# ============================================================
# Console output
# ============================================================
def print_table(rows: List[Dict[str, Any]]) -> None:
    if not rows:
        print("  (no rows)")
        return

    w_mat = max(len("Material"), max(len(r["material"]) for r in rows))
    w_prn = max(len("Printer"), max(len(r["oxa_assigned_printer"]) for r in rows))
    w_uv = 3

    header = (f"{'Material':<{w_mat}}  {'Printer':<{w_prn}}  "
              f"{'UV':>{w_uv}}  Failure Mode / Tests")
    print(header)
    print("-" * len(header))

    for r in rows:
        print(f"{r['material']:<{w_mat}}  {r['oxa_assigned_printer']:<{w_prn}}  "
              f"{r['uv_stability_score']:>3d}  {r['failure_mode']}")
        print(f"{'':<{w_mat}}  {'':<{w_prn}}  {'':>3s}  Tests: {r['recommended_tests']}")
        print()


# ============================================================
# Main
# ============================================================
def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", default=DEFAULT_INPUT)
    parser.add_argument("--output", default=DEFAULT_OUTPUT)
    args = parser.parse_args()

    if not os.path.exists(args.input):
        print(f"[ERROR] Input not found: {args.input}")
        print("        Run main.py first so filtered_materials.csv exists.")
        return

    rows = load_csv(args.input)
    if not rows:
        print(f"[WARN] {args.input} has no rows.")
        return

    processed = postprocess(rows)

    fields = ["material", "oxa_assigned_printer", "uv_stability_score",
              "failure_mode", "recommended_tests"]
    with open(args.output, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(processed)
    print(f"[DONE] Wrote {len(processed)} rows to {os.path.abspath(args.output)}\n")

    print_table(processed)


if __name__ == "__main__":
    main()