import io
import re
from typing import Any, Dict, List, Optional, Tuple
import openpyxl
from openpyxl.utils import column_index_from_string

ROMAN_TO_INT = {
    "I": 1, "II": 2, "III": 3, "IV": 4, "V": 5,
    "VI": 6, "VII": 7, "VIII": 8, "IX": 9, "X": 10,
}

STOP_ROW_PATTERNS = re.compile(
    r"^\s*(jumlah\s+total|grand\s+total|total\s+keseluruhan|terbilang\b|harga\s+tersebut)",
    re.IGNORECASE,
)

UNIT_COUNT_RE = re.compile(r"\(\s*(\d+)\s*unit\s*\)", re.IGNORECASE)
CELL_REF_RE = re.compile(r"\$?([A-Za-z]{1,3})\$?(\d+)")


def _norm_header(val: Any) -> str:
    if val is None:
        return ""
    return re.sub(r"\s+", " ", str(val).strip()).upper()


def _to_float(val: Any) -> Optional[float]:
    if val is None or isinstance(val, bool):
        return None
    if isinstance(val, (int, float)):
        return float(val)
    s = str(val).strip()
    if not s or s.startswith("="):
        return None
    s_clean = s.replace("Rp", "").replace("rp", "").replace(" ", "")
    # Handle Indonesian thousand/decimal formatting carefully if plain string
    if re.match(r"^-?\d{1,3}(\.\d{3})+(,\d+)?$", s_clean):
        s_clean = s_clean.replace(".", "").replace(",", ".")
    elif re.match(r"^-?\d{1,3}(,\d{3})+(\.\d+)?$", s_clean):
        s_clean = s_clean.replace(",", "")
    try:
        return float(s_clean)
    except ValueError:
        return None


class SimpleSheetEvaluator:
    """Reads cached values from data_only sheet and falls back to simple arithmetic formula evaluation."""

    def __init__(self, ws_val, ws_f):
        self.ws_val = ws_val
        self.ws_f = ws_f
        self._cache: Dict[Tuple[int, int], Any] = {}
        self._visiting = set()

    def get(self, row: int, col: int) -> Any:
        key = (row, col)
        if key in self._cache:
            return self._cache[key]
        v = self.ws_val.cell(row, col).value
        f = self.ws_f.cell(row, col).value
        if v is not None:
            self._cache[key] = v
            return v
        if isinstance(f, str) and f.startswith("="):
            if key in self._visiting:
                return None
            self._visiting.add(key)
            val = self._eval_formula(f[1:].strip())
            self._visiting.remove(key)
            self._cache[key] = val
            return val
        self._cache[key] = f
        return f

    def _eval_formula(self, expr: str) -> Optional[float]:
        # Support SUM(A1:A10)
        m_sum = re.match(r"^\+?SUM\(\s*\$?([A-Za-z]+)\$?(\d+)\s*:\s*\$?([A-Za-z]+)\$?(\d+)\s*\)$", expr, re.I)
        if m_sum:
            c1 = column_index_from_string(m_sum.group(1).upper())
            r1 = int(m_sum.group(2))
            c2 = column_index_from_string(m_sum.group(3).upper())
            r2 = int(m_sum.group(4))
            total = 0.0
            for rr in range(min(r1, r2), max(r1, r2) + 1):
                for cc in range(min(c1, c2), max(c1, c2) + 1):
                    num = _to_float(self.get(rr, cc))
                    if num is not None:
                        total += num
            return total

        # Support simple arithmetic expressions with cell references (+E8*D8, +D8-H8, 30*2)
        if not re.match(r"^[0-9A-Za-z\$\+\-\*\/\(\)\.\s]+$", expr):
            return None

        def repl(match: re.Match) -> str:
            col_idx = column_index_from_string(match.group(1).upper())
            row_idx = int(match.group(2))
            val = _to_float(self.get(row_idx, col_idx))
            return str(val if val is not None else 0.0)

        substituted = CELL_REF_RE.sub(repl, expr)
        if not re.match(r"^[0-9\+\-\*\/\(\)\.\s]+$", substituted):
            return None
        try:
            return float(eval(substituted, {"__builtins__": {}}, {}))
        except Exception:
            return None


