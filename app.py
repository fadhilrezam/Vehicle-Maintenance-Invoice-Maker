import io
import random
import urllib.parse
from pathlib import Path
from typing import Any, Dict, List, Optional

import openpyxl
import uvicorn
from fastapi import FastAPI, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from core.database import Database
from core.excel_exporter import export_termin_excel
from core.project_service import ProjectService
from core.rab_parser import inspect_rab_sheets
from core.validator import validate_project

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
STATIC_DIR = BASE_DIR / "static"

db = Database(DATA_DIR / "invoice_app.db")
service = ProjectService(db)

app = FastAPI(
    title="Generator Invoice Service Kendaraan Bermotor (RAB Multi-Termin)",
    version="1.0.0",
)

app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


# --- Pydantic Request Schemas ---
class CreateProjectReq(BaseModel):
    name: str = "Project Baru"
    company_name: str = ""
    company_address: str = ""
    signer_name: str = ""
    signer_greeting: str = "Hormat Kami,"
    tax_note: str = "* harga sudah termasuk pajak"
    client_name: str = ""
    client_address: str = ""
    invoice_heading: str = "INVOICE"
    po_label: str = "No PO"


class PasteVehiclesReq(BaseModel):
    text: str


class GroupMappingItem(BaseModel):
    group_id: int
    mapped_vehicle_type: Optional[str] = ""
    mapped_vehicle_types: Optional[List[str]] = None
    display_vehicle_type: Optional[str] = ""
    use_raw_vehicle_type: bool = False
    user_approved: bool = False
    prefix: str


class UpdateMappingsReq(BaseModel):
    mappings: List[GroupMappingItem]


class UpdateVehicleReq(BaseModel):
    plate_number: str
    raw_type: Optional[str] = None


class TerminStatusReq(BaseModel):
    ready: Optional[bool] = None
    locked: Optional[bool] = None


class RedistributeReq(BaseModel):
    termin_no: Optional[int] = None
    shuffle: bool = False


class TransferItemReq(BaseModel):
    termin_no: int
    rab_item_id: int
    from_vehicle_id: int
    to_vehicle_id: int
    qty: int = 1
    swap_item_id: Optional[int] = None


@app.get("/")
def serve_index():
    return FileResponse(str(STATIC_DIR / "index.html"))


@app.get("/api/projects")
def list_projects():
    return {"projects": db.list_projects()}


@app.post("/api/projects")
def create_project(req: CreateProjectReq):
    pid = db.create_project(**req.model_dump())
    return service.get_project_with_validation(pid)


@app.get("/api/projects/{project_id}")
def get_project(project_id: int):
    proj = service.get_project_with_validation(project_id)
    if not proj:
        raise HTTPException(status_code=404, detail="Project tidak ditemukan.")
    return proj


@app.patch("/api/projects/{project_id}")
def patch_project(project_id: int, payload: Dict[str, Any]):
    try:
        proj = service.update_project_settings(project_id, payload)
        if not proj:
            raise HTTPException(status_code=404, detail="Project tidak ditemukan.")
        return proj
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.delete("/api/projects/{project_id}")
def delete_project(project_id: int):
    db.delete_project(project_id)
    return {"ok": True}


@app.post("/api/rab/sheets")
async def get_rab_sheets(file: UploadFile = File(...)):
    try:
        raw = await file.read()
        sheets = inspect_rab_sheets(raw)
        return {"sheets": sheets}
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Gagal membaca sheet Excel RAB: {e}")


@app.post("/api/projects/{project_id}/upload-rab")
async def upload_rab(
    project_id: int,
    file: UploadFile = File(...),
    sheet_name: Optional[str] = Form(None),
):
    try:
        raw = await file.read()
        pref = sheet_name.strip() if sheet_name and sheet_name.strip() else None
        return service.import_rab_into_project(project_id, raw, file.filename or "rab.xlsx", preferred_sheet=pref)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Gagal memproses file RAB: {e}")


