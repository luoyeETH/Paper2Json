#!/usr/bin/env python3
"""
完整文档处理程序 - 最终版本
支持：
1. 每次处理2页（解决跨页问题）
2. 质量检查（AI做题验证）
3. 二次解析机制
4. 并发处理
5. 断点续传（新增）
"""
import sys
import json
import re
from pathlib import Path
import time
from concurrent.futures import ThreadPoolExecutor, TimeoutError, as_completed
from typing import List, Tuple
import signal

sys.path.insert(0, str(Path(__file__).parent / "src"))

from config import Config
from document.pdf_reader import PDFReader
from ai.multimodal_processor import MultimodalPDFProcessor
from ai.quality_checker import QualityChecker
from ai.ai_matcher import AIAnswerMatcher  # 新增
from storage.output_writer import OutputWriter
from models import Question, FailedExtraction


def load_progress(progress_file: Path):
    """
    加载进度文件，实现断点续传

    Returns:
        (questions, current_page, current_answer_page)
    """
    if not progress_file.exists():
        return [], 0, 0

    try:
        with open(progress_file, 'r', encoding='utf-8') as f:
            questions_data = json.load(f)

        if not questions_data:
            return [], 0, 0

        # 转换为 Question 对象
        questions = []
        for q_data in questions_data:
            q = Question(**q_data)
            questions.append(q)

        # 找出最大处理页码
        max_page = max(q.source_page for q in questions) if questions else 0

        # 估算答案页码（通常与题目页码接近）
        answer_page = max_page

        print(f"✓ 加载进度文件: 已处理 {len(questions)} 道题")
        print(f"✓ 上次处理到第 {max_page + 1} 页")
        print(f"✓ 将从第 {max_page + 2} 页继续处理\n")

        return questions, max_page + 1, answer_page  # 从下一页开始

    except Exception as e:
        print(f"⚠ 加载进度文件失败: {e}")
        print("将从头开始处理\n")
        return [], 0, 0


def extract_question_number(stem: str) -> str:
    """从题干中提取题号"""
    patterns = [
        r'\([\d]+\s+[\u4e00-\u9fa5A-Z]+\s+([A-Z\s]*\d+)\)',
        r'第?\s*(\d+)\s*[题題]',
        r'^(\d+)[\.、]',
    ]

    for pattern in patterns:
        match = re.search(pattern, stem)
        if match:
            num_str = match.group(1).strip()
            num_match = re.search(r'(\d+)', num_str)
            if num_match:
                return num_match.group(1)
    return None


def process_two_pages_concurrent(page_data: Tuple) -> Tuple[int, int, List[Question], bool]:
    """
    并发处理两页PDF（带超时和重试）

    Args:
        page_data: (page_num1, page_num2, img_bytes1, img_bytes2, source_file, processor)

    Returns:
        (page_num1, page_num2, questions, success)
    """
    page_num1, page_num2, img_bytes1, img_bytes2, source_file, processor = page_data

    max_retries = 2  # 最多重试2次
    timeout_seconds = 120  # 超时时间120秒

    for attempt in range(max_retries + 1):
        try:
            if img_bytes2:
                # 两页同时识别
                questions = processor.process_two_page_images(
                    img_bytes1, img_bytes2, page_num1, page_num2, source_file
                )
            else:
                # 只有一页（最后一页的情况）
                questions = processor.process_page_image(img_bytes1, page_num1, source_file)

            return (page_num1, page_num2, questions if questions else [], True)

        except Exception as e:
            if attempt < max_retries:
                print(f"    ⚠ 第 {page_num1 + 1}-{page_num2 + 1 if page_num2 else page_num1 + 1} 页处理失败，重试 {attempt + 1}/{max_retries}...")
                time.sleep(2)  # 等待2秒后重试
            else:
                print(f"    ✗ 第 {page_num1 + 1}-{page_num2 + 1 if page_num2 else page_num1 + 1} 页处理失败: {str(e)}")
                return (page_num1, page_num2, [], False)


def reparse_page(reader, page_num1, page_num2, source_file, processor):
    """
    重新解析页面

    Args:
        reader: PDF 读取器
        page_num1: 第一页页码
        page_num2: 第二页页码（可能为None）
        source_file: 源文件名
        processor: 处理器

    Returns:
        重新解析的题目列表
    """
    print(f"    重新解析第 {page_num1 + 1}" + (f"-{page_num2 + 1}" if page_num2 else "") + " 页...")

    img_bytes1 = reader.render_page_image(page_num1, zoom=2.5)  # 更高分辨率
    img_bytes2 = reader.render_page_image(page_num2, zoom=2.5) if page_num2 else None

    if img_bytes2:
        questions = processor.process_two_page_images(
            img_bytes1, img_bytes2, page_num1, page_num2, source_file
        )
    else:
        questions = processor.process_page_image(img_bytes1, page_num1, source_file)

    return questions if questions else []


