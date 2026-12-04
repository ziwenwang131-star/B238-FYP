import re
import csv
import time
import requests
from typing import Dict, List, Optional, Any, Tuple
from bs4 import BeautifulSoup

# ============================================================
# Configuration
# ============================================================
WIKI_BASE = "https://wiki.polymaker.com"
LLMS_URL = f"{WIKI_BASE}/llms.txt"
SITEMAP_URL = f"{WIKI_BASE}/sitemap.md"
FIBERON_COMPARE_URL = "https://fiberon.polymaker.com/material-comparison/"

GLANCE_URLS = [
    "https://wiki.polymaker.com/~/revisions/XuCCXhYZGkPoqFyfoO5q/"
    "polymaker-products/polymaker-filaments/technical-data-at-a-glance.md",
    f"{WIKI_BASE}/polymaker-products/polymaker-filaments/"
    "technical-data-at-a-glance.md",
]

OUTPUT_CSV = "polymaker_materials_full.csv"
REQUEST_DELAY = 0.3
HEADERS = {"User-Agent": "MaterialSelectorBot/8.0 (educational project)"}


def fetch(url: str, timeout: int = 30) -> requests.Response:
    r = requests.get(url, headers=HEADERS, timeout=timeout)
    r.raise_for_status()
    return r


# ============================================================
# Discovery
# ============================================================
def discover_tds_urls() -> List[str]:
    urls, seen = [], set()
    for label, src_url in [("llms.txt", LLMS_URL), ("sitemap.md", SITEMAP_URL)]:
        try:
            text = fetch(src_url).text
        except Exception as e:
            print(f"      [WARN] {label} discovery failed: {e}")
            continue
        for m in re.finditer(
            r"\[.*?\]\((https://wiki\.polymaker\.com/[^\)]+\.md)\)", text
        ):
            url = m.group(1)
            if "-zh" in url or "/zh/" in url:
                continue
            if "technical-data-sheets" not in url:
                continue
            if url in seen:
                continue
            seen.add(url)
            urls.append(url)
    return urls


# ============================================================
# Generic helpers
# ============================================================
def parse_number(text: Optional[str]) -> Optional[float]:
    if not text:
        return None
    m = re.search(r"(\d+(?:\.\d+)?)", text.replace(",", ""))
    return float(m.group(1)) if m else None


_EMPTY = (
    "", "-", "—", "N/A", "n/a", "NA", "—",
    "Not applicable", "Not Available", "not available",
    "No data available", "no data available", "No data",
)


def _ok(v: Optional[str]) -> bool:
    return v is not None and v not in _EMPTY


def get_str(props: Dict[str, str], *keys: str) -> Optional[str]:
    for k in keys:
        if k in props and _ok(props[k]):
            return props[k]
    return None


def get_str_fuzzy(
    props: Dict[str, str],
    include: List[str],
    exclude: Optional[List[str]] = None,
) -> Optional[str]:
    exclude = exclude or []
    for pat in include:
        for key, val in props.items():
            if not _ok(val):
                continue
            if not re.search(pat, key, re.IGNORECASE):
                continue
            if any(re.search(ex, key, re.IGNORECASE) for ex in exclude):
                continue
            return val
    return None


def get_float_fuzzy(
    props: Dict[str, str],
    aliases: List[str],
    include: List[str],
    exclude: Optional[List[str]] = None,
) -> Optional[float]:
    v = parse_number(get_str(props, *aliases))
    if v is not None:
        return v
    raw = get_str_fuzzy(props, include, exclude)
    return parse_number(raw)


# ============================================================
# TDS Markdown parsing
# ============================================================
def extract_md_table_rows(md_text: str) -> Dict[str, str]:
    props: Dict[str, str] = {}
    for line in md_text.splitlines():
        stripped = line.strip()
        if not (stripped.startswith("|") and stripped.endswith("|")):
            continue
        cells = [c.strip() for c in stripped.strip("|").split("|")]
        if len(cells) < 2:
            continue
        if cells[0].lower() in (
            "property", "properties", "testing method", "test method"
        ):
            continue
        if all(re.fullmatch(r":?-{2,}:?", c) for c in cells if c):
            continue
        key, val = cells[0], cells[-1]
        if key and _ok(val):
            props[key] = val
    return props


