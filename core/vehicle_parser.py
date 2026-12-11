import csv
import io
import re
from typing import Any, Dict, List, Optional, Set, Tuple
import openpyxl

BRAND_STOPWORDS = {"yamaha", "honda", "suzuki", "kawasaki", "bmw", "vespa", "piaggio", "ktm", "tvs", "motor", "sepeda"}
BRAND_ABBR = {
    "kawasaki": "KWSK",
    "yamaha": "YMH",
    "suzuki": "SZK",
    "honda": "HND",
    "bmw": "BMW",
}

HEADER_TYPE_KEYWORDS = {"merk", "tipe", "jenis", "motor", "tipe kendaraan", "jenis kendaraan", "merk motor", "type"}
HEADER_PLATE_KEYWORDS = {"plat", "no plat", "nomor plat", "nopol", "no kendaraan", "nomor kendaraan", "no. kendaraan", "no polisi"}
HEADER_NO_KEYWORDS = {"no", "no.", "nomor", "urut"}


def normalize_vehicle_type(s: str) -> str:
    s = re.sub(r"\(\s*\d+\s*unit\s*\)", "", str(s or ""), flags=re.IGNORECASE)
    s = re.sub(r"[^a-zA-Z0-9]+", " ", s).strip().lower()
    return re.sub(r"\s+", " ", s)


def _tokens_for_matching(s: str) -> Set[str]:
    norm = normalize_vehicle_type(s)
    toks = set(norm.split())
    expanded = set()
    for t in toks:
        if t in ("cc", "r2", "unit"):
            continue
        expanded.add(t)
        # Also split alpha+digit codes like "f850" or "r850" into digits "850" for smart matching against "bmw 850"
        m = re.match(r"^([a-z]+)(\d{2,4})$", t)
        if m:
            expanded.add(m.group(2))
    return expanded


def looks_like_plate(val: str) -> bool:
    s = str(val or "").strip()
    if not s:
        return False
    # Matches patterns like 110017-42, 10029-42, D 1234 ABC, B 4567 XX
    if re.match(r"^\d{3,8}\s*-\s*\d{1,4}$", s):
        return True
    if re.match(r"^[A-Za-z]{1,2}\s*\d{1,4}\s*[A-Za-z]{1,3}$", s):
        return True
    digits = sum(ch.isdigit() for ch in s)
    letters = sum(ch.isalpha() for ch in s)
    return digits >= 4 and digits > letters


def suggest_prefix(vehicle_type: str, memory: Dict[str, str], used_prefixes: Optional[Set[str]] = None) -> str:
    used = set(used_prefixes or set())
    norm = normalize_vehicle_type(vehicle_type)
    if norm in memory:
        return memory[norm]

    # Check partial token match in memory (e.g., 'yamaha nmax 150 cc' -> 'yamaha nmax')
    toks = norm.split()
    without_cc = " ".join(t for t in toks if t != "cc" and not (t.isdigit() and len(toks) >= 3 and not norm.startswith("kawasaki")))
    if without_cc in memory:
        return memory[without_cc]

    # Build clean abbreviation
    clean_tokens = [t for t in toks if t != "cc"]
    non_brand = [t for t in clean_tokens if t not in BRAND_STOPWORDS]

    if not non_brand:
        base = "".join(clean_tokens).upper()[:6] or "MTR"
    elif all(t.isdigit() for t in non_brand) and clean_tokens:
        # e.g., "Kawasaki 150 CC" -> KWSK150
        brand = clean_tokens[0]
        b_abbr = BRAND_ABBR.get(brand, re.sub(r"[AEIOU]", "", brand.upper())[:4] or brand.upper()[:4])
        base = f"{b_abbr}{''.join(non_brand)}"
    else:
        model_words = [t for t in non_brand if not t.isdigit()]
        nums = [t for t in non_brand if t.isdigit()]
        primary = model_words[0].upper()
        if len(primary) <= 5:
            base = primary
        else:
            consonants = primary[0] + re.sub(r"[AEIOU]", "", primary[1:])
            base = consonants[:4] if len(consonants) >= 3 else primary[:4]
        if nums and base in used:
            base = f"{base}{nums[0]}"

    base = re.sub(r"[^A-Z0-9]", "", base.upper())[:10] or "MTR"
    candidate = base
    suffix = 2
    while candidate in used and memory.get(norm) != candidate:
        candidate = f"{base[:8]}{suffix}"
        suffix += 1
    return candidate


