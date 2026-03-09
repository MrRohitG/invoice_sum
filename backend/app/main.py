from __future__ import annotations

import os
import tempfile
from concurrent.futures import ThreadPoolExecutor, as_completed
from io import BytesIO
from typing import Literal

import pandas as pd
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter
from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse

from .extractor import extract_invoice_fields
from .pdf_utils import extract_text_per_page

MAX_FILES = int(os.getenv("MAX_UPLOAD_FILES", "60"))
MAX_WORKERS = int(os.getenv("MAX_WORKERS", "6"))

app = FastAPI(title="Invoice Extractor API", version="0.1.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


def _blank_record(filename: str, page_number: int = 0, error: str = "") -> dict:
    return {
        "source_file": filename,
        "source_page": page_number,
        "party_name": "",
        "invoice_number": "",
        "invoice_series": "",
        "invoice_date": "",
        "party_gstin_no": "",
        "total_sale_value_before_gst": "",
        "sgst": "",
        "igst": "",
        "grand_total": "",
        "raw_text_chars": 0,
        "error": error,
    }


def _process_one_pdf(filename: str, pdf_bytes: bytes, use_ocr: bool) -> list[dict]:
    with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as tmp:
        tmp.write(pdf_bytes)
        tmp_path = tmp.name

    try:
        page_texts = extract_text_per_page(tmp_path, use_ocr=use_ocr)
    finally:
        try:
            os.remove(tmp_path)
        except OSError:
            pass

    if not page_texts:
        return [_blank_record(filename, page_number=0, error="No text extracted")]

    results: list[dict] = []
    for idx, text in enumerate(page_texts, start=1):
        fields = extract_invoice_fields(text, filename=filename)
        results.append(
            {
                "source_file": filename,
                "source_page": idx,
                "party_name": fields.get("party_name", ""),
                "invoice_number": fields.get("invoice_number", ""),
                "invoice_series": fields.get("invoice_series", ""),
                "invoice_date": fields.get("invoice_date", ""),
                "party_gstin_no": fields.get("party_gstin_no", ""),
                "total_sale_value_before_gst": fields.get("total_sale_value_before_gst", ""),
                "sgst": fields.get("sgst", ""),
                "igst": fields.get("igst", ""),
                "grand_total": fields.get("grand_total", ""),
                "raw_text_chars": len(text),
                "error": "",
            }
        )

    return results


@app.post("/api/invoices/extract")
async def extract_invoices(
    files: list[UploadFile] = File(...),
    output_format: Literal["csv", "xlsx"] = "xlsx",
    use_ocr: bool = False,
):
    if not files:
        raise HTTPException(status_code=400, detail="No files uploaded.")

    if len(files) > MAX_FILES:
        raise HTTPException(
            status_code=400,
            detail=f"Too many files. Max allowed is {MAX_FILES}.",
        )

    payload: list[tuple[str, bytes]] = []
    for f in files:
        if not f.filename.lower().endswith(".pdf"):
            raise HTTPException(status_code=400, detail=f"Only PDF files are supported: {f.filename}")
        payload.append((f.filename, await f.read()))

    records: list[dict] = []
    with ThreadPoolExecutor(max_workers=min(MAX_WORKERS, len(payload))) as executor:
        futures = {
            executor.submit(_process_one_pdf, name, content, use_ocr): name
            for name, content in payload
        }
        for future in as_completed(futures):
            source = futures[future]
            try:
                records.extend(future.result())
            except Exception as exc:
                records.append(_blank_record(source, page_number=0, error=str(exc)))

    df = pd.DataFrame(records)
    ordered_cols = [
        "source_file",
        "source_page",
        "party_name",
        "invoice_number",
        "invoice_series",
        "invoice_date",
        "party_gstin_no",
        "total_sale_value_before_gst",
        "sgst",
        "igst",
        "grand_total",
        "error",
    ]
    for col in ordered_cols:
        if col not in df.columns:
            df[col] = ""
    df = df[ordered_cols]
    df = df.sort_values(["source_file", "source_page"], ascending=[True, True], kind="stable")

    output = BytesIO()
    if output_format == "csv":
        output.write(df.to_csv(index=False).encode("utf-8"))
        media_type = "text/csv"
        filename = "invoice_extract.csv"
    else:
        with pd.ExcelWriter(output, engine="openpyxl") as writer:
            df.to_excel(writer, index=False, sheet_name="invoices")
            ws = writer.sheets["invoices"]

            ws.freeze_panes = "A2"
            ws.auto_filter.ref = ws.dimensions

            header_fill = PatternFill(start_color="1F4E78", end_color="1F4E78", fill_type="solid")
            header_font = Font(color="FFFFFF", bold=True)
            for cell in ws[1]:
                cell.fill = header_fill
                cell.font = header_font

            money_columns = {"total_sale_value_before_gst", "sgst", "igst", "grand_total"}
            for idx, col in enumerate(df.columns, start=1):
                if col in money_columns:
                    for row in range(2, ws.max_row + 1):
                        current = ws.cell(row=row, column=idx).value
                        if current in (None, ""):
                            continue
                        try:
                            ws.cell(row=row, column=idx, value=float(str(current).replace(",", "")))
                        except (TypeError, ValueError):
                            continue
                        ws.cell(row=row, column=idx).number_format = '"₹"#,##0.00'

            for idx, col in enumerate(df.columns, start=1):
                max_len = len(str(col))
                for value in df[col].head(500):
                    value_len = len(str(value)) if value is not None else 0
                    if value_len > max_len:
                        max_len = value_len
                ws.column_dimensions[get_column_letter(idx)].width = min(max(max_len + 2, 12), 60)

        media_type = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        filename = "invoice_extract.xlsx"

    output.seek(0)
    headers = {"Content-Disposition": f'attachment; filename="{filename}"'}
    return StreamingResponse(output, media_type=media_type, headers=headers)
