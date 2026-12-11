import io
import re
from datetime import date, datetime
from typing import Any, Dict, List, Optional, Tuple

import openpyxl
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side

ACCENT_RED = "C0392B"
WHITE = "FFFFFF"
ACCOUNTING_FMT = '_-* #,##0_-;\\-* #,##0_-;_-* "-"_-;_-@_-'


def _parse_invoice_date(date_str: str, date_format: str) -> Tuple[Any, str]:
    """
    Parses user date input into a Python `date` + Excel number_format.
    Supports 'mm-yyyy' (default) and 'dd-mm-yyyy' (as well as ISO yyyy-mm-dd / yyyy-mm).
    Falls back to literal text if unparseable.
    """
    fmt_mode = (date_format or "mm-yyyy").strip().lower()
    excel_fmt = "dd-mm-yyyy" if fmt_mode == "dd-mm-yyyy" else "mm-yyyy"
    raw = (date_str or "").strip()
    if not raw:
        return date.today(), excel_fmt

    patterns = [
        ("%d-%m-%Y", False),
        ("%d/%m/%Y", False),
        ("%Y-%m-%d", False),
        ("%m-%Y", True),
        ("%m/%Y", True),
        ("%Y-%m", True),
    ]
    for pat, is_month_only in patterns:
        try:
            dt = datetime.strptime(raw, pat)
            if is_month_only:
                return date(dt.year, dt.month, 1), excel_fmt
            return dt.date(), excel_fmt
        except ValueError:
            continue

    return raw, "@"


def _sanitize_sheet_name(name: str, used_names: set) -> str:
    clean = re.sub(r"[:\\/?*\[\]]", "-", name).strip(" '")
    if not clean:
        clean = "INV"
    base = clean[:31]
    candidate = base
    idx = 2
    while candidate.upper() in used_names:
        suffix = f"-{idx}"
        candidate = f"{base[: 31 - len(suffix)]}{suffix}"
        idx += 1
    used_names.add(candidate.upper())
    return candidate


def _quote_sheet_ref(sheet_name: str) -> str:
    escaped = sheet_name.replace("'", "''")
    return f"'{escaped}'"


