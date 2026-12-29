import csv
import io
import os
from fastapi import FastAPI, File, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from dotenv import load_dotenv

import database
import audit_engine

load_dotenv()

# Server start ayinappude SQLite tables automatic ga create avuthayi
database.init_db()

app = FastAPI(title="AuditFlow - AI Invoice & Compliance Engine")

app.mount("/static", StaticFiles(directory="static"), name="static")

DEMO_INVOICES = {
    "valid": {
        "filename": "Sample_Valid_CloudTech_Invoice.pdf",
        "text": """
        TAX INVOICE
        Vendor: CloudTech Solutions Pvt Ltd
        GSTIN: 29ABCDE1234F1Z5
        Invoice Number: INV-2026-1042
        Invoice Date: 2026-12-15
        Description: Cloud Infrastructure & API Maintenance (Q4)
        Subtotal: Rs. 25,000.00
        GST (18%): Rs. 4,500.00
        Grand Total: Rs. 29,500.00
        """,
    },
    "fraud": {
        "filename": "Sample_Suspicious_Vendor_Bill.pdf",
        "text": """
        COMMERCIAL BILL
        Vendor: Apex Supply Traders
        GSTIN: 99INVALIDGST00
        Invoice No: APX-8821
        Date: 2026-12-18
        Items: Office Hardware Bulk Purchase
        Subtotal: Rs. 18,000.00
        Tax (18%): Rs. 3,240.00
        Total Payable: Rs. 26,500.00
        """,
    },
    "high_value": {
        "filename": "Sample_Enterprise_Server_Order.pdf",
        "text": """
        TAX INVOICE
        Vendor: Infosys Enterprise Systems Ltd
        GSTIN: 27AABCI1234K1Z2
        Invoice Number: INF-2026-9901
        Invoice Date: 2026-12-20
        Description: Annual Enterprise Data Center License
        Subtotal: Rs. 65,000.00
        IGST (18%): Rs. 11,700.00
        Grand Total: Rs. 76,700.00
        """,
    },
}


@app.get("/")
def home():
    return FileResponse("static/index.html")


@app.get("/health")
def health_check():
    api_loaded = bool(os.getenv("GROQ_API_KEY"))
    return {"status": "online", "groq_key_configured": api_loaded}


@app.post("/upload-invoice")
async def upload_invoice(file: UploadFile = File(...)):
    if not file.filename.lower().endswith(".pdf"):
        raise HTTPException(status_code=400, detail="Only PDF invoice files are supported.")

    try:
        file_bytes = await file.read()
        raw_text = audit_engine.extract_text_from_pdf(file_bytes)
        if not raw_text:
            raise HTTPException(
                status_code=400,
                detail="Could not read text from this PDF. Please upload a text-based PDF invoice.",
            )

        extracted = audit_engine.extract_invoice_data(raw_text)
        is_duplicate = database.check_duplicate(extracted["invoice_number"], extracted["vendor_name"])
        status, risks = audit_engine.run_compliance_audit(extracted, is_duplicate)
        invoice_id = database.save_invoice_and_logs(file.filename, extracted, status, risks)

        return {
            "id": invoice_id,
            "filename": file.filename,
            "data": extracted,
            "status": status,
            "risks": risks,
        }
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Audit processing failed: {str(e)}")


@app.post("/demo-invoice/{scenario}")
def run_demo_invoice(scenario: str):
    if scenario not in DEMO_INVOICES:
        raise HTTPException(status_code=404, detail="Invalid demo scenario.")

    demo = DEMO_INVOICES[scenario]
    try:
        extracted = audit_engine.extract_invoice_data(demo["text"])
        is_duplicate = database.check_duplicate(extracted["invoice_number"], extracted["vendor_name"])
        status, risks = audit_engine.run_compliance_audit(extracted, is_duplicate)
        invoice_id = database.save_invoice_and_logs(demo["filename"], extracted, status, risks)

        return {
            "id": invoice_id,
            "filename": demo["filename"],
            "data": extracted,
            "status": status,
            "risks": risks,
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Demo audit failed: {str(e)}")


@app.get("/invoices")
def list_invoices(status: str = Query(default=None)):
    return database.get_all_invoices(status_filter=status)


@app.get("/dashboard-stats")
def dashboard_stats():
    return database.get_dashboard_stats()


@app.delete("/invoices/{invoice_id}")
def remove_invoice(invoice_id: int):
    database.delete_invoice(invoice_id)
    return {"message": "Invoice deleted successfully"}


@app.get("/export-csv")
def export_csv():
    invoices = database.get_all_invoices()
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow([
        "ID", "Filename", "Invoice Number", "Vendor Name", "Date",
        "GSTIN", "Subtotal (INR)", "Tax (INR)", "Total (INR)",
        "Audit Status", "Risk Flags", "Processed At"
    ])

    for inv in invoices:
        risk_summary = " | ".join(
            [f"[{r['severity']}] {r['risk_reason']}" for r in inv["risks"]]
        ) or "None"
        writer.writerow([
            inv["id"], inv["filename"], inv["invoice_number"], inv["vendor_name"],
            inv["invoice_date"], inv["gst_number"], inv["subtotal"], inv["tax_amount"],
            inv["total_amount"], inv["status"], risk_summary, inv["created_at"]
        ])

    output.seek(0)
    return StreamingResponse(
        iter([output.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=auditflow_compliance_report.csv"},
    )