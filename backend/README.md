# Invoice Extractor MVP (V1)

This project provides a Version 1 system to upload multiple invoice PDFs, extract key fields, and download a single CSV/XLSX output.

## Features
- Multi-file upload (30-50 PDFs supported)
- Parallel invoice processing with thread pool
- Extract fields:
  - GST Number
  - Invoice Number
  - Description / Item
  - CGST
  - SGST or GST
  - Total Amount
- Single downloadable CSV or Excel file
- Optional OCR fallback for scanned invoices (Tesseract)
- Optional LLM-first extraction (OpenAI) with regex fallback

## Backend Setup (FastAPI)
1. Create virtual environment:
   - `python -m venv .venv`
   - `.venv\\Scripts\\activate`
2. Install dependencies:
   - `pip install -r requirements.txt`
3. (Optional) Configure environment:
   - `copy .env.example .env`
4. Run API:
   - `uvicorn app.main:app --reload --host 0.0.0.0 --port 8000`

Health endpoint:
- `GET http://localhost:8000/health`

Extraction endpoint:
- `POST http://localhost:8000/api/invoices/extract`
- Form fields:
  - `files` (multi-part, multiple PDFs)
  - `output_format` (`csv` or `xlsx`, default `xlsx`)
  - `use_ocr` (`true` or `false`, default `false`)

## Frontend Setup (Simple UI)
No build is required.

1. Open `Frontend/index.html` directly in browser, or serve it with a static server.
2. Set API URL (`http://localhost:8000` by default).
3. Upload PDFs, choose output format, and click **Process & Download**.

## Notes
- For OCR support, install Tesseract on your machine and ensure `tesseract` is available on PATH.
- LLM extraction activates when `OPENAI_API_KEY` is set. Otherwise regex extraction is used.
- Current version uses temporary files and in-memory output (no database).
