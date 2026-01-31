"""
AI 处理层 - 使用 AI 进行结构修复和多模态复核
"""
import base64
import json
from typing import Optional, Dict, Any, List
from pathlib import Path
import sys
sys.path.append(str(Path(__file__).parent.parent))

from models import Question, ParseResult, BBox
from config import Config


class AIProcessor:
    """AI 处理器 - 使用 OpenAI 兼容接口"""

    def __init__(self, config: Config):
        self.config = config
        self.client = None
        self._init_client()

    def _init_client(self):
        """初始化 OpenAI 客户端"""
        try:
            # 动态导入以避免依赖问题
            import openai

            if self.config.ai_base_url:
                self.client = openai.OpenAI(
                    base_url=self.config.ai_base_url,
                    api_key=self.config.ai_api_key
                )
            else:
                self.client = openai.OpenAI(
                    api_key=self.config.ai_api_key
                )
        except ImportError:
            print("警告: openai 库未安装，AI 功能将不可用")
            self.client = None

    def repair_question(self, raw_text: str, failure_reason: str,
                       context_before: str = "", context_after: str = "") -> ParseResult:
        """使用 AI 修复解析失败的题目"""
        if not self.client:
            return ParseResult(
                success=False,
                confidence=0.0,
                failure_reason="AI 客户端未初始化",
                raw_text=raw_text
            )

        prompt = self._build_repair_prompt(raw_text, failure_reason, context_before, context_after)

        try:
            response = self.client.chat.completions.create(
                model=self.config.ai_model,
                messages=[
                    {"role": "system", "content": "你是一个试题结构化助手。请严格按照 JSON 格式输出，不要添加任何额外内容。"},
                    {"role": "user", "content": prompt}
                ],
                temperature=0.1,
                max_tokens=2000
            )

            result_text = response.choices[0].message.content.strip()

            # 解析 JSON 响应
            # 尝试提取 JSON（可能包含 markdown 代码块）
            if "```json" in result_text:
                result_text = result_text.split("```json")[1].split("```")[0].strip()
            elif "```" in result_text:
                result_text = result_text.split("```")[1].split("```")[0].strip()

            result_data = json.loads(result_text)

            # 构建 Question 对象
            question = Question(
                question_id=Question.generate_id(
                    result_data.get("stem", ""),
                    result_data.get("options")
                ),
                stem=result_data.get("stem", ""),
                question_type=result_data.get("question_type", "未知"),
                options=result_data.get("options"),
                answer=result_data.get("answer"),
                analysis=result_data.get("analysis"),
                extracted_by=f"ai_{self.config.ai_model}",
                confidence=result_data.get("confidence", 0.7)
            )

            return ParseResult(
                success=True,
                confidence=question.confidence,
                question=question,
                raw_text=raw_text
            )

        except Exception as e:
            return ParseResult(
                success=False,
                confidence=0.0,
                failure_reason=f"AI 处理失败: {str(e)}",
                raw_text=raw_text
            )

    def verify_with_multimodal(self, question: Question, image_bytes: bytes,
                               raw_text: str = "") -> Dict[str, Any]:
        """使用多模态 AI 复核解析结果"""
        if not self.client:
            return {
                "verified": False,
                "confidence": 0.0,
                "issues": ["AI 客户端未初始化"]
            }

        # 将图片转换为 base64
        image_base64 = base64.b64encode(image_bytes).decode('utf-8')

        prompt = self._build_multimodal_prompt(question, raw_text)

        try:
            response = self.client.chat.completions.create(
                model=self.config.ai_model,
                messages=[
                    {
                        "role": "system",
                        "content": "你是一个试题质量检查助手。请仔细对比图片中的原文和提供的解析结果，指出任何不一致之处。"
                    },
                    {
                        "role": "user",
                        "content": [
                            {"type": "text", "text": prompt},
                            {
                                "type": "image_url",
                                "image_url": {
                                    "url": f"data:image/png;base64,{image_base64}"
                                }
                            }
                        ]
                    }
                ],
                temperature=0.1,
                max_tokens=1000
            )

            result_text = response.choices[0].message.content.strip()

            # 解析验证结果
            if "```json" in result_text:
                result_text = result_text.split("```json")[1].split("```")[0].strip()
            elif "```" in result_text:
                result_text = result_text.split("```")[1].split("```")[0].strip()

            try:
                result_data = json.loads(result_text)
            except:
                # 如果不是 JSON，进行简单的文本分析
                result_data = {
                    "verified": "正确" in result_text or "一致" in result_text,
                    "confidence": 0.8 if "正确" in result_text else 0.5,
                    "issues": [],
                    "feedback": result_text
                }

            return result_data

        except Exception as e:
            return {
                "verified": False,
                "confidence": 0.0,
                "issues": [f"多模态验证失败: {str(e)}"]
            }

    def _build_repair_prompt(self, raw_text: str, failure_reason: str,
                            context_before: str, context_after: str) -> str:
        """构建修复提示词"""
        prompt = f"""请将以下试题文本解析为标准的 JSON 格式。

【解析失败原因】
{failure_reason}

【试题文本】
{raw_text}

【上文】
{context_before if context_before else "(无)"}

【下文】
{context_after if context_after else "(无)"}

【要求】
1. 严格按照下面的 JSON schema 输出
2. 如果某个字段在原文中不存在，设为 null，不要猜测或编造
3. 题型可以是：单选、多选、判断、填空、简答、材料题
4. confidence 为你对解析结果的置信度（0.0-1.0）

【输出格式】
```json
{{
  "stem": "题干内容",
  "question_type": "单选",
  "options": ["A. 选项A", "B. 选项B", "C. 选项C", "D. 选项D"],
  "answer": "A",
  "analysis": "解析内容",
  "confidence": 0.85
}}
```

请直接输出 JSON，不要有其他说明文字。
"""
        return prompt

    def _build_multimodal_prompt(self, question: Question, raw_text: str = "") -> str:
        """构建多模态验证提示词"""
        prompt = f"""请对比图片中的原文和下面的解析结果，验证是否正确。

【解析结果】
题干：{question.stem}
题型：{question.question_type}
选项：{json.dumps(question.options, ensure_ascii=False) if question.options else "无"}
答案：{question.answer if question.answer else "无"}
解析：{question.analysis if question.analysis else "无"}

【要求】
1. 仔细对比图片中的文字和上述解析结果
2. 检查题干、选项、答案、解析是否与原文一致
3. 指出任何遗漏、错误或不一致之处

【输出格式】
```json
{{
  "verified": true/false,
  "confidence": 0.95,
  "issues": ["问题列表"],
  "suggestions": ["改进建议"]
}}
```

请直接输出 JSON。
"""
        return prompt