def match_answers_for_batch(questions, answer_pdf_path, config, start_page, max_workers=4):
    """批量匹配答案（使用AI智能匹配）"""
    print(f"\n  匹配答案（AI智能匹配，从第 {start_page + 1} 页开始）...")

    processor = MultimodalPDFProcessor(config)
    matcher = AIAnswerMatcher(config)
    matched_count = 0

    with PDFReader(answer_pdf_path) as reader:
        metadata = reader.get_metadata()
        # 动态计算需要提取的页数：根据题目数量，每页约5-8道题，取1.5倍保险
        estimated_pages = max(3, int(len(questions) / 5 * 1.5))
        max_pages = min(start_page + estimated_pages, metadata.total_pages)
        print(f"    预计提取 {max_pages - start_page} 页答案（约 {len(questions)} 道题）")

        # 准备答案页面数据
        page_data_list = []
        for page_num in range(start_page, max_pages):
            img_bytes = reader.render_page_image(page_num, zoom=2.0)
            if img_bytes:
                page_data_list.append((
                    page_num, img_bytes,
                    Path(answer_pdf_path).name, processor
                ))

        # 并发处理答案页面
        def process_answer_page(data):
            page_num, img_bytes, source_file, proc = data
            try:
                answers = proc.process_answer_page_image(img_bytes, page_num, source_file)
                return (page_num, answers if answers else [])
            except:
                return (page_num, [])

        all_answers = []
        with ThreadPoolExecutor(max_workers=max_workers) as executor:
            results = list(executor.map(process_answer_page, page_data_list))

        # 收集所有答案
        for page_num, answers in results:
            all_answers.extend(answers)

        if not all_answers:
            return 0, start_page

        # 使用AI智能匹配
        print(f"    提取到 {len(all_answers)} 条答案，开始AI智能匹配...")
        matched_count = matcher.batch_match_answers(questions, all_answers, window_size=15)

        last_page = max_pages - 1 if page_data_list else start_page

    return matched_count, last_page


