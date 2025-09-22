from fastapi import FastAPI, File, UploadFile, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from typing import List
import os
import shutil
from pathlib import Path
import json

from app.workflow_orchestrator import WorkflowOrchestrator
from app.utlis.logger import get_logger
from app.config import Config

# Initialize FastAPI app
app = FastAPI(title="Rubrics Automation Service", version="1.0.0")

# Setup logging
logger = get_logger(__name__)

# Setup static files and templates (absolute paths)
static_dir = (Config.APP_DIR / "ui" / "templates" / "static")
templates_dir = (Config.APP_DIR / "ui" / "templates")
app.mount("/static", StaticFiles(directory=str(static_dir)), name="static")
templates = Jinja2Templates(directory=str(templates_dir))

# Initialize orchestrator
orchestrator = WorkflowOrchestrator()

# Ensure directories exist
os.makedirs(str(Config.INPUT_DIR), exist_ok=True)
os.makedirs(str(Config.TEMP_DIR), exist_ok=True)

# Serve extracted data (images) under /data
app.mount("/data", StaticFiles(directory=str(Config.DATA_DIR)), name="data")
@app.middleware("http")
async def log_requests(request, call_next):
    """Simple request logging to trace frontend calls."""
    try:
        logger.info(f"HTTP {request.method} {request.url.path}")
        response = await call_next(request)
        logger.info(f"HTTP {request.method} {request.url.path} -> {response.status_code}")
        return response
    except Exception as e:
        logger.error(f"HTTP {request.method} {request.url.path} EXC: {str(e)}")
        raise


@app.get("/", response_class=HTMLResponse)
async def home(request: Request):
    """Serve the main upload page"""
    return templates.TemplateResponse("index.html", {"request": request})


