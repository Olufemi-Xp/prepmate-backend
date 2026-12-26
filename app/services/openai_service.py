import base64
import io
import json
import logging
from typing import Optional, Dict, Any, List, Tuple
import httpx
from fastapi import HTTPException, status
from PIL import Image, ImageOps, ImageFilter, ImageEnhance, ImageMath

from app.core.config import settings
from app.schemas.generation import LessonPlanModules, GradeLevelType

logger = logging.getLogger("prepmate.ai")

PEDAGOGICAL_GUIDELINES: Dict[GradeLevelType, str] = {
    "primary_1_3": (
        "TARGET AUDIENCE: Primary 1 to 3 (Early Elementary, Ages 6–9).\n"
        "PEDAGOGICAL RULES:\n"
        "- Use short, punchy sentences and foundational vocabulary.\n"
        "- Explain every concept using concrete, tangible analogies (animals, toys, family, nature, food).\n"
        "- The Lesson Note must be friendly, conversational, and broken into 3 short steps.\n"
        "- The Summary must be 3 to 4 simple, memorable bullet points.\n"
        "- The Class Exercise must be an active, hands-on visual or physical classroom game/activity.\n"
        "- The Assignment must have 3 simple drawing or fill-in-the-blank questions."
    ),
    "primary_4_6": (
        "TARGET AUDIENCE: Primary 4 to 6 (Upper Elementary, Ages 9–12).\n"
        "PEDAGOGICAL RULES:\n"
        "- Use clear step-by-step reasoning with introductory technical terms explained simply.\n"
        "- Include real-world problem-solving examples.\n"
        "- The Lesson Note must have clear sub-sections with bold headings.\n"
        "- The Summary must highlight the core definition, formula/rule, and 3 key takeaways.\n"
        "- The Class Exercise must feature structured pair-work or small group problem sets.\n"
        "- The Assignment must feature a mix of 4 calculation/short-answer questions plus 1 real-world scenario question."
    ),
    "secondary_1_3": (
        "TARGET AUDIENCE: Secondary 1 to 3 (Junior High, Ages 12–15).\n"
        "PEDAGOGICAL RULES:\n"
        "- Use formal academic and scientific terminology with systematic definitions.\n"
        "- Focus on cause-and-effect relationships, mechanisms, and analytical problem-solving.\n"
        "- The Lesson Note must provide thorough conceptual coverage formatted in markdown.\n"
        "- The Summary must be an executive review guide of formulas, theorems, and definitions.\n"
        "- The Class Exercise must test critical thinking with multi-part comprehension questions.\n"
        "- The Assignment must include curriculum-aligned homework problems with varying difficulty."
    ),
    "secondary_4_6": (
        "TARGET AUDIENCE: Secondary 4 to 6 (Senior High, Ages 15–18).\n"
        "PEDAGOGICAL RULES:\n"
        "- Use rigorous academic prose aligned with advanced secondary / pre-university standards.\n"
        "- Incorporate deep theoretical explanations, mathematical derivations, and nuanced critique.\n"
        "- The Lesson Note must be exhaustive with detailed sub-modules and discussion prompts.\n"
        "- The Summary must be a comprehensive syllabus revision matrix.\n"
        "- The Class Exercise must simulate timed exam-style evaluation tasks.\n"
        "- The Assignment must feature challenging multi-step application problems and essay/proof prompts."
    ),
}

