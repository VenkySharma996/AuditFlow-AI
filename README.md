# AuditFlow AI — Automated Invoice & GST Compliance Audit Platform
<img width="1901" height="908" alt="auditflow-dashboard png" src="https://github.com/user-attachments/assets/8e9c3deb-7ca3-4619-8d79-9f010e757def"/>


**Live Demo:** https://auditflow-ai-venky.onrender.com  
**GitHub Repo:** https://github.com/VenkySharma996/AuditFlow-AI

## Overview
AuditFlow AI automates vendor invoice verification using LLM-based structured extraction and deterministic business compliance rules. It extracts financial fields from PDF invoices and flags duplicate billing, math/tax mismatches, invalid Indian GSTIN formats, and high-value approval breaches.

## Key Features
* **AI Structured Extraction:** Parses PDFs with `pdfplumber` and Groq LLM API (JSON mode with dynamic active-model fallback).
* **5-Rule Compliance Engine:**
  1. Duplicate Invoice Detection (Vendor + Invoice # SQL lookup)
  2. Math & Tax Verification (`Subtotal + Tax == Total`)
  3. 15-Character Indian GSTIN Format Validation (Regex)
  4. High-Value Spend Alerts (> ₹50,000 Manager Review)
  5. Incomplete Metadata Flagging
* **Enterprise Dashboard:** Real-time KPI cards, search & status filters, 1-click demo invoices, and downloadable CSV audit reports.

## Tech Stack
Python · FastAPI · Uvicorn · SQLite · Groq API · pdfplumber · HTML5 · Tailwind CSS · JavaScript · Render

## Note
Hosted on Render free tier — first load after inactivity may take ~50 seconds to wake up.

## Run Locally
1. Clone the repo: `git clone https://github.com/VenkySharma996/AuditFlow-AI.git`
2. Install dependencies: `pip install -r requirements.txt`
3. Create a `.env` file and add `GROQ_API_KEY=your_key_here`
4. Start the server: `uvicorn main:app --reload`
