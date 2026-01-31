"""
质量检查模块
使用 AI 做题验证识别准确性
"""
import json
import re
from typing import List, Optional, Dict
from pathlib import Path
import sys
sys.path.append(str(Path(__file__).parent.parent))

from models import Question
from config import Config


class QualityChecker:
    """质量检查器 - 验证题目识别准确性"""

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

    def ai_solve_question(self, question: Question) -> Optional[str]:
        """
        使用 AI 做题，获得 AI 的答案

        Args:
            question: 题目对象

        Returns:
            AI 的答案（如 "A"、"B"、"AB" 等），失败返回 None
        """
        if not self.client:
            return None

        # 构建做题 prompt
        options_text = "\n".join(question.options) if question.options else "无选项"

        prompt = f"""请回答以下题目，只输出答案字母（如A、B、C、D或它们的组合），不要有任何解释：

{question.stem}

{options_text}

答案："""

        try:
            response = self.client.chat.completions.create(
                model=self.config.ai_model,
                messages=[
                    {"role": "user", "content": prompt}
                ],
                temperature=0.1,
                max_tokens=10
            )

            ai_answer = response.choices[0].message.content.strip()
            # 提取答案字母
            answer_match = re.search(r'([A-D]+)', ai_answer.upper())
            if answer_match:
                return answer_match.group(1)

            return None

        except Exception as e:
            print(f"      AI 做题失败: {str(e)}")
            return None

    def check_analysis_relevance(self, question: Question) -> float:
        """
        检查解析与题干、选项的相关性

        Args:
            question: 题目对象

        Returns:
            相关性分数 0.0-1.0
        """
        if not question.analysis or not self.client:
            return 0.0

        # 构建检查 prompt
        options_text = "\n".join(question.options) if question.options else "无选项"

        prompt = f"""请判断以下题目的解析是否与题干和选项相关。

题干：{question.stem}

选项：
{options_text}

解析：{question.analysis[:500]}

请回答：
1. 如果解析内容与题目高度相关，回答"相关"
2. 如果解析内容与题目无关或答非所问，回答"不相关"

只输出"相关"或"不相关"，不要有其他文字。
"""

        try:
            response = self.client.chat.completions.create(
                model=self.config.ai_model,
                messages=[
                    {"role": "user", "content": prompt}
                ],
                temperature=0.1,
                max_tokens=10
            )

            result = response.choices[0].message.content.strip()

            if "相关" in result and "不相关" not in result:
                return 1.0
            elif "不相关" in result:
                return 0.0
            else:
                return 0.5

        except Exception as e:
            print(f"      相关性检查失败: {str(e)}")
            return 0.5

    def verify_question(self, question: Question) -> Dict[str, any]:
        """
        全面验证题目质量

        Args:
            question: 题目对象

        Returns:
            验证结果字典：
            {
                "valid": bool,  # 是否通过验证
                "ai_answer": str,  # AI 做题答案
                "answer_match": bool,  # 答案是否匹配
                "relevance_score": float,  # 相关性分数
                "need_reparse": bool,  # 是否需要重新解析
                "reason": str  # 不通过的原因
            }
        """
        result = {
            "valid": True,
            "ai_answer": None,
            "answer_match": None,
            "relevance_score": 1.0,
            "need_reparse": False,
            "reason": ""
        }

        # 如果没有答案，跳过验证
        if not question.answer:
            return result

        # 步骤1: AI 做题
        ai_answer = self.ai_solve_question(question)
        result["ai_answer"] = ai_answer

        if not ai_answer:
            result["reason"] = "AI 做题失败"
            # 不标记为需要重新解析，因为可能是题目本身问题
            return result

        # 步骤2: 对比答案
        answer_match = (ai_answer == question.answer)
        result["answer_match"] = answer_match

        if answer_match:
            # 答案匹配，认为识别正确
            result["valid"] = True
            return result

        # 步骤3: 答案不匹配，检查解析相关性
        relevance_score = self.check_analysis_relevance(question)
        result["relevance_score"] = relevance_score

        if relevance_score < 0.5:
            # 解析不相关，需要重新解析
            result["valid"] = False
            result["need_reparse"] = True
            result["reason"] = f"答案不匹配({ai_answer} vs {question.answer})且解析不相关(分数:{relevance_score})"
        else:
            # 解析相关，可能是 AI 做题错误或题目有多个合理答案
            result["valid"] = True
            result["reason"] = f"答案不匹配但解析相关(AI答案:{ai_answer}, 识别答案:{question.answer})"

        return result

    def batch_verify(self, questions: List[Question]) -> Dict[str, any]:
        """
        批量验证题目

        Args:
            questions: 题目列表

        Returns:
            统计结果
        """
        stats = {
            "total": len(questions),
            "verified": 0,
            "answer_matched": 0,
            "need_reparse": 0,
            "invalid": 0,
            "reparse_indices": []  # 需要重新解析的题目索引
        }

        for i, q in enumerate(questions):
            if not q.answer:
                continue

            result = self.verify_question(q)
            stats["verified"] += 1

            if result["answer_match"]:
                stats["answer_matched"] += 1

            if result["need_reparse"]:
                stats["need_reparse"] += 1
                stats["reparse_indices"].append(i)

            if not result["valid"]:
                stats["invalid"] += 1

        return stats
