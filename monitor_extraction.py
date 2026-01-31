#!/usr/bin/env python3
"""监控题目和答案提取进度"""
import json
import time
from pathlib import Path

def monitor():
    print("\n" + "="*80)
    print("提取进度监控")
    print("="*80 + "\n")
    
    while True:
        # 题目进度
        questions_file = Path("output/01 常识（题本）_questions_streaming.json")
        if questions_file.exists():
            with open(questions_file) as f:
                questions = json.load(f)
            q_count = len(questions)
            q_answered = sum(1 for q in questions if q.get('answer'))
            print(f"📝 题目: {q_count} 道 (已答: {q_answered})")
        else:
            print(f"📝 题目: 等待中...")
        
        # 答案进度
        answers_file = Path("output/01 常识（答案）_answers_extracted.json")
        if answers_file.exists():
            with open(answers_file) as f:
                answers = json.load(f)
            print(f"💡 答案: {len(answers)} 条")
        else:
            print(f"💡 答案: 等待中...")
        
        # 状态文件
        q_state = Path("output/01 常识（题本）_questions_streaming_state.json")
        a_state = Path("output/01 常识（答案）_extract_state.json")
        
        q_page = "?"
        a_page = "?"
        
        if q_state.exists():
            with open(q_state) as f:
                state = json.load(f)
                q_page = state.get("question_page", 0)
        
        if a_state.exists():
            with open(a_state) as f:
                state = json.load(f)
                a_page = state.get("answer_page", 0)
        
        print(f"\n进度: 题本第 {q_page} 页 | 答案第 {a_page} 页")
        print("="*80)
        
        time.sleep(10)

if __name__ == "__main__":
    try:
        monitor()
    except KeyboardInterrupt:
        print("\n\n监控结束")
