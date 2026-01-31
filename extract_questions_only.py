#!/usr/bin/env python3
"""
只提取题目，不提取答案
"""
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent / "src"))

from config import Config
from document.pdf_reader import PDFReader
from streaming_processor import ProgressManager, QuestionExtractor

def main():
    config = Config.from_env()
    
    output_file = Path(config.output_dir) / "01 常识（题本）_questions_streaming.json"
    progress = ProgressManager(output_file)
    
    # 加载状态
    state = progress.load_state()
    question_page = state.get("question_page", 0)
    
    print(f"从第 {question_page + 1} 页开始提取题目...")
    
    extractor = QuestionExtractor(config, progress)
    question_pdf = "/home/Paper2Json/01 常识（题本）.pdf"
    
    with PDFReader(question_pdf) as reader:
        metadata = reader.get_metadata()
        total_pages = metadata.total_pages
        
        while question_page < total_pages:
            print(f"\n[题目] 处理第 {question_page + 1}/{total_pages} 页...")
            
            img_bytes = reader.render_page_image(question_page, zoom=2.0)
            if img_bytes:
                try:
                    extractor.extract_page(
                        img_bytes,
                        question_page,
                        Path(question_pdf).name
                    )
                except Exception as e:
                    print(f"  ✗ 错误: {e}")
            
            question_page += 1
            
            # 保存状态
            progress.save_state(question_page, 0, 0, 0)
            
            time.sleep(1)
    
    print(f"\n✓ 完成！共提取 {len(progress.questions)} 道题")

if __name__ == "__main__":
    main()
