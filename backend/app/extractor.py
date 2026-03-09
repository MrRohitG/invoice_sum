from __future__ import annotations

import json
import os
import re
from typing import Any

try:
    from openai import OpenAI
except Exception:  # pragma: no cover
    OpenAI = None  # type: ignore


# Relaxed GSTIN match to tolerate OCR confusions (e.g., 1 vs I) while keeping 15-char alphanumeric shape.
GST_PATTERN = re.compile(r"\b[0-9A-Z]{15}\b")
AMOUNT_PATTERN = re.compile(r"(?:Rs\.?\s*)?([\d,]+(?:\.\d{1,2})?)")


def _normalize_amount(value: str) -> str:
    value = value.strip().replace(",", "")
    try:
        return f"{float(value):.2f}"
    except ValueError:
        return value


def _extract_amount_from_line(line: str) -> str:
    matches = AMOUNT_PATTERN.findall(line)
    if not matches:
        return ""

    # Ignore percentage-only lines like "SGST @ 9 %" when no amount is present.
    if "%" in line and len(matches) == 1:
        try:
            if float(matches[0].replace(",", "")) <= 28:
                return ""
        except ValueError:
            pass

    return _normalize_amount(matches[-1])


def _search_amount(text: str, patterns: list[str]) -> str:
    for line in text.splitlines():
        clean = line.strip()
        if not clean:
            continue
        if any(re.search(p, clean, flags=re.IGNORECASE) for p in patterns):
            val = _extract_amount_from_line(clean)
            if val:
                return val
    return ""


def _extract_party_name_and_date(text: str) -> tuple[str, str]:
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    party_name = ""
    invoice_date = ""

    for i, line in enumerate(lines):
        if re.search(r"\bdate\s*:", line, flags=re.IGNORECASE):
            date_match = re.search(r"\bdate\s*:\s*([0-3]?\d/[0-1]?\d/\d{4})", line, flags=re.IGNORECASE)
            if date_match:
                invoice_date = date_match.group(1)

            before_date = re.sub(r"\bdate\s*:.*$", "", line, flags=re.IGNORECASE).strip(" :-")

            # If line is just "BILL TO", pick the next meaningful customer line.
            if before_date and not re.fullmatch(r"bill\s*to", before_date, flags=re.IGNORECASE):
                party_name = before_date
            else:
                for j in range(i + 1, min(i + 6, len(lines))):
                    candidate = lines[j].strip(" :-")
                    if not candidate:
                        continue
                    if re.search(r"ship\s*to|party\s*gstin|state\s*:|invoice\s*no", candidate, flags=re.IGNORECASE):
                        continue
                    party_name = candidate
                    break
            break

    return party_name, invoice_date


def _extract_invoice_number(text: str) -> tuple[str, str]:
    invoice_number = ""
    invoice_series = ""
    match = re.search(
        r"(?:invoice\s*(?:no\.?|number|#)\s*[:\-]?\s*)([A-Za-z0-9\-/]+)",
        text,
        flags=re.IGNORECASE,
    )
    if match:
        invoice_number = match.group(1).strip()
        if "/" in invoice_number:
            invoice_series = invoice_number.split("/")[0].strip()
    return invoice_number, invoice_series


def _extract_party_gstin(text: str) -> str:
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]

    for i, line in enumerate(lines):
        if re.search(r"party\s*gstin\s*no", line, flags=re.IGNORECASE):
            window = " ".join(lines[i : min(i + 4, len(lines))]).upper()
            candidates = re.findall(r"\b[0-9A-Z]{15}\b", window)
            if candidates:
                return candidates[0]

    # Fallback: if multiple GSTIN-like values exist, first is usually seller and second is party.
    all_candidates = re.findall(r"\b[0-9A-Z]{15}\b", text.upper())
    if len(all_candidates) >= 2:
        return all_candidates[1]
    if all_candidates:
        return all_candidates[0]

    return ""


def _extract_with_regex(text: str) -> dict[str, str]:
    party_name, invoice_date = _extract_party_name_and_date(text)
    invoice_number, invoice_series = _extract_invoice_number(text)
    party_gstin = _extract_party_gstin(text)

    total_sale_value_before_gst = _search_amount(text, [r"total\s*sale\s*value\s*before\s*adding\s*gst"])
    sgst = _search_amount(text, [r"\bsgst\b"])
    igst = _search_amount(text, [r"\bigst\b"])
    grand_total = _search_amount(text, [r"\bgrand\s*total\b"])

    return {
        "party_name": party_name,
        "invoice_number": invoice_number,
        "invoice_series": invoice_series,
        "invoice_date": invoice_date,
        "party_gstin_no": party_gstin,
        "total_sale_value_before_gst": total_sale_value_before_gst,
        "sgst": sgst,
        "igst": igst,
        "grand_total": grand_total,
    }


def _extract_json_block(text: str) -> dict[str, Any] | None:
    start = text.find("{")
    end = text.rfind("}")
    if start == -1 or end == -1 or end <= start:
        return None
    try:
        return json.loads(text[start : end + 1])
    except json.JSONDecodeError:
        return None


def _extract_with_llm(text: str) -> dict[str, str] | None:
    api_key = os.getenv("OPENAI_API_KEY", "").strip()
    model = os.getenv("OPENAI_MODEL", "gpt-4o-mini")
    if not api_key or OpenAI is None:
        return None

    client = OpenAI(api_key=api_key)
    prompt = (
        "Extract invoice data and return only JSON with keys: "
        "party_name, invoice_number, invoice_series, invoice_date, party_gstin_no, "
        "total_sale_value_before_gst, sgst, igst, grand_total. "
        "Use empty string if not found."
    )

    response = client.responses.create(
        model=model,
        input=[
            {"role": "system", "content": "You extract structured fields from invoices."},
            {"role": "user", "content": prompt + "\n\nInvoice text:\n" + text[:12000]},
        ],
    )

    content = getattr(response, "output_text", "") or ""
    data = _extract_json_block(content)
    if not data:
        return None

    keys = [
        "party_name",
        "invoice_number",
        "invoice_series",
        "invoice_date",
        "party_gstin_no",
        "total_sale_value_before_gst",
        "sgst",
        "igst",
        "grand_total",
    ]
    return {k: str(data.get(k, "") or "") for k in keys}


def extract_invoice_fields(text: str, filename: str = "") -> dict[str, str]:
    llm_first = os.getenv("USE_LLM_FIRST", "true").lower() == "true"

    if llm_first:
        llm_result = _extract_with_llm(text)
        if llm_result:
            return llm_result

    regex_result = _extract_with_regex(text)
    if any(regex_result.values()):
        return regex_result

    llm_result = _extract_with_llm(text)
    if llm_result:
        return llm_result

    return {
        "party_name": "",
        "invoice_number": "",
        "invoice_series": "",
        "invoice_date": "",
        "party_gstin_no": "",
        "total_sale_value_before_gst": "",
        "sgst": "",
        "igst": "",
        "grand_total": "",
    }
