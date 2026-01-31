#!/usr/bin/env python3
"""
只提取答案和解析，不做匹配
"""
import sys
import json
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent / "src"))

from config import Config
from document.pdf_reader import PDFReader
from ai.multimodal_processor import MultimodalPDFProcessor

def main():
    config = Config.from_env()
    
    answers_file = Path(config.output_dir) / "01 常识（答案）_answers_extracted.json"
    state_file = Path(config.output_dir) / "01 常识（答案）_extract_state.json"
    
    # 加载现有答案
    all_answers = []
    if answers_file.exists():
        with open(answers_file, 'r', encoding='utf-8') as f:
            all_answers = json.load(f)
        print(f"✓ 加载现有答案: {len(all_answers)} 条")
    
    # 加载状态
    start_page = 0
    if state_file.exists():
        with open(state_file, 'r', encoding='utf-8') as f:
            state = json.load(f)
            start_page = state.get("answer_page", 0)
    
    print(f"从第 {start_page + 1} 页开始提取答案...\n")
    
    processor = MultimodalPDFProcessor(config)
    answer_pdf = "/home/Paper2Json/02_常识（答案）.pdf"
    
    with PDFReader(answer_pdf) as reader:
        metadata = reader.get_metadata()
        total_pages = metadata.total_pages
        
        current_page = start_page
        while current_page < total_pages:
            print(f"[答案] 处理第 {current_page + 1}/{total_pages} 页...")
            
            img_bytes = reader.render_page_image(current_page, zoom=2.0)
            if img_bytes:
                try:
                    # 提取答案
                    answers = processor.process_answer_page_image(
                        img_bytes,
                        current_page,
                        "02_常识（答案）.pdf"
                    )
                    
                    if answers:
                        # 给每个答案添加页码信息
                        for ans in answers:
                            ans['source_page'] = current_page
                        
                        all_answers.extend(answers)
                        print(f"  ✓ 提取 {len(answers)} 条答案 (总计: {len(all_answers)})")
                        
                        # 立即保存
                        with open(answers_file, 'w', encoding='utf-8') as f:
                            json.dump(all_answers, f, ensure_ascii=False, indent=2)
                    else:
                        print(f"  ○ 本页无答案（可能是目录/封面）")
                        
                except Exception as e:
                    print(f"  ✗ 错误: {e}")
            
            current_page += 1
            
            # 保存状态
            with open(state_file, 'w', encoding='utf-8') as f:
                json.dump({"answer_page": current_page}, f)
            
            time.sleep(1)
    
    print(f"\n✓ 完成！共提取 {len(all_answers)} 条答案")
    print(f"保存到: {answers_file}")

if __name__ == "__main__":
    main()
