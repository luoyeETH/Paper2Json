"""
规则解析层 - 基于规则的试题结构识别
"""
import re
from typing import List, Optional, Tuple
from pathlib import Path
import sys
sys.path.append(str(Path(__file__).parent.parent))

from models import TextBlock, Question, ParseResult


class RuleBasedParser:
    """基于规则的解析器"""

    def __init__(self):
        # 题号模式（匹配 "1." "1、" "1．" 等）
        self.question_patterns = [
            r'^\s*(\d+)[.、．]\s*',
            r'^\s*(\d+)\s*[.、．]',
        ]

        # 选项模式（匹配 "A." "A、" "A．" 等）
        self.option_patterns = [
            r'^\s*([A-Z])[.、．]\s*',
            r'^\s*([A-Z])\s*[.、．]',
        ]

        # 答案锚点模式
        self.answer_patterns = [
            r'【?\s*答案\s*】?\s*[:：]\s*([A-Z]+)',
            r'答案\s*[:：]\s*([A-Z]+)',
            r'正确答案\s*[:：]\s*([A-Z]+)',
        ]

        # 解析锚点模式
        self.analysis_patterns = [
            r'【?\s*解析\s*】?\s*[:：]',
            r'解析\s*[:：]',
            r'【?\s*解答\s*】?\s*[:：]',
        ]

    def split_questions(self, blocks: List[TextBlock]) -> List[List[TextBlock]]:
        """将文本块切分为题目"""
        questions = []
        current_question = []

        for block in blocks:
            # 检查是否是新题目的开始
            is_new_question = False
            for pattern in self.question_patterns:
                if re.match(pattern, block.text):
                    is_new_question = True
                    break

            if is_new_question and current_question:
                # 保存当前题目，开始新题目
                questions.append(current_question)
                current_question = [block]
            else:
                current_question.append(block)

        # 添加最后一个题目
        if current_question:
            questions.append(current_question)

        return questions

    def parse_question(self, blocks: List[TextBlock], source_file: str = "") -> ParseResult:
        """解析单个题目"""
        if not blocks:
            return ParseResult(
                success=False,
                confidence=0.0,
                failure_reason="空文本块"
            )

        # 合并文本
        raw_text = "\n".join([b.text for b in blocks])

        # 提取题号和题干
        stem, confidence_stem = self._extract_stem(blocks)
        if not stem:
            return ParseResult(
                success=False,
                confidence=0.0,
                failure_reason="无法提取题干",
                raw_text=raw_text
            )

        # 提取选项
        options, confidence_options = self._extract_options(blocks)

        # 提取答案
        answer, confidence_answer = self._extract_answer(raw_text)

        # 提取解析
        analysis, confidence_analysis = self._extract_analysis(raw_text)

        # 推断题型
        question_type = self._infer_question_type(options, answer)

        # 计算总体置信度
        confidence = self._calculate_confidence(
            confidence_stem,
            confidence_options,
            confidence_answer,
            confidence_analysis
        )

        # 生成题目对象
        question_id = Question.generate_id(stem, options)

        question = Question(
            question_id=question_id,
            stem=stem,
            question_type=question_type,
            options=options,
            answer=answer,
            analysis=analysis,
            source_file=source_file,
            source_page=blocks[0].page_num if blocks else 0,
            bbox=blocks[0].bbox.to_dict() if blocks else None,
            extracted_by="rule_v1",
            confidence=confidence
        )

        return ParseResult(
            success=confidence >= 0.3,  # 低于 0.3 视为失败
            confidence=confidence,
            question=question,
            raw_text=raw_text
        )

    def _extract_stem(self, blocks: List[TextBlock]) -> Tuple[str, float]:
        """提取题干"""
        if not blocks:
            return "", 0.0

        stem_parts = []
        found_question_num = False

        for block in blocks:
            text = block.text

            # 如果是题号行，去除题号
            for pattern in self.question_patterns:
                match = re.match(pattern, text)
                if match:
                    text = re.sub(pattern, '', text).strip()
                    found_question_num = True
                    break

            # 如果遇到选项，停止
            is_option = False
            for pattern in self.option_patterns:
                if re.match(pattern, text):
                    is_option = True
                    break

            if is_option:
                break

            # 如果遇到答案锚点，停止
            if any(re.search(p, text) for p in self.answer_patterns):
                break

            if text:
                stem_parts.append(text)

        stem = " ".join(stem_parts).strip()
        confidence = 0.8 if (found_question_num and stem) else 0.3

        return stem, confidence

    def _extract_options(self, blocks: List[TextBlock]) -> Tuple[Optional[List[str]], float]:
        """提取选项"""
        options = []
        in_options = False

        for block in blocks:
            text = block.text

            # 检查是否是选项
            for pattern in self.option_patterns:
                match = re.match(pattern, text)
                if match:
                    in_options = True
                    options.append(text)
                    break
            else:
                # 如果已经在选项中，但不匹配选项模式，可能是选项的续行
                if in_options:
                    # 检查是否遇到答案锚点
                    if any(re.search(p, text) for p in self.answer_patterns):
                        break
                    # 否则可能是上一个选项的续行（但这里简单处理，不合并）
                    # options[-1] += " " + text

        if not options:
            return None, 0.0

        # 验证选项的合理性
        if len(options) < 2:
            return options, 0.3
        elif len(options) <= 4:
            return options, 0.9
        else:
            return options, 0.6  # 选项过多可能有问题

    def _extract_answer(self, text: str) -> Tuple[Optional[str], float]:
        """提取答案"""
        for pattern in self.answer_patterns:
            match = re.search(pattern, text)
            if match:
                answer = match.group(1).strip()
                return answer, 0.9

        return None, 0.0

    def _extract_analysis(self, text: str) -> Tuple[Optional[str], float]:
        """提取解析"""
        for pattern in self.analysis_patterns:
            match = re.search(pattern, text)
            if match:
                # 提取解析内容（从匹配位置到文本结尾）
                analysis_start = match.end()
                analysis = text[analysis_start:].strip()
                if analysis:
                    return analysis, 0.8

        return None, 0.0

    def _infer_question_type(self, options: Optional[List[str]], answer: Optional[str]) -> str:
        """推断题型"""
        if not options:
            return "简答"

        if answer:
            if len(answer) == 1:
                return "单选"
            elif len(answer) > 1:
                return "多选"

        # 默认假设为单选
        return "单选"

    def _calculate_confidence(self, conf_stem: float, conf_options: float,
                            conf_answer: float, conf_analysis: float) -> float:
        """计算总体置信度"""
        # 题干权重最高
        weights = {
            'stem': 0.5,
            'options': 0.3,
            'answer': 0.15,
            'analysis': 0.05
        }

        confidence = (
            conf_stem * weights['stem'] +
            conf_options * weights['options'] +
            conf_answer * weights['answer'] +
            conf_analysis * weights['analysis']
        )

        return round(confidence, 2)