def extract_hdt(md_text: str) -> Tuple[Optional[float], Optional[float]]:
    hdt_045 = None
    hdt_18 = None
    for line in md_text.splitlines():
        low = line.lower()
        if "heat deflection" not in low and "hdt" not in low:
            continue
        nums = re.findall(r"(\d+(?:\.\d+)?)", line)
        if not nums:
            continue
        is_045 = "0.45" in line
        is_18 = "1.8" in line or "1.82" in line
        if not (is_045 or is_18):
            continue
        val = float(nums[-1])
        if is_045 and hdt_045 is None:
            hdt_045 = val
        elif is_18 and hdt_18 is None:
            hdt_18 = val
    return hdt_045, hdt_18


def scrape_tds_page(url: str) -> Optional[Dict[str, Any]]:
    try:
        md = fetch(url).text
    except Exception:
        return None

    name_m = re.search(r"^#\s+(.+)$", md, re.MULTILINE)
    name = (
        name_m.group(1).strip()
        if name_m
        else url.split("/")[-1].replace(".md", "")
    )
    props = extract_md_table_rows(md)
    hdt_045, hdt_18 = extract_hdt(md)

    rec: Dict[str, Any] = {"material": name, "source": url}

    rec["density_g_cm3"] = parse_number(
        get_str(props, "Density", "Density (g/cm³)", "Density (g/cm3)")
    )
    rec["tg_c"] = parse_number(
        get_str(props, "Glass transition temperature", "Tg")
    )
    rec["vicat_c"] = parse_number(
        get_str(props, "Vicat softening temperature", "Vicat softening point")
    )
    rec["hdt_045_mpa_c"] = hdt_045
    rec["hdt_18_mpa_c"] = hdt_18

    rec["tensile_strength_xy_mpa"] = get_float_fuzzy(
        props,
        ["Tensile strength (MPa) (X-Y)", "Tensile strength (X-Y)"],
        include=[r"tensile strength.*\(x-?\s*y\)"],
        exclude=[r"\(z\)"],
    )
    rec["tensile_strength_z_mpa"] = get_float_fuzzy(
        props,
        ["Tensile strength (MPa) (Z)", "Tensile strength (Z)"],
        include=[r"tensile strength.*\(z\)"],
    )

    rec["youngs_modulus_xy_mpa"] = get_float_fuzzy(
        props,
        ["Young's modulus (MPa) (X-Y)", "Young's modulus (X-Y)"],
        include=[
            r"young.{0,20}\(x-?\s*y\)",
            r"tensile modulus.{0,20}\(x-?\s*y\)",
            r"elastic modulus.{0,20}\(x-?\s*y\)",
        ],
        exclude=[r"\(z\)"],
    )
    rec["youngs_modulus_z_mpa"] = get_float_fuzzy(
        props,
        ["Young's modulus (MPa) (Z)", "Young's modulus (Z)"],
        include=[
            r"young.{0,20}\(z\)",
            r"tensile modulus.{0,20}\(z\)",
            r"elastic modulus.{0,20}\(z\)",
        ],
    )

    rec["flexural_modulus_xy_mpa"] = get_float_fuzzy(
        props,
        ["Bending modulus (MPa) (X-Y)", "Bending modulus (X-Y)"],
        include=[r"(?:bending|flexural).{0,25}modulus.*\(x-?\s*y\)"],
        exclude=[r"\(z\)"],
    )
    rec["flexural_strength_xy_mpa"] = get_float_fuzzy(
        props,
        ["Bending strength (MPa) (X-Y)", "Bending strength (X-Y)"],
        include=[r"(?:bending|flexural).{0,25}strength.*\(x-?\s*y\)"],
        exclude=[r"\(z\)"],
    )

    rec["charpy_notched_xy_kj_m2"] = get_float_fuzzy(
        props,
        [
            "Notched Charpy impact strength (kJ/m2) (X-Y)",
            "Charpy impact strength (X-Y)",
        ],
        include=[r"charpy", r"notched impact strength"],
        exclude=[r"\(z\)", r"\bizod\b"],
    )
    rec["charpy_notched_z_kj_m2"] = get_float_fuzzy(
        props,
        [
            "Notched Charpy impact strength (kJ/m2) (Z)",
            "Charpy impact strength (Z)",
        ],
        include=[r"charpy.{0,30}\(z\)", r"impact strength.{0,30}\(z\)"],
        exclude=[r"\bizod\b"],
    )

    rec["chem_weak_acid"] = get_str(props, "Effect of weak acids")
    rec["chem_strong_acid"] = get_str(props, "Effect of strong acids")
    rec["chem_weak_base"] = get_str(
        props, "Effect of weak alkalis", "Effect of weak bases"
    )
    rec["chem_strong_base"] = get_str(
        props, "Effect of strong alkalis", "Effect of strong bases"
    )
    rec["chem_oils_grease"] = get_str(props, "Effect of oils and grease")

    return rec


