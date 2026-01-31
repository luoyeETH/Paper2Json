"""
输出与存储层
"""
import json
from typing import List
from pathlib import Path
import sys
sys.path.append(str(Path(__file__).parent.parent))

from models import Question, FailedExtraction, ParseResult


class OutputWriter:
    """输出写入器"""

    def __init__(self, output_dir: str = "./output"):
        self.output_dir = Path(output_dir)
        self.output_dir.mkdir(parents=True, exist_ok=True)

    def save_questions_jsonl(self, questions: List[Question], filename: str = "questions.jsonl"):
        """保存题目为 JSONL 格式"""
        output_path = self.output_dir / filename

        with open(output_path, 'w', encoding='utf-8') as f:
            for question in questions:
                f.write(question.to_json() + '\n')

        return str(output_path)

    def save_questions_json(self, questions: List[Question], filename: str = "questions.json"):
        """保存题目为 JSON 格式"""
        output_path = self.output_dir / filename

        data = [q.to_dict() for q in questions]
        with open(output_path, 'w', encoding='utf-8') as f:
            json.dump(data, f, ensure_ascii=False, indent=2)

        return str(output_path)

    def save_failed_extractions(self, failures: List[FailedExtraction],
                               filename: str = "failed_extractions.jsonl"):
        """保存失败记录"""
        output_path = self.output_dir / filename

        with open(output_path, 'w', encoding='utf-8') as f:
            for failure in failures:
                f.write(failure.to_json() + '\n')

        return str(output_path)

    def save_intermediate(self, data: dict, filename: str):
        """保存中间产物"""
        output_path = self.output_dir / filename

        with open(output_path, 'w', encoding='utf-8') as f:
            json.dump(data, f, ensure_ascii=False, indent=2)

        return str(output_path)

    def save_parse_results(self, results: List[ParseResult], filename: str = "parse_results.json"):
        """保存解析结果（包含置信度等元数据）"""
        output_path = self.output_dir / filename

        data = [r.to_dict() for r in results]
        with open(output_path, 'w', encoding='utf-8') as f:
            json.dump(data, f, ensure_ascii=False, indent=2)

        return str(output_path)