def export_termin_excel(
    project: Dict[str, Any],
    termin_no: int,
    filter_group_ids: Optional[List[int]] = None,
) -> Tuple[bytes, str]:
    """
    Generates an Excel (.xlsx) workbook for `termin_no`:
      - Sheet 1: 'Rekap Invoice' (vehicle rows linked to each sheet's TOTAL + summary table per Tipe Kendaraan + signature)
      - Sheet 2..N: 1 sheet per vehicle (<PREFIX>-<PLATE>) matching contoh invoice.xlsx layout & live Excel formulas.
    Returns (xlsx_bytes, suggested_filename).
    """
    tk = str(termin_no)
    t_meta = project.get("termin_meta", {}).get(tk, {})

    company_name = project.get("company_name") or ""
    company_address = project.get("company_address") or ""
    signer_greeting = project.get("signer_greeting") or "Hormat Kami,"
    signer_name = project.get("signer_name") or ""
    tax_note = project.get("tax_note") if project.get("tax_note") is not None else "* harga sudah termasuk pajak"
    client_name = project.get("client_name") or ""
    client_address = project.get("client_address") or ""
    invoice_heading = project.get("invoice_heading") or "INVOICE"
    po_label = project.get("po_label") or "No PO"

    rekap_title = t_meta.get("rekap_title") or f"Rekap {project.get('name', '')} (Termin {termin_no})"
    date_str = t_meta.get("invoice_date") or datetime.now().strftime("%m-%Y")
    date_format = t_meta.get("date_format") or "mm-yyyy"
    discount_percent = float(t_meta.get("discount_percent") or 0.0)

    date_val, excel_date_fmt = _parse_invoice_date(date_str, date_format)

    groups = list(project.get("groups", []))
    if filter_group_ids:
        allowed_gids = set(int(g) for g in filter_group_ids)
        groups = [g for g in groups if g["id"] in allowed_gids]

    items_by_id = {it["id"]: it for it in project.get("items", [])}
    vehicles_by_norm: Dict[str, List[Dict[str, Any]]] = {}
    for v in project.get("vehicles", []):
        vehicles_by_norm.setdefault(v["norm_type"], []).append(v)

    # Index allocations for this termin: vehicle_id -> list of (sort_order, item, qty)
    allocs_for_vehicle: Dict[int, List[Tuple[int, Dict[str, Any], int]]] = {}
    for al in project.get("allocations", []):
        if int(al["termin_no"]) != int(termin_no):
            continue
        q = int(al["qty"])
        if q <= 0:
            continue
        it = items_by_id.get(int(al["rab_item_id"]))
        if not it:
            continue
        allocs_for_vehicle.setdefault(int(al["vehicle_id"]), []).append((int(it["sort_order"]), it, q))

    for vid in allocs_for_vehicle:
        allocs_for_vehicle[vid].sort(key=lambda x: x[0])

    # Styles
    thin = Side(border_style="thin", color="000000")
    border_all = Border(left=thin, right=thin, top=thin, bottom=thin)
    border_bottom = Border(bottom=thin)

    fill_red = PatternFill(fill_type="solid", start_color=ACCENT_RED, end_color=ACCENT_RED)

    font_hdr_white = Font(name="Arial", size=10, bold=True, color=WHITE)
    font_rekap_title = Font(name="Arial", size=11, bold=True, color="000000")
    font_body = Font(name="Arial", size=10, bold=False, color="000000")
    font_bold = Font(name="Arial", size=10, bold=True, color="000000")
    font_total_label = Font(name="Arial", size=11, bold=True, color="000000")
    font_inv_heading = Font(name="Calibri", size=24, bold=True, color="000000")
    font_company = Font(name="Arial", size=18, bold=True, color=ACCENT_RED)
    font_comp_addr = Font(name="Arial", size=11, bold=False, color="000000")

    align_center = Alignment(horizontal="center", vertical="center")
    align_left = Alignment(horizontal="left", vertical="center")
    align_right = Alignment(horizontal="right", vertical="center")

    wb = openpyxl.Workbook()
    ws_rekap = wb.active
    ws_rekap.title = "Rekap Invoice"
    used_sheet_names = {"REKAP INVOICE"}

    # Prepare ordered vehicle plan across groups
    vehicle_plan: List[Dict[str, Any]] = []
    distinct_display_types: List[str] = []

    for g in groups:
        m_norms = [x.strip() for x in (g.get("mapped_vehicle_types") or []) if x and x.strip()]
        if not m_norms and (g.get("mapped_vehicle_type") or "").strip():
            m_norms = [g["mapped_vehicle_type"].strip()]
        prefix = (g.get("prefix") or "INV").strip()
        disp_type = (g.get("display_vehicle_type") or "").strip()
        use_raw = bool(g.get("use_raw_vehicle_type", False))
        g_vehicles = []
        for nv in m_norms:
            g_vehicles.extend(vehicles_by_norm.get(nv, []))
        g_vehicles.sort(key=lambda v: (v.get("sort_order", 0), v["id"]))
        if not g_vehicles:
            continue

        for v in g_vehicles:
            v_disp_type = v["raw_type"] if use_raw else (disp_type or v["raw_type"])
            if v_disp_type not in distinct_display_types:
                distinct_display_types.append(v_disp_type)

            raw_sname = f"{prefix}-{v['plate_number']}"
            sname = _sanitize_sheet_name(raw_sname, used_sheet_names)
            v_items = allocs_for_vehicle.get(v["id"], [])
            item_rows_count = max(1, len(v_items))
            last_item_row = 10 + item_rows_count
            sub_total_row = last_item_row + 1
            disc_row = sub_total_row + 1
            total_row = disc_row + 1

            vehicle_plan.append(
                {
                    "vehicle": v,
                    "prefix": prefix,
                    "sheet_name": sname,
                    "display_type": v_disp_type,
                    "items": v_items,
                    "last_item_row": last_item_row,
                    "sub_total_row": sub_total_row,
                    "disc_row": disc_row,
                    "total_row": total_row,
                }
            )

    # -------------------------------------------------------------------------
    # 1. Build Sheet 1: Rekap Invoice
    # -------------------------------------------------------------------------
    rekap_widths = {"A": 7.5, "B": 21.0, "C": 14.5, "D": 18.5, "E": 22.0, "F": 19.0}
    for col_letter, width in rekap_widths.items():
        ws_rekap.column_dimensions[col_letter].width = width

    ws_rekap.page_setup.orientation = ws_rekap.ORIENTATION_PORTRAIT
    ws_rekap.page_setup.paperSize = ws_rekap.PAPERSIZE_A4
    ws_rekap.sheet_properties.pageSetUpPr.fitToPage = True
    ws_rekap.page_setup.fitToWidth = 1
    ws_rekap.page_setup.fitToHeight = 0

    ws_rekap.merge_cells("A1:F1")
    ws_rekap["A1"] = rekap_title
    ws_rekap["A1"].font = font_rekap_title
    ws_rekap["A1"].alignment = align_center
    ws_rekap.row_dimensions[1].height = 24
    for col_idx in range(1, 7):
        ws_rekap.cell(1, col_idx).border = border_bottom

    rekap_headers = ["No", po_label, "Tanggal", "No Kendaraan", "Tipe Kendaraan", "Jumlah (Rp.)"]
    ws_rekap.row_dimensions[2].height = 22
    for col_idx, h_text in enumerate(rekap_headers, start=1):
        c = ws_rekap.cell(2, col_idx, h_text)
        c.font = font_hdr_white
        c.fill = fill_red
        c.alignment = align_center
        c.border = border_all

    n_veh = len(vehicle_plan)
    for idx, vp in enumerate(vehicle_plan):
        r = 3 + idx
        sref = _quote_sheet_ref(vp["sheet_name"])

        c_no = ws_rekap.cell(r, 1, f"=ROW()-2")
        c_no.font = font_body
        c_no.alignment = align_center
        c_no.border = border_all

        c_po = ws_rekap.cell(r, 2, vp["sheet_name"])
        c_po.font = font_body
        c_po.alignment = align_left
        c_po.border = border_all

        c_dt = ws_rekap.cell(r, 3, f"={sref}!B5")
        c_dt.font = font_body
        c_dt.number_format = excel_date_fmt
        c_dt.alignment = align_center
        c_dt.border = border_all

        c_plat = ws_rekap.cell(r, 4, f"={sref}!D6")
        c_plat.font = font_body
        c_plat.alignment = align_left
        c_plat.border = border_all

        c_tipe = ws_rekap.cell(r, 5, vp["display_type"])
        c_tipe.font = font_body
        c_tipe.alignment = align_left
        c_tipe.border = border_all

        c_jml = ws_rekap.cell(r, 6, f"={sref}!D{vp['total_row']}")
        c_jml.font = font_body
        c_jml.number_format = ACCOUNTING_FMT
        c_jml.border = border_all

    r_grand = 3 + n_veh
    if n_veh > 0:
        c_tot_lbl = ws_rekap.cell(r_grand, 5, "TOTAL")
        c_tot_lbl.font = font_bold
        c_tot_lbl.alignment = align_center
        c_tot_lbl.border = border_all

        c_tot_val = ws_rekap.cell(r_grand, 6, f"=SUM(F3:F{2 + n_veh})")
        c_tot_val.font = font_bold
        c_tot_val.number_format = ACCOUNTING_FMT
        c_tot_val.border = border_all

        # Sub-table summary by Tipe Kendaraan
        r_sub_hdr = r_grand + 2
        sub_headers = [(2, "Tipe Kendaraan"), (3, "Unit"), (4, "Jumlah (Rp.)")]
        ws_rekap.row_dimensions[r_sub_hdr].height = 20
        for col_idx, text in sub_headers:
            sc = ws_rekap.cell(r_sub_hdr, col_idx, text)
            sc.font = font_hdr_white
            sc.fill = fill_red
            sc.alignment = align_center
            sc.border = border_all

        for s_idx, dtype in enumerate(distinct_display_types):
            rs = r_sub_hdr + 1 + s_idx
            cb = ws_rekap.cell(rs, 2, dtype)
            cb.font = font_body
            cb.alignment = align_left
            cb.border = border_all

            cc = ws_rekap.cell(rs, 3, f"=COUNTIF($E$3:$E${2 + n_veh},B{rs})")
            cc.font = font_body
            cc.alignment = align_center
            cc.border = border_all

            cd = ws_rekap.cell(rs, 4, f"=SUMIF($E$3:$E${2 + n_veh},B{rs},$F$3:$F${2 + n_veh})")
            cd.font = font_body
            cd.number_format = ACCOUNTING_FMT
            cd.border = border_all

        r_sig_start = r_sub_hdr + len(distinct_display_types) + 2
    else:
        r_sig_start = 5

    ws_rekap.merge_cells(start_row=r_sig_start, start_column=5, end_row=r_sig_start, end_column=6)
    c_rg = ws_rekap.cell(r_sig_start, 5, signer_greeting)
    c_rg.font = font_body
    c_rg.alignment = align_center

    ws_rekap.merge_cells(start_row=r_sig_start + 3, start_column=5, end_row=r_sig_start + 3, end_column=6)
    c_rs = ws_rekap.cell(r_sig_start + 3, 5, signer_name)
    c_rs.font = font_bold
    c_rs.alignment = align_center

    # -------------------------------------------------------------------------
    # 2. Build Individual Vehicle Invoice Sheets
    # -------------------------------------------------------------------------
    inv_widths = {"A": 8.5, "B": 34.5, "C": 20.5, "D": 35.0}

    for vp in vehicle_plan:
        ws = wb.create_sheet(title=vp["sheet_name"])
        for col_letter, width in inv_widths.items():
            ws.column_dimensions[col_letter].width = width

        ws.page_setup.orientation = ws.ORIENTATION_PORTRAIT
        ws.page_setup.paperSize = ws.PAPERSIZE_A4
        ws.sheet_properties.pageSetUpPr.fitToPage = True
        ws.page_setup.fitToWidth = 1
        ws.page_setup.fitToHeight = 1

        # Header Band
        ws.row_dimensions[1].height = 30
        ws["A1"] = invoice_heading
        ws["A1"].font = font_inv_heading
        ws["A1"].alignment = Alignment(vertical="center")

        ws.merge_cells("C1:D1")
        ws["C1"] = company_name
        ws["C1"].font = font_company
        ws["C1"].alignment = align_center

        ws.merge_cells("C2:D2")
        ws["C2"] = company_address
        ws["C2"].font = font_comp_addr
        ws["C2"].alignment = align_center
        ws["C2"].border = border_bottom
        ws["D2"].border = border_bottom

        # Metadata Rows 4..7
        ws["A4"] = po_label
        ws["A4"].font = font_bold
        ws["B4"] = f'="{vp["prefix"]}-"&D6'
        ws["B4"].font = font_body

        ws["C4"] = "Kepada Yth"
        ws["C4"].font = font_bold
        ws["D4"] = client_name
        ws["D4"].font = font_body

        ws["A5"] = "Tanggal"
        ws["A5"].font = font_bold
        ws["B5"] = date_val
        ws["B5"].font = font_body
        ws["B5"].number_format = excel_date_fmt
        ws["B5"].alignment = align_left

        ws["C5"] = "Alamat"
        ws["C5"].font = font_bold
        ws["D5"] = client_address
        ws["D5"].font = font_body

        ws["C6"] = "No Kendaraan"
        ws["C6"].font = font_bold
        ws["D6"] = vp["vehicle"]["plate_number"]
        ws["D6"].font = font_body

        ws["C7"] = "Tipe Kendaraan"
        ws["C7"].font = font_bold
        ws["D7"] = vp["display_type"]
        ws["D7"].font = font_body

        ws.merge_cells("B8:C8")

        # Items Table Header Row 10
        ws.row_dimensions[10].height = 22
        item_headers = ["Qty", "Nama Barang", "Harga Satuan (Rp.)", "Jumlah (Rp.)"]
        for col_idx, text in enumerate(item_headers, start=1):
            hc = ws.cell(10, col_idx, text)
            hc.font = font_hdr_white
            hc.fill = fill_red
            hc.alignment = align_center
            hc.border = border_all

        # Item Data Rows 11..last_item_row
        if vp["items"]:
            for idx_it, (_, it, qty) in enumerate(vp["items"]):
                ri = 11 + idx_it
                ca = ws.cell(ri, 1, int(qty))
                ca.font = font_body
                ca.alignment = align_right
                ca.border = border_all

                cb = ws.cell(ri, 2, it["name"])
                cb.font = font_body
                cb.alignment = align_left
                cb.border = border_all

                cc = ws.cell(ri, 3, float(it["unit_price"]))
                cc.font = font_body
                cc.number_format = ACCOUNTING_FMT
                cc.border = border_all

                cd = ws.cell(ri, 4, f"=A{ri}*C{ri}")
                cd.font = font_body
                cd.number_format = ACCOUNTING_FMT
                cd.border = border_all
        else:
            for col_idx in range(1, 5):
                ec = ws.cell(11, col_idx, None)
                ec.font = font_body
                ec.border = border_all

        # Sub Total, Disc %, TOTAL
        r_sub = vp["sub_total_row"]
        r_disc = vp["disc_row"]
        r_tot = vp["total_row"]
        last_ir = vp["last_item_row"]

        ws.cell(r_sub, 1, tax_note).font = font_body

        c_sub_lbl = ws.cell(r_sub, 3, "Sub Total")
        c_sub_lbl.font = font_bold
        c_sub_lbl.border = border_all

        c_sub_val = ws.cell(r_sub, 4, f"=SUM(D11:D{last_ir})")
        c_sub_val.font = font_body
        c_sub_val.number_format = ACCOUNTING_FMT
        c_sub_val.border = border_all

        disc_label = f"Disc {discount_percent:g}%" if discount_percent > 0 else "Disc %"
        c_disc_lbl = ws.cell(r_disc, 3, disc_label)
        c_disc_lbl.font = font_bold
        c_disc_lbl.border = border_all

        c_disc_val = ws.cell(
            r_disc,
            4,
            f"=ROUND(D{r_sub}*{discount_percent}/100,0)" if discount_percent > 0 else None,
        )
        c_disc_val.font = font_body
        c_disc_val.number_format = ACCOUNTING_FMT
        c_disc_val.border = border_all

        c_tot_lbl = ws.cell(r_tot, 3, "TOTAL")
        c_tot_lbl.font = font_total_label
        c_tot_lbl.border = border_all

        c_tot_val = ws.cell(r_tot, 4, f"=D{r_sub}-D{r_disc}")
        c_tot_val.font = font_bold
        c_tot_val.number_format = ACCOUNTING_FMT
        c_tot_val.border = border_all

        # Signature block
        r_greet = r_tot + 3
        r_sign = r_greet + 3
        ws.merge_cells(start_row=r_greet, start_column=3, end_row=r_greet, end_column=4)
        cg = ws.cell(r_greet, 3, signer_greeting)
        cg.font = font_body
        cg.alignment = align_center

        ws.merge_cells(start_row=r_sign, start_column=3, end_row=r_sign, end_column=4)
        cs = ws.cell(r_sign, 3, signer_name)
        cs.font = font_bold
        cs.alignment = align_center

    buf = io.BytesIO()
    wb.save(buf)
    wb.close()

    safe_proj = re.sub(r"[^A-Za-z0-9_\-]+", "_", project.get("name") or "Invoice").strip("_")[:40]
    filename = f"Invoice_Termin_{termin_no}_{safe_proj}.xlsx"
    return buf.getvalue(), filename
