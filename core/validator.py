import math
from typing import Any, Dict, List


def _is_int_qty(val: float) -> bool:
    return abs(val - round(val)) < 1e-6


def validate_project(project: Dict[str, Any], target_termin: int = 0) -> Dict[str, Any]:
    """
    Validates a full project structure (groups, items, vehicles, termin_meta, allocations).
    If target_termin > 0, also validates allocation completeness for that specific termin.
    Returns {valid: bool, can_export_termin: Dict[str, bool], errors: [...], warnings: [...], stats: {...}}
    """
    errors: List[Dict[str, Any]] = []
    warnings: List[Dict[str, Any]] = []

    groups = project.get("groups", [])
    items = project.get("items", [])
    vehicles = project.get("vehicles", [])
    allocations = project.get("allocations", [])
    termin_count = int(project.get("termin_count", 0))
    termin_meta: Dict[str, Dict[str, Any]] = project.get("termin_meta", {})

    if not groups or not items:
        errors.append(
            {
                "code": "NO_RAB",
                "scope": "rab",
                "message": "File RAB belum diupload atau tidak ada item pekerjaan yang terbaca.",
            }
        )

    if not vehicles:
        errors.append(
            {
                "code": "NO_VEHICLES",
                "scope": "vehicles",
                "message": "Daftar kendaraan & plat nomor belum diupload atau masih kosong.",
            }
        )

    # 1. Duplicate plate numbers check
    seen_plates: Dict[str, List[str]] = {}
    vehicles_by_norm: Dict[str, List[Dict[str, Any]]] = {}
    for v in vehicles:
        p_key = v["plate_number"].strip().upper()
        seen_plates.setdefault(p_key, []).append(v["raw_type"])
        vehicles_by_norm.setdefault(v["norm_type"], []).append(v)

    for p_key, types in seen_plates.items():
        if len(types) > 1:
            errors.append(
                {
                    "code": "DUPLICATE_PLATE",
                    "scope": "vehicles",
                    "plate": p_key,
                    "message": f"Plat nomor '{p_key}' tercatat ganda ({len(types)} kali) pada daftar kendaraan.",
                }
            )

    # 2. Group <-> Vehicle mapping & prefix validation (supports 1-to-many vehicle types per RAB group)
    group_by_id = {g["id"]: g for g in groups}
    mapped_norms_used: Dict[str, str] = {}
    seen_prefixes: Dict[str, str] = {}

    for g in groups:
        m_norms = [x.strip() for x in (g.get("mapped_vehicle_types") or []) if x and x.strip()]
        if not m_norms and (g.get("mapped_vehicle_type") or "").strip():
            m_norms = [g["mapped_vehicle_type"].strip()]
        valid_m_norms = [n for n in m_norms if n in vehicles_by_norm]
        user_approved = bool(g.get("user_approved", False))
        pref = (g.get("prefix") or "").strip()

        if not pref:
            errors.append(
                {
                    "code": "EMPTY_PREFIX",
                    "scope": "mapping",
                    "group_id": g["id"],
                    "message": f"Prefix kode No PO/Sheet untuk grup '{g['raw_title']}' belum diisi.",
                }
            )
        else:
            if any(ch in pref for ch in r':\/?*[]'):
                errors.append(
                    {
                        "code": "INVALID_PREFIX_CHARS",
                        "scope": "mapping",
                        "group_id": g["id"],
                        "message": f"Prefix '{pref}' mengandung karakter yang tidak diizinkan oleh nama sheet Excel (: \\ / ? * [ ]).",
                    }
                )
            seen_prefixes[pref] = g["raw_title"]

        if not valid_m_norms:
            if vehicles:
                errors.append(
                    {
                        "code": "UNMAPPED_RAB_GROUP",
                        "scope": "mapping",
                        "group_id": g["id"],
                        "message": f"Grup RAB '{g['raw_title']}' belum terhubung ke tipe motor mana pun pada Daftar Kendaraan.",
                    }
                )
        else:
            v_list: List[Dict[str, Any]] = []
            raw_type_names: List[str] = []
            for nv in valid_m_norms:
                if nv in mapped_norms_used:
                    errors.append(
                        {
                            "code": "DUPLICATE_VEHICLE_TYPE_MAPPING",
                            "scope": "mapping",
                            "group_id": g["id"],
                            "message": (
                                f"Tipe kendaraan '{vehicles_by_norm[nv][0]['raw_type']}' terpasang ganda di "
                                f"grup '{mapped_norms_used[nv]}' dan '{g['raw_title']}'. Satu tipe motor hanya boleh masuk ke 1 grup RAB."
                            ),
                        }
                    )
                else:
                    mapped_norms_used[nv] = g["raw_title"]
                v_list.extend(vehicles_by_norm[nv])
                raw_type_names.append(vehicles_by_norm[nv][0]["raw_type"])

            # Check mixed vehicle types under 1 RAB group -> requires explicit human validation!
            if len(valid_m_norms) > 1:
                joined_types = ", ".join(raw_type_names)
                if not user_approved:
                    errors.append(
                        {
                            "code": "MIXED_VEHICLE_TYPES_UNAPPROVED",
                            "scope": "mapping",
                            "group_id": g["id"],
                            "message": (
                                f"Perlu Validasi User: Grup RAB '{g['raw_title']}' menggabungkan {len(valid_m_norms)} tipe motor berbeda "
                                f"({joined_types}, total {len(v_list)} unit). Centang 'Setujui / Validasi User' pada tabel Mapping jika Anda mengizinkan pemrosesan ini."
                            ),
                        }
                    )
                else:
                    warnings.append(
                        {
                            "code": "MIXED_VEHICLE_TYPES_APPROVED",
                            "scope": "mapping",
                            "group_id": g["id"],
                            "message": (
                                f"Grup RAB '{g['raw_title']}' menggabungkan {len(valid_m_norms)} tipe motor berbeda "
                                f"({joined_types}, total {len(v_list)} unit) — sudah disetujui oleh user."
                            ),
                        }
                    )

            exp_u = g.get("expected_units")
            if exp_u is not None and len(v_list) != exp_u:
                if not user_approved:
                    errors.append(
                        {
                            "code": "UNIT_COUNT_MISMATCH",
                            "scope": "mapping",
                            "group_id": g["id"],
                            "message": (
                                f"Jumlah unit plat untuk '{g['raw_title']}' di Daftar Kendaraan ada {len(v_list)} unit, "
                                f"berbeda dengan keterangan RAB ({exp_u} Unit). Perbaiki daftar/mapping atau centang 'Setujui / Validasi User' jika tetap ingin diproses."
                            ),
                        }
                    )
                else:
                    warnings.append(
                        {
                            "code": "UNIT_COUNT_MISMATCH_APPROVED",
                            "scope": "mapping",
                            "group_id": g["id"],
                            "message": (
                                f"Jumlah unit plat untuk '{g['raw_title']}' ({len(v_list)} unit vs {exp_u} Unit di RAB) "
                                f"— sudah disetujui oleh user untuk tetap diproses."
                            ),
                        }
                    )

            # Check sheet name length <= 31 chars
            for v in v_list:
                sname = f"{pref}-{v['plate_number']}"
                if len(sname) > 31:
                    errors.append(
                        {
                            "code": "SHEET_NAME_TOO_LONG",
                            "scope": "mapping",
                            "group_id": g["id"],
                            "message": f"Nama sheet '{sname}' ({len(sname)} karakter) melebihi batas Excel 31 karakter. Perpendek prefix '{pref}'.",
                        }
                    )
                    break

    # Check if any vehicle type in Daftar Kendaraan is completely unreferenced by RAB
    for nv, v_list in vehicles_by_norm.items():
        if groups and nv not in mapped_norms_used:
            raw_sample = v_list[0]["raw_type"]
            warnings.append(
                {
                    "code": "UNMAPPED_VEHICLE_TYPE",
                    "scope": "mapping",
                    "message": f"Tipe kendaraan '{raw_sample}' ({len(v_list)} plat) ada di Daftar Kendaraan tetapi tidak terhubung ke grup RAB mana pun.",
                }
            )

    # 3. Termin readiness & RAB Item quantity/price checks
    ready_termins = [
        t_no
        for t_no in range(1, termin_count + 1)
        if termin_meta.get(str(t_no), {}).get("ready", False)
    ]
    all_termins_ready = termin_count > 0 and len(ready_termins) == termin_count

    if items and not ready_termins:
        errors.append(
            {
                "code": "NO_READY_TERMIN",
                "scope": "termin",
                "message": "Belum ada termin yang berstatus Ready (terisi volume > 0).",
            }
        )

    for it in items:
        g = group_by_id.get(it["group_id"], {})
        g_label = g.get("clean_name", "Grup")
        row_ref = f"Baris Excel {it['excel_row']} ({g_label} - {it['name']})"

        total_qty = float(it["total_qty"])
        unit_price = float(it["unit_price"])
        total_amt = float(it["total_amount"])

        if total_qty < 0 or not _is_int_qty(total_qty):
            errors.append(
                {
                    "code": "INVALID_TOTAL_QTY",
                    "scope": "rab",
                    "item_id": it["id"],
                    "excel_row": it["excel_row"],
                    "message": f"{row_ref}: Volume total RAB ({total_qty}) harus berupa bilangan bulat non-negatif.",
                }
            )

        if unit_price < 0:
            errors.append(
                {
                    "code": "NEGATIVE_PRICE",
                    "scope": "rab",
                    "item_id": it["id"],
                    "excel_row": it["excel_row"],
                    "message": f"{row_ref}: Harga satuan tidak boleh negatif ({unit_price:,.0f}).",
                }
            )

        expected_amt = round(total_qty * unit_price, 2)
        if abs(expected_amt - round(total_amt, 2)) > 1.0:
            errors.append(
                {
                    "code": "RAB_AMOUNT_MISMATCH",
                    "scope": "rab",
                    "item_id": it["id"],
                    "excel_row": it["excel_row"],
                    "message": (
                        f"{row_ref}: Jumlah biaya RAB (Rp {total_amt:,.0f}) tidak cocok dengan "
                        f"Volume × Harga Satuan ({total_qty:g} × Rp {unit_price:,.0f} = Rp {expected_amt:,.0f})."
                    ),
                }
            )

        cum_ready_qty = 0.0
        for t_no in ready_termins:
            tk = str(t_no)
            tq = float(it["termin_qtys"].get(tk, 0.0))
            if tq < 0 or not _is_int_qty(tq):
                errors.append(
                    {
                        "code": "INVALID_TERMIN_QTY",
                        "scope": "rab",
                        "item_id": it["id"],
                        "excel_row": it["excel_row"],
                        "termin_no": t_no,
                        "message": f"{row_ref}: Volume Termin {t_no} ({tq}) harus bilangan bulat >= 0.",
                    }
                )
            cum_ready_qty += tq

            tp = it.get("termin_prices", {}).get(tk)
            if tp is not None and tp > 0 and abs(float(tp) - unit_price) > 1.0:
                errors.append(
                    {
                        "code": "TERMIN_PRICE_MISMATCH",
                        "scope": "rab",
                        "item_id": it["id"],
                        "excel_row": it["excel_row"],
                        "termin_no": t_no,
                        "message": (
                            f"{row_ref}: Harga satuan Termin {t_no} (Rp {float(tp):,.0f}) berbeda dari "
                            f"Harga Satuan RAB utama (Rp {unit_price:,.0f})."
                        ),
                    }
                )

        if cum_ready_qty - total_qty > 1e-6:
            errors.append(
                {
                    "code": "TERMIN_EXCEEDS_RAB",
                    "scope": "rab",
                    "item_id": it["id"],
                    "excel_row": it["excel_row"],
                    "message": (
                        f"{row_ref}: Total volume termin aktif ({cum_ready_qty:g}) MELEBIHI "
                        f"Volume RAB ({total_qty:g})."
                    ),
                }
            )
        elif all_termins_ready and abs(cum_ready_qty - total_qty) > 1e-6:
            errors.append(
                {
                    "code": "TERMIN_SUM_NOT_EQUAL_RAB",
                    "scope": "rab",
                    "item_id": it["id"],
                    "excel_row": it["excel_row"],
                    "message": (
                        f"{row_ref}: Seluruh termin sudah aktif tetapi jumlah volume termin ({cum_ready_qty:g}) "
                        f"belum sama dengan Volume RAB ({total_qty:g})."
                    ),
                }
            )

    # 4. Allocation quota & zero-plate checks per Ready termin
    alloc_by_termin_item: Dict[tuple, int] = {}
    alloc_by_termin_vehicle: Dict[tuple, float] = {}
    item_price_map = {it["id"]: float(it["unit_price"]) for it in items}

    for al in allocations:
        t_no = int(al["termin_no"])
        qty = int(al["qty"])
        if qty <= 0:
            continue
        iid = int(al["rab_item_id"])
        vid = int(al["vehicle_id"])
        alloc_by_termin_item[(t_no, iid)] = alloc_by_termin_item.get((t_no, iid), 0) + qty
        alloc_by_termin_vehicle[(t_no, vid)] = alloc_by_termin_vehicle.get((t_no, vid), 0.0) + qty * item_price_map.get(iid, 0.0)

    can_export_termin: Dict[str, bool] = {}
    base_has_blocking_errors = len(errors) > 0

    for t_no in range(1, termin_count + 1):
        tk = str(t_no)
        is_ready = termin_meta.get(tk, {}).get("ready", False)
        if not is_ready:
            can_export_termin[tk] = False
            continue

        termin_alloc_mismatch = False
        for it in items:
            expected_q = int(round(float(it["termin_qtys"].get(tk, 0.0))))
            actual_q = alloc_by_termin_item.get((t_no, it["id"]), 0)
            if expected_q != actual_q:
                termin_alloc_mismatch = True
                if target_termin in (0, t_no):
                    g = group_by_id.get(it["group_id"], {})
                    errors.append(
                        {
                            "code": "ALLOCATION_QUOTA_MISMATCH",
                            "scope": "allocation",
                            "termin_no": t_no,
                            "item_id": it["id"],
                            "message": (
                                f"Termin {t_no} - {g.get('clean_name', '')} '{it['name']}': "
                                f"Alokasi ke plat ({actual_q}) belum sesuai dengan kuota RAB Termin {t_no} ({expected_q})."
                            ),
                        }
                    )

        # Check mapped vehicles with Rp 0 in this ready termin
        for g in groups:
            m_norms = [x.strip() for x in (g.get("mapped_vehicle_types") or []) if x and x.strip()]
            if not m_norms and (g.get("mapped_vehicle_type") or "").strip():
                m_norms = [g["mapped_vehicle_type"].strip()]
            for nv in m_norms:
                for v in vehicles_by_norm.get(nv, []):
                    v_total = alloc_by_termin_vehicle.get((t_no, v["id"]), 0.0)
                    if v_total <= 0:
                        warnings.append(
                            {
                                "code": "ZERO_AMOUNT_VEHICLE",
                                "scope": "allocation",
                                "termin_no": t_no,
                                "vehicle_id": v["id"],
                                "message": (
                                    f"Termin {t_no}: Kendaraan {v['raw_type']} plat '{v['plate_number']}' "
                                    f"memiliki total tagihan Rp 0 (tidak mendapat item pekerjaan)."
                                ),
                            }
                        )

        can_export_termin[tk] = (not base_has_blocking_errors) and (not termin_alloc_mismatch)

    return {
        "valid": len(errors) == 0,
        "all_termins_ready": all_termins_ready,
        "ready_termins": ready_termins,
        "can_export_termin": can_export_termin,
        "errors": errors,
        "warnings": warnings,
    }