def match_rab_groups_to_vehicle_types(
    rab_groups: List[Dict[str, Any]],
    vehicle_types: List[str],
    prefix_memory: Dict[str, str],
) -> List[Dict[str, Any]]:
    """
    Auto-matches each RAB motor group to one or more vehicle types from the uploaded vehicle list.
    Supports multi-type grouping (e.g. RAB 'BMW 850 (3 Unit)' matching both 'BMW F850 GS' and 'BMW R850 GS').
    """
    unique_vtypes = []
    vtype_counts: Dict[str, int] = {}
    seen_norm: Dict[str, str] = {}
    for vt in vehicle_types:
        nv = normalize_vehicle_type(vt)
        if not nv:
            continue
        vtype_counts[nv] = vtype_counts.get(nv, 0) + 1
        if nv not in seen_norm:
            seen_norm[nv] = vt.strip()
            unique_vtypes.append((nv, vt.strip()))

    used_vtypes: Set[str] = set()
    used_prefixes: Set[str] = set()
    results = []

    for g in rab_groups:
        g_norm = normalize_vehicle_type(g["clean_name"])
        g_toks = _tokens_for_matching(g["clean_name"])
        exp_units = g.get("expected_units")

        scored_candidates: List[Tuple[float, str, str]] = []
        for nv, raw_vt in unique_vtypes:
            v_toks = _tokens_for_matching(raw_vt)
            if not g_toks or not v_toks:
                continue
            if g_norm == nv:
                score = 100.0
            else:
                inter = g_toks & v_toks
                if not inter:
                    score = 0.0
                else:
                    specific_inter = {t for t in inter if t not in BRAND_STOPWORDS}
                    if not specific_inter:
                        score = 0.1
                    else:
                        # Reward when all tokens of RAB group (e.g. {'bmw', '850'}) appear in vehicle type
                        coverage = len(inter) / len(g_toks)
                        score = (2.0 * len(specific_inter) + 0.5 * len(inter)) / max(len(g_toks), len(v_toks)) + 0.5 * coverage
                        if nv not in used_vtypes:
                            score += 0.05
            if score >= 0.45:
                scored_candidates.append((score, nv, raw_vt))

        scored_candidates.sort(key=lambda x: -x[0])

        mapped_list: List[str] = []
        mapped_disp = g["clean_name"].title()
        use_raw_vehicle_type = False

        if scored_candidates:
            top_score, top_nv, top_raw = scored_candidates[0]
            if top_score >= 99.0 or (exp_units is not None and vtype_counts.get(top_nv, 0) == exp_units):
                mapped_list = [top_nv]
                mapped_disp = top_raw
            else:
                # Check if combining multiple strongly matching variants (like BMW F850 GS + BMW R850 GS) matches expected_units
                strong = [c for c in scored_candidates if c[0] >= max(0.75, top_score - 0.35) and c[1] not in used_vtypes]
                if len(strong) > 1 and (
                    exp_units is None or sum(vtype_counts.get(c[1], 0) for c in strong) == exp_units
                ):
                    mapped_list = [c[1] for c in strong]
                    mapped_disp = g["clean_name"].title()
                    use_raw_vehicle_type = True
                else:
                    mapped_list = [top_nv]
                    mapped_disp = top_raw

            for nv in mapped_list:
                used_vtypes.add(nv)

        pref_source = mapped_disp if len(mapped_list) == 1 else g["clean_name"]
        prefix = suggest_prefix(pref_source, prefix_memory, used_prefixes)
        used_prefixes.add(prefix)

        results.append(
            {
                **g,
                "mapped_vehicle_type": mapped_list[0] if mapped_list else "",
                "mapped_vehicle_types": mapped_list,
                "display_vehicle_type": mapped_disp,
                "use_raw_vehicle_type": use_raw_vehicle_type,
                "user_approved": False,
                "prefix": prefix,
            }
        )

    return results