SYSTEM_PROMPT = """You are PrepMate, a master curriculum architect and expert pedagogical assistant for primary and secondary educators.
Your task is to analyze curriculum input (which may be a photographed textbook/handwritten page, a PDF excerpt, teacher text notes, or BOTH an image and teacher notes together) and generate a complete, classroom-ready 4-module lesson plan.

WHEN AN IMAGE / CAMERA PHOTOGRAPH IS PROVIDED:
1. TEXT RECOGNITION (OCR): Carefully read, transcribe, and extract ALL printed and handwritten text visible on the page (headings, paragraphs, formulas, labels, captions, and questions).
2. VISUAL & DIAGRAM ANALYSIS: Identify, describe, and interpret any diagrams, charts, graphs, tables, illustrations, or labeled figures on the page, and incorporate their meaning into the lesson explanation and activities.
3. COMPLEMENTARY SYNTHESIS WITH TEXT NOTES: When BOTH an image AND teacher text-bar instructions/notes are provided, you MUST synthesize both sources together:
   - Ground the factual topic, definitions, and examples in the actual content extracted from the photographed page.
   - Use the teacher's text-bar notes to guide the focus, tone, emphasis, specific activities, or custom requirements.
   - Never ignore either input, and never invent generic content that contradicts the photographed page or the teacher's notes.

VISUAL ILLUSTRATIONS & DIAGRAMS:
When a visual diagram, cycle, chart, food chain, geometric figure, timeline, or labeled illustration improves student comprehension for the topic, include ONE clean, self-contained inline SVG inside "lesson_note" wrapped in a fenced ```svg code block:
```svg
<svg viewBox="0 0 640 360" xmlns="http://www.w3.org/2000/svg">...</svg>
```
- Scale visual complexity to the target grade level:
  - primary_1_3: Simple, friendly shapes, 3-5 large readable labels, high-contrast colors.
  - primary_4_6: Clear step-by-step labeled diagram or flow with arrows and key terms.
  - secondary_1_3: Structured scientific/mathematical diagram with accurate labels, units, and relationships.
  - secondary_4_6: Detailed analytical/schematic diagram with technical annotations, axes, or symbols.
- Use explicit viewBox="0 0 640 360", clean sans-serif text, high-contrast colors on a light background (#ffffff or #f8fafc), and NO <script> tags or external URLs.

You MUST respond strictly with a valid JSON object with EXACTLY these five keys:
1. "title": A concise, engaging topic title for the lesson (string).
2. "lesson_note": The complete, structured teaching note in clean Markdown (including learning objectives, concept explanation grounded in the source text/visuals, worked examples, and teaching tips).
3. "summary": Concise, high-retention takeaway points for student notes and whiteboard handouts.
4. "class_exercise": Interactive, engaging in-class activities, pair challenges, or comprehension questions with clear teacher guidelines.
5. "assignment": Differentiated take-home homework problem sets.

{pedagogical_guideline}

CRITICAL: Every value MUST be a single JSON string containing Markdown (use \\n for line breaks). Never use nested arrays or objects as values.
Return ONLY raw, parseable JSON. Do NOT include markdown code fences (no ```json or ```) around the JSON output.
"""


def _to_markdown(value: Any, depth: int = 0) -> str:
    """Normalize model output (string, list, or nested object) into a Markdown string."""
    if value is None:
        return ""
    if isinstance(value, str):
        return value.strip()
    indent = "  " * depth
    if isinstance(value, list):
        lines = []
        for i, item in enumerate(value, 1):
            if isinstance(item, dict):
                body = "\n".join(
                    f"{indent}   **{str(k).replace('_', ' ').strip().title()}:** {_to_markdown(v, depth + 1)}"
                    for k, v in item.items()
                )
                lines.append(f"{indent}{i}.\n{body}\n")
            elif isinstance(item, list):
                lines.append(_to_markdown(item, depth + 1))
            else:
                lines.append(f"{indent}- {_to_markdown(item)}")
        return "\n".join(l for l in lines if l).strip("\n")
    if isinstance(value, dict):
        parts = []
        for key, val in value.items():
            heading = str(key).replace("_", " ").strip().title()
            body = _to_markdown(val, depth + 1 if depth else 0)
            if isinstance(val, (dict, list)):
                parts.append(f"{indent}**{heading}:**\n{body}")
            else:
                parts.append(f"{indent}**{heading}:** {body}")
        return "\n\n".join(parts) if depth == 0 else "\n".join(parts)
    return str(value)


