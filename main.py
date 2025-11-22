from fastapi import FastAPI, UploadFile, File, HTTPException, Body
from fastapi.middleware.cors import CORSMiddleware
from typing import List
import google.generativeai as genai
import os
import json

# ❌ REMOVED: load_dotenv (Render handles this automatically)
# ❌ REMOVED: Internal imports (We put the logic right here)

# --- INIT APP ---
app = FastAPI(title="Autonomous QA Agent Backend")

# --- CORS SETTINGS ---
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:8501",
        "https://autonomous-app-agent-hszcbfvzvwhc6gwif589fk.streamlit.app"
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# --- GEMINI CONFIG ---
GENAI_KEY = os.getenv("GEMINI_API_KEY")
if GENAI_KEY:
    genai.configure(api_key=GENAI_KEY)

# --- IN-MEMORY DATABASE (Replaces file storage) ---
# Since Render is stateless, we store data in variables for the session.
db = {
    "knowledge_base": "",
    "test_cases": [] 
}

# ──────────────────────────────
# 1️⃣ Health Check
# ──────────────────────────────
@app.get("/health")
async def health():
    return {"status": "ok", "message": "Backend is live 🚀"}


# ──────────────────────────────
# 2️⃣ Ingest Docs + HTML
# ──────────────────────────────
@app.post("/ingest")
async def ingest_api(files: List[UploadFile] = File(...)):
    """
    Upload support docs + HTML to build knowledge base.
    """
    global db
    db["knowledge_base"] = "" # Reset kb
    file_summary = []

    try:
        for file in files:
            content = await file.read()
            # specific logic to handle text decoding
            try:
                text = content.decode("utf-8")
                db["knowledge_base"] += f"\n--- FILE: {file.filename} ---\n{text}"
                file_summary.append(file.filename)
            except:
                file_summary.append(f"{file.filename} (Skipped - Binary)")
        
        return {
            "status": "success",
            "message": "Knowledge base built successfully!",
            "knowledge_summary": {
                "files": file_summary,
                "total_chars": len(db["knowledge_base"])
            }
        }

    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Ingestion error: {str(e)}")


# ──────────────────────────────
# 3️⃣ Generate Test Cases using Gemini
# ──────────────────────────────
@app.post("/generate-test-cases")
async def generate_test_cases_api():
    """
    Generate grounded test cases using Gemini strictly based on knowledge base.
    """
    global db
    
    if not GENAI_KEY:
        raise HTTPException(status_code=500, detail="Gemini API Key missing on server.")
    
    if not db["knowledge_base"]:
        raise HTTPException(status_code=400, detail="Knowledge base empty. Upload files first.")

    try:
        model = genai.GenerativeModel("gemini-pro")
        
        prompt = f"""
        You are a QA Lead. Based on the following documentation, generate 5-7 distinct test cases.
        Return strictly valid JSON format exactly like this:
        {{
            "test_cases": [
                {{"test_id": "TC001", "description": "Verify login...", "expected_result": "User logs in..."}}
            ]
        }}
        
        DOCUMENTATION:
        {db["knowledge_base"][:30000]} 
        """
        
        response = model.generate_content(prompt)
        
        # Clean JSON
        clean_text = response.text.replace("```json", "").replace("```", "")
        data = json.loads(clean_text)
        
        # Save to memory
        db["test_cases"] = data.get("test_cases", [])

        return {
            "status": "success",
            "total_test_cases": len(db["test_cases"]),
            "test_cases": data,
        }

    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Test case generation error: {str(e)}")


# ──────────────────────────────
# 4️⃣ Generate Selenium Scripts
# ──────────────────────────────
@app.post("/generate-scripts")
async def generate_scripts_api(selected_test_ids: List[str] = Body(...)):
    """
    Given selected test case IDs, generate runnable Selenium Python scripts.
    """
    global db
    
    if not GENAI_KEY:
        raise HTTPException(status_code=500, detail="Gemini API Key missing.")

    # Find the details of the selected test cases
    selected_cases_details = [
        tc for tc in db["test_cases"] 
        if tc["test_id"] in selected_test_ids
    ]
    
    if not selected_cases_details:
         # Fallback if memory was wiped or IDs don't match
         selected_cases_details = f"Test IDs: {selected_test_ids}"

    try:
        model = genai.GenerativeModel("gemini-pro")
        
        prompt = f"""
        Generate a robust Python Selenium script using pytest for the following Test Cases:
        {json.dumps(selected_cases_details)}
        
        Use the Page Object Model design pattern.
        
        CONTEXT FROM DOCS: 
        {db["knowledge_base"][:10000]}
        """

        response = model.generate_content(prompt)
        code = response.text.replace("```python", "").replace("```", "")

        return {
            "status": "success",
            "message": "Scripts generated successfully",
            "code": code,
        }

    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Script generation error: {str(e)}")
