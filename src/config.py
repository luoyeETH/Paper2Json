"""
配置管理
"""
import os
from typing import Optional
from dataclasses import dataclass


@dataclass
class Config:
    """系统配置"""
    # AI 配置
    ai_provider: str = "openai"
    ai_model: str = "gpt-4o-mini"
    ai_base_url: Optional[str] = None
    ai_api_key: str = ""

    # 处理配置
    confidence_threshold_high: float = 0.8  # 高置信度阈值
    confidence_threshold_low: float = 0.5   # 低置信度阈值
    use_ai_verification: bool = True  # 是否对中等置信度使用 AI 验证
    use_multimodal_review: bool = True  # 是否使用多模态复核

    # 输出配置
    output_dir: str = "./output"
    save_intermediate: bool = True  # 是否保存中间产物

    # 日志配置
    log_dir: str = "./logs"
    log_level: str = "INFO"

    @classmethod
    def from_env(cls) -> "Config":
        """从环境变量加载配置"""
        from dotenv import load_dotenv
        load_dotenv()

        return cls(
            ai_provider=os.getenv("AI_PROVIDER", "openai"),
            ai_model=os.getenv("AI_MODEL", "gpt-4o-mini"),
            ai_base_url=os.getenv("AI_BASE_URL"),
            ai_api_key=os.getenv("AI_API_KEY", ""),
        )

    def validate(self) -> bool:
        """验证配置"""
        if not self.ai_api_key:
            raise ValueError("AI_API_KEY is required")
        return True
