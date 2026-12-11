import json
import re
from datetime import datetime
from typing import Any, Dict, List, Optional

from .database import Database, now_iso
from .distributor import compute_termin_allocations
from .rab_parser import parse_rab_workbook
from .validator import validate_project
from .vehicle_parser import (
    match_rab_groups_to_vehicle_types,
    normalize_vehicle_type,
    parse_vehicle_file,
    parse_vehicle_text,
    suggest_prefix,
)


def _norm_item_name(s: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^a-zA-Z0-9]+", " ", str(s or "")).strip().lower())


def default_month_year_str() -> str:
    return datetime.now().strftime("%m-%Y")


class ProjectService:
    def __init__(self, db: Database):
        self.db = db

    def get_project_with_validation(self, project_id: int) -> Optional[Dict[str, Any]]:
        proj = self.db.get_project_full(project_id)
        if not proj:
            return None
        proj["validation"] = validate_project(proj)
        return proj

    def update_project_settings(self, project_id: int, payload: Dict[str, Any]) -> Dict[str, Any]:
        allowed = [
            "name",
            "company_name",
            "company_address",
            "signer_name",
            "signer_greeting",
            "tax_note",
            "client_name",
            "client_address",
            "invoice_heading",
            "po_label",
        ]
        updates = {k: str(payload[k]).strip() for k in allowed if k in payload and payload[k] is not None}
        with self.db.connect() as conn:
            if updates:
                set_clause = ", ".join(f"{k} = ?" for k in updates)
                conn.execute(
                    f"UPDATE projects SET {set_clause}, updated_at = ? WHERE id = ?",
                    [*updates.values(), now_iso(), project_id],
                )
            if "termin_meta" in payload and isinstance(payload["termin_meta"], dict):
                cur_row = conn.execute(
                    "SELECT termin_meta_json FROM projects WHERE id = ?", (project_id,)
                ).fetchone()
                cur_meta = json.loads((cur_row["termin_meta_json"] if cur_row else "{}") or "{}")
                for tk, t_patch in payload["termin_meta"].items():
                    if isinstance(t_patch, dict):
                        cur_meta.setdefault(str(tk), {}).update(t_patch)
                conn.execute(
                    "UPDATE projects SET termin_meta_json = ?, updated_at = ? WHERE id = ?",
                    (json.dumps(cur_meta), now_iso(), project_id),
                )
        return self.get_project_with_validation(project_id)

    def import_rab_into_project(
        self,
        project_id: int,
        file_bytes: bytes,
        filename: str,
        preferred_sheet: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Parses and imports/updates RAB into `project_id`.
        If the project already has LOCKED termins, preserves all locked termin allocations
        and verifies that locked termin quantities in the newly uploaded RAB match what was locked!
        """
        parsed = parse_rab_workbook(file_bytes, preferred_sheet=preferred_sheet)
        existing = self.db.get_project_full(project_id)
        if not existing:
            raise ValueError("Project tidak ditemukan.")

        old_meta: Dict[str, Dict[str, Any]] = existing.get("termin_meta", {})
        locked_termins = [
            int(tk) for tk, m in old_meta.items() if isinstance(m, dict) and m.get("locked", False)
        ]

        # Build lookup of old groups & items if we have locked termins to preserve
        old_groups_by_id = {g["id"]: g for g in existing.get("groups", [])}
        old_group_by_norm = {
            normalize_vehicle_type(g["clean_name"]): g for g in existing.get("groups", [])
        }
        old_items_by_sig: Dict[tuple, List[Dict[str, Any]]] = {}
        for it in existing.get("items", []):
            og = old_groups_by_id.get(it["group_id"])
            g_norm = normalize_vehicle_type(og["clean_name"]) if og else ""
            sig = (g_norm, _norm_item_name(it["name"]))
            old_items_by_sig.setdefault(sig, []).append(it)

        old_locked_allocs = [
            al for al in existing.get("allocations", []) if int(al["termin_no"]) in set(locked_termins)
        ]

        # Check locked termin integrity before overwriting
        if locked_termins and existing.get("items"):
            temp_sig_cursor: Dict[tuple, int] = {}
            for g in parsed["groups"]:
                g_norm = normalize_vehicle_type(g["clean_name"])
                for it in g["items"]:
                    sig = (g_norm, _norm_item_name(it["name"]))
                    idx = temp_sig_cursor.get(sig, 0)
                    temp_sig_cursor[sig] = idx + 1
                    candidates = old_items_by_sig.get(sig, [])
                    if idx < len(candidates):
                        old_it = candidates[idx]
                        for lt in locked_termins:
                            ltk = str(lt)
                            old_q = round(float(old_it["termin_qtys"].get(ltk, 0.0)), 4)
                            new_q = round(float(it["termin_qtys"].get(ltk, 0.0)), 4)
                            if abs(old_q - new_q) > 1e-5:
                                raise ValueError(
                                    f"Gagal update RAB: Termin {lt} sudah DIKUNCI, tetapi pada file RAB baru "
                                    f"volume item '{it['name']}' ({g['clean_name']}) berubah dari {old_q:g} menjadi {new_q:g}. "
                                    f"Buka kunci Termin {lt} terlebih dahulu jika memang ingin merombak Termin {lt}."
                                )

        # Match groups to existing vehicles (if vehicles already uploaded)
        existing_vehicles = existing.get("vehicles", [])
        vtypes = [v["raw_type"] for v in existing_vehicles]
        prefix_mem = self.db.get_prefix_map()
        matched_groups = match_rab_groups_to_vehicle_types(parsed["groups"], vtypes, prefix_mem)

        # Preserve previous manual group mappings & custom prefixes when updating RAB
        for mg in matched_groups:
            g_norm = normalize_vehicle_type(mg["clean_name"])
            if g_norm in old_group_by_norm:
                prev_g = old_group_by_norm[g_norm]
                if prev_g.get("mapped_vehicle_types"):
                    mg["mapped_vehicle_types"] = prev_g["mapped_vehicle_types"]
                    mg["mapped_vehicle_type"] = prev_g["mapped_vehicle_types"][0]
                elif prev_g.get("mapped_vehicle_type"):
                    mg["mapped_vehicle_type"] = prev_g["mapped_vehicle_type"]
                    mg["mapped_vehicle_types"] = [prev_g["mapped_vehicle_type"]]
                if prev_g.get("display_vehicle_type"):
                    mg["display_vehicle_type"] = prev_g["display_vehicle_type"]
                if prev_g.get("prefix"):
                    mg["prefix"] = prev_g["prefix"]
                mg["use_raw_vehicle_type"] = bool(prev_g.get("use_raw_vehicle_type", False))
                mg["user_approved"] = bool(prev_g.get("user_approved", False))

        # Build merged termin_meta
        new_termin_meta: Dict[str, Dict[str, Any]] = {}
        base_title = parsed["rab_title"]
        for tk, tsum in parsed["termin_summary"].items():
            prev_t = old_meta.get(tk, {})
            is_locked = bool(prev_t.get("locked", False))
            is_ready = True if is_locked else bool(tsum["auto_ready"])
            new_termin_meta[tk] = {
                "termin_no": tsum["termin_no"],
                "label": prev_t.get("label") or tsum["label"],
                "auto_ready": bool(tsum["auto_ready"]),
                "ready": is_ready,
                "locked": is_locked,
                "rekap_title": prev_t.get("rekap_title") or f"Rekap (Termin {tsum['termin_no']})",
                "invoice_date": prev_t.get("invoice_date") or default_month_year_str(),
                "date_format": prev_t.get("date_format") or "mm-yyyy",
                "discount_percent": float(prev_t.get("discount_percent") or 0.0),
            }

        with self.db.connect() as conn:
            # Update project header if name was placeholder
            new_proj_name = existing["name"]
            if not new_proj_name or new_proj_name.startswith("Project Baru"):
                new_proj_name = base_title

            conn.execute(
                """
                UPDATE projects
                SET name = ?, rab_filename = ?, rab_sheet_name = ?, rab_title = ?,
                    termin_count = ?, termin_meta_json = ?, updated_at = ?
                WHERE id = ?
                """,
                (
                    new_proj_name,
                    filename,
                    parsed["sheet_name"],
                    parsed["rab_title"],
                    parsed["termin_count"],
                    json.dumps(new_termin_meta),
                    now_iso(),
                    project_id,
                ),
            )

            # Clear old groups & items (cascades allocations; we will re-insert locked allocations mapped to new item IDs)
            conn.execute("DELETE FROM rab_groups WHERE project_id = ?", (project_id,))

            old_to_new_item_id: Dict[int, int] = {}
            sig_cursor: Dict[tuple, int] = {}
            item_sort = 0

            for g_idx, mg in enumerate(matched_groups):
                cur_g = conn.execute(
                    """
                    INSERT INTO rab_groups
                    (project_id, group_code, raw_title, clean_name, expected_units,
                     mapped_vehicle_type, mapped_vehicle_types_json, display_vehicle_type,
                     use_raw_vehicle_type, user_approved, prefix, sort_order)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        project_id,
                        mg["group_code"],
                        mg["raw_title"],
                        mg["clean_name"],
                        mg["expected_units"],
                        mg["mapped_vehicle_type"],
                        json.dumps(mg.get("mapped_vehicle_types", [])),
                        mg["display_vehicle_type"],
                        1 if mg.get("use_raw_vehicle_type") else 0,
                        1 if mg.get("user_approved") else 0,
                        mg["prefix"],
                        g_idx,
                    ),
                )
                new_gid = int(cur_g.lastrowid)
                g_norm = normalize_vehicle_type(mg["clean_name"])

                for it in mg["items"]:
                    item_sort += 1
                    cur_it = conn.execute(
                        """
                        INSERT INTO rab_items
                        (project_id, group_id, excel_row, item_no, name, unit,
                         total_qty, unit_price, total_amount,
                         termin_qtys_json, termin_prices_json, termin_amounts_json, sort_order)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            project_id,
                            new_gid,
                            it["excel_row"],
                            it["item_no"],
                            it["name"],
                            it["unit"],
                            it["total_qty"],
                            it["unit_price"],
                            it["total_amount"],
                            json.dumps(it["termin_qtys"]),
                            json.dumps(it["termin_prices"]),
                            json.dumps(it["termin_amounts"]),
                            item_sort,
                        ),
                    )
                    new_iid = int(cur_it.lastrowid)

                    sig = (g_norm, _norm_item_name(it["name"]))
                    c_idx = sig_cursor.get(sig, 0)
                    sig_cursor[sig] = c_idx + 1
                    candidates = old_items_by_sig.get(sig, [])
                    if c_idx < len(candidates):
                        old_to_new_item_id[candidates[c_idx]["id"]] = new_iid

            # Restore locked termin allocations
            for al in old_locked_allocs:
                mapped_new_iid = old_to_new_item_id.get(al["rab_item_id"])
                if mapped_new_iid:
                    conn.execute(
                        """
                        INSERT OR REPLACE INTO allocations
                        (project_id, termin_no, rab_item_id, vehicle_id, qty, is_manual)
                        VALUES (?, ?, ?, ?, ?, ?)
                        """,
                        (
                            project_id,
                            int(al["termin_no"]),
                            mapped_new_iid,
                            int(al["vehicle_id"]),
                            int(al["qty"]),
                            int(al.get("is_manual", 0)),
                        ),
                    )

        # Auto-distribute all unlocked Ready termins if vehicles are present
        self.redistribute_project(project_id)
        res = self.get_project_with_validation(project_id)
        res["available_rab_sheets"] = parsed["available_sheets"]
        return res

    def import_vehicles_into_project(
        self,
        project_id: int,
        vehicles_data: List[Dict[str, str]],
        source_filename: str = "Input Tabel",
    ) -> Dict[str, Any]:
        existing = self.db.get_project_full(project_id)
        if not existing:
            raise ValueError("Project tidak ditemukan.")

        locked_termins = [
            int(tk)
            for tk, m in existing.get("termin_meta", {}).items()
            if isinstance(m, dict) and m.get("locked", False)
        ]
        if locked_termins:
            raise ValueError(
                f"Daftar kendaraan tidak dapat diupload ulang secara penuh karena Termin {', '.join(map(str, locked_termins))} "
                f"sudah dikunci. Gunakan fitur Edit Typo Plat Nomor pada daftar kendaraan, atau buka kunci termin terlebih dahulu."
            )

        if not vehicles_data:
            raise ValueError("Tidak ada baris kendaraan (Merk/Tipe & Plat Nomor) yang terbaca.")

        with self.db.connect() as conn:
            conn.execute("DELETE FROM vehicles WHERE project_id = ?", (project_id,))
            conn.execute("DELETE FROM allocations WHERE project_id = ?", (project_id,))
            for idx, v in enumerate(vehicles_data):
                raw_t = v["raw_type"].strip()
                plate = v["plate_number"].strip()
                conn.execute(
                    """
                    INSERT INTO vehicles (project_id, raw_type, norm_type, plate_number, sort_order)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (project_id, raw_t, normalize_vehicle_type(raw_t), plate, idx),
                )
            conn.execute(
                "UPDATE projects SET vehicle_filename = ?, updated_at = ? WHERE id = ?",
                (source_filename, now_iso(), project_id),
            )

            # Auto-match existing RAB groups to these newly uploaded vehicle types
            groups = [
                dict(r)
                for r in conn.execute(
                    "SELECT * FROM rab_groups WHERE project_id = ? ORDER BY sort_order",
                    (project_id,),
                ).fetchall()
            ]
            if groups:
                prefix_mem = self.db.get_prefix_map()
                vtypes = [v["raw_type"] for v in vehicles_data]
                matched = match_rab_groups_to_vehicle_types(groups, vtypes, prefix_mem)
                for mg in matched:
                    conn.execute(
                        """
                        UPDATE rab_groups
                        SET mapped_vehicle_type = ?, mapped_vehicle_types_json = ?,
                            display_vehicle_type = ?, use_raw_vehicle_type = ?,
                            user_approved = ?, prefix = ?
                        WHERE id = ? AND project_id = ?
                        """,
                        (
                            mg["mapped_vehicle_type"],
                            json.dumps(mg.get("mapped_vehicle_types", [])),
                            mg["display_vehicle_type"],
                            1 if mg.get("use_raw_vehicle_type") else 0,
                            0,
                            mg["prefix"],
                            mg["id"],
                            project_id,
                        ),
                    )

        self.redistribute_project(project_id)
        return self.get_project_with_validation(project_id)

    def import_vehicles_from_file(
        self, project_id: int, file_bytes: bytes, filename: str, preferred_sheet: Optional[str] = None
    ) -> Dict[str, Any]:
        vehicles_data = parse_vehicle_file(file_bytes, filename, preferred_sheet=preferred_sheet)
        return self.import_vehicles_into_project(project_id, vehicles_data, source_filename=filename)

    def import_vehicles_from_text(self, project_id: int, text: str) -> Dict[str, Any]:
        vehicles_data = parse_vehicle_text(text)
        return self.import_vehicles_into_project(project_id, vehicles_data, source_filename="Tempel Teks / Manual")

    def update_group_mappings(self, project_id: int, mappings: List[Dict[str, Any]]) -> Dict[str, Any]:
        """
        Updates mapped_vehicle_type, display_vehicle_type, and custom prefix for RAB groups.
        Saves custom prefixes into persistent prefix_memory.
        """
        existing = self.db.get_project_full(project_id)
        if not existing:
            raise ValueError("Project tidak ditemukan.")

        vtype_display_lookup: Dict[str, str] = {}
        for v in existing.get("vehicles", []):
            vtype_display_lookup.setdefault(v["norm_type"], v["raw_type"])

        mapping_changed = False
        old_map_by_gid = {
            g["id"]: sorted(g.get("mapped_vehicle_types") or ([g["mapped_vehicle_type"]] if g.get("mapped_vehicle_type") else []))
            for g in existing.get("groups", [])
        }

        with self.db.connect() as conn:
            for m in mappings:
                gid = int(m["group_id"])
                raw_types_list = m.get("mapped_vehicle_types")
                if raw_types_list is not None:
                    mapped_norms = list(dict.fromkeys(x.strip() for x in raw_types_list if x and x.strip()))
                else:
                    single = (m.get("mapped_vehicle_type") or "").strip()
                    mapped_norms = [single] if single else []

                primary_norm = mapped_norms[0] if mapped_norms else ""
                prefix = re.sub(r"\s+", "", str(m.get("prefix") or "").strip().upper())
                disp = (m.get("display_vehicle_type") or "").strip()
                if not disp and len(mapped_norms) == 1 and primary_norm in vtype_display_lookup:
                    disp = vtype_display_lookup[primary_norm]

                use_raw = bool(m.get("use_raw_vehicle_type", len(mapped_norms) > 1))
                user_approved = bool(m.get("user_approved", False))

                if old_map_by_gid.get(gid, []) != sorted(mapped_norms):
                    mapping_changed = True

                conn.execute(
                    """
                    UPDATE rab_groups
                    SET mapped_vehicle_type = ?, mapped_vehicle_types_json = ?,
                        display_vehicle_type = ?, use_raw_vehicle_type = ?,
                        user_approved = ?, prefix = ?
                    WHERE id = ? AND project_id = ?
                    """,
                    (
                        primary_norm,
                        json.dumps(mapped_norms),
                        disp,
                        1 if use_raw else 0,
                        1 if user_approved else 0,
                        prefix,
                        gid,
                        project_id,
                    ),
                )
                if len(mapped_norms) == 1 and primary_norm and prefix:
                    self.db.save_prefix(primary_norm, prefix)
            self.db.touch_project(conn, project_id)

        if mapping_changed:
            self.redistribute_project(project_id)
        return self.get_project_with_validation(project_id)

    def update_vehicle_plate(self, project_id: int, vehicle_id: int, plate_number: str, raw_type: Optional[str] = None) -> Dict[str, Any]:
        plate_clean = plate_number.strip()
        if not plate_clean:
            raise ValueError("Nomor plat kendaraan tidak boleh kosong.")
        with self.db.connect() as conn:
            if raw_type is not None and raw_type.strip():
                rt = raw_type.strip()
                conn.execute(
                    "UPDATE vehicles SET plate_number = ?, raw_type = ?, norm_type = ? WHERE id = ? AND project_id = ?",
                    (plate_clean, rt, normalize_vehicle_type(rt), vehicle_id, project_id),
                )
            else:
                conn.execute(
                    "UPDATE vehicles SET plate_number = ? WHERE id = ? AND project_id = ?",
                    (plate_clean, vehicle_id, project_id),
                )
            self.db.touch_project(conn, project_id)
        return self.get_project_with_validation(project_id)

    def update_rab_item_override(self, project_id: int, item_id: int, payload: Dict[str, Any]) -> Dict[str, Any]:
        """Allows quick in-web correction of RAB item numbers (total_qty, unit_price, termin_qtys) if validation catches an Excel typo."""
        existing = self.db.get_project_full(project_id)
        if not existing:
            raise ValueError("Project tidak ditemukan.")

        target_item = next((it for it in existing["items"] if it["id"] == item_id), None)
        if not target_item:
            raise ValueError("Item RAB tidak ditemukan.")

        locked_termins = {
            str(tk)
            for tk, m in existing.get("termin_meta", {}).items()
            if isinstance(m, dict) and m.get("locked", False)
        }

        new_name = str(payload.get("name", target_item["name"])).strip() or target_item["name"]
        new_total_qty = float(payload.get("total_qty", target_item["total_qty"]))
        new_unit_price = float(payload.get("unit_price", target_item["unit_price"]))
        new_termin_qtys = dict(target_item["termin_qtys"])
        changed_termins: List[int] = []

        if "termin_qtys" in payload and isinstance(payload["termin_qtys"], dict):
            for tk, val in payload["termin_qtys"].items():
                tk_s = str(tk)
                new_v = float(val)
                if abs(new_v - float(new_termin_qtys.get(tk_s, 0.0))) > 1e-6:
                    if tk_s in locked_termins:
                        raise ValueError(f"Termin {tk_s} sudah dikunci sehingga volumenya tidak dapat diubah.")
                    new_termin_qtys[tk_s] = new_v
                    changed_termins.append(int(tk_s))

        new_total_amount = round(new_total_qty * new_unit_price, 2)
        new_termin_prices = {tk: new_unit_price for tk in new_termin_qtys}
        new_termin_amounts = {tk: round(float(q) * new_unit_price, 2) for tk, q in new_termin_qtys.items()}

        with self.db.connect() as conn:
            conn.execute(
                """
                UPDATE rab_items
                SET name = ?, total_qty = ?, unit_price = ?, total_amount = ?,
                    termin_qtys_json = ?, termin_prices_json = ?, termin_amounts_json = ?
                WHERE id = ? AND project_id = ?
                """,
                (
                    new_name,
                    new_total_qty,
                    new_unit_price,
                    new_total_amount,
                    json.dumps(new_termin_qtys),
                    json.dumps(new_termin_prices),
                    json.dumps(new_termin_amounts),
                    item_id,
                    project_id,
                ),
            )
            self.db.touch_project(conn, project_id)

        if changed_termins:
            self.redistribute_project(project_id, specific_termins=changed_termins)
        return self.get_project_with_validation(project_id)

    def redistribute_project(
        self,
        project_id: int,
        specific_termins: Optional[List[int]] = None,
        seed: Optional[int] = None,
    ) -> Dict[str, Any]:
        """Runs fair Rupiah-balanced allocation for unlocked Ready termins (or `specific_termins`)."""
        proj = self.db.get_project_full(project_id)
        if not proj:
            raise ValueError("Project tidak ditemukan.")

        termin_meta = proj.get("termin_meta", {})
        termin_count = int(proj.get("termin_count", 0))

        if specific_termins is not None:
            for t_no in specific_termins:
                if termin_meta.get(str(t_no), {}).get("locked", False):
                    raise ValueError(f"Termin {t_no} sedang dikunci. Buka kunci terlebih dahulu untuk membagi ulang.")
            targets = [
                t_no for t_no in specific_termins if termin_meta.get(str(t_no), {}).get("ready", False)
            ]
        else:
            targets = [
                t_no
                for t_no in range(1, termin_count + 1)
                if termin_meta.get(str(t_no), {}).get("ready", False)
                and not termin_meta.get(str(t_no), {}).get("locked", False)
            ]

        with self.db.connect() as conn:
            # Clear allocations for non-ready unlocked termins too
            for t_no in range(1, termin_count + 1):
                tm = termin_meta.get(str(t_no), {})
                if not tm.get("ready", False) and not tm.get("locked", False):
                    conn.execute(
                        "DELETE FROM allocations WHERE project_id = ? AND termin_no = ?",
                        (project_id, t_no),
                    )

            if targets and proj["groups"] and proj["items"] and proj["vehicles"]:
                computed = compute_termin_allocations(
                    groups=proj["groups"],
                    items=proj["items"],
                    vehicles=proj["vehicles"],
                    existing_allocations=proj["allocations"],
                    target_termins=targets,
                    seed=seed,
                )
                for t_no, recs in computed.items():
                    conn.execute(
                        "DELETE FROM allocations WHERE project_id = ? AND termin_no = ?",
                        (project_id, t_no),
                    )
                    for rec in recs:
                        conn.execute(
                            """
                            INSERT INTO allocations (project_id, termin_no, rab_item_id, vehicle_id, qty, is_manual)
                            VALUES (?, ?, ?, ?, ?, 0)
                            """,
                            (project_id, t_no, rec["rab_item_id"], rec["vehicle_id"], rec["qty"]),
                        )
            self.db.touch_project(conn, project_id)

        return self.get_project_with_validation(project_id)

    def toggle_termin_status(
        self,
        project_id: int,
        termin_no: int,
        ready: Optional[bool] = None,
        locked: Optional[bool] = None,
    ) -> Dict[str, Any]:
        proj = self.db.get_project_full(project_id)
        if not proj:
            raise ValueError("Project tidak ditemukan.")

        tk = str(termin_no)
        t_meta = proj.get("termin_meta", {})
        if tk not in t_meta:
            raise ValueError(f"Termin {termin_no} tidak ditemukan.")

        cur_t = dict(t_meta[tk])
        if locked is not None:
            if locked and not cur_t.get("ready", False):
                raise ValueError("Termin yang masih kosong (Belum Ready) tidak dapat dikunci.")
            cur_t["locked"] = bool(locked)

        need_redist = False
        if ready is not None and bool(ready) != bool(cur_t.get("ready", False)):
            if cur_t.get("locked", False):
                raise ValueError(f"Termin {termin_no} sedang dikunci. Buka kunci terlebih dahulu.")
            cur_t["ready"] = bool(ready)
            need_redist = True

        t_meta[tk] = cur_t
        with self.db.connect() as conn:
            conn.execute(
                "UPDATE projects SET termin_meta_json = ?, updated_at = ? WHERE id = ?",
                (json.dumps(t_meta), now_iso(), project_id),
            )

        if need_redist:
            return self.redistribute_project(project_id)
        return self.get_project_with_validation(project_id)

    def transfer_item_between_plates(
        self,
        project_id: int,
        termin_no: int,
        rab_item_id: int,
        from_vehicle_id: int,
        to_vehicle_id: int,
        qty: int = 1,
        swap_item_id: Optional[int] = None,
    ) -> Dict[str, Any]:
        """
        Transfers `qty` of `rab_item_id` from `from_vehicle_id` to `to_vehicle_id` in `termin_no`
        (and optionally swaps 1 unit of `swap_item_id` in the opposite direction).
        Strictly preserves RAB item quota (quota lock) and ensures both plates belong to the same motor group!
        """
        if from_vehicle_id == to_vehicle_id:
            raise ValueError("Plat asal dan plat tujuan harus berbeda.")
        if qty <= 0:
            raise ValueError("Kuantitas pemindahan harus minimal 1.")

        proj = self.db.get_project_full(project_id)
        if not proj:
            raise ValueError("Project tidak ditemukan.")

        t_info = proj.get("termin_meta", {}).get(str(termin_no), {})
        if t_info.get("locked", False):
            raise ValueError(f"Termin {termin_no} sedang dikunci. Buka kunci terlebih dahulu untuk mengubah alokasi.")

        veh_map = {v["id"]: v for v in proj["vehicles"]}
        v_from = veh_map.get(from_vehicle_id)
        v_to = veh_map.get(to_vehicle_id)
        if not v_from or not v_to:
            raise ValueError("Kendaraan tidak ditemukan.")

        item_map = {it["id"]: it for it in proj["items"]}
        group_map = {g["id"]: g for g in proj["groups"]}
        it_main = item_map.get(rab_item_id)
        if not it_main:
            raise ValueError("Item pekerjaan tidak ditemukan.")
        g_main = group_map.get(it_main["group_id"])
        allowed_norms = set(g_main.get("mapped_vehicle_types") or []) if g_main else set()
        if g_main and g_main.get("mapped_vehicle_type"):
            allowed_norms.add(g_main["mapped_vehicle_type"])
        if not g_main or v_from["norm_type"] not in allowed_norms or v_to["norm_type"] not in allowed_norms:
            raise ValueError("Pemindahan item hanya diizinkan antar plat kendaraan yang berada dalam grup RAB yang sama.")

        with self.db.connect() as conn:
            row_from = conn.execute(
                """
                SELECT qty FROM allocations
                WHERE project_id = ? AND termin_no = ? AND rab_item_id = ? AND vehicle_id = ?
                """,
                (project_id, termin_no, rab_item_id, from_vehicle_id),
            ).fetchone()
            cur_from_qty = int(row_from["qty"]) if row_from else 0
            if cur_from_qty < qty:
                raise ValueError(
                    f"Plat {v_from['plate_number']} hanya memiliki qty {cur_from_qty} untuk item '{it_main['name']}'."
                )

            # Subtract from source
            new_from_qty = cur_from_qty - qty
            if new_from_qty == 0:
                conn.execute(
                    "DELETE FROM allocations WHERE project_id = ? AND termin_no = ? AND rab_item_id = ? AND vehicle_id = ?",
                    (project_id, termin_no, rab_item_id, from_vehicle_id),
                )
            else:
                conn.execute(
                    """
                    UPDATE allocations SET qty = ?, is_manual = 1
                    WHERE project_id = ? AND termin_no = ? AND rab_item_id = ? AND vehicle_id = ?
                    """,
                    (new_from_qty, project_id, termin_no, rab_item_id, from_vehicle_id),
                )

            # Add to destination
            row_to = conn.execute(
                """
                SELECT qty FROM allocations
                WHERE project_id = ? AND termin_no = ? AND rab_item_id = ? AND vehicle_id = ?
                """,
                (project_id, termin_no, rab_item_id, to_vehicle_id),
            ).fetchone()
            new_to_qty = (int(row_to["qty"]) if row_to else 0) + qty
            conn.execute(
                """
                INSERT INTO allocations (project_id, termin_no, rab_item_id, vehicle_id, qty, is_manual)
                VALUES (?, ?, ?, ?, ?, 1)
                ON CONFLICT(project_id, termin_no, rab_item_id, vehicle_id)
                DO UPDATE SET qty = excluded.qty, is_manual = 1
                """,
                (project_id, termin_no, rab_item_id, to_vehicle_id, new_to_qty),
            )

            # Optional counter-swap item from `to_vehicle_id` -> `from_vehicle_id`
            if swap_item_id is not None and int(swap_item_id) > 0:
                sid = int(swap_item_id)
                it_swap = item_map.get(sid)
                if not it_swap or it_swap["group_id"] != it_main["group_id"]:
                    raise ValueError("Item tukar silang harus berasal dari tipe motor yang sama.")
                row_swap_src = conn.execute(
                    """
                    SELECT qty FROM allocations
                    WHERE project_id = ? AND termin_no = ? AND rab_item_id = ? AND vehicle_id = ?
                    """,
                    (project_id, termin_no, sid, to_vehicle_id),
                ).fetchone()
                cur_swap_src = int(row_swap_src["qty"]) if row_swap_src else 0
                if cur_swap_src < 1:
                    raise ValueError(
                        f"Plat {v_to['plate_number']} tidak memiliki item '{it_swap['name']}' untuk ditukar."
                    )
                if cur_swap_src == 1:
                    conn.execute(
                        "DELETE FROM allocations WHERE project_id = ? AND termin_no = ? AND rab_item_id = ? AND vehicle_id = ?",
                        (project_id, termin_no, sid, to_vehicle_id),
                    )
                else:
                    conn.execute(
                        """
                        UPDATE allocations SET qty = ?, is_manual = 1
                        WHERE project_id = ? AND termin_no = ? AND rab_item_id = ? AND vehicle_id = ?
                        """,
                        (cur_swap_src - 1, project_id, termin_no, sid, to_vehicle_id),
                    )
                row_swap_dst = conn.execute(
                    """
                    SELECT qty FROM allocations
                    WHERE project_id = ? AND termin_no = ? AND rab_item_id = ? AND vehicle_id = ?
                    """,
                    (project_id, termin_no, sid, from_vehicle_id),
                ).fetchone()
                new_swap_dst = (int(row_swap_dst["qty"]) if row_swap_dst else 0) + 1
                conn.execute(
                    """
                    INSERT INTO allocations (project_id, termin_no, rab_item_id, vehicle_id, qty, is_manual)
                    VALUES (?, ?, ?, ?, ?, 1)
                    ON CONFLICT(project_id, termin_no, rab_item_id, vehicle_id)
                    DO UPDATE SET qty = excluded.qty, is_manual = 1
                    """,
                    (project_id, termin_no, sid, from_vehicle_id, new_swap_dst),
                )

            self.db.touch_project(conn, project_id)

        return self.get_project_with_validation(project_id)
