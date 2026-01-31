"""
主处理流程
"""
import sys
from pathlib import Path
from typing import List, Tuple
import time

sys.path.append(str(Path(__file__).parent))

from models import Question, ParseResult, FailedExtraction, TextBlock
from config import Config
from document.pdf_reader import PDFReader
from rules.rule_parser import RuleBasedParser
from ai.ai_processor import AIProcessor
from storage.output_writer import OutputWriter


class QuestionExtractor:
    """试题提取器 - 主处理流程"""

    def __init__(self, config: Config):
        self.config = config
        self.rule_parser = RuleBasedParser()
        self.ai_processor = AIProcessor(config)
        self.output_writer = OutputWriter(config.output_dir)

    def extract_from_pdf(self, pdf_path: str) -> Tuple[List[Question], List[FailedExtraction]]:
        """从 PDF 提取试题"""
        print(f"\n{'='*60}")
        print(f"开始处理: {pdf_path}")
        print(f"{'='*60}\n")

        questions = []
        failures = []
        all_results = []

        with PDFReader(pdf_path) as reader:
            # 1. 获取元数据
            metadata = reader.get_metadata()
            print(f"文档信息: {metadata.total_pages} 页")
            print(f"文件哈希: {metadata.file_hash[:16]}...\n")

            # 2. 提取所有文本块
            print("提取文本块...")
            all_blocks = reader.extract_all_text_blocks()
            print(f"提取到 {len(all_blocks)} 个文本块\n")

            # 保存中间产物
            if self.config.save_intermediate:
                blocks_data = [b.to_dict() for b in all_blocks]
                path = self.output_writer.save_intermediate(
                    {"blocks": blocks_data},
                    "raw_blocks.json"
                )
                print(f"已保存文本块: {path}\n")

            # 3. 使用规则切分题目
            print("使用规则切分题目...")
            question_blocks_list = self.rule_parser.split_questions(all_blocks)
            print(f"识别到 {len(question_blocks_list)} 个题目\n")

            # 4. 逐个解析题目
            for i, question_blocks in enumerate(question_blocks_list, 1):
                print(f"处理题目 {i}/{len(question_blocks_list)}...")
                start_time = time.time()

                # 规则解析
                result = self.rule_parser.parse_question(question_blocks, pdf_path)
                processing_time = int((time.time() - start_time) * 1000)

                if result.question:
                    result.question.processing_time_ms = processing_time
                    result.question.source_file = Path(pdf_path).name
                    result.question.source_hash = metadata.file_hash

                print(f"  规则解析: 置信度 {result.confidence:.2f}")

                # 根据置信度决定处理策略
                if result.confidence >= self.config.confidence_threshold_high:
                    # 高置信度：直接接受
                    print(f"  ✓ 高置信度，直接接受")
                    questions.append(result.question)
                    all_results.append(result)

                elif result.confidence >= self.config.confidence_threshold_low:
                    # 中等置信度：可选 AI 验证
                    if self.config.use_ai_verification:
                        print(f"  ? 中等置信度，使用 AI 验证...")
                        # TODO: AI 验证逻辑
                        questions.append(result.question)
                        all_results.append(result)
                    else:
                        questions.append(result.question)
                        all_results.append(result)

                else:
                    # 低置信度：AI 修复
                    print(f"  ✗ 低置信度，尝试 AI 修复...")

                    # 获取上下文
                    idx = question_blocks_list.index(question_blocks)
                    context_before = ""
                    context_after = ""

                    if idx > 0:
                        context_before = "\n".join([b.text for b in question_blocks_list[idx-1][:3]])
                    if idx < len(question_blocks_list) - 1:
                        context_after = "\n".join([b.text for b in question_blocks_list[idx+1][:3]])

                    # AI 修复
                    ai_result = self.ai_processor.repair_question(
                        result.raw_text,
                        result.failure_reason or "置信度过低",
                        context_before,
                        context_after
                    )

                    if ai_result.success and ai_result.question:
                        print(f"  ✓ AI 修复成功，置信度 {ai_result.confidence:.2f}")
                        ai_result.question.source_file = Path(pdf_path).name
                        ai_result.question.source_hash = metadata.file_hash
                        ai_result.question.processing_time_ms = processing_time
                        questions.append(ai_result.question)
                        all_results.append(ai_result)
                    else:
                        print(f"  ✗ AI 修复失败，记录为失败案例")
                        # 记录失败
                        failure = FailedExtraction(
                            failure_id=f"fail_{i}",
                            source_file=Path(pdf_path).name,
                            source_page=question_blocks[0].page_num if question_blocks else 0,
                            raw_text=result.raw_text,
                            failure_reason=ai_result.failure_reason or "AI 修复失败",
                            bbox=question_blocks[0].bbox.to_dict() if question_blocks else None,
                            attempted_methods=["rule_v1", f"ai_{self.config.ai_model}"]
                        )
                        failures.append(failure)
                        all_results.append(ai_result)

                # 多模态复核（针对所有成功解析的题目）
                if (self.config.use_multimodal_review and
                    result.success and result.question and
                    question_blocks):
                    self._multimodal_review(reader, result.question, question_blocks)

                print()

        # 5. 保存结果
        print(f"\n{'='*60}")
        print("保存结果...")
        print(f"{'='*60}\n")

        if questions:
            json_path = self.output_writer.save_questions_json(
                questions,
                f"{Path(pdf_path).stem}_questions.json"
            )
            print(f"✓ 成功题目 ({len(questions)} 个): {json_path}")

            jsonl_path = self.output_writer.save_questions_jsonl(
                questions,
                f"{Path(pdf_path).stem}_questions.jsonl"
            )
            print(f"✓ JSONL 格式: {jsonl_path}")

        if failures:
            fail_path = self.output_writer.save_failed_extractions(
                failures,
                f"{Path(pdf_path).stem}_failures.jsonl"
            )
            print(f"✗ 失败记录 ({len(failures)} 个): {fail_path}")

        # 保存所有解析结果
        results_path = self.output_writer.save_parse_results(
            all_results,
            f"{Path(pdf_path).stem}_parse_results.json"
        )
        print(f"ℹ 完整解析结果: {results_path}")

        print(f"\n{'='*60}")
        print("处理完成")
        print(f"{'='*60}\n")
        print(f"成功: {len(questions)} 题")
        print(f"失败: {len(failures)} 题")
        print(f"成功率: {len(questions) / (len(questions) + len(failures)) * 100:.1f}%")

        return questions, failures

    def _multimodal_review(self, reader: PDFReader, question: Question,
                          question_blocks: List[TextBlock]):
        """多模态复核"""
        try:
            print(f"  🔍 多模态复核...")

            # 渲染题目区域为图片
            bbox = question_blocks[0].bbox
            page_num = question_blocks[0].page_num

            # 扩展 bbox 以包含完整题目
            extended_bbox = bbox
            if len(question_blocks) > 1:
                last_bbox = question_blocks[-1].bbox
                from models import BBox
                extended_bbox = BBox(
                    x0=min(bbox.x0, last_bbox.x0),
                    y0=bbox.y0,
                    x1=max(bbox.x1, last_bbox.x1),
                    y1=last_bbox.y1,
                    page=page_num
                )

            image_bytes = reader.render_page_image(page_num, extended_bbox, zoom=2.0)

            if image_bytes:
                # AI 验证
                verification = self.ai_processor.verify_with_multimodal(
                    question,
                    image_bytes,
                    "\n".join([b.text for b in question_blocks])
                )

                if verification.get("verified"):
                    print(f"    ✓ 验证通过 (置信度: {verification.get('confidence', 0):.2f})")
                else:
                    print(f"    ⚠ 发现问题:")
                    for issue in verification.get("issues", []):
                        print(f"      - {issue}")

        except Exception as e:
            print(f"    ✗ 多模态复核失败: {str(e)}")
