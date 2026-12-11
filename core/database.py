import json
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

DEFAULT_PREFIX_SEEDS = {
    "suzuki hayate": "HYT",
    "hayate": "HYT",
    "yamaha vixion": "VXN",
    "vixion": "VXN",
    "yamaha scorpio": "SCRP",
    "scorpio": "SCRP",
    "yamaha nmax": "NMAX",
    "yamaha nmax 150 cc": "NMAX",
    "nmax": "NMAX",
    "kawasaki 150 cc": "KWSK150",
    "kawasaki klx 150": "KWSK150",
    "klx 150": "KWSK150",
    "kawasaki 250 cc": "KWSK250",
    "kawasaki klx 250": "KWSK250",
    "klx 250": "KWSK250",
    "honda pcx": "PCX",
    "honda vario": "VARIO",
    "honda beat": "BEAT",
    "honda cb150r": "CB150",
    "honda crf 150": "CRF150",
}


def now_iso() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


class Database:
    def __init__(self, db_path: Path):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    def connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path))
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        return conn

    def _init_db(self) -> None:
        with self.connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS prefix_memory (
                    norm_type TEXT PRIMARY KEY,
                    prefix TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS projects (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL,
                    rab_filename TEXT DEFAULT '',
                    rab_sheet_name TEXT DEFAULT '',
                    rab_title TEXT DEFAULT '',
                    vehicle_filename TEXT DEFAULT '',
                    company_name TEXT DEFAULT '',
                    company_address TEXT DEFAULT '',
                    signer_name TEXT DEFAULT '',
                    signer_greeting TEXT DEFAULT 'Hormat Kami,',
                    tax_note TEXT DEFAULT '* harga sudah termasuk pajak',
                    client_name TEXT DEFAULT '',
                    client_address TEXT DEFAULT '',
                    invoice_heading TEXT DEFAULT 'INVOICE',
                    po_label TEXT DEFAULT 'No PO',
                    termin_count INTEGER DEFAULT 0,
                    termin_meta_json TEXT DEFAULT '{}',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS rab_groups (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
                    group_code TEXT DEFAULT '',
                    raw_title TEXT NOT NULL,
                    clean_name TEXT NOT NULL,
                    expected_units INTEGER,
                    mapped_vehicle_type TEXT DEFAULT '',
                    mapped_vehicle_types_json TEXT DEFAULT '[]',
                    display_vehicle_type TEXT DEFAULT '',
                    use_raw_vehicle_type INTEGER NOT NULL DEFAULT 0,
                    user_approved INTEGER NOT NULL DEFAULT 0,
                    prefix TEXT DEFAULT '',
                    sort_order INTEGER NOT NULL
                );

                CREATE TABLE IF NOT EXISTS rab_items (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
                    group_id INTEGER NOT NULL REFERENCES rab_groups(id) ON DELETE CASCADE,
                    excel_row INTEGER NOT NULL,
                    item_no TEXT DEFAULT '',
                    name TEXT NOT NULL,
                    unit TEXT DEFAULT '',
                    total_qty REAL NOT NULL,
                    unit_price REAL NOT NULL,
                    total_amount REAL NOT NULL,
                    termin_qtys_json TEXT NOT NULL DEFAULT '{}',
                    termin_prices_json TEXT NOT NULL DEFAULT '{}',
                    termin_amounts_json TEXT NOT NULL DEFAULT '{}',
                    sort_order INTEGER NOT NULL
                );

                CREATE TABLE IF NOT EXISTS vehicles (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
                    raw_type TEXT NOT NULL,
                    norm_type TEXT NOT NULL,
                    plate_number TEXT NOT NULL,
                    sort_order INTEGER NOT NULL
                );

                CREATE TABLE IF NOT EXISTS allocations (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
                    termin_no INTEGER NOT NULL,
                    rab_item_id INTEGER NOT NULL REFERENCES rab_items(id) ON DELETE CASCADE,
                    vehicle_id INTEGER NOT NULL REFERENCES vehicles(id) ON DELETE CASCADE,
                    qty INTEGER NOT NULL,
                    is_manual INTEGER NOT NULL DEFAULT 0,
                    UNIQUE(project_id, termin_no, rab_item_id, vehicle_id)
                );
                """
            )
            ts = now_iso()
            for norm_k, pref in DEFAULT_PREFIX_SEEDS.items():
                conn.execute(
                    "INSERT OR IGNORE INTO prefix_memory (norm_type, prefix, updated_at) VALUES (?, ?, ?)",
                    (norm_k, pref, ts),
                )
            # Auto-migrate existing databases safely
            existing_cols = {
                r["name"] for r in conn.execute("PRAGMA table_info(rab_groups)").fetchall()
            }
            if "mapped_vehicle_types_json" not in existing_cols:
                conn.execute("ALTER TABLE rab_groups ADD COLUMN mapped_vehicle_types_json TEXT DEFAULT '[]'")
                rows = conn.execute("SELECT id, mapped_vehicle_type FROM rab_groups").fetchall()
                for row in rows:
                    mt = (row["mapped_vehicle_type"] or "").strip()
                    conn.execute(
                        "UPDATE rab_groups SET mapped_vehicle_types_json = ? WHERE id = ?",
                        (json.dumps([mt] if mt else []), row["id"]),
                    )
            if "use_raw_vehicle_type" not in existing_cols:
                conn.execute("ALTER TABLE rab_groups ADD COLUMN use_raw_vehicle_type INTEGER NOT NULL DEFAULT 0")
            if "user_approved" not in existing_cols:
                conn.execute("ALTER TABLE rab_groups ADD COLUMN user_approved INTEGER NOT NULL DEFAULT 0")

    def get_prefix_map(self) -> Dict[str, str]:
        with self.connect() as conn:
            rows = conn.execute("SELECT norm_type, prefix FROM prefix_memory").fetchall()
            return {r["norm_type"]: r["prefix"] for r in rows}

    def save_prefix(self, norm_type: str, prefix: str) -> None:
        if not norm_type or not prefix:
            return
        with self.connect() as conn:
            conn.execute(
                """
                INSERT INTO prefix_memory (norm_type, prefix, updated_at)
                VALUES (?, ?, ?)
                ON CONFLICT(norm_type) DO UPDATE SET prefix = excluded.prefix, updated_at = excluded.updated_at
                """,
                (norm_type.strip().lower(), prefix.strip().upper(), now_iso()),
            )

    def list_projects(self) -> List[Dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute(
                """
                SELECT p.*,
                       (SELECT COUNT(*) FROM vehicles v WHERE v.project_id = p.id) AS vehicle_count,
                       (SELECT COUNT(*) FROM rab_items ri WHERE ri.project_id = p.id) AS item_count,
                       (SELECT COALESCE(SUM(ri.total_amount), 0) FROM rab_items ri WHERE ri.project_id = p.id) AS rab_total
                FROM projects p
                ORDER BY p.updated_at DESC, p.id DESC
                """
            ).fetchall()
            result = []
            for r in rows:
                d = dict(r)
                d["termin_meta"] = json.loads(d.pop("termin_meta_json") or "{}")
                result.append(d)
            return result

    def create_project(self, name: str, **kwargs: Any) -> int:
        ts = now_iso()
        fields = {
            "name": name.strip() or f"Project {ts}",
            "company_name": kwargs.get("company_name", ""),
            "company_address": kwargs.get("company_address", ""),
            "signer_name": kwargs.get("signer_name", ""),
            "signer_greeting": kwargs.get("signer_greeting", "Hormat Kami,"),
            "tax_note": kwargs.get("tax_note", "* harga sudah termasuk pajak"),
            "client_name": kwargs.get("client_name", ""),
            "client_address": kwargs.get("client_address", ""),
            "invoice_heading": kwargs.get("invoice_heading", "INVOICE"),
            "po_label": kwargs.get("po_label", "No PO"),
            "created_at": ts,
            "updated_at": ts,
        }
        cols = ", ".join(fields.keys())
        placeholders = ", ".join(["?"] * len(fields))
        with self.connect() as conn:
            cur = conn.execute(
                f"INSERT INTO projects ({cols}) VALUES ({placeholders})",
                list(fields.values()),
            )
            return int(cur.lastrowid)

    def delete_project(self, project_id: int) -> None:
        with self.connect() as conn:
            conn.execute("DELETE FROM projects WHERE id = ?", (project_id,))

    def touch_project(self, conn: sqlite3.Connection, project_id: int) -> None:
        conn.execute("UPDATE projects SET updated_at = ? WHERE id = ?", (now_iso(), project_id))

    def get_project_full(self, project_id: int) -> Optional[Dict[str, Any]]:
        with self.connect() as conn:
            proj = conn.execute("SELECT * FROM projects WHERE id = ?", (project_id,)).fetchone()
            if not proj:
                return None
            p = dict(proj)
            p["termin_meta"] = json.loads(p.pop("termin_meta_json") or "{}")

            groups = []
            for r in conn.execute(
                "SELECT * FROM rab_groups WHERE project_id = ? ORDER BY sort_order, id",
                (project_id,),
            ).fetchall():
                gd = dict(r)
                raw_list = json.loads(gd.pop("mapped_vehicle_types_json", "[]") or "[]")
                if not raw_list and gd.get("mapped_vehicle_type"):
                    raw_list = [gd["mapped_vehicle_type"]]
                gd["mapped_vehicle_types"] = [x for x in raw_list if x]
                gd["use_raw_vehicle_type"] = bool(gd.get("use_raw_vehicle_type", 0))
                gd["user_approved"] = bool(gd.get("user_approved", 0))
                groups.append(gd)
            items = []
            for r in conn.execute(
                "SELECT * FROM rab_items WHERE project_id = ? ORDER BY sort_order, id",
                (project_id,),
            ).fetchall():
                it = dict(r)
                it["termin_qtys"] = json.loads(it.pop("termin_qtys_json") or "{}")
                it["termin_prices"] = json.loads(it.pop("termin_prices_json") or "{}")
                it["termin_amounts"] = json.loads(it.pop("termin_amounts_json") or "{}")
                items.append(it)

            vehicles = [
                dict(r)
                for r in conn.execute(
                    "SELECT * FROM vehicles WHERE project_id = ? ORDER BY sort_order, id",
                    (project_id,),
                ).fetchall()
            ]
            allocations = [
                dict(r)
                for r in conn.execute(
                    "SELECT * FROM allocations WHERE project_id = ? AND qty > 0 ORDER BY termin_no, rab_item_id, vehicle_id",
                    (project_id,),
                ).fetchall()
            ]

            p["groups"] = groups
            p["items"] = items
            p["vehicles"] = vehicles
            p["allocations"] = allocations
            return p
