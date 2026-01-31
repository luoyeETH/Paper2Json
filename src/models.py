"""
数据模型定义
"""
from typing import List, Optional, Dict, Any, Tuple
from dataclasses import dataclass, field, asdict
from datetime import datetime
import hashlib
import json


@dataclass
class BBox:
    """边界框坐标"""
    x0: float
    y0: float
    x1: float
    y1: float
    page: int

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    def area(self) -> float:
        return (self.x1 - self.x0) * (self.y1 - self.y0)


@dataclass
class TextBlock:
    """文本块"""
    page_num: int
    bbox: BBox
    text: str
    font_size: float = 0.0
    line_num: int = 0
    block_type: str = "text"  # text | table | image

    def to_dict(self) -> Dict[str, Any]:
        data = asdict(self)
        data['bbox'] = self.bbox.to_dict()
        return data


@dataclass
class Question:
    """试题对象"""
    question_id: str
    stem: str  # 题干
    question_type: str = "未知"  # 单选 | 多选 | 判断 | 填空 | 简答 | 材料题
    options: Optional[List[str]] = None  # 选项
    answer: Optional[str] = None  # 答案
    analysis: Optional[str] = None  # 解析
    accuracy_rate: Optional[str] = None  # 正确率（如 "51%"、"42.5%" 等）
    tags: Optional[List[str]] = None  # 标签

    # 来源信息
    source_file: str = ""
    source_page: int = 0
    source_hash: str = ""
    bbox: Optional[Dict[str, Any]] = None

    # 处理元数据
    extracted_by: str = ""  # rule_v1 | ai_gpt4o
    confidence: float = 0.0
    processing_time_ms: int = 0
    timestamp: str = field(default_factory=lambda: datetime.now().isoformat())

    @staticmethod
    def generate_id(stem: str, options: Optional[List[str]] = None) -> str:
        """生成基于内容的唯一 ID"""
        content = stem
        if options:
            content += "".join(options)
        return hashlib.sha256(content.encode()).hexdigest()[:16]

    def to_dict(self) -> Dict[str, Any]:
        return {
            k: v for k, v in asdict(self).items()
            if v is not None
        }

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), ensure_ascii=False, indent=2)


@dataclass
class ParseResult:
    """解析结果"""
    success: bool
    confidence: float
    question: Optional[Question] = None
    failure_reason: Optional[str] = None
    raw_text: str = ""

    def to_dict(self) -> Dict[str, Any]:
        data = {
            "success": self.success,
            "confidence": self.confidence,
            "failure_reason": self.failure_reason,
            "raw_text": self.raw_text
        }
        if self.question:
            data["question"] = self.question.to_dict()
        return data


@dataclass
class FailedExtraction:
    """失败提取记录"""
    failure_id: str
    source_file: str
    source_page: int
    raw_text: str
    failure_reason: str
    bbox: Optional[Dict[str, Any]] = None
    attempted_methods: List[str] = field(default_factory=list)
    timestamp: str = field(default_factory=lambda: datetime.now().isoformat())

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), ensure_ascii=False, indent=2)


@dataclass
class DocumentMetadata:
    """文档元数据"""
    file_path: str
    file_hash: str
    total_pages: int
    format: str = "pdf"
    metadata: Dict[str, Any] = field(default_factory=dict)

    @staticmethod
    def compute_hash(file_path: str) -> str:
        """计算文件 hash"""
        sha256_hash = hashlib.sha256()
        with open(file_path, "rb") as f:
            for byte_block in iter(lambda: f.read(4096), b""):
                sha256_hash.update(byte_block)
        return sha256_hash.hexdigest()

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)
