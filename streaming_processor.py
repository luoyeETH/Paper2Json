#!/usr/bin/env python3
"""
流式处理器 - 持续更新题目和答案
"""
import sys
import json
import time
import threading
from pathlib import Path
from typing import List, Dict, Optional
from queue import Queue
from dataclasses import asdict

sys.path.insert(0, str(Path(__file__).parent / "src"))

from config import Config
from document.pdf_reader import PDFReader
from ai.multimodal_processor import MultimodalPDFProcessor
from ai.ai_matcher import AIAnswerMatcher
from models import Question


class ProgressManager:
    """进度管理器 - 负责保存和更新JSON"""

    def __init__(self, output_file: Path):
        self.output_file = output_file
        self.state_file = output_file.parent / f"{output_file.stem}_state.json"  # 状态文件
        self.answers_cache_file = output_file.parent / f"{output_file.stem}_answers_cache.json"  # 答案缓存
        self.questions: List[Question] = []
        self.lock = threading.Lock()
        self._load()

    def _load(self):
        """加载现有进度"""
        if self.output_file.exists():
            with open(self.output_file, 'r', encoding='utf-8') as f:
                data = json.load(f)
                self.questions = [Question(**q) for q in data]
            print(f"✓ 加载现有进度: {len(self.questions)} 道题")

    def load_state(self) -> Dict:
        """加载处理状态（页码等）"""
        if self.state_file.exists():
            with open(self.state_file, 'r', encoding='utf-8') as f:
                return json.load(f)
        return {"question_page": 0, "answer_page": 0, "next_match_position": 0, "match_offset": 0}

    def save_state(self, question_page: int, answer_page: int, next_match_position: int, match_offset: int = 0):
        """保存处理状态"""
        with open(self.state_file, 'w', encoding='utf-8') as f:
            json.dump({
                "question_page": question_page,
                "answer_page": answer_page,
                "next_match_position": next_match_position,
                "match_offset": match_offset
            }, f)

    def load_answers_cache(self) -> List[Dict]:
        """加载答案缓存"""
        if self.answers_cache_file.exists():
            with open(self.answers_cache_file, 'r', encoding='utf-8') as f:
                return json.load(f)
        return []

    def save_answers_cache(self, answers: List[Dict]):
        """保存答案缓存"""
        with open(self.answers_cache_file, 'w', encoding='utf-8') as f:
            json.dump(answers, f, ensure_ascii=False, indent=2)

    def add_question(self, question: Question):
        """添加新题目并立即保存"""
        with self.lock:
            self.questions.append(question)
            self._save()
            print(f"  ✓ 保存题目 {len(self.questions)}")

    def update_answer(self, question_index: int, answer: str, analysis: str, accuracy_rate: Optional[str] = None):
        """更新题目答案并立即保存"""
        with self.lock:
            if question_index < len(self.questions):
                q = self.questions[question_index]
                q.answer = answer
                q.analysis = analysis
                q.accuracy_rate = accuracy_rate
                self._save()
                print(f"  ✓ 更新题目 {question_index + 1} 答案: {answer}")

    def get_questions(self) -> List[Question]:
        """获取所有题目（线程安全）"""
        with self.lock:
            return self.questions.copy()

    def _save(self):
        """保存到JSON"""
        data = [asdict(q) for q in self.questions]
        with open(self.output_file, 'w', encoding='utf-8') as f:
            json.dump(data, f, ensure_ascii=False, indent=2)


