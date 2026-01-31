"""
AI智能答案匹配模块
让AI判断解析属于哪道题目
"""
import json
from typing import List, Dict, Optional
from pathlib import Path
import sys
sys.path.append(str(Path(__file__).parent.parent))

from models import Question
from config import Config


class AIAnswerMatcher:
    """AI智能答案匹配器"""

    def __init__(self, config: Config):
        self.config = config
        self.client = None
        self._init_client()

    def _init_client(self):
        """初始化 OpenAI 客户端"""
        try:
            import openai
            api_base = self.config.ai_base_url
            if api_base and not api_base.endswith('/v1'):
                api_base = api_base.rstrip('/') + '/v1'

            self.client = openai.OpenAI(
                base_url=api_base,
                api_key=self.config.ai_api_key
            )
        except ImportError:
            print("警告: openai 库未安装")
            self.client = None

    def match_answer_to_questions(self, answer_data: Dict, nearby_questions: List[Question]) -> Optional[int]:
        """
        使用AI判断答案/解析属于哪道题

        Args:
            answer_data: 答案数据 {"answer": "A", "analysis": "解析内容..."}
            nearby_questions: 附近的题目列表（10道左右）

        Returns:
            匹配的题目索引，如果没有匹配返回 None
        """
        if not self.client or not answer_data.get('analysis'):
            return None

        # 构建prompt
        questions_text = ""
        for i, q in enumerate(nearby_questions):
            questions_text += f"\n【题目{i+1}】\n"
            questions_text += f"{q.stem}\n"
            if q.options:
                for opt in q.options:
                    questions_text += f"  {opt}\n"

        analysis = answer_data.get('analysis', '')
        answer = answer_data.get('answer', '')

        prompt = f"""你是一个题目匹配专家。现在需要判断一条解析对应哪道题目。

【待匹配的解析】
答案: {answer}
解析内容: {analysis}

【候选题目列表】
{questions_text}

【任务】
仔细阅读解析内容，找出解析在解答上面哪道题目。
解析中会提到题目的关键词、概念或选项内容。

【输出格式】
只输出一个数字：
- 如果解析对应题目1，输出：1
- 如果解析对应题目2，输出：2
- 依此类推
- 如果都不匹配，输出：0

只输出数字，不要任何解释。
"""

        try:
            response = self.client.chat.completions.create(
                model=self.config.ai_model,
                messages=[
                    {"role": "user", "content": prompt}
                ],
                temperature=0.1,
                max_tokens=500  # 给AI足够的思考空间
            )

            result = response.choices[0].message.content.strip()
            print(f"      AI返回: {result}")

            # 提取数字
            import re
            match = re.search(r'\d+', result)
            if match:
                index = int(match.group()) - 1  # 转换为0索引
                if 0 <= index < len(nearby_questions):
                    return index
                elif int(match.group()) == 0:
                    print(f"      AI判断: 都不匹配")
                    return None

            print(f"      无法从AI返回中提取有效数字")
            return None

        except Exception as e:
            print(f"      AI匹配失败: {str(e)}")
            return None

    def batch_match_answers(self, questions: List[Question], answers: List[Dict],
                           window_size: int = 10) -> int:
        """
        批量匹配答案

        Args:
            questions: 题目列表
            answers: 答案列表
            window_size: 搜索窗口大小（在题目前后各window_size道题中搜索）

        Returns:
            成功匹配的数量
        """
        matched_count = 0

        for ans_idx, ans in enumerate(answers):
            print(f"  匹配答案 {ans_idx + 1}/{len(answers)}...")

            # 确定搜索范围（当前位置附近的题目）
            center = min(ans_idx, len(questions) - 1)
            start = max(0, center - window_size // 2)
            end = min(len(questions), start + window_size)

            nearby_questions = questions[start:end]

            if not nearby_questions:
                continue

            # AI判断
            matched_index = self.match_answer_to_questions(ans, nearby_questions)

            if matched_index is not None:
                # 转换为全局索引
                global_index = start + matched_index
                q = questions[global_index]

                # 填充答案
                if not q.answer:  # 只填充空答案
                    q.answer = ans.get('answer')
                    q.analysis = ans.get('analysis')
                    q.accuracy_rate = ans.get('accuracy_rate')
                    matched_count += 1
                    print(f"    ✓ 匹配成功: 题目 {global_index + 1}")

        return matched_count
