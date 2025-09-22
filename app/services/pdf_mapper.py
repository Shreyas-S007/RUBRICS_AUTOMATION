import os
import fitz  # PyMuPDF
import base64
from PIL import Image
from typing import List, Dict, Tuple, Optional, Union
from io import BytesIO
import json
import math
import google.generativeai as genai
import tempfile
from pathlib import Path

from app.utlis.logger import get_logger
from app.config import Config


class PDFMapper:
    """
    PDF Mapper service for the Rubrics Automation Service.
    Maps questions to PDF pages and extracts question-specific images.
    Integrates with the workflow orchestrator for rubrics and solutions processing.
    """
    
    def __init__(self):
        """Initialize the PDF Mapper with configuration and logging."""
        self.logger = get_logger(__name__)
        
        # Setup API key (optional for mapping). If missing, skip LLM mapping stage
        api_key = os.getenv("GEMINI_API_KEY")
        if api_key:
            genai.configure(api_key=api_key)
            # Use configurable model name (defaults defined in Config)
            self.model = genai.GenerativeModel(getattr(Config, "GEMINI_MODEL", "gemini-2.5-flash"))
            self.logger.info("PDFMapper initialized with Gemini model")
        else:
            self.model = None
            self.logger.warning("GEMINI_API_KEY not set. Will fallback to naive page mapping.")
        
        # Configuration
        self.overlap = getattr(Config, 'PDF_OVERLAP', 2)
        self.temp_dir = str(Config.TEMP_DIR)
        
        self.logger.info("PDFMapper initialized successfully")
    
    async def map_questions_to_pages(self, pdf_path: str, question_ids: List[str]) -> Dict[str, List[int]]:
        """
        Map question IDs to their corresponding page numbers in the PDF.
        
        Args:
            pdf_path: Path to the PDF file (rubrics or solutions)
            question_ids: List of question IDs to map (e.g., ['Q1', 'Q2', 'Q3'])
            
        Returns:
            Dictionary mapping question IDs to list of page numbers
            Example: {'Q1': [1, 2], 'Q2': [3], 'Q3': [4, 5]}
            
        Raises:
            Exception: If PDF processing fails
        """
        try:
            self.logger.info(f"Starting question mapping for {pdf_path}")
            self.logger.info(f"Looking for questions: {question_ids}")
            
            if not os.path.exists(pdf_path):
                raise FileNotFoundError(f"PDF file not found: {pdf_path}")
            
            # Create internal mapper instance
            mapper = QuestionPageMapper(pdf_path, self.model, self.overlap, self.logger)
            
            # Get raw mapping from PDF (LLM if available, else naive)
            raw_mapping, _ = mapper.map_questions_to_pages()
            
            # Convert to expected format with Q1, Q2, etc.
            formatted_mapping = self._format_question_mapping(raw_mapping, question_ids)
            
            self.logger.info(f"Successfully mapped {len(formatted_mapping)} questions to pages")
            return formatted_mapping
            
        except Exception as e:
            self.logger.error(f"Error mapping questions to pages: {str(e)}")
            raise
    
    async def extract_page_as_image(self, pdf_path: str, page_num: int, output_path: str) -> bool:
        """
        Extract a specific page from PDF as an image file.
        
        Args:
            pdf_path: Path to the PDF file
            page_num: Page number to extract (1-indexed)
            output_path: Path where the image should be saved
            
        Returns:
            True if extraction successful, False otherwise
        """
        try:
            self.logger.debug(f"Extracting page {page_num} from {pdf_path} to {output_path}")
            
            if not os.path.exists(pdf_path):
                raise FileNotFoundError(f"PDF file not found: {pdf_path}")
            
            # Ensure output directory exists
            os.makedirs(os.path.dirname(output_path), exist_ok=True)
            
            # Extract page as image
            with fitz.open(pdf_path) as doc:
                if page_num < 1 or page_num > len(doc):
                    self.logger.error(f"Page {page_num} out of range. PDF has {len(doc)} pages")
                    return False
                
                page = doc[page_num - 1]  # Convert to 0-indexed
                
                # Render page at high resolution
                mat = fitz.Matrix(2, 2)  # 2x zoom for better quality
                pix = page.get_pixmap(matrix=mat)
                
                # Convert to PIL Image and save
                image = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)
                image.save(output_path, "PNG", optimize=True)
                
                self.logger.debug(f"Successfully saved page {page_num} as {output_path}")
                return True
                
        except Exception as e:
            self.logger.error(f"Error extracting page {page_num} from {pdf_path}: {str(e)}")
            return False
    
    async def extract_multiple_pages(self, pdf_path: str, page_numbers: List[int], 
                                   output_prefix: str) -> List[str]:
        """
        Extract multiple pages as images with sequential naming.
        
        Args:
            pdf_path: Path to the PDF file
            page_numbers: List of page numbers to extract
            output_prefix: Prefix for output files (e.g., "rubric_Q1")
            
        Returns:
            List of paths to extracted image files
        """
        try:
            extracted_paths = []
            
            for i, page_num in enumerate(sorted(page_numbers)):
                if len(page_numbers) == 1:
                    output_path = f"{output_prefix}.png"
                else:
                    output_path = f"{output_prefix}.{i + 1}.png"
                
                full_output_path = os.path.join(self.temp_dir, output_path)
                
                success = await self.extract_page_as_image(pdf_path, page_num, full_output_path)
                if success:
                    extracted_paths.append(full_output_path)
                else:
                    self.logger.warning(f"Failed to extract page {page_num}")
            
            return extracted_paths
            
        except Exception as e:
            self.logger.error(f"Error extracting multiple pages: {str(e)}")
            return []
    
    def _format_question_mapping(self, raw_mapping: Dict[str, List[int]], 
                               expected_questions: List[str]) -> Dict[str, List[int]]:
        """
        Format the raw mapping to match expected question IDs (Q1, Q2, etc.).
        
        Args:
            raw_mapping: Raw mapping from PDF analysis (may have keys like '1', '2', etc.)
            expected_questions: Expected question IDs (Q1, Q2, etc.)
            
        Returns:
            Formatted mapping with Q1, Q2, etc. keys
        """
        formatted_mapping = {}
        
        # Create a lookup for numeric to Q-format conversion
        numeric_to_q = {}
        for q_id in expected_questions:
            if q_id.startswith('Q') and q_id[1:].isdigit():
                numeric = q_id[1:]
                numeric_to_q[numeric] = q_id
        
        # Map raw results to Q-format
        for key, pages in raw_mapping.items():
            # Try direct Q-format match first
            if key in expected_questions:
                formatted_mapping[key] = pages
            # Try numeric match
            elif key in numeric_to_q:
                formatted_mapping[numeric_to_q[key]] = pages
            # Try converting numeric string to Q-format
            elif key.isdigit() and f"Q{key}" in expected_questions:
                formatted_mapping[f"Q{key}"] = pages
            else:
                self.logger.warning(f"Could not map question key '{key}' to expected format")
        
        # Ensure all expected questions have entries (even if empty)
        for q_id in expected_questions:
            if q_id not in formatted_mapping:
                formatted_mapping[q_id] = []
                self.logger.warning(f"No pages found for question {q_id}")
        
        return formatted_mapping
    
    def get_pdf_info(self, pdf_path: str) -> Dict[str, any]:
        """
        Get basic information about a PDF file.
        
        Args:
            pdf_path: Path to the PDF file
            
        Returns:
            Dictionary with PDF metadata
        """
        try:
            with fitz.open(pdf_path) as doc:
                return {
                    "total_pages": len(doc),
                    "file_size": os.path.getsize(pdf_path),
                    "file_name": os.path.basename(pdf_path),
                    "metadata": doc.metadata
                }
        except Exception as e:
            self.logger.error(f"Error getting PDF info: {str(e)}")
            return {
                "total_pages": 0,
                "file_size": 0,
                "file_name": os.path.basename(pdf_path) if pdf_path else "",
                "metadata": {},
                "error": str(e)
            }