class QuestionExtractor:
    """题目提取器 - 逐页识别题目"""

    def __init__(self, config: Config, progress_manager: ProgressManager):
        self.config = config
        self.processor = MultimodalPDFProcessor(config)
        self.progress = progress_manager
        self.incomplete_question = None  # 暂存未完成的题目

    def extract_page(self, img_bytes: bytes, page_num: int, source_file: str):
        """提取单页题目"""
        # 修改prompt，让AI判断题目是否完整
        questions = self.processor.process_page_image_with_completion_check(
            img_bytes, page_num, source_file
        )

        if not questions:
            return

        # 处理第一个题目（可能需要与上一页拼接）
        first_question = questions[0]
        if self.incomplete_question:
            # 拼接上一页未完成的题目
            merged = self._merge_questions(self.incomplete_question, first_question)
            if merged.get("is_complete"):
                # 移除不需要的字段
                merged.pop("is_complete", None)
                # 拼接完成，保存
                complete_q = Question(**merged)
                self.progress.add_question(complete_q)
                print(f"  ✓ 跨页题目拼接完成")
                self.incomplete_question = None
                questions = questions[1:]  # 剩余题目

        # 处理其他题目
        for i, q in enumerate(questions):
            is_last = (i == len(questions) - 1)

            if is_last and q.get("is_incomplete"):
                # 最后一个题目不完整，暂存
                self.incomplete_question = q
                print(f"  ⏳ 题目不完整，暂存待下一页拼接")
            else:
                # 完整题目，转换字段名并保存
                if isinstance(q, dict):
                    # 将 question_number 转换为 question_id
                    if "question_number" in q:
                        q["question_id"] = q.pop("question_number")
                    # 移除不需要的字段
                    q.pop("is_incomplete", None)
                    q.pop("incomplete_reason", None)
                    question = Question(**q)
                else:
                    question = q
                self.progress.add_question(question)

    def _merge_questions(self, prev: Dict, current: Dict) -> Dict:
        """拼接两个题目片段"""
        # 调用AI拼接
        merged_stem = prev.get("stem", "") + " " + current.get("stem", "")
        merged_options = prev.get("options", [])

        # 如果前一个没有选项，用当前的
        if not merged_options:
            merged_options = current.get("options", [])

        return {
            "stem": merged_stem,
            "options": merged_options,
            "question_id": prev.get("question_number") or current.get("question_number") or prev.get("question_id") or current.get("question_id"),
            "question_type": current.get("question_type", "未知"),
            "source_file": prev.get("source_file"),
            "source_page": prev.get("source_page"),
            "tags": current.get("tags", []),
            "is_complete": True
        }


class AnswerExtractor:
    """答案提取器 - 逐页识别答案"""

    def __init__(self, config: Config):
        self.config = config
        self.processor = MultimodalPDFProcessor(config)
        self.incomplete_answer = None  # 暂存未完成的解析

    def extract_page(self, img_bytes: bytes, page_num: int, source_file: str) -> List[Dict]:
        """提取单页答案"""
        answers = self.processor.process_answer_page_image_with_completion_check(
            img_bytes, page_num, source_file
        )

        if not answers:
            return []

        result = []

        # 处理第一个答案（可能需要拼接）
        first_answer = answers[0]
        if self.incomplete_answer:
            merged = self._merge_answers(self.incomplete_answer, first_answer)
            if merged.get("is_complete"):
                result.append(merged)
                print(f"  ✓ 跨页解析拼接完成")
                self.incomplete_answer = None
                answers = answers[1:]

        # 处理其他答案
        for i, ans in enumerate(answers):
            is_last = (i == len(answers) - 1)

            if is_last and ans.get("is_incomplete"):
                self.incomplete_answer = ans
                print(f"  ⏳ 解析不完整，暂存待下一页拼接")
            else:
                result.append(ans)

        return result

    def _merge_answers(self, prev: Dict, current: Dict) -> Dict:
        """拼接两个答案片段"""
        merged_analysis = prev.get("analysis", "") + " " + current.get("analysis", "")

        return {
            "answer": prev.get("answer") or current.get("answer"),
            "analysis": merged_analysis,
            "accuracy_rate": current.get("accuracy_rate"),
            "is_complete": True
        }


