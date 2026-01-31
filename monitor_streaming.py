#!/usr/bin/env python3
"""实时监控流式处理进度"""
import json
import time
from pathlib import Path

def monitor():
    json_file = Path("output/01 常识（题本）_questions_streaming.json")

    prev_total = 0
    prev_answered = 0

    while True:
        print("\n" + "="*80)
        print(f"流式处理监控 - {time.strftime('%H:%M:%S')}")
        print("="*80)

        if json_file.exists():
            with open(json_file, 'r', encoding='utf-8') as f:
                questions = json.load(f)

            total = len(questions)
            answered = sum(1 for q in questions if q.get('answer'))

            # 计算增量
            new_questions = total - prev_total
            new_answers = answered - prev_answered

            print(f"总题数: {total} (+{new_questions})")
            print(f"已答题: {answered} (+{new_answers})")
            print(f"待答题: {total - answered}")
            if total > 0:
                print(f"完成率: {answered/total*100:.1f}%")

            # 最近3道题
            print("\n最近添加的题目:")
            for i, q in enumerate(questions[-3:], 1):
                num = q.get('question_number', '?')
                stem = q.get('stem', '')[:50]
                ans = q.get('answer', '待匹配')
                print(f"  {i}. [{num}] {stem}... | 答案: {ans}")

            prev_total = total
            prev_answered = answered
        else:
            print("等待数据文件生成...")

        print("\n" + "="*80)
        print("每30秒更新 | Ctrl+C 退出")

        time.sleep(30)

if __name__ == "__main__":
    try:
        monitor()
    except KeyboardInterrupt:
        print("\n\n监控结束")
