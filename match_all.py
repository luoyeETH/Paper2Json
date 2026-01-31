#!/usr/bin/env python3
"""
统一匹配脚本 - 将答案匹配到题目
"""
import sys
import json
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent / "src"))

from config import Config
from ai.ai_matcher import AIAnswerMatcher
from models import Question

def main():
    print("\n" + "="*80)
    print("答案匹配 - 将提取的答案匹配到题目")
    print("="*80 + "\n")

    # 加载题目
    questions_file = Path("output/01 常识（题本）_questions_streaming.json")
    if not questions_file.exists():
        print("❌ 题目文件不存在！请先运行题目提取。")
        return

    with open(questions_file, 'r', encoding='utf-8') as f:
        questions_data = json.load(f)

    questions = [Question(**q) for q in questions_data]
    print(f"✓ 加载题目: {len(questions)} 道")

    # 加载答案
    answers_file = Path("output/01 常识（答案）_answers_extracted.json")
    if not answers_file.exists():
        print("❌ 答案文件不存在！请先运行答案提取。")
        return

    with open(answers_file, 'r', encoding='utf-8') as f:
        answers = json.load(f)

    print(f"✓ 加载答案: {len(answers)} 条\n")

    # 统计
    answered_count = sum(1 for q in questions if q.answer)
    matched_answers_count = sum(1 for ans in answers if ans.get('matched'))

    print(f"已有答案的题目: {answered_count} 道")
    print(f"待匹配的题目: {len(questions) - answered_count} 道")
    print(f"已匹配的答案: {matched_answers_count} 条")
    print(f"待匹配的答案: {len(answers) - matched_answers_count} 条\n")
    
    # 初始化匹配器
    config = Config.from_env()
    matcher = AIAnswerMatcher(config)
    
    print("="*80)
    print("开始匹配")
    print("="*80 + "\n")

    matched_count = 0
    failed_answers = []

    # 遍历每条答案
    for i, answer in enumerate(answers, 1):
        # 跳过已匹配的答案
        if answer.get('matched'):
            print(f"[{i}/{len(answers)}] 答案已匹配，跳过")
            continue

        print(f"[{i}/{len(answers)}] 匹配答案...")
        print(f"  解析片段: {answer.get('analysis', '')[:80]}...")
        
        # 找到所有未匹配的题目
        unanswered_indices = [idx for idx, q in enumerate(questions) if not q.answer]
        
        if not unanswered_indices:
            print("  ✓ 所有题目都已匹配！")
            break
        
        # 选取候选题目窗口（10个未匹配的题目）
        window_size = 10
        # 从当前位置开始，取10个未匹配的题目
        candidate_indices = unanswered_indices[:window_size]
        candidate_questions = [questions[idx] for idx in candidate_indices]
        
        # AI匹配
        matched_local_index = matcher.match_answer_to_questions(answer, candidate_questions)
        
        if matched_local_index is not None:
            # 匹配成功
            global_index = candidate_indices[matched_local_index]

            # 更新题目
            questions[global_index].answer = answer.get('answer')
            questions[global_index].analysis = answer.get('analysis')
            questions[global_index].accuracy_rate = answer.get('accuracy_rate')

            # 标记答案为已匹配
            answer['matched'] = True
            answer['matched_to_question'] = global_index + 1  # 记录匹配到的题目编号

            matched_count += 1
            print(f"  ✓ 匹配成功: 题目 {global_index + 1}")

            # 每10个保存一次
            if matched_count % 10 == 0:
                save_results(questions, questions_file)
                save_answers(answers, answers_file)
                print(f"\n💾 进度保存 ({matched_count} 条已匹配)\n")
        else:
            print(f"  ✗ 未匹配（暂存稍后重试）")
            failed_answers.append(answer)
    
    # 第二轮：重试失败的答案，使用更大的窗口
    if failed_answers:
        print("\n" + "="*80)
        print(f"第二轮匹配 - 重试 {len(failed_answers)} 条失败的答案（窗口扩大到20）")
        print("="*80 + "\n")
        
        window_size = 20
        for i, answer in enumerate(failed_answers, 1):
            # 跳过已匹配的
            if answer.get('matched'):
                print(f"[重试 {i}/{len(failed_answers)}] 答案已匹配，跳过")
                continue

            print(f"[重试 {i}/{len(failed_answers)}] 匹配答案...")
            print(f"  解析片段: {answer.get('analysis', '')[:80]}...")
            
            unanswered_indices = [idx for idx, q in enumerate(questions) if not q.answer]
            if not unanswered_indices:
                break
            
            candidate_indices = unanswered_indices[:window_size]
            candidate_questions = [questions[idx] for idx in candidate_indices]
            
            matched_local_index = matcher.match_answer_to_questions(answer, candidate_questions)
            
            if matched_local_index is not None:
                global_index = candidate_indices[matched_local_index]
                questions[global_index].answer = answer.get('answer')
                questions[global_index].analysis = answer.get('analysis')
                questions[global_index].accuracy_rate = answer.get('accuracy_rate')

                # 标记答案为已匹配
                answer['matched'] = True
                answer['matched_to_question'] = global_index + 1

                matched_count += 1
                print(f"  ✓ 匹配成功: 题目 {global_index + 1}")
            else:
                print(f"  ✗ 仍未匹配")
    
    # 保存最终结果
    save_results(questions, questions_file)
    save_answers(answers, answers_file)

    # 统计
    print("\n" + "="*80)
    print("匹配完成")
    print("="*80)

    total_matched = sum(1 for ans in answers if ans.get('matched'))

    print(f"\n总题目: {len(questions)} 道")
    print(f"总答案: {len(answers)} 条")
    print(f"本轮匹配: {matched_count} 条")
    print(f"已匹配答案: {total_matched} 条")
    print(f"未匹配答案: {len(answers) - total_matched} 条")

    final_answered = sum(1 for q in questions if q.answer)
    print(f"\n最终已答题目: {final_answered} 道 ({final_answered/len(questions)*100:.1f}%)")
    print(f"\n结果已保存:")
    print(f"  题目: {questions_file}")
    print(f"  答案: {answers_file}")


def save_results(questions, output_file):
    """保存题目结果"""
    from dataclasses import asdict
    data = [asdict(q) for q in questions]
    with open(output_file, 'w', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def save_answers(answers, output_file):
    """保存答案（带匹配标记）"""
    with open(output_file, 'w', encoding='utf-8') as f:
        json.dump(answers, f, ensure_ascii=False, indent=2)


if __name__ == "__main__":
    main()