@app.post("/upload")
async def upload_files(
    question_paper: UploadFile = File(...),
    rubrics: UploadFile = File(...),
    solutions: UploadFile = File(...)
):
    """
    Upload and save the three required PDF files
    """
    try:
        logger.info("/upload invoked")
        # Validate file types
        allowed_types = ["application/pdf"]
        files = [
            ("question_paper.pdf", question_paper),
            ("rubrics.pdf", rubrics),
            ("solutions.pdf", solutions)
        ]
        
        for filename, file in files:
            if file.content_type not in allowed_types:
                raise HTTPException(
                    status_code=400, 
                    detail=f"File {file.filename} must be a PDF"
                )
        
        # Save files to input directory
        saved_files = {}
        for filename, file in files:
            file_path = os.path.join(str(Config.INPUT_DIR), filename)
            with open(file_path, "wb") as buffer:
                shutil.copyfileobj(file.file, buffer)
            saved_files[filename] = file_path
            logger.info(f"Saved {filename} to {file_path}")
        
        return JSONResponse({
            "status": "success",
            "message": "Files uploaded successfully",
            "files": saved_files
        })
        
    except Exception as e:
        logger.error(f"Error uploading files: {str(e)}")
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/evaluate")
async def evaluate(
    question_paper: UploadFile | None = None,
    rubrics: UploadFile | None = None,
    solutions: UploadFile | None = None
):
    """
    Process the uploaded PDFs and generate master.json
    """
    try:
        logger.info("/evaluate invoked")
        # If files are provided directly to this endpoint, save them first
        if question_paper and rubrics and solutions:
            allowed_types = ["application/pdf"]
            files = [
                ("question_paper.pdf", question_paper),
                ("rubrics.pdf", rubrics),
                ("solutions.pdf", solutions)
            ]
            for filename, file in files:
                if file.content_type not in allowed_types:
                    raise HTTPException(status_code=400, detail=f"File {file.filename} must be a PDF")
                dest = os.path.join(str(Config.INPUT_DIR), filename)
                with open(dest, "wb") as buffer:
                    shutil.copyfileobj(file.file, buffer)
                logger.info(f"Saved {filename} to {dest} (via /evaluate)")
        else:
            # Otherwise, ensure files were already uploaded
            required_files = ["question_paper.pdf", "rubrics.pdf", "solutions.pdf"]
            for filename in required_files:
                file_path = os.path.join(str(Config.INPUT_DIR), filename)
                if not os.path.exists(file_path):
                    raise HTTPException(
                        status_code=400, 
                        detail=f"Required file {filename} not found. Please upload all files first."
                    )
        
        # Run orchestrator to process files
        logger.info("Starting evaluation process...")
        result = await orchestrator.process_files()
        
        logger.info("Evaluation completed successfully")
        return JSONResponse({
            "status": "success",
            "message": "Files processed successfully",
            "questions": list(result.keys()) if result else [],
            "total_questions": len(result) if result else 0
        })
        
    except Exception as e:
        logger.error(f"Error during evaluation: {str(e)}")
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/questions")
async def get_questions():
    """
    Get list of all extracted questions
    """
    try:
        master_json_path = os.path.join(str(Config.DATA_DIR), "master.json")
        if not os.path.exists(master_json_path):
            return JSONResponse({
                "status": "error",
                "message": "No processed data found. Please upload and evaluate files first."
            })
        
        with open(master_json_path, 'r', encoding='utf-8') as f:
            data = json.load(f)
        
        return JSONResponse({
            "status": "success",
            "questions": list(data.keys()),
            "total": len(data)
        })
        
    except Exception as e:
        logger.error(f"Error getting questions: {str(e)}")
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/question/{question_id}")
async def get_question_details(question_id: str):
    """
    Get details for a specific question including text and image paths
    """
    try:
        master_json_path = os.path.join(str(Config.DATA_DIR), "master.json")
        if not os.path.exists(master_json_path):
            raise HTTPException(
                status_code=404, 
                detail="No processed data found. Please evaluate files first."
            )
        
        with open(master_json_path, 'r', encoding='utf-8') as f:
            data = json.load(f)
        
        if question_id not in data:
            raise HTTPException(
                status_code=404, 
                detail=f"Question {question_id} not found"
            )
        
        question_data = data[question_id]
        
        # Verify image files exist
        for img_type in ['rubric_imgs', 'solution_imgs']:
            if img_type in question_data:
                existing_imgs = []
                for img_path in question_data[img_type]:
                    # Convert filesystem path under data dir to web URL
                    if os.path.exists(img_path):
                        try:
                            rel_path = os.path.relpath(img_path, str(Config.DATA_DIR))
                            url_path = "/data/" + rel_path.replace(os.sep, "/")
                        except Exception:
                            url_path = img_path
                        existing_imgs.append(url_path)
                    else:
                        logger.warning(f"Image not found: {img_path}")
                question_data[img_type] = existing_imgs
        
        return JSONResponse({
            "status": "success",
            "question_id": question_id,
            "data": question_data
        })
        
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error getting question details: {str(e)}")
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/generate-rubric/{question_id}")
async def generate_rubric(question_id: str):
    """
    Generate rubric for a specific question using Gemini
    """
    try:
        # Get question details first
        master_json_path = os.path.join(str(Config.DATA_DIR), "master.json")
        if not os.path.exists(master_json_path):
            raise HTTPException(
                status_code=404, 
                detail="No processed data found. Please evaluate files first."
            )
        
        with open(master_json_path, 'r', encoding='utf-8') as f:
            data = json.load(f)
        
        if question_id not in data:
            raise HTTPException(
                status_code=404, 
                detail=f"Question {question_id} not found"
            )
        
        # Generate rubric using orchestrator
        logger.info(f"Generating rubric for {question_id}")
        rubric = await orchestrator.generate_rubric(question_id, data[question_id])
        
        return JSONResponse({
            "status": "success",
            "question_id": question_id,
            "rubric": rubric
        })
        
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error generating rubric: {str(e)}")
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/health")
async def health_check():
    """Health check endpoint"""
    return JSONResponse({
        "status": "healthy",
        "service": "Rubrics Automation Service",
        "version": "1.0.0"
    })


@app.delete("/cleanup")
async def cleanup():
    """
    Clean up temp files and reset the system
    """
    try:
        # Clear temp directory
        if os.path.exists(str(Config.TEMP_DIR)):
            shutil.rmtree(str(Config.TEMP_DIR))
            os.makedirs(str(Config.TEMP_DIR), exist_ok=True)
        
        # Clear input directory
        if os.path.exists(str(Config.INPUT_DIR)):
            shutil.rmtree(str(Config.INPUT_DIR))
            os.makedirs(str(Config.INPUT_DIR), exist_ok=True)
        
        # Remove master.json
        master_json_path = os.path.join(str(Config.DATA_DIR), "master.json")
        if os.path.exists(master_json_path):
            os.remove(master_json_path)
        
        logger.info("Cleanup completed successfully")
        return JSONResponse({
            "status": "success",
            "message": "All files cleaned up successfully"
        })
        
    except Exception as e:
        logger.error(f"Error during cleanup: {str(e)}")
        raise HTTPException(status_code=500, detail=str(e))


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000, reload=True)