import os
import json
import asyncio
from pathlib import Path
from typing import Dict, List, Any, Optional

from app.services.question_extractor import QuestionExtractor
from app.services.pdf_mapper import PDFMapper
from app.services.rubric_generator import RubricGenerator
from app.utlis.files_utils import FileUtils
from app.utlis.json_utils import JSONUtils
from app.utlis.logger import get_logger
from app.config import Config


class WorkflowOrchestrator:
    """
    Orchestrates the entire workflow for rubrics automation:
    1. Extract questions from question paper
    2. Map and extract images from rubrics PDF
    3. Map and extract images from solutions PDF
    4. Build master JSON with all consolidated data
    5. Generate rubrics on-demand using Gemini
    """
    
    def __init__(self):
        self.logger = get_logger(__name__)
        self.question_extractor = QuestionExtractor()
        self.pdf_mapper = PDFMapper()
        self.rubric_generator = RubricGenerator()
        self.file_utils = FileUtils()
        self.json_utils = JSONUtils()
        
        # Ensure directories exist
        os.makedirs(Config.DATA_DIR, exist_ok=True)
        os.makedirs(Config.TEMP_DIR, exist_ok=True)
        os.makedirs(Config.INPUT_DIR, exist_ok=True)
    
    async def process_files(self) -> Dict[str, Any]:
        """
        Main orchestration method that processes all uploaded PDFs
        and generates the master JSON
        
        Returns:
            Dict containing the master JSON structure
        """
        try:
            self.logger.info("Starting file processing workflow...")
            
            # Define file paths
            question_paper_path = os.path.join(str(Config.INPUT_DIR), "question_paper.pdf")
            rubrics_path = os.path.join(str(Config.INPUT_DIR), "rubrics.pdf")
            solutions_path = os.path.join(str(Config.INPUT_DIR), "solutions.pdf")
            
            # Validate all files exist
            self._validate_input_files([question_paper_path, rubrics_path, solutions_path])
            
            # Step 1: Extract questions from question paper
            self.logger.info("Step 1: Extracting questions from question paper...")
            questions_dict = await self._extract_questions(question_paper_path)
            
            if not questions_dict:
                raise Exception("No questions extracted from question paper")
            
            self.logger.info(f"Extracted {len(questions_dict)} questions")
            
            # Step 2: Process rubrics PDF - map questions to pages and extract images
            self.logger.info("Step 2: Processing rubrics PDF...")
            rubrics_mapping = await self._process_pdf_with_mapping(
                rubrics_path, 
                list(questions_dict.keys()), 
                "rubric"
            )
            
            # Step 3: Process solutions PDF - map questions to pages and extract images
            self.logger.info("Step 3: Processing solutions PDF...")
            solutions_mapping = await self._process_pdf_with_mapping(
                solutions_path, 
                list(questions_dict.keys()), 
                "solution"
            )
            
            # Step 4: Build master JSON
            self.logger.info("Step 4: Building master JSON...")
            master_data = self._build_master_json(
                questions_dict, 
                rubrics_mapping, 
                solutions_mapping
            )
            
            # Step 5: Save master JSON
            master_json_path = os.path.join(str(Config.DATA_DIR), "master.json")
            self.json_utils.save_json(master_data, master_json_path)
            
            self.logger.info(f"Workflow completed successfully. Master JSON saved to {master_json_path}")
            return master_data
            
        except Exception as e:
            self.logger.error(f"Error in workflow orchestration: {str(e)}")
            raise
    
    async def generate_rubric(self, question_id: str, question_data: Dict[str, Any]) -> str:
        """
        Generate rubric for a specific question using Gemini
        
        Args:
            question_id: The question identifier (e.g., "Q1")
            question_data: Dictionary containing question text and image paths
            
        Returns:
            Generated rubric text
        """
        try:
            self.logger.info(f"Generating rubric for {question_id}")
            
            # Validate question data
            if "question" not in question_data:
                raise ValueError(f"No question text found for {question_id}")
            
            question_text = question_data["question"]
            rubric_images = question_data.get("rubric_imgs", [])
            solution_images = question_data.get("solution_imgs", [])
            
            # Validate image files exist
            all_images = rubric_images + solution_images
            existing_images = []
            
            for img_path in all_images:
                if os.path.exists(img_path):
                    existing_images.append(img_path)
                else:
                    self.logger.warning(f"Image file not found: {img_path}")
            
            if not existing_images:
                self.logger.warning(f"No images found for {question_id}, generating rubric with text only")
            
            # Generate rubric using the rubric generator service
            rubric = await self.rubric_generator.generate_rubric(
                question_text=question_text,
                rubric_images=rubric_images,
                solution_images=solution_images
            )
            
            self.logger.info(f"Successfully generated rubric for {question_id}")
            return rubric
            
        except Exception as e:
            self.logger.error(f"Error generating rubric for {question_id}: {str(e)}")
            raise
    
    def _validate_input_files(self, file_paths: List[str]) -> None:
        """
        Validate that all required input files exist
        
        Args:
            file_paths: List of file paths to validate
            
        Raises:
            FileNotFoundError: If any required file is missing
        """
        for file_path in file_paths:
            if not os.path.exists(file_path):
                raise FileNotFoundError(f"Required file not found: {file_path}")
            
            if os.path.getsize(file_path) == 0:
                raise ValueError(f"File is empty: {file_path}")
    
    async def _extract_questions(self, question_paper_path: str) -> Dict[str, str]:
        """
        Extract questions from question paper PDF
        
        Args:
            question_paper_path: Path to the question paper PDF
            
        Returns:
            Dictionary with question IDs as keys and question text as values
        """
        try:
            questions = await self.question_extractor.extract_questions(question_paper_path)
            
            # Ensure we have proper question IDs (Q1, Q2, etc.)
            if questions and not all(key.startswith('Q') for key in questions.keys()):
                # If questions don't have proper IDs, create them
                formatted_questions = {}
                for i, (key, value) in enumerate(questions.items(), 1):
                    formatted_questions[f"Q{i}"] = value
                return formatted_questions
            
            return questions
            
        except Exception as e:
            self.logger.error(f"Error extracting questions: {str(e)}")
            raise
    
    async def _process_pdf_with_mapping(
        self, 
        pdf_path: str, 
        question_ids: List[str], 
        image_type: str
    ) -> Dict[str, List[str]]:
        """
        Process PDF using mapper to extract question-specific images
        
        Args:
            pdf_path: Path to the PDF file
            question_ids: List of question IDs to map
            image_type: Type of images being extracted ('rubric' or 'solution')
            
        Returns:
            Dictionary mapping question IDs to lists of image paths
        """
        try:
            # Use PDF mapper to map questions to pages
            question_to_pages = await self.pdf_mapper.map_questions_to_pages(
                pdf_path, 
                question_ids
            )
            
            image_mapping = {}
            
            for question_id, pages in question_to_pages.items():
                if not pages:
                    self.logger.warning(f"No pages found for {question_id} in {image_type} PDF")
                    image_mapping[question_id] = []
                    continue
                
                question_images = []
                
                for page_num in pages:
                    # Generate image filename following flat naming convention
                    if len(pages) == 1:
                        image_filename = f"{image_type}_{question_id}.png"
                    else:
                        page_index = pages.index(page_num) + 1
                        image_filename = f"{image_type}_{question_id}.{page_index}.png"
                    
                    image_path = os.path.join(str(Config.TEMP_DIR), image_filename)
                    
                    # Extract page as image
                    success = await self.pdf_mapper.extract_page_as_image(
                        pdf_path, 
                        page_num, 
                        image_path
                    )
                    
                    if success and os.path.exists(image_path):
                        question_images.append(image_path)
                        self.logger.debug(f"Extracted {image_type} image: {image_path}")
                    else:
                        self.logger.warning(f"Failed to extract {image_type} image for {question_id}, page {page_num}")
                
                image_mapping[question_id] = question_images
            
            return image_mapping
            
        except Exception as e:
            self.logger.error(f"Error processing {image_type} PDF: {str(e)}")
            raise
    
    def _build_master_json(
        self, 
        questions_dict: Dict[str, str], 
        rubrics_mapping: Dict[str, List[str]], 
        solutions_mapping: Dict[str, List[str]]
    ) -> Dict[str, Any]:
        """
        Build the master JSON structure combining all extracted data
        
        Args:
            questions_dict: Dictionary of question IDs to question text
            rubrics_mapping: Dictionary of question IDs to rubric image paths
            solutions_mapping: Dictionary of question IDs to solution image paths
            
        Returns:
            Master JSON dictionary
        """
        master_data = {}
        
        for question_id in questions_dict.keys():
            master_data[question_id] = {
                "question": questions_dict[question_id],
                "rubric_imgs": rubrics_mapping.get(question_id, []),
                "solution_imgs": solutions_mapping.get(question_id, [])
            }
        
        # Log summary
        total_rubric_imgs = sum(len(imgs) for imgs in rubrics_mapping.values())
        total_solution_imgs = sum(len(imgs) for imgs in solutions_mapping.values())
        
        self.logger.info(f"Master JSON built with {len(master_data)} questions, "
                        f"{total_rubric_imgs} rubric images, {total_solution_imgs} solution images")
        
        return master_data
    
    async def get_master_data(self) -> Optional[Dict[str, Any]]:
        """
        Get the current master data if it exists
        
        Returns:
            Master JSON data or None if not found
        """
        try:
            master_json_path = os.path.join(str(Config.DATA_DIR), "master.json")
            if os.path.exists(master_json_path):
                return self.json_utils.load_json(master_json_path)
            return None
        except Exception as e:
            self.logger.error(f"Error loading master data: {str(e)}")
            return None
    
    def cleanup_temp_files(self) -> None:
        """
        Clean up temporary files
        """
        try:
            self.file_utils.cleanup_directory(Config.TEMP_DIR)
            self.logger.info("Temporary files cleaned up successfully")
        except Exception as e:
            self.logger.error(f"Error cleaning up temp files: {str(e)}")
    
    def get_workflow_status(self) -> Dict[str, Any]:
        """
        Get current workflow status and statistics
        
        Returns:
            Dictionary with workflow status information
        """
        try:
            master_json_path = os.path.join(Config.DATA_DIR, "master.json")
            
            if not os.path.exists(master_json_path):
                return {
                    "status": "not_processed",
                    "message": "No files have been processed yet"
                }
            
            master_data = self.json_utils.load_json(master_json_path)
            
            total_questions = len(master_data)
            total_rubric_imgs = sum(len(data.get("rubric_imgs", [])) for data in master_data.values())
            total_solution_imgs = sum(len(data.get("solution_imgs", [])) for data in master_data.values())
            
            return {
                "status": "processed",
                "total_questions": total_questions,
                "total_rubric_images": total_rubric_imgs,
                "total_solution_images": total_solution_imgs,
                "questions": list(master_data.keys())
            }
            
        except Exception as e:
            self.logger.error(f"Error getting workflow status: {str(e)}")
            return {
                "status": "error",
                "message": str(e)
            }