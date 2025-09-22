# IMPLEMENTATION.md
## Rubrics Automation Service — Phase 1  

---

## 🎯 Goal
The service automates **rubrics generation** from three input PDFs:  
- **Question Paper** (text of questions)  
- **Partial Rubrics** (marking scheme in PDF)  
- **Solutions** (student answers/solutions in PDF)  

The system extracts, organizes, and aligns information from these PDFs, then leverages an LLM (Gemini) to generate detailed rubrics **per question**.  

---

## 🏗️ High-Level Workflow
1. **User Upload**  
   - Uploads 3 separate PDFs (question paper, rubrics, solutions) via UI.  
   - Clicks `Evaluate`.  

2. **Processing**  
   - **Question Paper** → Extract all questions into structured JSON `{Q1: "text", Q2: "text", …}`.  
   - **Rubrics PDF** → Use `pdf_mapper.py` to map questions → pages. Extract relevant pages as images.  
   - **Solution PDF** → Same mapping approach, extract solution images.  
   - Store all extracted images in **temp folder** with a flat, clean naming convention.  
   - Build a **master JSON** that consolidates all data per question.  

3. **Review / Cross-check**  
   - UI lists all question numbers.  
   - Clicking a question shows either:  
     - The **master JSON entry**, or  
     - A structured view: question text + rubric images + solution images.  

4. **Rubric Generation**  
   - On-demand: User clicks **Generate Rubric** for a question.  
   - The service fetches its question text + associated images and calls Gemini with a well-defined prompt.  
   - The generated rubric is displayed on the UI.  

---

## 📂 Folder Structure
```
rubrics-service/
├── app/
│   ├── main.py                  # FastAPI app entrypoint (API + UI backend)
│   ├── workflow_orchestrator.py # Orchestration logic (ties everything together)
│   ├── services/
│   │   ├── question_extractor.py  # Extract questions (JSON) from question paper
│   │   ├── pdf_mapper.py          # Existing logic to map questions → pages + images
│   │   ├── rubric_generator.py    # Calls Gemini with (question text + images)
│   │   └── __init__.py
│   ├── ui/
│   │   ├── templates/
│   │   │   └── index.html         # Upload page + question browser
│   │   ├── static/
│   │   │   ├── js/app.js          # Frontend interactions (upload, evaluate, generate)
│   │   │   └── css/styles.css     # UI styling
│   │   └── __init__.py
│   ├── utils/
│   │   ├── file_utils.py          # Save images, manage naming (rubric_Q1.png, etc.)
│   │   ├── json_utils.py          # Read/write master JSON
│   │   └── logger.py              # Centralized logging
│   ├── config.py                  # API keys, model config, temp paths
│   └── __init__.py
│
├── data/
│   ├── input/                     # Uploaded PDFs
│   │   ├── question_paper.pdf
│   │   ├── rubrics.pdf
│   │   └── solutions.pdf
│   ├── temp/                      # Extracted images
│   │   ├── rubric_Q1.png
│   │   ├── rubric_Q2.1.png
│   │   ├── solution_Q1.png
│   │   └── solution_Q2.1.png
│   └── master.json                # Consolidated mapping of all data
│
├── tests/                         # Unit tests (later phases)
├── requirements.txt
├── README.md
└── .gitignore
```

---

## 📑 Master JSON Structure
This is the **single source of truth** after processing.  

```json
{
  "Q1": {
    "question": "Explain Newton’s 2nd Law of Motion.",
    "rubric_imgs": ["data/temp/rubric_Q1.png"],
    "solution_imgs": ["data/temp/solution_Q1.png"]
  },
  "Q2": {
    "question": "What is Ohm’s Law?",
    "rubric_imgs": ["data/temp/rubric_Q2.1.png", "data/temp/rubric_Q2.2.png"],
    "solution_imgs": ["data/temp/solution_Q2.1.png"]
  }
}
```

- **Keys** → Question IDs (`Q1`, `Q2`, …).  
- **Values** → Question text + paths to rubric and solution images.  
- **Flat temp folder naming convention** ensures easy debugging.  

---

## 🖥️ User Interface Flow
1. **Upload Screen**  
   - Three file inputs: `Question Paper`, `Rubrics`, `Solutions`.  
   - Button: `Evaluate`.  

2. **Evaluation Step**  
   - Backend runs orchestrator: extracts questions, maps images, builds `master.json`.  
   - Frontend shows **list of question numbers** (`Q1`, `Q2`, …).  

3. **Question View**  
   - When clicking on `Q1`:  
     - Option A: Show raw JSON entry from `master.json`.  
     - Option B: Show:  
       - Question Text  
       - Rubric Images (display thumbnails or inline)  
       - Solution Images  
     - Button: **Generate Rubric**  

4. **Rubric Generation**  
   - On click, backend calls Gemini with `(question text + rubric_imgs + solution_imgs)`.  
   - Display generated rubric below the images.  

---

## 🔑 Design Decisions
- **Hybrid Storage (Option C)**  
  - Store images locally in `data/temp/`.  
  - Keep file paths in JSON.  
  - Convert to base64 only at API call to Gemini.  
- **Flat Naming Convention**  
  - Easy to debug, avoids subfolder complexity.  
  - Example: `rubric_Q3.2.png`, `solution_Q3.1.png`.  
- **Single Orchestrator**  
  - `workflow_orchestrator.py` manages entire pipeline:  
    - Extract → Map → Save Images → Build JSON.  
- **UI First Approach**  
  - User can verify outputs before generating rubrics.  
  - Provides transparency and debugging during Phase 1.  
- **Future-Proofing**  
  - Later replace `data/temp/` with DB or S3.  
  - No workflow changes needed — just update storage utils.  

---

## 📌 Phase 1 Deliverables
- Working **backend pipeline** (`question_extractor`, `pdf_mapper`, `workflow_orchestrator`).  
- **Master JSON** generated for all uploaded PDFs.  
- **UI** to upload PDFs, view extracted questions, preview images, and generate rubric per question.  
- Integration with Gemini for rubric generation (on-demand).  

---

✅ This document defines the **architecture, workflow, and storage strategy** for Phase 1 of your Rubrics Automation Service.  
