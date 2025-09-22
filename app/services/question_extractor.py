import os
import json
import re
from typing import Dict, Optional
import google.generativeai as genai
from PyPDF2 import PdfReader
from dotenv import load_dotenv

from app.utlis.logger import get_logger

# Load environment variables
load_dotenv()

class QuestionExtractor:
    """
    Service for extracting questions from question paper PDFs and converting them
    to structured JSON format with proper Q1, Q2, etc. identifiers
    """
    
    def __init__(self):
        self.logger = get_logger(__name__)
        
        # Configure Gemini API if available (fallback to local heuristics if not)
        api_key = os.getenv("GEMINI_API_KEY")
        if api_key:
            genai.configure(api_key=api_key)
            # Use configurable model name with default to gemini-2.5-flash
            from app.config import Config
            self.model = genai.GenerativeModel(getattr(Config, "GEMINI_MODEL", "gemini-2.5-flash"))
            self.logger.info("QuestionExtractor initialized with Gemini model")
        else:
            self.model = None
            self.logger.warning("GEMINI_API_KEY not set. Falling back to local question extraction.")
    
    async def extract_questions(self, pdf_path: str) -> Dict[str, str]:
        """
        Extract questions from a PDF file and return them in structured format
        
        Args:
            pdf_path: Path to the question paper PDF
            
        Returns:
            Dictionary with question IDs (Q1, Q2, etc.) as keys and question text as values
            
        Raises:
            Exception: If extraction fails or no questions found
        """
        try:
            self.logger.info(f"Starting question extraction from {pdf_path}")
            
            # Extract text from PDF
            text = self._extract_text_from_pdf(pdf_path)
            if not text.strip():
                raise Exception("No text could be extracted from the PDF")
            
            self.logger.info(f"Extracted {len(text)} characters from PDF")
            
            # Get questions using Gemini if available; otherwise use fallback
            if self.model:
                questions_dict = await self._get_questions_json(text)
            else:
                questions_dict = self._fallback_extract_questions(text)
            
            if not questions_dict:
                raise Exception("No questions could be extracted from the text")
            
            self.logger.info(f"Successfully extracted {len(questions_dict)} questions")
            return questions_dict
            
        except Exception as e:
            self.logger.error(f"Error extracting questions from {pdf_path}: {str(e)}")
            raise

    def _fallback_extract_questions(self, text: str) -> Dict[str, str]:
        """
        Simple heuristic-based question extraction when Gemini is unavailable.
        Splits on lines that look like question starts (e.g., '1.', 'Q1', '1)') and groups
        subsequent lines until the next question start.
        """
        try:
            lines = [ln.strip() for ln in text.splitlines()]
            question_blocks = []
            current = []

            def is_q_start(s: str) -> bool:
                return bool(re.match(r"^(Q\d+\b|\d+\s*[\.)])", s))

            for ln in lines:
                if not ln:
                    continue
                if is_q_start(ln) and current:
                    question_blocks.append(" ".join(current).strip())
                    current = [ln]
                else:
                    current.append(ln)

            if current:
                question_blocks.append(" ".join(current).strip())

            questions: Dict[str, str] = {}
            for i, qb in enumerate(question_blocks, 1):
                # Normalize whitespace
                qb_norm = re.sub(r"\s+", " ", qb).strip()
                questions[f"Q{i}"] = qb_norm

            # If nothing detected, fallback to whole text as Q1 (trimmed)
            if not questions and text.strip():
                questions["Q1"] = re.sub(r"\s+", " ", text.strip())

            return questions
        except Exception:
            # Last-resort fallback
            return {"Q1": text[:2000]}
    
    def _extract_text_from_pdf(self, file_path: str) -> str:
        """
        Extract text content from PDF file
        
        Args:
            file_path: Path to the PDF file
            
        Returns:
            Extracted text content
            
        Raises:
            Exception: If PDF cannot be read or is empty
        """
        try:
            if not os.path.exists(file_path):
                raise FileNotFoundError(f"PDF file not found: {file_path}")
            
            reader = PdfReader(file_path)
            if len(reader.pages) == 0:
                raise Exception("PDF file has no pages")
            
            text = ""
            for page_num, page in enumerate(reader.pages):
                page_text = page.extract_text() or ""
                text += page_text
                self.logger.debug(f"Extracted {len(page_text)} characters from page {page_num + 1}")
            
            return text.strip()
            
        except Exception as e:
            self.logger.error(f"Error extracting text from PDF: {str(e)}")
            raise
    
    async def _get_questions_json(self, text: str) -> Dict[str, str]:
        """
        Use Gemini to extract questions from text and return structured JSON
        
        Args:
            text: Extracted text from question paper
            
        Returns:
            Dictionary with Q1, Q2, etc. as keys and question text as values
        """
        try:
            prompt = self._build_extraction_prompt(text)
            
            self.logger.debug("Sending request to Gemini for question extraction")
            response = self.model.generate_content(prompt)
            
            if not response.text:
                raise Exception("Empty response from Gemini API")
            
            # Parse the response and extract questions
            questions_dict = self._parse_gemini_response(response.text)
            
            return questions_dict
            
        except Exception as e:
            self.logger.error(f"Error getting questions from Gemini: {str(e)}")
            raise
    
    def _build_extraction_prompt(self, text: str) -> str:
        """
        Build a detailed prompt for Gemini to extract questions properly
        
        Args:
            text: Text content from question paper
            
        Returns:
            Formatted prompt string
        """
        prompt = f"""
You are an expert question paper analyzer. Your task is to extract ALL questions from the given exam/test paper text and return them in a specific JSON format.

**IMPORTANT INSTRUCTIONS:**
1. Extract EVERY question from the text, including main questions, sub-questions, and parts (a, b, c, etc.)
2. Maintain the original question numbering and structure
3. Include the complete question text with all parts, formulas, and instructions
4. For questions with multiple parts, include ALL parts in the question text
5. Use "Q1", "Q2", "Q3" etc. as keys regardless of original numbering
6. Preserve mathematical expressions, chemical formulas, and special characters
7. Include any diagrams references like "refer to figure X" or "see diagram below"
8. Do NOT include answer choices for MCQs, only the question stem
9. Include marks allocation if mentioned (e.g., "[5 marks]")
10. Maintain proper formatting and line breaks within questions

**RESPONSE FORMAT:**
Return ONLY a valid JSON object in this exact structure:

{{
  "Q1": "Complete first question text with all parts and sub-questions",
  "Q2": "Complete second question text with all parts and sub-questions", 
  "Q3": "Complete third question text with all parts and sub-questions"
}}

**EXAMPLE INPUT:**
"1. Define photosynthesis. [2 marks]
2. a) What is Newton's first law? 
   b) Give two examples. [3+2=5 marks]
3. Solve the equation: 2x + 5 = 15"

**EXAMPLE OUTPUT:**
{{
  "Q1": "Define photosynthesis. [2 marks]",
  "Q2": "a) What is Newton's first law? b) Give two examples. [3+2=5 marks]",
  "Q3": "Solve the equation: 2x + 5 = 15"
}}

**QUESTION PAPER TEXT TO ANALYZE:**
{text}

**RESPONSE (JSON ONLY):**
"""
        return prompt
    
    def _parse_gemini_response(self, response_text: str) -> Dict[str, str]:
        """
        Parse Gemini response and extract questions dictionary
        
        Args:
            response_text: Raw response from Gemini
            
        Returns:
            Parsed questions dictionary with Q1, Q2, etc. keys
            
        Raises:
            Exception: If parsing fails or no valid JSON found
        """
        try:
            self.logger.debug("Parsing Gemini response")
            
            # Clean the response - remove code blocks if present
            cleaned_response = response_text.strip()
            
            # Remove markdown code blocks
            if cleaned_response.startswith('```json'):
                cleaned_response = cleaned_response[7:]
            if cleaned_response.startswith('```'):
                cleaned_response = cleaned_response[3:]
            if cleaned_response.endswith('```'):
                cleaned_response = cleaned_response[:-3]
            
            cleaned_response = cleaned_response.strip()
            
            # Try to find JSON object in the response
            json_match = re.search(r'\{.*\}', cleaned_response, re.DOTALL)
            if json_match:
                json_str = json_match.group(0)
            else:
                json_str = cleaned_response
            
            # Parse JSON
            try:
                parsed_json = json.loads(json_str)
            except json.JSONDecodeError:
                # Try to fix common JSON issues
                json_str = self._fix_common_json_issues(json_str)
                parsed_json = json.loads(json_str)
            
            # Extract questions and ensure proper format
            questions_dict = self._format_questions_dict(parsed_json)
            
            if not questions_dict:
                raise Exception("No questions found in parsed JSON")
            
            self.logger.info(f"Successfully parsed {len(questions_dict)} questions from Gemini response")
            return questions_dict
            
        except Exception as e:
            self.logger.error(f"Error parsing Gemini response: {str(e)}")
            self.logger.debug(f"Original response: {response_text[:500]}...")
            raise Exception(f"Failed to parse questions from Gemini response: {str(e)}")
    
    def _fix_common_json_issues(self, json_str: str) -> str:
        """
        Fix common JSON formatting issues in Gemini responses
        
        Args:
            json_str: JSON string that may have formatting issues
            
        Returns:
            Fixed JSON string
        """
        # Remove extra whitespace
        json_str = json_str.strip()
        
        # Fix unescaped quotes in values
        json_str = re.sub(r'(?<!\\)"(?=(?:[^"\\]|\\.)*"[^"]*:)', '\\"', json_str)
        
        # Ensure proper comma placement
        json_str = re.sub(r'"\s*\n\s*"', '",\n  "', json_str)
        
        # Remove trailing commas
        json_str = re.sub(r',(\s*[}\]])', r'\1', json_str)
        
        return json_str
    
    def _format_questions_dict(self, parsed_json: dict) -> Dict[str, str]:
        """
        Format the parsed JSON to ensure proper Q1, Q2, etc. keys
        
        Args:
            parsed_json: Raw parsed JSON from Gemini
            
        Returns:
            Properly formatted questions dictionary
        """
        questions_dict = {}
        
        # Handle different possible JSON structures
        if isinstance(parsed_json, dict):
            # Check if it has a "questions" wrapper
            if "questions" in parsed_json:
                source_dict = parsed_json["questions"]
            else:
                source_dict = parsed_json
            
            # Convert to Q1, Q2, etc. format
            question_counter = 1
            for key, value in source_dict.items():
                if isinstance(value, str) and value.strip():
                    # Clean the question text
                    clean_value = value.strip()
                    # Remove extra whitespace and normalize line breaks
                    clean_value = re.sub(r'\s+', ' ', clean_value)
                    clean_value = re.sub(r'\n\s*', '\n', clean_value)
                    
                    questions_dict[f"Q{question_counter}"] = clean_value
                    question_counter += 1
        
        return questions_dict
    
    def validate_extracted_questions(self, questions_dict: Dict[str, str]) -> bool:
        """
        Validate the extracted questions dictionary
        
        Args:
            questions_dict: Dictionary of extracted questions
            
        Returns:
            True if valid, False otherwise
        """
        try:
            if not questions_dict:
                self.logger.warning("Questions dictionary is empty")
                return False
            
            # Check that all keys follow Q1, Q2, etc. format
            for key in questions_dict.keys():
                if not re.match(r'^Q\d+$', key):
                    self.logger.warning(f"Invalid question key format: {key}")
                    return False
            
            # Check that all values are non-empty strings
            for key, value in questions_dict.items():
                if not isinstance(value, str) or not value.strip():
                    self.logger.warning(f"Invalid question text for {key}")
                    return False
            
            # Check for reasonable question length (not too short or too long)
            for key, value in questions_dict.items():
                if len(value.strip()) < 10:
                    self.logger.warning(f"Question {key} seems too short: {len(value)} characters")
                elif len(value.strip()) > 2000:
                    self.logger.warning(f"Question {key} seems too long: {len(value)} characters")
            
            self.logger.info("Questions validation passed")
            return True
            
        except Exception as e:
            self.logger.error(f"Error validating questions: {str(e)}")
            return False