# ============================================================
# Glance parser (HTML)
# ============================================================
_GLANCE_HEADER_MAP: List[Tuple[str, str]] = [
    (r"product|material",       "material"),
    (r"density",                "density_g_cm3"),
    (r"hdt.{0,10}0\.45|heat\s*deflection.{0,10}0\.45", "hdt_045_mpa_c"),
    (r"hdt.{0,10}1\.8|heat\s*deflection.{0,10}1\.8",   "hdt_18_mpa_c"),
    (r"hdt|heat\s*deflection",  "hdt_045_mpa_c"),
    (r"vicat",                  "vicat_c"),
    (r"glass\s*transition|\btg\b", "tg_c"),
    (r"tensile.{0,15}\(z\)|tensile.{0,15}\bz\b",       "tensile_strength_z_mpa"),
    (r"tensile",                "tensile_strength_xy_mpa"),
    (r"charpy|notched|impact",  "charpy_notched_xy_kj_m2"),
    (r"young|modulus",          "youngs_modulus_xy_mpa"),
]


def _map_header_to_field(header: str) -> Optional[str]:
    low = header.lower().strip()
    for pat, fld in _GLANCE_HEADER_MAP:
        if re.search(pat, low):
            return fld
    return None


def _parse_glance_table(
    table_tag, series_name: str
) -> List[Dict[str, Any]]:
    rows = table_tag.find_all("tr")
    if not rows:
        return []

    header_cells = None
    thead = table_tag.find("thead")
    if thead:
        header_cells = thead.find_all(["th", "td"])
    if not header_cells:
        first_row = rows[0]
        header_cells = first_row.find_all(["th", "td"])

    if not header_cells:
        return []

    headers = [h.get_text(" ", strip=True) for h in header_cells]
    col_map: Dict[str, int] = {}
    for idx, h in enumerate(headers):
        fld = _map_header_to_field(h)
        if fld and fld not in col_map:
            col_map[fld] = idx

    if "material" not in col_map:
        return []

    data_rows = []
    skip_first = not bool(thead)
    for i, tr in enumerate(rows):
        if skip_first and i == 0:
            continue
        cells = tr.find_all(["td", "th"])
        if cells:
            data_rows.append(cells)

    records: List[Dict[str, Any]] = []
    for cells in data_rows:
        texts = [c.get_text(" ", strip=True) for c in cells]
        mi = col_map["material"]
        if mi >= len(texts):
            continue
        name = texts[mi].strip()
        if not name:
            continue

        rec: Dict[str, Any] = {
            "material": name,
            "source": "glance_table",
            "series": series_name or "Uncategorized",
        }

        def cell_num(field: str) -> Optional[float]:
            if field not in col_map:
                return None
            idx = col_map[field]
            if idx >= len(texts):
                return None
            return parse_number(texts[idx])

        rec["density_g_cm3"] = cell_num("density_g_cm3")
        rec["tensile_strength_xy_mpa"] = cell_num("tensile_strength_xy_mpa")
        rec["tensile_strength_z_mpa"] = cell_num("tensile_strength_z_mpa")
        rec["hdt_045_mpa_c"] = cell_num("hdt_045_mpa_c")
        rec["hdt_18_mpa_c"] = cell_num("hdt_18_mpa_c")
        rec["vicat_c"] = cell_num("vicat_c")
        rec["tg_c"] = cell_num("tg_c")
        rec["youngs_modulus_xy_mpa"] = cell_num("youngs_modulus_xy_mpa")
        rec["charpy_notched_xy_kj_m2"] = cell_num("charpy_notched_xy_kj_m2")

        if rec.get("tensile_strength_xy_mpa") is not None or rec.get(
            "density_g_cm3"
        ) is not None:
            records.append(rec)

    return records