def main():
    """主处理流程"""
    print(f"\n{'='*80}")
    print("Paper2Json - 完整文档处理（质量检查版 + 断点续传）")
    print(f"{'='*80}\n")

    # 配置
    config = Config.from_env()
    config.validate()

    question_pdf_path = "/home/Paper2Json/01 常识（题本）.pdf"
    answer_pdf_path = "/home/Paper2Json/02_常识（答案）.pdf"

    # 处理参数
    BATCH_SIZE = 10  # 每批次题目数
    MAX_WORKERS = 3  # 并发数
    PAGES_PER_BATCH = 10  # 每批处理的页数（2页一组，实际5组）

    # 创建处理器
    multimodal_processor = MultimodalPDFProcessor(config)
    quality_checker = QualityChecker(config)
    output_writer = OutputWriter(config.output_dir)

    # 进度文件路径
    progress_file = Path(config.output_dir) / "01 常识（题本）_questions_full_progress.json"

    # 尝试加载进度（断点续传）
    print(f"{'='*80}")
    print("检查是否有未完成的任务")
    print(f"{'='*80}\n")

    all_questions, current_page, current_answer_page = load_progress(progress_file)

    all_failures = []
    skipped_pages = []  # 记录跳过的非题目页
    start_time = time.time()

    print(f"处理配置:")
    print(f"  题本: {question_pdf_path}")
    print(f"  答案: {answer_pdf_path}")
    print(f"  每批题数: {BATCH_SIZE}")
    print(f"  并发数: {MAX_WORKERS}")
    print(f"  处理模式: 每次2页（处理跨页题目）")
    print(f"  答案匹配: AI智能匹配（基于解析内容）")  # 新增
    if all_questions:
        print(f"  断点续传: ✓ 从第 {current_page + 1} 页继续")
    else:
        print(f"  断点续传: 从头开始")
    print()

    with PDFReader(question_pdf_path) as reader:
        total_pages = reader.get_metadata().total_pages
        print(f"题本信息: 共 {total_pages} 页")
        if all_questions:
            print(f"已处理: {current_page} 页, 已识别: {len(all_questions)} 道题")
            print(f"剩余: {total_pages - current_page} 页\n")
        else:
            print()

        print(f"{'='*80}")
        print("开始处理" if not all_questions else "继续处理")
        print(f"{'='*80}\n")

        batch_num = 1

        while current_page < total_pages:
            print(f"[批次 {batch_num}] 识别题目（2页一组）...")

            # 准备本批次的页面数据（2页一组）
            page_pairs = []
            batch_start = current_page
            batch_end = min(current_page + PAGES_PER_BATCH, total_pages)

            for page_num1 in range(batch_start, batch_end, 2):
                page_num2 = page_num1 + 1 if page_num1 + 1 < total_pages else None

                img1 = reader.render_page_image(page_num1, zoom=2.0)
                img2 = reader.render_page_image(page_num2, zoom=2.0) if page_num2 else None

                if img1:
                    page_pairs.append((
                        page_num1, page_num2, img1, img2,
                        Path(question_pdf_path).name,
                        multimodal_processor
                    ))

            if not page_pairs:
                current_page = batch_end
                continue

            # 并发处理（带超时控制）
            print(f"  并发处理 {len(page_pairs)} 组页面...")
            results = []
            timeout_per_task = 150  # 每个任务超时150秒

            with ThreadPoolExecutor(max_workers=MAX_WORKERS) as executor:
                # 提交所有任务
                future_to_data = {
                    executor.submit(process_two_pages_concurrent, page_data): page_data
                    for page_data in page_pairs
                }

                # 等待完成，带超时
                for future in as_completed(future_to_data, timeout=timeout_per_task * len(page_pairs)):
                    page_data = future_to_data[future]
                    page_num1 = page_data[0]
                    page_num2 = page_data[1]

                    try:
                        result = future.result(timeout=timeout_per_task)
                        results.append(result)
                    except TimeoutError:
                        print(f"    ⏱ 第 {page_num1 + 1}-{page_num2 + 1 if page_num2 else page_num1 + 1} 页超时，已跳过")
                        results.append((page_num1, page_num2, [], False))
                    except Exception as e:
                        print(f"    ✗ 第 {page_num1 + 1}-{page_num2 + 1 if page_num2 else page_num1 + 1} 页异常: {str(e)}")
                        results.append((page_num1, page_num2, [], False))

            # 收集结果和失败的页面
            batch_questions = []
            failed_pages = []  # 记录失败的页面，稍后重试

            for page_num1, page_num2, questions, success in sorted(results, key=lambda x: x[0]):
                if success and questions:
                    page_range = f"{page_num1 + 1}-{page_num2 + 1}" if page_num2 else f"{page_num1 + 1}"
                    print(f"    ✓ 第 {page_range} 页: {len(questions)} 道题")
                    batch_questions.extend(questions)
                elif success:
                    page_range = f"{page_num1 + 1}-{page_num2 + 1}" if page_num2 else f"{page_num1 + 1}"
                    print(f"    ○ 第 {page_range} 页: 无题目（可能是目录/封面/空白页）")
                    skipped_pages.append(page_num1)
                    if page_num2:
                        skipped_pages.append(page_num2)
                else:
                    # 失败的页面，记录下来
                    failed_pages.append((page_num1, page_num2))

            # 重试失败的页面（单独处理，不占用批次）
            if failed_pages:
                print(f"\n  重试失败的 {len(failed_pages)} 组页面...")
                for page_num1, page_num2 in failed_pages:
                    print(f"    重试第 {page_num1 + 1}-{page_num2 + 1 if page_num2 else page_num1 + 1} 页...")

                    img1 = reader.render_page_image(page_num1, zoom=2.0)
                    img2 = reader.render_page_image(page_num2, zoom=2.0) if page_num2 else None

                    if img1:
                        page_data = (page_num1, page_num2, img1, img2,
                                   Path(question_pdf_path).name, multimodal_processor)
                        _, _, questions, success = process_two_pages_concurrent(page_data)

                        if success and questions:
                            print(f"      ✓ 重试成功: {len(questions)} 道题")
                            batch_questions.extend(questions)
                        else:
                            print(f"      ✗ 重试仍失败，跳过此页面")
                            all_failures.append(FailedExtraction(
                                failure_id=f"page_{page_num1}_{page_num2}",
                                source_file=Path(question_pdf_path).name,
                                source_page=page_num1,
                                raw_text=f"第 {page_num1 + 1}-{page_num2 + 1 if page_num2 else page_num1 + 1} 页",
                                failure_reason="多次重试后仍失败（超时或错误）",
                                attempted_methods=["multimodal_ai_2page"]
                            ))
                print()

            current_page = batch_end

            if not batch_questions:
                print("  本批次未识别到题目\n")
                continue

            print(f"  本批次识别: {len(batch_questions)} 道题\n")

            # 匹配答案
            matched, last_ans_page = match_answers_for_batch(
                batch_questions, answer_pdf_path, config,
                current_answer_page, max_workers=4
            )
            current_answer_page = max(current_answer_page, last_ans_page)
            print(f"  匹配答案: {matched} 道\n")

            # 质量检查
            print("  质量检查...")
            reparse_questions = []

            for i, q in enumerate(batch_questions):
                if q.answer:  # 只检查有答案的题目
                    verification = quality_checker.verify_question(q)

                    if verification["answer_match"]:
                        print(f"    ✓ 题目 {i+1}: 答案匹配 (AI答案={verification['ai_answer']})")
                    elif verification["need_reparse"]:
                        print(f"    ⚠ 题目 {i+1}: 需要重新解析 - {verification['reason']}")
                        reparse_questions.append((i, q))
                    else:
                        print(f"    ⚪ 题目 {i+1}: {verification['reason']}")

            # 二次解析
            if reparse_questions:
                print(f"\n  二次解析 {len(reparse_questions)} 道题...")
                for idx, old_q in reparse_questions:
                    reparsed = reparse_page(
                        reader,
                        old_q.source_page,
                        old_q.source_page + 1 if old_q.source_page + 1 < total_pages else None,
                        old_q.source_file,
                        multimodal_processor
                    )

                    if reparsed:
                        # 尝试找到对应的题目
                        old_num = extract_question_number(old_q.stem)
                        for new_q in reparsed:
                            new_num = extract_question_number(new_q.stem)
                            if new_num == old_num:
                                batch_questions[idx] = new_q
                                print(f"    ✓ 题号 {old_num} 重新解析成功")
                                break

            # 添加到总列表
            all_questions.extend(batch_questions)

            # 阶段性保存
            output_writer.save_questions_json(
                all_questions,
                "01 常识（题本）_questions_full_progress.json"
            )

            # 显示进度
            answered = sum(1 for q in all_questions if q.answer)
            accuracy = sum(1 for q in all_questions if q.accuracy_rate)
            elapsed = time.time() - start_time

            print(f"\n  进度: {current_page}/{total_pages} 页, {len(all_questions)} 题, {answered} 答案, {accuracy} 正确率")
            print(f"  耗时: {elapsed/60:.1f} 分钟, {elapsed/len(all_questions):.2f} 秒/题\n")
            print(f"{'='*80}\n")

            batch_num += 1

    # 最终保存
    processing_time = time.time() - start_time

    print(f"{'='*80}")
    print("保存最终结果")
    print(f"{'='*80}\n")

    json_path = output_writer.save_questions_json(
        all_questions,
        "01 常识（题本）_questions_full.json"
    )
    print(f"✓ JSON: {json_path}")

    jsonl_path = output_writer.save_questions_jsonl(
        all_questions,
        "01 常识（题本）_questions_full.jsonl"
    )
    print(f"✓ JSONL: {jsonl_path}")

    # 统计
    answered = sum(1 for q in all_questions if q.answer)
    analyzed = sum(1 for q in all_questions if q.analysis)
    accuracy = sum(1 for q in all_questions if q.accuracy_rate)

    print(f"\n{'='*80}")
    print("处理统计")
    print(f"{'='*80}\n")
    print(f"处理页数: {current_page}/{total_pages}")
    print(f"跳过页数: {len(skipped_pages)} 页（目录/封面/空白页等）")
    print(f"识别题目: {len(all_questions)} 道")
    print(f"有答案: {answered} 道 ({answered/len(all_questions)*100:.1f}%)")
    print(f"有解析: {analyzed} 道 ({analyzed/len(all_questions)*100:.1f}%)")
    print(f"有正确率: {accuracy} 道 ({accuracy/len(all_questions)*100:.1f}%)")
    print(f"处理时间: {processing_time/60:.1f} 分钟")
    if all_questions:
        print(f"平均每题: {processing_time/len(all_questions):.2f} 秒")

    print(f"\n{'='*80}")
    print("处理完成！")
    print(f"{'='*80}\n")


if __name__ == "__main__":
    main()