@app.post("/api/projects/{project_id}/upload-vehicles")
async def upload_vehicles(
    project_id: int,
    file: UploadFile = File(...),
    sheet_name: Optional[str] = Form(None),
):
    try:
        raw = await file.read()
        pref = sheet_name.strip() if sheet_name and sheet_name.strip() else None
        return service.import_vehicles_from_file(
            project_id, raw, file.filename or "kendaraan.xlsx", preferred_sheet=pref
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Gagal memproses file daftar kendaraan: {e}")


@app.post("/api/projects/{project_id}/paste-vehicles")
def paste_vehicles(project_id: int, req: PasteVehiclesReq):
    try:
        return service.import_vehicles_from_text(project_id, req.text)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.put("/api/projects/{project_id}/mappings")
def update_mappings(project_id: int, req: UpdateMappingsReq):
    try:
        return service.update_group_mappings(project_id, [m.model_dump() for m in req.mappings])
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.patch("/api/projects/{project_id}/vehicles/{vehicle_id}")
def update_vehicle(project_id: int, vehicle_id: int, req: UpdateVehicleReq):
    try:
        return service.update_vehicle_plate(project_id, vehicle_id, req.plate_number, req.raw_type)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.patch("/api/projects/{project_id}/rab-items/{item_id}")
def update_rab_item(project_id: int, item_id: int, payload: Dict[str, Any]):
    try:
        return service.update_rab_item_override(project_id, item_id, payload)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.post("/api/projects/{project_id}/termins/{termin_no}/status")
def set_termin_status(project_id: int, termin_no: int, req: TerminStatusReq):
    try:
        return service.toggle_termin_status(project_id, termin_no, ready=req.ready, locked=req.locked)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.post("/api/projects/{project_id}/redistribute")
def redistribute(project_id: int, req: RedistributeReq):
    try:
        targets = [req.termin_no] if req.termin_no is not None else None
        seed = random.randint(1, 999999) if req.shuffle else None
        return service.redistribute_project(project_id, specific_termins=targets, seed=seed)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.post("/api/projects/{project_id}/transfer-item")
def transfer_item(project_id: int, req: TransferItemReq):
    try:
        return service.transfer_item_between_plates(
            project_id=project_id,
            termin_no=req.termin_no,
            rab_item_id=req.rab_item_id,
            from_vehicle_id=req.from_vehicle_id,
            to_vehicle_id=req.to_vehicle_id,
            qty=req.qty,
            swap_item_id=req.swap_item_id,
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.get("/api/projects/{project_id}/export/{termin_no}")
def export_excel(
    project_id: int,
    termin_no: int,
    group_ids: Optional[str] = Query(None, description="Comma-separated group IDs if filtering by motor type"),
):
    proj = db.get_project_full(project_id)
    if not proj:
        raise HTTPException(status_code=404, detail="Project tidak ditemukan.")

    val = validate_project(proj, target_termin=termin_no)
    if not val["can_export_termin"].get(str(termin_no), False):
        err_msgs = "; ".join(e["message"] for e in val["errors"][:5])
        raise HTTPException(
            status_code=400,
            detail=f"Export diblokir karena validasi Termin {termin_no} belum terpenuhi: {err_msgs or 'Termin belum Ready.'}",
        )

    filter_gids = None
    if group_ids and group_ids.strip():
        filter_gids = [int(x) for x in group_ids.split(",") if x.strip().isdigit()]

    xlsx_bytes, filename = export_termin_excel(proj, termin_no=termin_no, filter_group_ids=filter_gids)
    quoted_fn = urllib.parse.quote(filename)
    return Response(
        content=xlsx_bytes,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={
            "Content-Disposition": f"attachment; filename=\"{filename}\"; filename*=UTF-8''{quoted_fn}",
        },
    )


@app.get("/api/templates/contoh-daftar-kendaraan.xlsx")
def download_vehicle_sample_template():
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Daftar Kendaraan"
    ws["A1"] = "Merk / Tipe Motor"
    ws["B1"] = "Plat Nomor"
    sample_rows = [
        ("Yamaha Nmax", "110066-42"),
        ("Yamaha Nmax", "110067-42"),
        ("Kawasaki 150 CC", "110016-42"),
        ("Kawasaki 150 CC", "110018-42"),
    ]
    for idx, (m, p) in enumerate(sample_rows, start=2):
        ws.cell(idx, 1, m)
        ws.cell(idx, 2, p)
    ws.column_dimensions["A"].width = 24
    ws.column_dimensions["B"].width = 18
    buf = io.BytesIO()
    wb.save(buf)
    wb.close()
    return Response(
        content=buf.getvalue(),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": 'attachment; filename="contoh_daftar_kendaraan.xlsx"'},
    )


if __name__ == "__main__":
    print("=" * 65)
    print(" Aplikasi Generator Invoice Service Motor (RAB Multi-Termin)")
    print(" Buka di browser: http://localhost:8000")
    print("=" * 65)
    uvicorn.run("app:app", host="127.0.0.1", port=8000, reload=False)
