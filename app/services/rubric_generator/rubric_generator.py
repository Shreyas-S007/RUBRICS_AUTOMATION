import os
import json
import base64
from typing import List, Dict, Any, Optional
import google.generativeai as genai
import PIL.Image
from pathlib import Path
import ast
import typing_extensions as typing

from app.utlis.logger import get_logger
from app.config import Config


class RubricResponse(typing.TypedDict):
    """Schema for rubric response from Gemini"""
    Criteria: str
    score: float


class RubricGenerator:
    """
    Rubric Generator service for the Rubrics Automation Service.
    Generates detailed rubrics using Gemini AI based on question text,
    rubric images, and solution images.
    """
    
    def __init__(self):
        """Initialize the Rubric Generator with Gemini configuration."""
        self.logger = get_logger(__name__)
        
        # Setup API key
        api_key = os.getenv("GEMINI_API_KEY")
        if not api_key:
            raise ValueError("GEMINI_API_KEY not found in environment variables")
        
        # Configure Gemini
        genai.configure(api_key=api_key)
        
        # Model configuration (default to gemini-2.5-flash)
        model_name = os.getenv("MODEL_NAME", getattr(Config, "GEMINI_MODEL", "gemini-2.5-flash"))
        
        # Setup Gemini model with JSON response schema for structured rubrics
        self.model = genai.GenerativeModel(
            model_name,
            generation_config=genai.GenerationConfig(
                response_mime_type="application/json",
                response_schema=list[RubricResponse],
                temperature=0.3  # Slightly more deterministic for consistent rubrics
            )
        )
        
        # Load prompts
        self.prompts = self._load_prompts()
        
        self.logger.info("RubricGenerator initialized successfully")
    
    async def generate_rubric(self, question_text: str, rubric_images: List[str], 
                            solution_images: List[str], subject: str = "math") -> str:
        """
        Generate detailed rubric based on question text and associated images.
        
        Args:
            question_text: The text of the question
            rubric_images: List of paths to rubric/marking scheme images
            solution_images: List of paths to solution images
            subject: Subject for rubric generation (math, physics, chemistry)
            
        Returns:
            Generated rubric as formatted JSON string
            
        Raises:
            Exception: If rubric generation fails
        """
        try:
            self.logger.info(f"Generating rubric for {subject} question")
            self.logger.debug(f"Question text: {question_text[:100]}...")
            self.logger.debug(f"Rubric images: {len(rubric_images)}")
            self.logger.debug(f"Solution images: {len(solution_images)}")
            
            # Validate inputs
            if not question_text or not question_text.strip():
                raise ValueError("Question text cannot be empty")
            
            # Get subject-specific prompt template
            prompt_template = self._get_prompt_template(subject)
            
            # Prepare images for processing
            all_image_paths = rubric_images + solution_images
            if not all_image_paths:
                self.logger.warning("No images provided, generating text-only rubric")
                return await self._generate_text_only_rubric(question_text, subject)
            
            # Load and validate images
            loaded_images = self._load_images(all_image_paths)
            
            # Build content for Gemini API call
            content = self._build_content(
                prompt_template, 
                question_text, 
                loaded_images, 
                rubric_images, 
                solution_images
            )
            
            # Generate rubric using Gemini
            rubric_result = await self._call_gemini_api(content)
            
            # Format and return result
            formatted_rubric = self._format_rubric_response(rubric_result)
            
            self.logger.info("Successfully generated rubric")
            return formatted_rubric
            
        except Exception as e:
            self.logger.error(f"Error generating rubric: {str(e)}")
            raise
    
    def _load_prompts(self) -> Dict[str, Any]:
        """Load subject-specific prompts from prompts.py file."""
        try:
            # Use the actual prompts file in the same directory
            prompts_path = os.path.join(os.path.dirname(__file__), "prompts.py")
            if not os.path.exists(prompts_path):
                # Try alternative paths
                alt_paths = [
                    "app/services/rubric_generator/prompts.py",
                    "prompts.py",
                    "app/prompts/prompts.py"
                ]
                for alt_path in alt_paths:
                    if os.path.exists(alt_path):
                        prompts_path = alt_path
                        break
                else:
                    raise FileNotFoundError("prompts.py not found in expected locations")
            
            with open(prompts_path, "r", encoding="utf-8") as f:
                content = f.read()
            
            # Parse the prompts dictionary
            prompts = ast.literal_eval(content)
            
            self.logger.info(f"Loaded prompts from {prompts_path}")
            self.logger.debug(f"Available prompt subjects: {list(prompts.keys())}")
            
            return prompts
            
        except FileNotFoundError as e:
            self.logger.error(f"Prompts file not found: {str(e)}")
            raise
        except Exception as e:
            self.logger.error(f"Failed to load prompts: {str(e)}")
            raise
    
    def _get_prompt_template(self, subject: str) -> str:
        """Get the appropriate prompt template for the subject."""
        subject_lower = subject.lower()
        
        if subject_lower not in self.prompts:
            self.logger.warning(f"No prompt template found for subject: {subject}. Using default 'math' template.")
            subject_lower = "math"
        
        if subject_lower not in self.prompts:
            raise ValueError(f"No prompt template available for subject: {subject}")
        
        # Get the rubric generation template
        subject_prompts = self.prompts[subject_lower]
        
        if "generate_rubric" not in subject_prompts:
            raise ValueError(f"No 'generate_rubric' template found for subject: {subject}")
        
        return subject_prompts["generate_rubric"]
    
    def _load_images(self, image_paths: List[str]) -> List[PIL.Image.Image]:
        """Load and validate image files."""
        loaded_images = []
        
        for i, image_path in enumerate(image_paths):
            try:
                if not os.path.exists(image_path):
                    self.logger.warning(f"Image file not found: {image_path}")
                    continue
                
                # Load image using PIL
                image = PIL.Image.open(image_path)
                
                # Validate image
                if image.size[0] == 0 or image.size[1] == 0:
                    self.logger.warning(f"Invalid image dimensions for {image_path}")
                    continue
                
                loaded_images.append(image)
                self.logger.debug(f"Loaded image {i+1}: {image_path} ({image.size})")
                
            except Exception as e:
                self.logger.error(f"Error loading image {image_path}: {str(e)}")
                continue
        
        if not loaded_images:
            self.logger.warning("No valid images could be loaded")
        
        return loaded_images
    
    def _build_content(self, prompt_template: str, question_text: str, 
                      loaded_images: List[PIL.Image.Image], rubric_images: List[str], 
                      solution_images: List[str]) -> List[Any]:
        """Build content list for Gemini API call."""
        
        # Enhanced prompt that includes question text context
        enhanced_prompt = f"""
{prompt_template}

QUESTION TEXT:
{question_text}

Please analyze the provided images and generate a comprehensive rubric based on:
1. The question text provided above
2. The rubric/marking scheme images
3. The solution images

Ensure the rubric is detailed, covers all aspects of the question, and provides clear scoring criteria.
"""
        
        content = [enhanced_prompt]
        
        # Add images with proper labeling
        image_index = 0
        
        # Add rubric images
        if rubric_images and loaded_images:
            num_rubric_images = len(rubric_images)
            for i in range(min(num_rubric_images, len(loaded_images))):
                if i == 0:
                    content.extend(["Rubric/Marking Scheme:", loaded_images[image_index]])
                else:
                    content.extend([f"Rubric/Marking Scheme (Page {i+1}):", loaded_images[image_index]])
                image_index += 1
        
        # Add solution images
        if solution_images and image_index < len(loaded_images):
            num_solution_images = len(solution_images)
            solution_start_index = image_index
            
            for i in range(min(num_solution_images, len(loaded_images) - solution_start_index)):
                if i == 0:
                    content.extend(["Student Solution:", loaded_images[image_index]])
                else:
                    content.extend([f"Student Solution (Page {i+1}):", loaded_images[image_index]])
                image_index += 1

        # Important instruction to avoid cross-question leakage when pages include multiple questions
        content.append(
            "Only use the rubric and solution content related to the specific QUESTION TEXT above."
            " Ignore any other questions or parts visible in the images."
            " If a page shows multiple questions, extract and assess only the parts that correspond"
            " to the given question."
        )
        
        return content
    
    async def _call_gemini_api(self, content: List[Any]) -> List[Dict[str, Any]]:
        """Call Gemini API to generate rubric."""
        try:
            self.logger.debug("Calling Gemini API for rubric generation")
            
            response = self.model.generate_content(content)
            
            if not response.text:
                raise Exception("Empty response from Gemini API")
            
            # Parse JSON response
            try:
                result = json.loads(response.text)
                if not isinstance(result, list):
                    raise ValueError("Expected list response from Gemini")
                
                return result
                
            except json.JSONDecodeError as e:
                self.logger.error(f"Failed to parse JSON response: {response.text}")
                raise Exception(f"Invalid JSON response from Gemini: {str(e)}")
            
        except Exception as e:
            self.logger.error(f"Error calling Gemini API: {str(e)}")
            raise
    
    async def _generate_text_only_rubric(self, question_text: str, subject: str) -> str:
        """Generate rubric using only question text when no images are available."""
        try:
            self.logger.info("Generating text-only rubric (no images)")
            
            prompt_template = self._get_prompt_template(subject)
            
            # Build text-only content
            text_only_prompt = f"""
{prompt_template}

QUESTION TEXT:
{question_text}

Note: No images are available for this question. Please generate a comprehensive rubric based solely on the question text provided above. Include appropriate scoring criteria and assessment points that would be typical for this type of question.
"""
            
            content = [text_only_prompt]
            
            # Call Gemini API
            result = await self._call_gemini_api(content)
            
            return self._format_rubric_response(result)
            
        except Exception as e:
            self.logger.error(f"Error generating text-only rubric: {str(e)}")
            raise
    
    def _format_rubric_response(self, rubric_result: List[Dict[str, Any]]) -> str:
        """Format the rubric response for consistent output."""
        try:
            # Validate rubric structure
            if not rubric_result:
                return json.dumps([{"Criteria": "No rubric generated", "score": 0.0}], indent=2)
            
            # Ensure all entries have required fields
            formatted_result = []
            for item in rubric_result:
                if isinstance(item, dict):
                    formatted_item = {
                        "Criteria": item.get("Criteria", item.get("criteria", "No criteria specified")),
                        "score": float(item.get("score", item.get("Score", 0.0)))
                    }
                    formatted_result.append(formatted_item)
                else:
                    self.logger.warning(f"Invalid rubric item format: {item}")
            
            if not formatted_result:
                return json.dumps([{"Criteria": "No valid rubric items", "score": 0.0}], indent=2)
            
            # Return formatted JSON
            return json.dumps(formatted_result, indent=2, ensure_ascii=False)
            
        except Exception as e:
            self.logger.error(f"Error formatting rubric response: {str(e)}")
            # Return a fallback response
            return json.dumps([{
                "Criteria": f"Error formatting rubric: {str(e)}", 
                "score": 0.0
            }], indent=2)
    
    def validate_rubric_format(self, rubric_json: str) -> bool:
        """Validate that the rubric follows the expected format."""
        try:
            data = json.loads(rubric_json)
            
            if not isinstance(data, list):
                return False
            
            for item in data:
                if not isinstance(item, dict):
                    return False
                
                if "Criteria" not in item or "score" not in item:
                    return False
                
                if not isinstance(item["Criteria"], str) or not isinstance(item["score"], (int, float)):
                    return False
            
            return True
            
        except (json.JSONDecodeError, KeyError, TypeError):
            return False
    
    def get_available_subjects(self) -> List[str]:
        """Get list of available subjects for rubric generation."""
        return list(self.prompts.keys())
    
    def get_subject_info(self, subject: str) -> Dict[str, Any]:
        """Get information about a specific subject's prompts."""
        subject_lower = subject.lower()
        
        if subject_lower not in self.prompts:
            return {"error": f"Subject '{subject}' not found"}
        
        subject_data = self.prompts[subject_lower]
        
        return {
            "subject": subject,
            "available_templates": list(subject_data.keys()),
            "has_generate_rubric": "generate_rubric" in subject_data
        }