def scrape_glance_md(md_text: str) -> List[Dict[str, Any]]:
    records: List[Dict[str, Any]] = []
    series_blocks = re.split(r"^###\s+", md_text, flags=re.MULTILINE)
    has_series = len(series_blocks) > 1

    if has_series:
        for block in series_blocks[1:]:
            lines = block.splitlines()
            if not lines:
                continue
            head = lines[0].strip()
            series_name = re.split(r"\s{2,}", head)[0].strip()
            if not series_name:
                series_name = "Uncategorized"

            soup = BeautifulSoup(block, "html.parser")
            for table in soup.find_all("table"):
                records.extend(_parse_glance_table(table, series_name))
    else:
        soup = BeautifulSoup(md_text, "html.parser")
        for table in soup.find_all("table"):
            records.extend(_parse_glance_table(table, "Uncategorized"))

    dedup: Dict[str, Dict[str, Any]] = {}
    for r in records:
        name = r["material"]
        if name not in dedup:
            dedup[name] = r
        else:
            for k, v in r.items():
                if k in ("material", "source", "series"):
                    continue
                if dedup[name].get(k) is None and v is not None:
                    dedup[name][k] = v

    return list(dedup.values())


# ============================================================
# Name canonicalization
# ============================================================
_BRAND_PREFIXES = [
    "polylite", "polymax", "polysonic", "polyflex",
    "polymide", "polysmooth", "polycast", "polymaker", "fiberon",
]

_STATE_SUFFIX = re.compile(
    r"\s*\(\s*(?:un[- ]?annealed|annealed|as[- ]?printed|as[- ]?built|"
    r"dry|wet)\s*\)\s*$",
    re.IGNORECASE,
)


def _clean_name(name: str) -> str:
    """Remove trademark symbols, strip state suffixes, collapse whitespace, lowercase."""
    if not name:
        return ""
    n = re.sub(r"[™®©]", "", name)
    n = _STATE_SUFFIX.sub("", n)
    n = re.sub(r"\s+", " ", n).strip()
    return n.lower()


def _strip_brand(name: str) -> str:
    """Strip brand prefixes (polylite / polymax / fiberon / ...)."""
    low = name.lower()
    for p in _BRAND_PREFIXES:
        if low.startswith(p + " ") or low.startswith(p + "™"):
            rest = low[len(p):].lstrip("™ ").strip()
            return rest
    return low


def _brand_rank(name: str) -> int:
    """Brand priority: lower number means higher priority. PolyLite is the lowest (most basic series)."""
    low = name.lower()
    for i, b in enumerate(_BRAND_PREFIXES):
        if low.startswith(b):
            return i
    return len(_BRAND_PREFIXES)


def canonicalize_glance_names(
    records: List[Dict[str, Any]],
    reference_recs: List[Dict[str, Any]],
) -> Tuple[List[Dict[str, Any]], Dict[str, int]]:
    """
    Map simplified names in records to full names in reference_recs.
    v8 FIX: Parameterized reference pool for joint TDS+Glance reference for Fiberon.
    """
    exact_names = {r["material"].strip() for r in reference_recs}

    clean_idx: Dict[str, List[Dict[str, Any]]] = {}
    stripped_idx: Dict[str, List[Dict[str, Any]]] = {}
    for r in reference_recs:
        name = r["material"].strip()
        clean_idx.setdefault(_clean_name(name), []).append(r)
        stripped_idx.setdefault(_strip_brand(_clean_name(name)), []).append(r)

    stats = {"exact": 0, "clean": 0, "stripped": 0, "ambiguous": 0, "unmatched": 0}

    for g in records:
        gname = g["material"].strip()

        # 1) Exact match
        if gname in exact_names:
            stats["exact"] += 1
            continue

        # 2) Match after removing trademark symbols/state suffixes
        c = _clean_name(gname)
        if c in clean_idx and len(clean_idx[c]) == 1:
            g["material"] = clean_idx[c][0]["material"]
            stats["clean"] += 1
            continue

        # 3) Match after stripping brand prefixes
        s = _strip_brand(c)
        candidates = stripped_idx.get(s, [])
        if len(candidates) == 1:
            g["material"] = candidates[0]["material"]
            stats["stripped"] += 1
            continue
        elif len(candidates) > 1:
            sorted_c = sorted(candidates, key=lambda r: _brand_rank(r["material"]))
            g["material"] = sorted_c[0]["material"]
            stats["ambiguous"] += 1
            continue

        stats["unmatched"] += 1

    return records, stats


# ============================================================
# v8 FIX: Annealed/Unannealed split
# ============================================================
_UNANNEALED_RE = re.compile(r"\bun[- ]?annealed\b", re.IGNORECASE)
_ANNEALED_RE = re.compile(r"\bannealed\b", re.IGNORECASE)