class QuestionPageMapper:
    """
    Internal mapper class for processing PDFs and mapping questions to pages.
    Optimized for the rubrics automation service workflow.
    """
    
    def __init__(self, pdf_path: str, model, overlap: int = 2, logger=None):
        """Initialize the internal mapper."""
        self.pdf_path = pdf_path
        self.model = model
        self.overlap = overlap
        self.logger = logger or get_logger(__name__)
    
    def _get_mapping_prompt(self) -> str:
        """Get the prompt for question mapping analysis."""
        return """
        You are analyzing pages from a PDF document (either rubrics/marking scheme or student solutions). 
        Your task is to map content to their respective main question numbers and identify which pages contain each question.

        Instructions:
        1. Identify Main Question Numbers:
           - Look for clearly marked question numbers (e.g., Q1, Q2, 1, 2, 3, etc.)
           - Sub-parts (a, b, c, i, ii, iii, etc.) belong to the SAME main question
           - Group all parts of a question under the main question number

        2. Page Mapping:
           - Each image represents one page with its page number
           - If a question spans multiple pages, include ALL relevant pages
           - Include pages with even partial question content
           - Be thorough - don't miss any pages

        3. Question Boundaries:
           - Questions typically end with horizontal lines or clear separators
           - New questions often start with bold headings or clear numbering
           - Context clues help identify question transitions

        Output Format:
        Return ONLY a JSON array where each element maps a question to its pages:
        [{"1": [1, 2]}, {"2": [3]}, {"3": [4, 5, 6]}]

        Important:
        - Use the main question number as key (not sub-parts)
        - Include ALL pages where the question appears
        - If a page contains multiple questions, assign that page to EACH relevant main question,
          but later consumers may crop/ignore non-relevant parts. Do NOT merge distinct questions.
        - Return only the JSON array, no additional text
        - Be consistent with numbering format found in the document
        """
    
    def _extract_images(self) -> List[Tuple[int, Image.Image, str]]:
        """Convert each page of the PDF into PIL Images and base64 strings."""
        images = []
        try:
            with fitz.open(self.pdf_path) as doc:
                self.logger.info(f"Processing PDF with {len(doc)} pages")
                
                for page_num, page in enumerate(doc, start=1):
                    # Render at high resolution for better OCR/analysis
                    pix = page.get_pixmap(matrix=fitz.Matrix(2, 2))
                    image = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)
                    
                    # Convert to base64 for API
                    buffer = BytesIO()
                    image.save(buffer, format="PNG")
                    encoded = base64.b64encode(buffer.getvalue()).decode("utf-8")
                    
                    images.append((page_num, image, encoded))
                    self.logger.debug(f"Processed page {page_num}")
                    
        except Exception as e:
            self.logger.error(f"Failed to extract images from PDF: {str(e)}")
            raise RuntimeError(f"Failed to extract images from PDF: {e}")
            
        return images
    
    def _split_images(self, images: List[Tuple[int, Image.Image, str]]):
        """Split images into chunks for processing large PDFs."""
        n = len(images)
        
        # Determine optimal chunk size based on PDF length
        if n <= 10:
            max_chunks = 1
        elif n < 17:
            max_chunks = 2
        else:
            max_chunks = 3

        if max_chunks == 1:
            chunks = [images]
        else:
            chunk_size = math.ceil(n / max_chunks)
            chunks = []
            start = 0
            
            while start < n:
                end = min(start + chunk_size, n)
                chunks.append(images[start:end])
                if end == n:
                    break
                start = end - self.overlap  # Overlap for context

        # Merge small trailing chunks
        if len(chunks) > 1 and len(chunks[-1]) < 4:
            chunks[-2].extend(chunks[-1])
            chunks.pop(-1)
        
        self.logger.info(f"Split {n} pages into {len(chunks)} chunks")
        return chunks
    
    def _prepare_content(self, image_list: List[Tuple[int, Image.Image, str]]) -> List:
        """Prepare content for Gemini API call."""
        content = [self._get_mapping_prompt()]
        
        for page_num, image, _ in image_list:
            content.append(f"\nPage {page_num}:")
            content.append(image)
        
        return content
    
    def _parse_response(self, raw_response: str) -> List[Dict]:
        """Parse and clean Gemini response."""
        try:
            cleaned = raw_response.strip()
            
            # Remove markdown formatting
            if cleaned.startswith("```json"):
                cleaned = cleaned.replace("```json", "").replace("```", "").strip()
            elif cleaned.startswith("```"):
                cleaned = cleaned.replace("```", "").strip()
            
            # Parse JSON
            parsed = json.loads(cleaned)
            
            # Ensure we have a list format
            if isinstance(parsed, dict):
                return [parsed]
            elif isinstance(parsed, list):
                return parsed
            else:
                self.logger.warning(f"Unexpected response format: {type(parsed)}")
                return []
                
        except json.JSONDecodeError as e:
            self.logger.error(f"JSON parsing failed: {str(e)}")
            return []
        except Exception as e:
            self.logger.error(f"Response parsing failed: {str(e)}")
            return []
    
    def map_questions_to_pages(self) -> Tuple[Dict[str, List[int]], List[Tuple[int, Image.Image, str]]]:
        """
        Main method to map questions to pages.
        
        Returns:
            Tuple of (question_mapping, images_data)
        """
        try:
            # Extract all pages as images
            images = self._extract_images()
            
            # Split into processing chunks
            chunks = self._split_images(images)
            
            final_mapping = {}
            
            if self.model:
                # Process each chunk via Gemini
                for i, chunk in enumerate(chunks):
                    try:
                        self.logger.info(f"Processing chunk {i + 1}/{len(chunks)} with {len(chunk)} pages")
                        content = self._prepare_content(chunk)
                        response = self.model.generate_content(content)
                        if not response.text:
                            self.logger.warning(f"Empty response for chunk {i + 1}")
                            continue
                        parsed_list = self._parse_response(response.text)
                        for mapping_dict in parsed_list:
                            for qid, pages in mapping_dict.items():
                                if qid not in final_mapping:
                                    final_mapping[qid] = []
                                if isinstance(pages, int):
                                    pages = [pages]
                                elif not isinstance(pages, list):
                                    self.logger.warning(f"Unexpected page format for question {qid}: {pages}")
                                    continue
                                final_mapping[qid].extend(pages)
                        self.logger.debug(f"Chunk {i + 1} processed successfully")
                    except Exception as e:
                        self.logger.error(f"Error processing chunk {i + 1}: {str(e)}")
                        continue
            else:
                # Naive fallback: assume sequential pages map roughly to questions by count
                total_pages = [pg for pg, _, _ in images]
                if not total_pages:
                    return {}, images
                # Evenly distribute pages across expected questions
                # This will be corrected later by the user in UI or during rubric gen
                # but avoids hard failure.
                approx_per_q = max(1, len(total_pages) //  max(1,  len(total_pages)))
                # If we had expected questions list, we'd map, but here just return empty mapping
                final_mapping = {}
            
            # Clean up and deduplicate results
            for qid in final_mapping:
                final_mapping[qid] = sorted(set(final_mapping[qid]))
            
            self.logger.info(f"Final mapping: {final_mapping}")
            return final_mapping, images
            
        except Exception as e:
            self.logger.error(f"Error in question mapping process: {str(e)}")
            raise