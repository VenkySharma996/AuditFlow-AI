import io
import json
import os
import re
import pdfplumber
from groq import Groq

GSTIN_REGEX = re.compile(r"^[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z]{1}[1-9A-Z]{1}Z[0-9A-Z]{1}$")
APPROVAL_LIMIT = 50000.0
CACHED_MODEL = None


def safe_float(value) -> float:
    if value is None:
        return 0.0
    if isinstance(value, (int, float)):
        return float(value)
    cleaned = re.sub(r"[^0-9.\-]", "", str(value))
    try:
        return float(cleaned) if cleaned else 0.0
    except ValueError:
        return 0.0


def get_active_groq_model(client: Groq) -> str:
    global CACHED_MODEL
    if CACHED_MODEL:
        return CACHED_MODEL

    models_resp = client.models.list()
    available_ids = [
        m.id for m in models_resp.data
        if getattr(m, "active", True)
    ]

    preferred_models = [
        "llama-3.1-8b-instant",
        "meta-llama/llama-4-scout-17b-16e-instruct",
        "meta-llama/llama-4-maverick-17b-128e-instruct",
        "qwen/qwen3-32b",
        "openai/gpt-oss-120b",
        "openai/gpt-oss-20b",
        "llama-3.3-70b-versatile",
    ]

    for model_id in preferred_models:
        if model_id in available_ids:
            CACHED_MODEL = model_id
            return CACHED_MODEL

    skip_keywords = (
        "whisper", "tts", "guard", "orpheus", "playai",
        "audio", "speech", "embed", "compound",
    )
    for model_id in available_ids:
        if not any(word in model_id.lower() for word in skip_keywords):
            CACHED_MODEL = model_id
            return CACHED_MODEL

    raise ValueError(f"No active chat model available on this Groq API key. Found: {available_ids}")


def extract_text_from_pdf(file_bytes: bytes) -> str:
    text_parts = []
    with pdfplumber.open(io.BytesIO(file_bytes)) as pdf:
        for page in pdf.pages:
            page_text = page.extract_text()
            if page_text:
                text_parts.append(page_text)
    return "\n".join(text_parts).strip()


def extract_invoice_data(raw_text: str) -> dict:
    api_key = os.getenv("GROQ_API_KEY")
    if not api_key:
        raise ValueError("GROQ_API_KEY is missing in .env file.")

    client = Groq(api_key=api_key)
    model_name = get_active_groq_model(client)

    system_prompt = """
    You are a strict financial invoice data extraction engine.
    Extract the following fields from the provided invoice text and return ONLY a valid JSON object:
    {
      "invoice_number": "string or UNKNOWN",
      "vendor_name": "string or UNKNOWN",
      "invoice_date": "YYYY-MM-DD or string or UNKNOWN",
      "gst_number": "15-char GSTIN string or N/A",
      "subtotal": number,
      "tax_amount": number,
      "total_amount": number
    }
    Rules:
    - Return numeric values without currency symbols or commas.
    - If subtotal is missing but total and tax exist, calculate subtotal = total - tax.
    - If tax is missing, set tax_amount to 0.
    """

    messages = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": f"Extract invoice fields from this text:\n\n{raw_text[:8000]}"},
    ]

    try:
        response = client.chat.completions.create(
            model=model_name,
            messages=messages,
            temperature=0,
            response_format={"type": "json_object"},
        )
    except Exception as e:
        if "response_format" in str(e).lower() or "json" in str(e).lower():
            response = client.chat.completions.create(
                model=model_name,
                messages=messages,
                temperature=0,
            )
        else:
            raise

    content = response.choices[0].message.content.strip()
    match = re.search(r"\{.*\}", content, re.DOTALL)
    if not match:
        raise ValueError(f"AI returned unreadable JSON format: {content[:200]}")

    parsed = json.loads(match.group(0))

    subtotal = safe_float(parsed.get("subtotal"))
    tax_amount = safe_float(parsed.get("tax_amount"))
    total_amount = safe_float(parsed.get("total_amount"))

    if subtotal == 0.0 and total_amount > 0.0:
        subtotal = round(total_amount - tax_amount, 2)

    return {
        "invoice_number": str(parsed.get("invoice_number") or "UNKNOWN").strip(),
        "vendor_name": str(parsed.get("vendor_name") or "UNKNOWN").strip(),
        "invoice_date": str(parsed.get("invoice_date") or "UNKNOWN").strip(),
        "gst_number": str(parsed.get("gst_number") or "N/A").strip().upper(),
        "subtotal": round(subtotal, 2),
        "tax_amount": round(tax_amount, 2),
        "total_amount": round(total_amount, 2),
    }


def run_compliance_audit(data: dict, is_duplicate: bool):
    risks = []

    # Rule 1: Duplicate Invoice Detection
    if is_duplicate:
        risks.append({
            "reason": f"Duplicate Invoice: '{data['invoice_number']}' from {data['vendor_name']} already exists.",
            "severity": "High",
        })

    # Rule 2: Math & Tax Calculation Verification
    expected_total = round(data["subtotal"] + data["tax_amount"], 2)
    if data["total_amount"] <= 0:
        risks.append({
            "reason": "Invalid Total Amount: Invoice total is zero or unreadable.",
            "severity": "High",
        })
    elif abs(expected_total - data["total_amount"]) > 1.0:
        risks.append({
            "reason": f"Math Mismatch: Subtotal ({data['subtotal']}) + Tax ({data['tax_amount']}) = {expected_total}, but Invoice Total is {data['total_amount']}.",
            "severity": "High",
        })

    # Rule 3: Indian GSTIN Compliance Format Check
    gstin = data["gst_number"]
    if gstin in ("N/A", "UNKNOWN", "", "NONE"):
        risks.append({
            "reason": "Missing GSTIN: Tax identification number not found on invoice.",
            "severity": "Medium",
        })
    elif not GSTIN_REGEX.match(gstin):
        risks.append({
            "reason": f"Invalid GSTIN Format: '{gstin}' does not match 15-character Indian GST standard.",
            "severity": "Medium",
        })

    # Rule 4: High-Value Spend Threshold Policy
    if data["total_amount"] > APPROVAL_LIMIT:
        risks.append({
            "reason": f"Threshold Breach: Total ₹{data['total_amount']:,.2f} exceeds ₹50,000 auto-approval limit (Manager Review Required).",
            "severity": "Medium",
        })

    # Rule 5: Missing Critical Metadata
    if data["invoice_number"] == "UNKNOWN" or data["vendor_name"] == "UNKNOWN":
        risks.append({
            "reason": "Incomplete Metadata: Invoice number or vendor name could not be verified.",
            "severity": "Low",
        })

    status = "Flagged" if len(risks) > 0 else "Approved"
    return status, risks