def _parse_rows_to_vehicles(rows: List[List[Any]]) -> List[Dict[str, str]]:
    cleaned_rows: List[List[str]] = []
    for r in rows:
        vals = [re.sub(r"\s+", " ", str(c).strip()) if c is not None else "" for c in r]
        if any(vals):
            cleaned_rows.append(vals)

    if not cleaned_rows:
        return []

    max_cols = max(len(r) for r in cleaned_rows)
    padded = [r + [""] * (max_cols - len(r)) for r in cleaned_rows]

    # Check if row 0 is a header row
    first_lower = [c.lower().strip(" .:") for c in padded[0]]
    has_header = any(
        c in HEADER_TYPE_KEYWORDS or c in HEADER_PLATE_KEYWORDS or c in HEADER_NO_KEYWORDS
        for c in first_lower
    )

    col_type = None
    col_plate = None

    if has_header:
        for idx, h in enumerate(first_lower):
            if col_plate is None and (h in HEADER_PLATE_KEYWORDS or "plat" in h or "kendaraan" in h and "no" in h):
                col_plate = idx
            elif col_type is None and (h in HEADER_TYPE_KEYWORDS or "motor" in h or "merk" in h or "tipe" in h):
                col_type = idx
        data_rows = padded[1:]
    else:
        data_rows = padded

    if not data_rows:
        return []

    # Auto-detect columns if header didn't explicitly identify both
    if col_type is None or col_plate is None:
        non_empty_cols = [
            c for c in range(max_cols) if sum(1 for r in data_rows if r[c]) >= max(1, len(data_rows) // 3)
        ]
        # Filter out pure sequential row-number columns (1, 2, 3...)
        candidate_cols = []
        for c in non_empty_cols:
            sample = [r[c] for r in data_rows[:10] if r[c]]
            if len(non_empty_cols) > 2 and all(re.match(r"^\d{1,3}$", v) for v in sample):
                continue
            candidate_cols.append(c)

        if len(candidate_cols) >= 2:
            plate_scores = {
                c: sum(1 for r in data_rows if looks_like_plate(r[c])) for c in candidate_cols
            }
            best_plate_col = max(candidate_cols, key=lambda c: (plate_scores[c], c))
            if col_plate is None:
                col_plate = best_plate_col if plate_scores[best_plate_col] > 0 else candidate_cols[1]
            if col_type is None:
                remaining = [c for c in candidate_cols if c != col_plate]
                col_type = remaining[0]
        elif len(non_empty_cols) >= 2:
            col_type = non_empty_cols[0]
            col_plate = non_empty_cols[1]
        else:
            raise ValueError("Tabel kendaraan minimal harus memiliki 2 kolom: Merk/Tipe Motor dan Plat Nomor.")

    vehicles: List[Dict[str, str]] = []
    for r in data_rows:
        v_type = r[col_type].strip() if col_type < len(r) else ""
        v_plate = r[col_plate].strip() if col_plate < len(r) else ""
        if not v_type and not v_plate:
            continue
        if v_type.lower() in ("total", "jumlah") or v_plate.lower() in ("total", "jumlah"):
            break
        if not v_type or not v_plate:
            continue
        vehicles.append(
            {
                "raw_type": v_type,
                "norm_type": normalize_vehicle_type(v_type),
                "plate_number": v_plate,
            }
        )
    return vehicles


def parse_vehicle_file(file_bytes: bytes, filename: str, preferred_sheet: Optional[str] = None) -> List[Dict[str, str]]:
    lower_name = (filename or "").lower()
    if lower_name.endswith(".csv") or lower_name.endswith(".txt") or lower_name.endswith(".tsv"):
        text = file_bytes.decode("utf-8-sig", errors="replace")
        return parse_vehicle_text(text)

    wb = openpyxl.load_workbook(io.BytesIO(file_bytes), data_only=True)
    target_ws = wb[preferred_sheet] if (preferred_sheet and preferred_sheet in wb.sheetnames) else wb[wb.sheetnames[0]]

    # Check if vehicle table is in main columns A..F, or side columns (like K..M in Master Invoice)
    rows_main = []
    for r in range(1, (target_ws.max_row or 1) + 1):
        rows_main.append([target_ws.cell(r, c).value for c in range(1, min(15, (target_ws.max_column or 1) + 1))])
    wb.close()
    return _parse_rows_to_vehicles(rows_main)


def parse_vehicle_text(text: str) -> List[Dict[str, str]]:
    lines = [ln for ln in text.splitlines() if ln.strip()]
    if not lines:
        return []
    sample = "\n".join(lines[:10])
    delimiter = "\t" if "\t" in sample else (";" if sample.count(";") > sample.count(",") else ",")
    reader = csv.reader(lines, delimiter=delimiter)
    return _parse_rows_to_vehicles(list(reader))