def split_annealed_variants(glance_recs: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """
    Handle paired Glance records like "HT-PLA (unannealed)" / "HT-PLA (annealed)":
    - Primary (unannealed) records keep standard fields.
    - Key HDT data from the annealed record is attached as *_annealed fields.
    - Orphan annealed records are output independently with flag=only_annealed_data.
    """
    primary: Dict[str, Dict[str, Any]] = {}
    extra: Dict[str, Dict[str, Any]] = {}
    result: List[Dict[str, Any]] = []

    for r in glance_recs:
        mat = r.get("material", "")
        is_un = bool(_UNANNEALED_RE.search(mat))
        is_an = bool(_ANNEALED_RE.search(mat)) and not is_un
        if not (is_un or is_an):
            result.append(r)
            continue
        base_name = _STATE_SUFFIX.sub("", re.sub(r"[™®©]", "", mat)).strip()
        base_key = _clean_name(base_name)
        if is_un:
            r["material"] = base_name
            primary[base_key] = r
            result.append(r)
        else:
            extra[base_key] = r

    # Attach annealed HDT data to corresponding primary records
    for r in result:
        key = _clean_name(r["material"])
        if key in extra:
            ex = extra.pop(key)
            for fld in ("hdt_045_mpa_c", "hdt_18_mpa_c", "vicat_c"):
                if ex.get(fld) is not None:
                    r[f"{fld}_annealed"] = ex[fld]

    # Orphan annealed records: output independently and move state info to flag
    for ex in extra.values():
        mat = ex.get("material", "")
        base_name = _STATE_SUFFIX.sub("", re.sub(r"[™®©]", "", mat)).strip()
        ex["material"] = base_name
        flag = ex.get("data_quality_flag") or ""
        ex["data_quality_flag"] = (
            flag + ",only_annealed_data" if flag else "only_annealed_data"
        )
        result.append(ex)

    return result


# ============================================================
# v8 FIX: Glance series variant marking (e.g., Panchroma sub-series)
# ============================================================
def mark_glance_variants(
    glance_recs: List[Dict[str, Any]],
    tds_recs: List[Dict[str, Any]],
) -> List[Dict[str, Any]]:
    """
    Treat unmatched Glance rows as series variants and rename to "Series - Variant".
    e.g., Basic Colors / Matte / Satin / Silk / Others under Panchroma PLA.
    """
    tds_keys = {_clean_name(r["material"]) for r in tds_recs}
    for r in glance_recs:
        ser = (r.get("series") or "").strip()
        mat = (r.get("material") or "").strip()
        if not ser or ser.lower() == "uncategorized" or not mat:
            continue
        # Brand-prefixed materials are not considered variants (e.g., Fiberon™ PET-CF17)
        if mat.lower().startswith("fiberon"):
            continue
        key = _clean_name(mat)
        if key in tds_keys:
            continue
        if key == _clean_name(ser):
            continue
        r["variant"] = mat
        r["material"] = f"{ser} - {mat}"
    return glance_recs


# ============================================================
# Fiberon comparison
# ============================================================
def _fiberon_target_field(prop_label: str) -> Optional[str]:
    low = prop_label.lower().strip()
    low_sp = " " + re.sub(r"\s+", " ", low) + " "
    is_z = (
        "(z)" in low
        or " z " in low_sp
        or "z-axis" in low
        or "z axis" in low
        or "z-direction" in low
        or "z direction" in low
        or low.endswith(" z")
        or low.endswith("-z")
    )

    if "tensile" in low and "strength" in low:
        return "tensile_strength_z_mpa" if is_z else "tensile_strength_xy_mpa"
    if "young" in low and "modulus" in low:
        return "youngs_modulus_z_mpa" if is_z else "youngs_modulus_xy_mpa"
    if "bending" in low or "flexural" in low:
        if "strength" in low:
            return "flexural_strength_xy_mpa"
        if "modulus" in low:
            return "flexural_modulus_xy_mpa"
    if "density" in low:
        return "density_g_cm3"
    if "hdt" in low or "heat deflection" in low:
        if "0.45" in low:
            return "hdt_045_mpa_c"
        if "1.8" in low:
            return "hdt_18_mpa_c"
        return "hdt_045_mpa_c"
    if "vicat" in low:
        return "vicat_c"
    if "glass transition" in low or " tg " in low_sp:
        return "tg_c"
    if "charpy" in low or "notched" in low or "impact" in low:
        return "charpy_notched_z_kj_m2" if is_z else "charpy_notched_xy_kj_m2"
    return None


def scrape_fiberon_comparison(url: str) -> List[Dict[str, Any]]:
    try:
        html = fetch(url).text
        soup = BeautifulSoup(html, "html.parser")
    except Exception as e:
        print(f"      [WARN] Fiberon page unavailable: {e}")
        return []

    records: List[Dict[str, Any]] = []
    try:
        for table in soup.find_all("table"):
            text = table.get_text(" ", strip=True).lower()
            if "pps-cf10" not in text and "pa6-cf20" not in text:
                continue
            rows = table.find_all("tr")
            if not rows:
                continue
            header_cells = [
                c.get_text(" ", strip=True) for c in rows[0].find_all(["th", "td"])
            ]
            material_cols = []
            for i, h in enumerate(header_cells):
                h_clean = re.sub(r"[^\w\-]", "", h).lower()
                if any(
                    k in h_clean
                    for k in ["pps", "pet", "pa6", "pa12", "pa612", "petg"]
                ):
                    material_cols.append((i, h.strip()))
            if not material_cols:
                continue

            for tr in rows[1:]:
                cells = [
                    c.get_text(" ", strip=True) for c in tr.find_all(["td", "th"])
                ]
                if not cells or len(cells) < 2:
                    continue
                target = _fiberon_target_field(cells[0].strip())
                if target is None:
                    continue
                for col_idx, mat_name in material_cols:
                    if col_idx >= len(cells):
                        continue
                    val = parse_number(cells[col_idx])
                    if val is None:
                        continue
                    rec = next(
                        (r for r in records if r["material"] == mat_name), None
                    )
                    if rec is None:
                        rec = {
                            "material": mat_name,
                            "source": "fiberon_comparison",
                        }
                        records.append(rec)
                    if rec.get(target) is None:
                        rec[target] = val
    except Exception as e:
        print(f"      [WARN] Failed to parse Fiberon page: {e}")

    return records


# ============================================================
# Merge: TDS > Glance > Fiberon
# ============================================================
# v8 FIX: Numeric fields set, used for isolation when cross-source conditions differ
_NUMERIC_FIELDS = {
    "tensile_strength_xy_mpa", "tensile_strength_z_mpa",
    "youngs_modulus_xy_mpa", "youngs_modulus_z_mpa",
    "flexural_modulus_xy_mpa", "flexural_strength_xy_mpa",
    "charpy_notched_xy_kj_m2", "charpy_notched_z_kj_m2",
    "density_g_cm3", "hdt_045_mpa_c", "hdt_18_mpa_c",
    "vicat_c", "tg_c",
}


def _source_family(src: Any) -> str:
    src = str(src or "")
    if "technical-data-sheets" in src:
        return "tds"
    if "glance" in src:
        return "glance"
    if "fiberon" in src:
        return "fiberon"
    return "other"


def _same_testing_condition(
    base: Dict[str, Any], other: Dict[str, Any]
) -> bool:
    """
    Same source -> always True.
    Cross-source -> use tensile_strength_xy_mpa as anchor: < 15% difference means same testing condition.
    Typical counterexample: TDS injection/annealed 109.3 vs Fiberon FDM printed 54.7 -> False.
    """
    if _source_family(base.get("source")) == _source_family(other.get("source")):
        return True
    axy = base.get("tensile_strength_xy_mpa")
    bxy = other.get("tensile_strength_xy_mpa")
    if isinstance(axy, (int, float)) and isinstance(bxy, (int, float)) and max(axy, bxy) > 0:
        return abs(axy - bxy) / max(axy, bxy) < 0.15
    return True


def merge_records(all_records: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    grouped: Dict[str, List[Dict[str, Any]]] = {}
    for r in all_records:
        name = r.get("material", "").strip()
        if not name:
            continue
        grouped.setdefault(name, []).append(r)

    merged: List[Dict[str, Any]] = []
    for name, recs in grouped.items():
        def priority(r: Dict[str, Any]) -> int:
            return {"tds": 0, "glance": 1, "fiberon": 2}.get(
                _source_family(r.get("source")), 3
            )

        recs_sorted = sorted(recs, key=priority)
        base = dict(recs_sorted[0])

        for other in recs_sorted[1:]:
            # v8 FIX: When conditions differ, do not merge; output separate "(FDM)" record instead
            if not _same_testing_condition(base, other):
                alt = dict(other)
                fam = _source_family(other.get("source"))
                if fam == "fiberon":
                    alt["material"] = f"{name} (FDM)"
                else:
                    alt["material"] = name
                flag = alt.get("data_quality_flag") or ""
                alt["data_quality_flag"] = (
                    flag + ",split_from_TDS" if flag else "split_from_TDS"
                )
                merged.append(alt)
                continue

            for k, v in other.items():
                if k in ("material", "source"):
                    continue
                if k == "series":
                    if v and not base.get("series"):
                        base["series"] = v
                    continue
                if base.get(k) in (None, "", "None") and v not in (
                    None, "", "None",
                ):
                    base[k] = v

        if base.get("tensile_strength_xy_mpa") is None:
            continue

        # v8 FIX: Keep original value in *_original column when Z=XY is suspected
        xy = base.get("tensile_strength_xy_mpa")
        z = base.get("tensile_strength_z_mpa")
        existing_flag = base.get("data_quality_flag") or ""
        if (
            isinstance(xy, (int, float))
            and isinstance(z, (int, float))
            and abs(z - xy) < 0.01
        ):
            base["tensile_strength_z_mpa_original"] = z
            base["tensile_strength_z_mpa"] = None
            base["data_quality_flag"] = (
                existing_flag + ",Z_equals_XY_suspect"
                if existing_flag else "Z_equals_XY_suspect"
            )
            existing_flag = base["data_quality_flag"]

        # Ratio calculation: suspicious Z always None
        xy = base.get("tensile_strength_xy_mpa")
        z = base.get("tensile_strength_z_mpa")
        if "Z_equals_XY_suspect" in existing_flag:
            base["z_xy_tensile_ratio"] = None
        elif (
            isinstance(xy, (int, float))
            and isinstance(z, (int, float))
            and xy > 0
        ):
            base["z_xy_tensile_ratio"] = round(z / xy, 3)
        else:
            base["z_xy_tensile_ratio"] = None

        hdt = base.get("hdt_045_mpa_c")
        base["hdt_margin_at_80c"] = (
            round(hdt - 80, 1) if isinstance(hdt, (int, float)) else None
        )

        merged.append(base)

    return merged


# ============================================================
# Diagnostics
# ============================================================
def print_coverage(rows: List[Dict[str, Any]]):
    if not rows:
        return
    all_keys = sorted({k for r in rows for k in r})
    print("\n--- Field coverage (non-null / total) ---")
    for k in all_keys:
        cnt = sum(1 for r in rows if r.get(k) not in (None, "", "None"))
        flag = "  <-- EMPTY" if cnt == 0 else ""
        print(f"  {k:34s} {cnt:3d}/{len(rows)}{flag}")
    print("-----------------------------------------\n")


def print_source_summary(
    tds_recs: List[Dict[str, Any]],
    glance_recs: List[Dict[str, Any]],
    fiberon_recs: List[Dict[str, Any]],
    match_stats: Optional[Dict[str, Dict[str, int]]] = None,
):
    print("\n--- Raw record counts per source ---")
    print(f"  TDS    : {len(tds_recs)}")
    print(f"  Glance : {len(glance_recs)}")
    print(f"  Fiberon: {len(fiberon_recs)}")

    if match_stats:
        for src_key, label in [("glance", "Glance"), ("fiberon", "Fiberon")]:
            st = match_stats.get(src_key)
            if not st:
                continue
            print(f"  {label} name matching:")
            for k in ("exact", "clean", "stripped", "ambiguous", "unmatched"):
                print(f"    {k:10s}: {st.get(k, 0)}")

    if glance_recs:
        series_set = sorted({(r.get("series") or "Uncategorized") for r in glance_recs})
        print(f"  Glance series values: {series_set}")
        print("  Glance sample (first 3):")
        for r in glance_recs[:3]:
            print(
                f"    {r.get('material','?'):42s} "
                f"series={str(r.get('series')):22s} "
                f"density={r.get('density_g_cm3')} "
                f"tensile={r.get('tensile_strength_xy_mpa')}"
            )

    if fiberon_recs:
        fields_present = sorted(
            {k for r in fiberon_recs for k in r if k not in ("material", "source")}
        )
        print(f"  Fiberon fields present: {fields_present}")
    print("-------------------------------------\n")


# ============================================================
# Main
# ============================================================
def main():
    print("[1/3] Discovering TDS pages...")
    tds_urls = discover_tds_urls()
    print(f"      Found {len(tds_urls)} TDS pages.")
    tds_recs: List[Dict[str, Any]] = []
    for i, url in enumerate(tds_urls, 1):
        rec = scrape_tds_page(url)
        if rec:
            tds_recs.append(rec)
        if i % 20 == 0:
            print(f"      Scraped {i}/{len(tds_urls)}")
        time.sleep(REQUEST_DELAY)

    print("[2/3] Scraping 'Technical Data at a Glance'...")
    glance_recs: List[Dict[str, Any]] = []
    used_glance_url = None
    for gurl in GLANCE_URLS:
        try:
            glance_md = fetch(gurl).text
        except Exception as e:
            print(f"      [WARN] Glance URL failed ({gurl[:60]}...): {e}")
            continue
        parsed = scrape_glance_md(glance_md)
        if parsed:
            glance_recs = parsed
            used_glance_url = gurl
            break
        else:
            print(f"      [INFO] Glance URL returned 0 rows, trying next...")
    if used_glance_url:
        print(f"      Extracted {len(glance_recs)} rows from {used_glance_url}")
    else:
        print(f"      [WARN] All Glance URLs yielded 0 rows.")

    match_stats: Dict[str, Dict[str, int]] = {}

    # v8 FIX order: split first (preserve annealed data) -> canonicalize -> mark variants
    if glance_recs:
        glance_recs = split_annealed_variants(glance_recs)
        print(f"      After annealed split: {len(glance_recs)} rows.")

        glance_recs, g_stats = canonicalize_glance_names(glance_recs, tds_recs)
        match_stats["glance"] = g_stats
        print(f"      Canonicalized {len(glance_recs)} Glance names.")

        glance_recs = mark_glance_variants(glance_recs, tds_recs)
        n_variants = sum(1 for r in glance_recs if r.get("variant"))
        print(f"      Marked {n_variants} series variants.")

    print("[3/3] Scraping Fiberon comparison page...")
    fiberon_recs = scrape_fiberon_comparison(FIBERON_COMPARE_URL)
    print(f"      Extracted {len(fiberon_recs)} Fiberon materials.")

    # v8 FIX: Canonicalize Fiberon names as well (reference pool = TDS + Glance)
    if fiberon_recs:
        reference_pool = tds_recs + glance_recs
        fiberon_recs, f_stats = canonicalize_glance_names(
            fiberon_recs, reference_pool
        )
        match_stats["fiberon"] = f_stats
        print(f"      Canonicalized {len(fiberon_recs)} Fiberon names.")

    all_records = tds_recs + glance_recs + fiberon_recs
    print_source_summary(tds_recs, glance_recs, fiberon_recs, match_stats)

    print("Merging and cleaning...")
    final = merge_records(all_records)
    print(f"Final valid materials: {len(final)}")

    if not final:
        print("No valid records.")
        return

    if not any(r.get("series") for r in final):
        print(
            "[WARN] No record has 'series'. Likely Glance=0 rows "
            "or Glance material names mismatch TDS names."
        )
        for r in final:
            r.setdefault("series", None)

    print_coverage(final)

    fieldnames = sorted({k for r in final for k in r})
    priority = [
        "material", "source", "series", "variant",
        "tensile_strength_xy_mpa", "tensile_strength_z_mpa",
        "tensile_strength_z_mpa_original", "z_xy_tensile_ratio",
        "hdt_045_mpa_c", "hdt_045_annealed_c",
        "hdt_18_mpa_c", "hdt_18_annealed_c",
        "hdt_margin_at_80c",
        "tg_c", "vicat_c", "vicat_c_annealed",
        "youngs_modulus_xy_mpa", "youngs_modulus_z_mpa",
        "flexural_modulus_xy_mpa", "flexural_strength_xy_mpa",
        "charpy_notched_xy_kj_m2", "charpy_notched_z_kj_m2",
        "density_g_cm3",
        "chem_weak_acid", "chem_strong_acid",
        "chem_weak_base", "chem_strong_base", "chem_oils_grease",
        "data_quality_flag",
    ]
    ordered = [f for f in priority if f in fieldnames] + [
        f for f in fieldnames if f not in priority
    ]

    with open(OUTPUT_CSV, "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=ordered)
        writer.writeheader()
        writer.writerows(final)

    print(f"Written to {OUTPUT_CSV}")


if __name__ == "__main__":
    main()