def inspect_rab_sheets(file_bytes: bytes) -> List[str]:
    wb = openpyxl.load_workbook(io.BytesIO(file_bytes), read_only=True, data_only=True)
    names = list(wb.sheetnames)
    wb.close()
    return names


def _score_rab_sheet(ws) -> int:
    score = 0
    max_r = min(15, ws.max_row or 1)
    max_c = min(30, ws.max_column or 1)
    for r in range(1, max_r + 1):
        for c in range(1, max_c + 1):
            txt = _norm_header(ws.cell(r, c).value)
            if not txt:
                continue
            if "URAIAN" in txt or "PEKERJAAN" in txt:
                score += 10
            if "TERMIN" in txt:
                score += 8
            if "VOLUME" in txt or "QTY" in txt:
                score += 4
            if "HARGA" in txt:
                score += 4
    return score


def parse_rab_workbook(file_bytes: bytes, preferred_sheet: Optional[str] = None) -> Dict[str, Any]:
    wb_val = openpyxl.load_workbook(io.BytesIO(file_bytes), data_only=True)
    wb_f = openpyxl.load_workbook(io.BytesIO(file_bytes), data_only=False)

    sheet_names = list(wb_val.sheetnames)
    if preferred_sheet and preferred_sheet in sheet_names:
        target_sheet = preferred_sheet
    else:
        scored = [( _score_rab_sheet(wb_f[s]), idx, s ) for idx, s in enumerate(sheet_names)]
        scored.sort(key=lambda x: (-x[0], x[1]))
        target_sheet = scored[0][2]

    ws_val = wb_val[target_sheet]
    ws_f = wb_f[target_sheet]
    ev = SimpleSheetEvaluator(ws_val, ws_f)

    max_row = ws_f.max_row or 1
    max_col = min(60, ws_f.max_column or 1)

    # 1. Extract RAB Title (top rows before table header)
    rab_title = ""
    header_top_row = 2
    col_no = 1
    col_uraian = 2

    for r in range(1, min(15, max_row + 1)):
        row_texts = [_norm_header(ev.get(r, c)) for c in range(1, min(15, max_col + 1))]
        joined = " | ".join(t for t in row_texts if t)
        if any("URAIAN" in t or "NAMA BARANG" in t or "ITEM PEKERJAAN" in t for t in row_texts):
            header_top_row = r
            for idx, t in enumerate(row_texts, start=1):
                if t in ("NO", "NO."):
                    col_no = idx
                elif "URAIAN" in t or "NAMA BARANG" in t or "ITEM PEKERJAAN" in t:
                    col_uraian = idx
            break
        elif r <= 3 and not rab_title:
            first_non_empty = next((str(ev.get(r, c)).strip() for c in range(1, 8) if ev.get(r, c) is not None and str(ev.get(r, c)).strip()), "")
            if first_non_empty:
                rab_title = re.sub(r"\s+", " ", first_non_empty)

    # 2. Propagate merged cells horizontally across header band (header_top_row .. header_top_row+3)
    header_band_end = min(max_row, header_top_row + 3)
    merged_top_labels: Dict[Tuple[int, int], str] = {}
    for rng in ws_f.merged_cells.ranges:
        if rng.min_row <= header_band_end and rng.max_row >= header_top_row:
            lbl = _norm_header(ev.get(rng.min_row, rng.min_col))
            for rr in range(rng.min_row, rng.max_row + 1):
                for cc in range(rng.min_col, rng.max_col + 1):
                    merged_top_labels[(rr, cc)] = lbl

    def hdr_at(r: int, c: int) -> str:
        direct = _norm_header(ev.get(r, c))
        if direct:
            return direct
        return merged_top_labels.get((r, c), "")

    # 3. Detect Termin blocks and Base (Sesuai Pelaksanaan / RAB Total) columns
    termin_Anchor_cols: List[Tuple[int, int, str]] = []  # (termin_no, start_col, label)
    seen_termins = {}
    for r in range(header_top_row, header_band_end + 1):
        for c in range(col_uraian + 1, max_col + 1):
            raw_cell = _norm_header(ev.get(r, c))
            m = re.search(r"\bTERMIN\s*(?:KE[\-\s]*)?(\d+|[IVX]+)\b", raw_cell)
            if m:
                tok = m.group(1).upper()
                t_no = int(tok) if tok.isdigit() else ROMAN_TO_INT.get(tok, 0)
                if t_no > 0 and t_no not in seen_termins:
                    seen_termins[t_no] = (t_no, c, f"TERMIN {t_no}")
    termin_Anchor_cols = sorted(seen_termins.values(), key=lambda x: x[1])

    first_termin_col = termin_Anchor_cols[0][1] if termin_Anchor_cols else max_col + 1

    # Detect Base columns between col_uraian+1 and first_termin_col-1
    col_sat = None
    col_vol = None
    col_price = None
    col_amount = None

    for c in range(col_uraian + 1, first_termin_col):
        col_headers = " ".join(hdr_at(r, c) for r in range(header_top_row, header_band_end + 1))
        if col_sat is None and re.search(r"\bSAT(\.|UAN)?\b", col_headers):
            col_sat = c
        elif col_vol is None and re.search(r"\b(VOLUME|VOL\.?|QTY|KUANTITAS)\b", col_headers):
            col_vol = c
        elif col_price is None and re.search(r"\bHARGA\b", col_headers):
            col_price = c
        elif col_amount is None and re.search(r"\b(JUMLAH|TOTAL)\b", col_headers):
            col_amount = c

    # Fallback defaults matching standard RAB layout (C=3, D=4, E=5, F=6)
    if col_vol is None:
        col_vol = col_uraian + 2
    if col_sat is None and col_vol > col_uraian + 1:
        col_sat = col_uraian + 1
    if col_price is None:
        col_price = col_vol + 1
    if col_amount is None:
        col_amount = col_price + 1

    # Map sub-columns for each Termin block
    termin_defs: List[Dict[str, Any]] = []
    for idx, (t_no, start_c, t_label) in enumerate(termin_Anchor_cols):
        end_c = termin_Anchor_cols[idx + 1][1] - 1 if idx + 1 < len(termin_Anchor_cols) else max_col
        t_vol = None
        t_price = None
        t_amount = None
        for c in range(start_c, min(end_c + 1, start_c + 6)):
            col_headers = " ".join(hdr_at(r, c) for r in range(header_top_row, header_band_end + 1))
            if t_vol is None and re.search(r"\b(VOLUME|VOL\.?|QTY|KUANTITAS)\b", col_headers):
                t_vol = c
            elif t_price is None and re.search(r"\bHARGA\b", col_headers):
                t_price = c
            elif t_amount is None and re.search(r"\b(JUMLAH|BIAYA|TOTAL)\b", col_headers):
                t_amount = c
        if t_vol is None:
            t_vol = start_c
        termin_defs.append(
            {
                "termin_no": t_no,
                "label": t_label,
                "col_vol": t_vol,
                "col_price": t_price,
                "col_amount": t_amount,
            }
        )

    # If no explicit TERMIN column exists, create single default TERMIN 1 pointing to base volume
    if not termin_defs:
        termin_defs.append(
            {
                "termin_no": 1,
                "label": "TERMIN 1",
                "col_vol": col_vol,
                "col_price": col_price,
                "col_amount": col_amount,
            }
        )

    # 4. Scan data rows below header band
    data_start_row = header_top_row + 1
    for r in range(header_top_row + 1, min(header_top_row + 5, max_row + 1)):
        u_txt = _norm_header(ev.get(r, col_uraian))
        if u_txt in ("", "SATUAN", "BIAYA", "2") or "URAIAN" in u_txt:
            data_start_row = r + 1

    groups: List[Dict[str, Any]] = []
    current_group: Optional[Dict[str, Any]] = None

    for r in range(data_start_row, max_row + 1):
        raw_no = ev.get(r, col_no)
        raw_name = ev.get(r, col_uraian)
        name_str = re.sub(r"\s+", " ", str(raw_name).strip()) if raw_name is not None else ""
        no_str = str(raw_no).strip() if raw_no is not None else ""

        # Check stop row (JUMLAH TOTAL / Terbilang)
        combined_left = f"{no_str} {name_str}".strip()
        if STOP_ROW_PATTERNS.search(combined_left):
            break

        # Skip column-number index row like 1 | 2 | 7 | 8 | 9 | 10
        if not name_str or not re.search(r"[A-Za-z]", name_str):
            continue

        vol_val = _to_float(ev.get(r, col_vol))
        price_val = _to_float(ev.get(r, col_price))
        amt_val = _to_float(ev.get(r, col_amount)) if col_amount else None
        sat_val = str(ev.get(r, col_sat)).strip() if (col_sat and ev.get(r, col_sat) is not None) else ""

        is_section_header = (vol_val is None and price_val is None) or (
            re.match(r"^[A-Z]{1,4}$", no_str) and (vol_val is None or vol_val == 0) and (price_val is None or price_val == 0)
        )

        if is_section_header:
            m_units = UNIT_COUNT_RE.search(name_str)
            expected_units = int(m_units.group(1)) if m_units else None
            clean_name = UNIT_COUNT_RE.sub("", name_str).strip(" -–:()")
            clean_name = re.sub(r"\s+", " ", clean_name).strip()
            current_group = {
                "group_code": no_str if re.match(r"^[A-Za-z0-9\.]{1,5}$", no_str) else "",
                "raw_title": name_str,
                "clean_name": clean_name or name_str,
                "expected_units": expected_units,
                "excel_row": r,
                "items": [],
            }
            groups.append(current_group)
            continue

        # Must be an item row
        if current_group is None:
            current_group = {
                "group_code": "A",
                "raw_title": "UMUM",
                "clean_name": "UMUM",
                "expected_units": None,
                "excel_row": r,
                "items": [],
            }
            groups.append(current_group)

        v_num = vol_val if vol_val is not None else 0.0
        p_num = price_val if price_val is not None else 0.0
        a_num = amt_val if amt_val is not None else round(v_num * p_num, 2)

        termin_qtys: Dict[str, float] = {}
        termin_prices: Dict[str, Optional[float]] = {}
        termin_amounts: Dict[str, Optional[float]] = {}

        for td in termin_defs:
            tk = str(td["termin_no"])
            tq = _to_float(ev.get(r, td["col_vol"]))
            tp = _to_float(ev.get(r, td["col_price"])) if td["col_price"] else None
            ta = _to_float(ev.get(r, td["col_amount"])) if td["col_amount"] else None
            termin_qtys[tk] = tq if tq is not None else 0.0
            termin_prices[tk] = tp
            termin_amounts[tk] = ta if ta is not None else round((tq or 0.0) * (tp if tp is not None else p_num), 2)

        item_no_disp = ""
        if isinstance(raw_no, (int, float)):
            item_no_disp = str(int(raw_no))
        elif no_str and not no_str.startswith("="):
            item_no_disp = no_str
        else:
            item_no_disp = str(len(current_group["items"]) + 1)

        current_group["items"].append(
            {
                "excel_row": r,
                "item_no": item_no_disp,
                "name": name_str,
                "unit": sat_val,
                "total_qty": v_num,
                "unit_price": p_num,
                "total_amount": a_num,
                "termin_qtys": termin_qtys,
                "termin_prices": termin_prices,
                "termin_amounts": termin_amounts,
            }
        )

    # Filter out macro-category headers that had 0 items directly underneath (e.g. 'I | MOTOR PATROLI/PATWAL')
    active_groups = [g for g in groups if len(g["items"]) > 0]

    # Determine auto-readiness per termin
    termin_summary: Dict[str, Dict[str, Any]] = {}
    for td in termin_defs:
        tk = str(td["termin_no"])
        total_t_qty = sum(it["termin_qtys"].get(tk, 0.0) for g in active_groups for it in g["items"])
        total_t_amt = sum(
            it["termin_qtys"].get(tk, 0.0) * it["unit_price"] for g in active_groups for it in g["items"]
        )
        non_zero_items = sum(1 for g in active_groups for it in g["items"] if it["termin_qtys"].get(tk, 0.0) > 0)
        auto_ready = total_t_qty > 0 and non_zero_items > 0
        termin_summary[tk] = {
            "termin_no": td["termin_no"],
            "label": td["label"],
            "auto_ready": auto_ready,
            "ready": auto_ready,
            "total_qty": total_t_qty,
            "total_amount": total_t_amt,
            "non_zero_items": non_zero_items,
        }

    wb_val.close()
    wb_f.close()

    return {
        "sheet_name": target_sheet,
        "available_sheets": sheet_names,
        "rab_title": rab_title or f"RAB {target_sheet}",
        "termin_count": len(termin_defs),
        "termin_summary": termin_summary,
        "groups": active_groups,
    }