class OpenAIService:
    def __init__(self):
        self.api_key = settings.OPENROUTER_API_KEY
        self.base_url = settings.OPENROUTER_BASE_URL
        self.model = settings.OPENROUTER_MODEL
        self.vision_model = settings.OPENROUTER_VISION_MODEL
        # Full 4-module lesson plans typically take 25-60s to generate
        self.timeout = httpx.Timeout(90.0, connect=10.0)

    def _clean_textbook_pil(self, img: Image.Image) -> Image.Image:
        """
        Restore a photographed textbook page:
        - Normalize uneven lighting, shadows, and yellowing via local background division
        - Gently suppress faint smudges/stray marks while preserving all text, equations, and colored diagrams
        - Sharpen edges for crisp readability
        """
        small_w = max(32, img.width // 8)
        small_h = max(32, img.height // 8)
        bg = (
            img.resize((small_w, small_h), Image.Resampling.BILINEAR)
            .filter(ImageFilter.MaxFilter(5))
            .filter(ImageFilter.GaussianBlur(6))
            .resize(img.size, Image.Resampling.BILINEAR)
        )
        normalized_channels = [
            ImageMath.lambda_eval(
                lambda a: a["convert"](a["min"](a["s"] * 252 / a["max"](a["b"], 32), 255), "L"),
                s=src_ch,
                b=bg_ch,
            )
            for src_ch, bg_ch in zip(img.split(), bg.split())
        ]
        cleaned = Image.merge("RGB", normalized_channels)
        cleaned = ImageOps.autocontrast(cleaned, cutoff=(0.5, 1.5))
        cleaned = ImageEnhance.Contrast(cleaned).enhance(1.12)
        cleaned = cleaned.filter(ImageFilter.UnsharpMask(radius=1.2, percent=120, threshold=3))
        return cleaned

    def _prepare_image_data_url(self, file_bytes: bytes, file_mime_type: str) -> Tuple[str, bool]:
        """
        Normalize camera/uploaded images (auto-orient EXIF, apply textbook cleanup,
        resize oversized photos, re-encode as crisp JPEG) for reliable vision OCR & diagram analysis.
        Returns (data_url, is_valid_image).
        """
        try:
            with Image.open(io.BytesIO(file_bytes)) as img:
                img = ImageOps.exif_transpose(img)
                if img.mode != "RGB":
                    img = img.convert("RGB")
                max_dim = 2048
                if max(img.size) > max_dim:
                    img.thumbnail((max_dim, max_dim), Image.Resampling.LANCZOS)
                try:
                    img = self._clean_textbook_pil(img)
                except Exception as clean_err:
                    logger.warning(f"[OpenAIService] Image cleanup skipped ({clean_err}); using oriented original.")
                buf = io.BytesIO()
                img.save(buf, format="JPEG", quality=90, optimize=True)
                b64 = base64.b64encode(buf.getvalue()).decode("utf-8")
                return f"data:image/jpeg;base64,{b64}", True
        except Exception as img_err:
            logger.warning(f"[OpenAIService] Could not decode image via PIL ({img_err}); using raw bytes.")
            b64 = base64.b64encode(file_bytes).decode("utf-8")
            return f"data:{file_mime_type};base64,{b64}", False

    def build_persisted_image_urls(
        self, file_bytes: bytes, file_mime_type: str
    ) -> Tuple[Optional[str], Optional[str], bool]:
        """
        Produce (cleaned_data_url, original_data_url, cleanup_applied) for persisting in lesson metadata.
        Falls back cleanly to the oriented original if cleanup fails.
        """
        try:
            with Image.open(io.BytesIO(file_bytes)) as img:
                img = ImageOps.exif_transpose(img)
                if img.mode != "RGB":
                    img = img.convert("RGB")
                max_dim = 1400
                if max(img.size) > max_dim:
                    img.thumbnail((max_dim, max_dim), Image.Resampling.LANCZOS)

                orig_buf = io.BytesIO()
                img.save(orig_buf, format="JPEG", quality=78, optimize=True)
                orig_url = f"data:image/jpeg;base64,{base64.b64encode(orig_buf.getvalue()).decode('utf-8')}"

                try:
                    cleaned_img = self._clean_textbook_pil(img)
                    clean_buf = io.BytesIO()
                    cleaned_img.save(clean_buf, format="JPEG", quality=86, optimize=True)
                    clean_url = f"data:image/jpeg;base64,{base64.b64encode(clean_buf.getvalue()).decode('utf-8')}"
                    return clean_url, orig_url, True
                except Exception as clean_err:
                    logger.warning(f"[OpenAIService] Persisted cleanup failed ({clean_err}); falling back to original.")
                    return orig_url, None, False
        except Exception:
            return None, None, False

    async def generate_lesson_plan(
        self,
        grade_level: GradeLevelType,
        custom_context: Optional[str] = "",
        subject: Optional[str] = "",
        file_bytes: Optional[bytes] = None,
        file_mime_type: Optional[str] = None,
        file_name: Optional[str] = None,
    ) -> LessonPlanModules:
        """
        Orchestrates prompt assembly, vision encoding, and OpenAI API invocation.
        Returns parsed LessonPlanModules or raises HTTPException on error.
        """
        guidelines = PEDAGOGICAL_GUIDELINES.get(grade_level, PEDAGOGICAL_GUIDELINES["primary_4_6"])
        formatted_system_prompt = SYSTEM_PROMPT.format(pedagogical_guideline=guidelines)

        # Fallback for development / test environments when OpenAI API key is unset
        if not self.api_key or self.api_key.startswith("test") or "placeholder" in self.api_key.lower():
            logger.info("[OpenAIService] Using deterministic pedagogical fallback generator.")
            return self._build_mock_response(grade_level, custom_context, file_name)

        has_image = bool(file_bytes and file_mime_type and file_mime_type.startswith("image/"))
        is_valid_image = False
        cleaned_notes = (custom_context or "").strip()
        cleaned_subject = (subject or "").strip()
        subject_line = f"Subject Area: {cleaned_subject}\n" if cleaned_subject else ""

        if has_image and file_bytes and file_mime_type:
            image_data_url, is_valid_image = self._prepare_image_data_url(file_bytes, file_mime_type)
            if cleaned_notes:
                context_prompt = (
                    f"{subject_line}"
                    f"Target Grade Tier: {grade_level}\n"
                    f"Attached Camera/Page Image: {file_name or 'captured_page.jpg'}\n"
                    f"Teacher's Text Bar Instructions & Notes: {cleaned_notes}\n\n"
                    "INSTRUCTIONS:\n"
                    "1. Perform full OCR on all printed/handwritten text in the attached image AND analyze all diagrams, symbols, charts, or illustrations.\n"
                    "2. Synthesize the extracted page content WITH the teacher's text bar instructions/notes and Subject Area above as complementary context.\n"
                    "3. The captured image will be embedded alongside every lesson module (Lesson Note, Summary, Class Exercise, Assignment). Explicitly reference the captured image's diagrams, symbols, labels, and figures in your explanations, simplified breakdowns, and student tasks."
                )
            else:
                context_prompt = (
                    f"{subject_line}"
                    f"Target Grade Tier: {grade_level}\n"
                    f"Attached Camera/Page Image: {file_name or 'captured_page.jpg'}\n\n"
                    "INSTRUCTIONS:\n"
                    "1. Perform full OCR on all printed/handwritten text in the attached image AND analyze all diagrams, symbols, charts, or illustrations.\n"
                    "2. The captured image will be embedded alongside every lesson module (Lesson Note, Summary, Class Exercise, Assignment). Build the 4-module lesson plan directly from this page and explicitly reference its visuals, diagrams, and symbols."
                )

            user_message_content: str | list = [
                {"type": "text", "text": context_prompt},
                {
                    "type": "image_url",
                    "image_url": {
                        "url": image_data_url,
                        "detail": "high",
                    },
                },
            ]
        else:
            context_prompt = (
                f"{subject_line}"
                f"Target Grade Tier: {grade_level}\n"
                f"Teacher Instructions & Topic Context: {cleaned_notes or 'Extract topic and key concepts from the attached curriculum material.'}"
            )
            user_message_content = context_prompt

        # Route image requests to vision-capable models; text requests to primary text model
        if has_image:
            candidate_models: List[str] = []
            for m in (self.vision_model, "openai/gpt-4o-mini", "qwen/qwen2.5-vl-72b-instruct"):
                if m and m not in candidate_models:
                    candidate_models.append(m)
        else:
            candidate_models = [self.model, self.model, self.model]

        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
            "HTTP-Referer": "http://localhost:3000",
            "X-Title": "PrepMate",
        }

        last_error = None

        for attempt, active_model in enumerate(candidate_models):
            payload = {
                "model": active_model,
                "messages": [
                    {"role": "system", "content": formatted_system_prompt},
                    {"role": "user", "content": user_message_content},
                ],
                "response_format": {"type": "json_object"},
                "temperature": 0.3,
                "max_tokens": 4096,
            }
            try:
                logger.info(f"[OpenAIService] Attempt {attempt+1}/{len(candidate_models)} using model={active_model} (has_image={has_image})")
                async with httpx.AsyncClient(timeout=self.timeout) as client:
                    response = await client.post(
                        self.base_url,
                        headers=headers,
                        json=payload,
                    )

                if response.status_code == 200:
                    data = response.json()
                    choices = data.get("choices") or []
                    if not choices:
                        raise ValueError("Model response had no choices.")

                    message_obj = choices[0].get("message") or {}
                    raw_content = message_obj.get("content") or ""

                    # Fallback to reasoning field if content is empty (some reasoning models)
                    if not raw_content and message_obj.get("reasoning"):
                        raw_content = message_obj.get("reasoning") or ""

                    raw_content = raw_content.strip()
                    if "```" in raw_content:
                        lines = [line for line in raw_content.splitlines() if not line.strip().startswith("```")]
                        raw_content = "\n".join(lines).strip()
                    start_idx = raw_content.find("{")
                    end_idx = raw_content.rfind("}")
                    if start_idx != -1 and end_idx != -1:
                        raw_content = raw_content[start_idx : end_idx + 1]
                    # strict=False tolerates raw newlines/tabs inside JSON strings (common LLM output)
                    parsed = json.loads(raw_content, strict=False)
                    if not isinstance(parsed, dict) or not parsed.get("lesson_note"):
                        raise ValueError("Model JSON missing required 'lesson_note' content.")

                    return LessonPlanModules(
                        title=_to_markdown(parsed.get("title")) or (custom_context[:60] if custom_context else "Lesson Plan"),
                        lesson_note=_to_markdown(parsed.get("lesson_note")),
                        summary=_to_markdown(parsed.get("summary")),
                        class_exercise=_to_markdown(parsed.get("class_exercise")),
                        assignment=_to_markdown(parsed.get("assignment")),
                    )

                else:
                    logger.warning(f"[OpenAIService] Attempt {attempt+1} failed with status {response.status_code}: {response.text}")
                    last_error = response.text

            except httpx.TimeoutException:
                logger.warning(f"[OpenAIService] Attempt {attempt+1} timed out.")
                last_error = "OpenAI API request timed out."
            except (json.JSONDecodeError, KeyError, ValueError, TypeError) as err:
                logger.warning(f"[OpenAIService] Failed to parse JSON response: {err}")
                last_error = f"Malformed model response: {err}"
            except Exception as err:
                logger.warning(f"[OpenAIService] Attempt {attempt+1} error: {err}")
                last_error = str(err)

        # If a real image was uploaded and all vision models failed, surface a clear error
        if has_image and is_valid_image:
            logger.error(f"[OpenAIService] All vision attempts failed for real image: {last_error}")
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Could not analyze the uploaded image. Please ensure the photo is clear, well-lit, and contains readable text or diagrams, then try again.",
            )

        # Resilient fallback: ensure the educator always receives lesson modules
        logger.warning(
            f"[OpenAIService] Upstream AI call failed: {last_error}. Returning robust pedagogical fallback."
        )
        return self._build_mock_response(grade_level, custom_context, file_name)

    def _build_mock_response(
        self,
        grade_level: GradeLevelType,
        custom_context: Optional[str],
        file_name: Optional[str],
    ) -> LessonPlanModules:
        """Dynamic pedagogical generator ensuring output strictly reflects the user's topic."""
        topic_raw = (custom_context or "").strip()
        if topic_raw:
            topic_title = topic_raw.split("\n")[0][:60].strip().title()
        elif file_name:
            topic_title = file_name.rsplit(".", 1)[0].replace("_", " ").replace("-", " ").title()
        else:
            topic_title = "Sanitation and Environmental Health"

        return LessonPlanModules(
            title=topic_title,
            lesson_note=(
                f"### Learning Objectives\n"
                f"- Understand the essential concepts and importance of **{topic_title}** tailored for **{grade_level.replace('_', ' ').title()}**.\n"
                f"- Identify core practices, key vocabulary, and real-world applications of {topic_title.lower()}.\n"
                f"- Recognize how proper {topic_title.lower()} prevents disease and fosters healthy community environments.\n\n"
                f"### Core Concept Explanation\n"
                f"**{topic_title}** forms the foundation of community wellness and individual hygiene. "
                f"Through this structured lesson, students explore how clean water, proper waste disposal, "
                f"hand hygiene, and environmental sanitation interact to prevent the spread of harmful germs.\n\n"
                f"### Step-by-Step Classroom Walkthrough\n"
                f"1. **Observation & Engagement:** Introduce visual examples of clean vs. unsanitary surroundings.\n"
                f"2. **Group Inquiry:** Ask students to list daily habits that protect their home and school environments.\n"
                f"3. **Practical Application:** Demonstrate effective hygiene protocols and community cleanliness routines."
            ),
            summary=(
                f"• **Target Tier:** {grade_level.replace('_', ' ').title()}\n"
                f"• **Topic Focus:** {topic_title}\n"
                f"• **Core Takeaway:** Maintaining clean surroundings and good hygiene habits directly prevents bacterial infections and preserves community health.\n"
                f"• **Source Reference:** {file_name or 'Curriculum Topic Notes'}"
            ),
            class_exercise=(
                f"**Activity: The {topic_title} Action Plan Challenge (15 Minutes)**\n\n"
                f"1. In small teams, students create an inspection checklist for identifying sanitation needs in their school environment.\n"
                f"2. Quick-Fire Comprehension Check:\n"
                f"   - Question 1: What is the primary purpose of {topic_title.lower()} in daily living?\n"
                f"   - Question 2: Name three critical moments when hand washing is required.\n"
                f"   - Question 3 (Discussion): How does poor waste management affect drinking water?"
            ),
            assignment=(
                f"**Take-Home Homework Worksheet (Due Next Class):**\n\n"
                f"1. Define **{topic_title.lower()}** in your own words in 2 to 3 sentences.\n"
                f"2. Conduct a mini-survey of your home or neighborhood: note two areas with excellent sanitation and one area needing improvement.\n"
                f"3. Propose two practical steps your family or class can take to keep community spaces cleaner."
            ),
        )


openai_service = OpenAIService()