class StreamingProcessor:
    """流式处理器 - 主控制器"""

    def __init__(self, question_pdf: str, answer_pdf: str, config: Config):
        self.question_pdf = question_pdf
        self.answer_pdf = answer_pdf
        self.config = config

        # 进度管理
        output_file = Path(config.output_dir) / f"{Path(question_pdf).stem}_questions_streaming.json"
        self.progress = ProgressManager(output_file)

        # 加载状态（断点续传）
        state = self.progress.load_state()
        self.question_page = state.get("question_page", 0)
        self.answer_page = state.get("answer_page", 0)
        self.next_match_position = state.get("next_match_position", 0)
        self.match_offset = state.get("match_offset", 0)  # 偏移量（处理错位）

        print(f"✓ 断点续传: 题本第{self.question_page+1}页, 答案第{self.answer_page+1}页")
        print(f"  匹配位置: 第{self.next_match_position+1}题, 偏移量: {self.match_offset}")

        # 提取器
        self.question_extractor = QuestionExtractor(config, self.progress)
        self.answer_extractor = AnswerExtractor(config)
        self.answer_matcher = AIAnswerMatcher(config)

        # 暂存队列 - 从缓存加载
        cached_answers = self.progress.load_answers_cache()
        self.pending_answers = cached_answers  # 未匹配的答案（改为列表，保持顺序）
        self.pending_answers_lock = threading.Lock()

        if cached_answers:
            print(f"✓ 加载答案缓存: {len(cached_answers)} 条待匹配")

        # 状态
        self.running = True

    def start(self):
        """启动流式处理"""
        print("\n" + "="*80)
        print("流式处理模式 - 持续更新题目和答案")
        print("="*80 + "\n")

        # 启动题目识别线程
        question_thread = threading.Thread(target=self._extract_questions_loop, daemon=True)
        question_thread.start()
        print("✓ 题目识别线程已启动\n")

        # 启动答案匹配线程（立即启动，优先消耗缓存）
        matching_thread = threading.Thread(target=self._match_answers_loop, daemon=True)
        matching_thread.start()
        print("✓ 答案匹配线程已启动\n")

        # 如果有缓存答案，优先匹配；否则等待3分钟积累题目
        with self.pending_answers_lock:
            has_cached = len(self.pending_answers) > 0

        if has_cached:
            print("⚡ 检测到答案缓存，优先匹配缓存答案")
            print("⏳ 等待1分钟让题目识别积累...")
            time.sleep(60)
        else:
            print("⏳ 等待3分钟，积累题目...")
            time.sleep(180)

        print("✓ 开始答案识别\n")

        # 启动答案识别线程
        answer_thread = threading.Thread(target=self._extract_answers_loop, daemon=True)
        answer_thread.start()

        # 主线程监控
        try:
            while self.running:
                time.sleep(10)
                self._print_status()
        except KeyboardInterrupt:
            print("\n\n⚠ 用户中断，正在保存进度...")
            self.running = False
            time.sleep(2)

    def _extract_questions_loop(self):
        """题目识别循环"""
        with PDFReader(self.question_pdf) as reader:
            metadata = reader.get_metadata()
            total_pages = metadata.total_pages

            while self.question_page < total_pages and self.running:
                print(f"\n[题目] 处理第 {self.question_page + 1}/{total_pages} 页...")

                img_bytes = reader.render_page_image(self.question_page, zoom=2.0)
                if img_bytes:
                    self.question_extractor.extract_page(
                        img_bytes,
                        self.question_page,
                        Path(self.question_pdf).name
                    )

                self.question_page += 1
                time.sleep(1)  # 避免API限流

        print("\n✓ 题目识别完成")

    def _extract_answers_loop(self):
        """答案识别循环"""
        with PDFReader(self.answer_pdf) as reader:
            metadata = reader.get_metadata()
            total_pages = metadata.total_pages

            # answer_page 从断点续传中加载，不重置

            while self.answer_page < total_pages and self.running:
                print(f"\n[答案] 处理第 {self.answer_page + 1}/{total_pages} 页...")

                img_bytes = reader.render_page_image(self.answer_page, zoom=2.0)
                if img_bytes:
                    # 使用原有方法提取答案（暂不使用完整性检查）
                    answers = self.answer_extractor.processor.process_answer_page_image(
                        img_bytes,
                        self.answer_page,
                        Path(self.answer_pdf).name
                    )

                    # 将答案加入待匹配队列（保持顺序）
                    with self.pending_answers_lock:
                        for ans in answers:
                            self.pending_answers.append(ans)
                            print(f"  ✓ 提取答案，加入匹配队列 (待匹配: {len(self.pending_answers)})")

                        # 保存答案缓存
                        self.progress.save_answers_cache(self.pending_answers)

                self.answer_page += 1
                time.sleep(1)

        print("\n✓ 答案识别完成")

    def _match_answers_loop(self):
        """答案匹配循环 - 渐进式匹配策略"""
        while self.running:
            with self.pending_answers_lock:
                has_answers = len(self.pending_answers) > 0

            if not has_answers:
                time.sleep(5)
                continue

            # 获取所有题目
            questions = self.progress.get_questions()

            # 找到第一个无答案的题目位置（加上偏移量）
            first_unanswered = None
            for i in range(self.next_match_position + self.match_offset, len(questions)):
                if not questions[i].answer:
                    first_unanswered = i
                    break

            if first_unanswered is None:
                # 所有题目都有答案了，等待新题目
                time.sleep(5)
                continue

            # 取第一个待匹配的答案
            with self.pending_answers_lock:
                if not self.pending_answers:
                    continue
                current_answer = self.pending_answers[0]

            # 渐进式匹配：1题 -> 5题 -> 20题
            window_sizes = [1, 5, 20]
            matched_index = None

            for attempt, window_size in enumerate(window_sizes, 1):
                # 计算窗口范围
                end_pos = min(first_unanswered + window_size, len(questions))
                candidate_questions = questions[first_unanswered:end_pos]
                candidate_indices = list(range(first_unanswered, end_pos))

                if not candidate_questions:
                    break

                print(f"\n[匹配] 尝试 {attempt}/{len(window_sizes)}: 窗口大小={len(candidate_questions)}")
                print(f"  题目范围: {first_unanswered+1}-{end_pos}")
                print(f"  解析片段: {current_answer.get('analysis', '')[:60]}...")

                # AI判断
                matched_local_index = self.answer_matcher.match_answer_to_questions(
                    current_answer, candidate_questions
                )

                if matched_local_index is not None:
                    # 匹配成功
                    matched_index = candidate_indices[matched_local_index]
                    print(f"  ✓ 匹配成功: 题目 {matched_index + 1}")

                    # 更新答案
                    self.progress.update_answer(
                        matched_index,
                        current_answer.get("answer"),
                        current_answer.get("analysis"),
                        current_answer.get("accuracy_rate")
                    )

                    # 更新下一个匹配位置
                    self.next_match_position = matched_index + 1

                    # 匹配成功，重置偏移量
                    if self.match_offset > 0:
                        print(f"  ↻ 重置偏移量: {self.match_offset} -> 0")
                        self.match_offset = 0

                    # 移除已匹配的答案
                    with self.pending_answers_lock:
                        self.pending_answers.pop(0)
                        print(f"  剩余待匹配: {len(self.pending_answers)} 条答案")

                        # 保存答案缓存
                        self.progress.save_answers_cache(self.pending_answers)

                    break  # 成功，跳出尝试循环
                else:
                    print(f"  ✗ 窗口大小 {window_size} 匹配失败")

            # 所有窗口都失败了
            if matched_index is None:
                print(f"  ⚠ 所有窗口都失败，增加偏移量")
                self.match_offset += 1
                print(f"  新偏移量: {self.match_offset}")

                # 如果偏移量过大（超过10），可能是严重错位，将这个答案移到队尾
                if self.match_offset >= 10:
                    print(f"  ⚠ 偏移量过大，跳过此答案，稍后重试")
                    with self.pending_answers_lock:
                        failed_answer = self.pending_answers.pop(0)
                        self.pending_answers.append(failed_answer)
                    self.match_offset = 0  # 重置偏移量
                    time.sleep(2)

            time.sleep(1)  # 避免API限流

    def _print_status(self):
        """打印状态"""
        questions = self.progress.get_questions()
        answered = sum(1 for q in questions if q.answer)

        with self.pending_answers_lock:
            pending = len(self.pending_answers)

        # 保存状态（断点续传）
        self.progress.save_state(
            self.question_page,
            self.answer_page,
            self.next_match_position,
            self.match_offset
        )

        print(f"\n{'='*80}")
        print(f"状态: 题目 {len(questions)} | 已答 {answered} | 待匹配 {pending}")
        print(f"进度: 题本第 {self.question_page} 页 | 答案第 {self.answer_page} 页")
        print(f"匹配: 位置 {self.next_match_position+1} | 偏移 {self.match_offset}")
        print(f"{'='*80}")


def main():
    config = Config.from_env()

    processor = StreamingProcessor(
        question_pdf="/home/Paper2Json/01 常识（题本）.pdf",
        answer_pdf="/home/Paper2Json/02_常识（答案）.pdf",
        config=config
    )

    processor.start()


if __name__ == "__main__":
    main()
