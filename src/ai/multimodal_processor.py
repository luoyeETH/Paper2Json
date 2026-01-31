"""
AI 处理层 - 针对图片型 PDF 的多模态识别
"""
import base64
import json
from typing import Optional, List
from pathlib import Path
import sys
sys.path.append(str(Path(__file__).parent.parent))

from models import Question, ParseResult
from config import Config


class MultimodalPDFProcessor:
    """图片型 PDF 多模态识别器"""

    def __init__(self, config: Config):
        self.config = config
        self.client = None
        self._init_client()

    def _init_client(self):
        """初始化 OpenAI 客户端"""
        try:
            import openai
            # 确保 API 端点正确
            api_base = self.config.ai_base_url
            if api_base and not api_base.endswith('/v1'):
                api_base = api_base.rstrip('/') + '/v1'

            self.client = openai.OpenAI(
                base_url=api_base,
                api_key=self.config.ai_api_key
            )
        except ImportError:
            print("警告: openai 库未安装，AI 功能将不可用")
            self.client = None

    def process_page_image(self, image_bytes: bytes, page_num: int, source_file: str) -> List[Question]:
        """处理整页图片，识别所有试题"""
        if not self.client:
            return []

        # 转换为 base64
        img_base64 = base64.b64encode(image_bytes).decode('utf-8')

        # 构建 prompt
        prompt = """请仔细识别这张图片的内容，并按照以下 JSON 格式输出：

{
  "page_type": "页面类型（question_page|directory|cover|blank|other）",
  "questions": [
    {
      "question_number": "题号（如1、2、3等）",
      "stem": "完整的题干内容",
      "question_type": "题型（单选/多选/判断/填空/简答/材料题）",
      "options": ["A. 选项A", "B. 选项B", "C. 选项C", "D. 选项D"],
      "answer": "答案（如A、B、AB等，如果没有则为null）",
      "analysis": "解析内容（如果没有则为null）"
    }
  ]
}

重要说明：
1. 首先判断页面类型：
   - question_page: 包含试题的页面
   - directory: 目录页
   - cover: 封面页
   - blank: 空白页或无内容页
   - other: 其他类型（如说明页、注意事项等）

2. 如果是目录页、封面页、空白页或其他非试题页：
   - page_type 设为对应类型
   - questions 设为空数组 []

3. 如果是试题页（question_page）：
   - 仔细识别图片中的所有试题，不要遗漏
   - 准确提取题号、题干、选项
   - 题干要包含完整的问题描述
   - 如果没有选项（如填空题、简答题），options 设为 null
   - 如果没有答案或解析，对应字段设为 null
   - 题型要准确判断（根据选项数量和问题形式）

4. 不要把页码、页眉、页脚误识别为题目
5. 不要把目录、章节标题误识别为题目
6. 只输出 JSON，不要有任何其他文字

请开始识别：
"""

        try:
            response = self.client.chat.completions.create(
                model=self.config.ai_model,
                messages=[
                    {
                        "role": "user",
                        "content": [
                            {"type": "text", "text": prompt},
                            {
                                "type": "image_url",
                                "image_url": {
                                    "url": f"data:image/png;base64,{img_base64}"
                                }
                            }
                        ]
                    }
                ],
                temperature=0.1,
                max_tokens=4000
            )

            result_text = response.choices[0].message.content.strip()

            # 提取 JSON
            if "```json" in result_text:
                result_text = result_text.split("```json")[1].split("```")[0].strip()
            elif "```" in result_text:
                result_text = result_text.split("```")[1].split("```")[0].strip()

            data = json.loads(result_text)

            # 检查页面类型
            page_type = data.get("page_type", "question_page")

            # 如果不是试题页，返回空列表
            if page_type != "question_page":
                print(f"      页面类型: {page_type}（跳过）")
                return []

            # 转换为 Question 对象
            questions = []
            for q_data in data.get("questions", []):
                question = Question(
                    question_id=Question.generate_id(
                        q_data.get("stem", ""),
                        q_data.get("options")
                    ),
                    stem=q_data.get("stem", ""),
                    question_type=q_data.get("question_type", "未知"),
                    options=q_data.get("options"),
                    answer=q_data.get("answer"),
                    analysis=q_data.get("analysis"),
                    source_file=source_file,
                    source_page=page_num,
                    extracted_by=f"multimodal_ai_{self.config.ai_model}",
                    confidence=0.95  # 多模态识别的置信度
                )
                questions.append(question)

            return questions

        except Exception as e:
            print(f"AI 识别失败: {str(e)}")
            import traceback
            traceback.print_exc()
            return []

    def process_two_page_images(self, image_bytes1: bytes, image_bytes2: bytes,
                                page_num1: int, page_num2: int, source_file: str) -> List[Question]:
        """
        处理两页图片，识别所有试题（用于处理跨页题目）

        Args:
            image_bytes1: 第一页图片
            image_bytes2: 第二页图片
            page_num1: 第一页页码
            page_num2: 第二页页码
            source_file: 来源文件名

        Returns:
            题目列表
        """
        if not self.client:
            return []

        # 转换为 base64
        img_base64_1 = base64.b64encode(image_bytes1).decode('utf-8')
        img_base64_2 = base64.b64encode(image_bytes2).decode('utf-8')

        # 构建 prompt
        prompt = f"""请仔细识别这两张连续的图片中的内容，并按照以下 JSON 格式输出：

{{
  "page_type": "页面类型（question_page|directory|cover|blank|other）",
  "questions": [
    {{
      "question_number": "题号（如1、2、3等）",
      "stem": "完整的题干内容",
      "question_type": "题型（单选/多选/判断/填空/简答/材料题）",
      "options": ["A. 选项A", "B. 选项B", "C. 选项C", "D. 选项D"],
      "answer": "答案（如A、B、AB等，如果没有则为null）",
      "analysis": "解析内容（如果没有则为null）",
      "page_location": "题目所在页面（1表示第一页，2表示第二页，12表示跨两页）"
    }}
  ]
}}

重要说明：
1. 首先判断这两页的内容类型：
   - question_page: 包含试题的页面
   - directory: 目录页
   - cover: 封面页
   - blank: 空白页或无内容页
   - other: 其他类型（如说明页、注意事项等）

2. 如果是目录页、封面页、空白页或其他非试题页：
   - page_type 设为对应类型
   - questions 设为空数组 []

3. 如果是试题页（question_page）：
   - 仔细识别两张图片中的所有试题，特别注意跨页的题目
   - 如果一道题的题干在第一页，选项在第二页，请完整提取并标记为跨页(page_location=12)
   - 准确提取题号、题干、选项
   - 题干要包含完整的问题描述
   - 如果没有选项（如填空题、简答题），options 设为 null
   - 如果没有答案或解析，对应字段设为 null
   - 题型要准确判断（根据选项数量和问题形式）

4. 不要把页码、页眉、页脚误识别为题目
5. 不要把目录、章节标题误识别为题目
6. 只输出 JSON，不要有任何其他文字

图片1是第{page_num1 + 1}页，图片2是第{page_num2 + 1}页。

请开始识别：
"""

        try:
            response = self.client.chat.completions.create(
                model=self.config.ai_model,
                messages=[
                    {
                        "role": "user",
                        "content": [
                            {"type": "text", "text": prompt},
                            {
                                "type": "image_url",
                                "image_url": {
                                    "url": f"data:image/png;base64,{img_base64_1}"
                                }
                            },
                            {
                                "type": "image_url",
                                "image_url": {
                                    "url": f"data:image/png;base64,{img_base64_2}"
                                }
                            }
                        ]
                    }
                ],
                temperature=0.1,
                max_tokens=6000
            )

            result_text = response.choices[0].message.content.strip()

            # 提取 JSON
            if "```json" in result_text:
                result_text = result_text.split("```json")[1].split("```")[0].strip()
            elif "```" in result_text:
                result_text = result_text.split("```")[1].split("```")[0].strip()

            data = json.loads(result_text)

            # 检查页面类型
            page_type = data.get("page_type", "question_page")

            # 如果不是试题页，返回空列表
            if page_type != "question_page":
                print(f"      页面类型: {page_type}（跳过）")
                return []

            # 转换为 Question 对象
            questions = []
            for q_data in data.get("questions", []):
                # 确定题目所在页码
                page_loc = q_data.get("page_location", "1")
                if page_loc == "2":
                    source_page = page_num2
                elif page_loc == "12":
                    source_page = page_num1  # 跨页题目记录起始页
                else:
                    source_page = page_num1

                question = Question(
                    question_id=Question.generate_id(
                        q_data.get("stem", ""),
                        q_data.get("options")
                    ),
                    stem=q_data.get("stem", ""),
                    question_type=q_data.get("question_type", "未知"),
                    options=q_data.get("options"),
                    answer=q_data.get("answer"),
                    analysis=q_data.get("analysis"),
                    source_file=source_file,
                    source_page=source_page,
                    extracted_by=f"multimodal_ai_2page_{self.config.ai_model}",
                    confidence=0.95
                )
                questions.append(question)

            return questions

        except Exception as e:
            print(f"AI 识别失败: {str(e)}")
            import traceback
            traceback.print_exc()
            return []

    def process_answer_page_image(self, image_bytes: bytes, page_num: int, source_file: str) -> List[dict]:
        """处理答案页面图片，提取答案和解析"""
        if not self.client:
            return []

        # 转换为 base64
        img_base64 = base64.b64encode(image_bytes).decode('utf-8')

        # 构建 prompt - 专门用于答案识别
        prompt = """请仔细识别这张图片的内容，并按照以下 JSON 格式输出：

{
  "page_type": "页面类型（answer_page|directory|cover|blank|other）",
  "answers": [
    {
      "answer": "正确答案（如A、B、AB、C、ABCD等）",
      "analysis": "解析内容（完整的解析文字）",
      "accuracy_rate": "正确率（如果有，如 51%、42.5% 等，没有则为null）"
    }
  ]
}

重要说明：
1. **首先判断页面类型**：
   - answer_page: 包含答案和解析的页面
   - directory: 目录页
   - cover: 封面页
   - blank: 空白页
   - other: 其他类型

2. **如果是目录、封面、空白页等非答案页**：
   - page_type 设为对应类型
   - answers 设为空数组 []

3. **如果是答案页（answer_page）**：
   - 仔细识别所有答案和解析，不要遗漏
   - **不要提取题号**，只提取答案和解析内容
   - 提取正确率信息（如"粉笔大数据：本题正确率为 51%"）到 accuracy_rate
   - accuracy_rate 只包含数字和百分号，如 "51%" 或 "42.5%"
   - 解析要完整提取，包括所有解释性文字

4. 只输出 JSON，不要有任何其他文字

请开始识别：
"""

        try:
            response = self.client.chat.completions.create(
                model=self.config.ai_model,
                messages=[
                    {
                        "role": "user",
                        "content": [
                            {"type": "text", "text": prompt},
                            {
                                "type": "image_url",
                                "image_url": {
                                    "url": f"data:image/png;base64,{img_base64}"
                                }
                            }
                        ]
                    }
                ],
                temperature=0.1,
                max_tokens=4000
            )

            result_text = response.choices[0].message.content.strip()

            # 提取 JSON
            if "```json" in result_text:
                result_text = result_text.split("```json")[1].split("```")[0].strip()
            elif "```" in result_text:
                result_text = result_text.split("```")[1].split("```")[0].strip()

            data = json.loads(result_text)

            # 检查页面类型
            page_type = data.get("page_type", "answer_page")
            if page_type != "answer_page":
                print(f"    答案页类型: {page_type}（跳过）")
                return []

            return data.get("answers", [])

        except Exception as e:
            print(f"    答案识别失败: {str(e)}")
            import traceback
            traceback.print_exc()
            return []

    def process_page_image_with_completion_check(self, image_bytes: bytes, page_num: int, source_file: str) -> List[dict]:
        """处理单页图片，并判断题目是否完整"""
        if not self.client:
            return []

        img_base64 = base64.b64encode(image_bytes).decode('utf-8')

        prompt = """请仔细识别这张图片的内容，并按照以下 JSON 格式输出：

{
  "page_type": "页面类型（question_page|directory|cover|blank|other）",
  "questions": [
    {
      "question_number": "题号（如1、2、3等）",
      "stem": "完整的题干内容",
      "question_type": "题型（单选/多选/判断/填空/简答/材料题）",
      "options": ["A. 选项A", "B. 选项B", "C. 选项C", "D. 选项D"],
      "is_incomplete": false,
      "incomplete_reason": "如果题目不完整，说明缺少什么（如：题干被截断、选项不全等）"
    }
  ]
}

重要说明：
1. **判断页面类型**
2. **判断每道题是否完整**：
   - 如果题干在本页末尾被截断（没有结束标点），设置 is_incomplete=true
   - 如果选项不全（如只有AB没有CD），设置 is_incomplete=true
   - 如果题干和选项都完整，设置 is_incomplete=false
3. 如果是非题目页（目录、封面等），questions 为空数组
4. 只输出 JSON，不要其他文字

请开始识别：
"""

        try:
            response = self.client.chat.completions.create(
                model=self.config.ai_model,
                messages=[
                    {
                        "role": "user",
                        "content": [
                            {"type": "text", "text": prompt},
                            {
                                "type": "image_url",
                                "image_url": {
                                    "url": f"data:image/png;base64,{img_base64}"
                                }
                            }
                        ]
                    }
                ],
                temperature=0.1,
                max_tokens=4000
            )

            result_text = response.choices[0].message.content.strip()

            if "```json" in result_text:
                result_text = result_text.split("```json")[1].split("```")[0].strip()
            elif "```" in result_text:
                result_text = result_text.split("```")[1].split("```")[0].strip()

            data = json.loads(result_text)

            page_type = data.get("page_type", "question_page")
            if page_type != "question_page":
                print(f"    页面类型: {page_type}（跳过）")
                return []

            questions = []
            for q_data in data.get("questions", []):
                # 转换字段名：question_number -> question_id
                if "question_number" in q_data:
                    q_data["question_id"] = q_data.pop("question_number")

                # 添加必要字段
                q_data["source_file"] = source_file
                q_data["source_page"] = page_num
                q_data["answer"] = None
                q_data["analysis"] = None
                q_data["accuracy_rate"] = None
                questions.append(q_data)

            return questions

        except Exception as e:
            print(f"    识别失败: {str(e)}")
            return []

    def process_answer_page_image_with_completion_check(self, image_bytes: bytes, page_num: int, source_file: str) -> List[dict]:
        """处理答案页图片，并判断解析是否完整"""
        if not self.client:
            return []

        img_base64 = base64.b64encode(image_bytes).decode('utf-8')

        prompt = """请仔细识别这张图片中的答案和解析，并按照以下 JSON 格式输出：

{
  "answers": [
    {
      "question_number": "题号",
      "answer": "答案（如A、B、AB等）",
      "analysis": "解析内容",
      "accuracy_rate": "正确率（如51%，没有则为null）",
      "is_incomplete": false,
      "incomplete_reason": "如果解析不完整，说明原因（如：解析被截断）"
    }
  ]
}

重要说明：
1. 识别所有答案和解析
2. **判断每个解析是否完整**：
   - 如果解析在页面末尾被截断（没有结束标点，或明显未完结），设置 is_incomplete=true
   - 如果解析完整，设置 is_incomplete=false
3. 提取正确率信息（如\"粉笔大数据：本题正确率为 51%\"）到 accuracy_rate
4. 只输出 JSON

请开始识别：
"""

        try:
            response = self.client.chat.completions.create(
                model=self.config.ai_model,
                messages=[
                    {
                        "role": "user",
                        "content": [
                            {"type": "text", "text": prompt},
                            {
                                "type": "image_url",
                                "image_url": {
                                    "url": f"data:image/png;base64,{img_base64}"
                                }
                            }
                        ]
                    }
                ],
                temperature=0.1,
                max_tokens=4000
            )

            result_text = response.choices[0].message.content.strip()

            if "```json" in result_text:
                result_text = result_text.split("```json")[1].split("```")[0].strip()
            elif "```" in result_text:
                result_text = result_text.split("```")[1].split("```")[0].strip()

            data = json.loads(result_text)
            return data.get("answers", [])

        except Exception as e:
            print(f"    答案识别失败: {str(e)}")
            return []
