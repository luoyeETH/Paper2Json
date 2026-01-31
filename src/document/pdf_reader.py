"""
文档输入层 - PDF 读取与元数据提取
"""
import fitz  # PyMuPDF
from typing import List, Dict, Any
from pathlib import Path
import sys
sys.path.append(str(Path(__file__).parent.parent))

from models import DocumentMetadata, TextBlock, BBox


class PDFReader:
    """PDF 文档读取器"""

    def __init__(self, file_path: str):
        self.file_path = file_path
        self.doc = None

    def __enter__(self):
        self.doc = fitz.open(self.file_path)
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        if self.doc:
            self.doc.close()

    def get_metadata(self) -> DocumentMetadata:
        """获取文档元数据"""
        file_hash = DocumentMetadata.compute_hash(self.file_path)
        metadata = self.doc.metadata if self.doc else {}

        return DocumentMetadata(
            file_path=self.file_path,
            file_hash=file_hash,
            total_pages=len(self.doc) if self.doc else 0,
            format="pdf",
            metadata=metadata
        )

    def extract_text_blocks(self, page_num: int) -> List[TextBlock]:
        """提取指定页面的文本块"""
        if not self.doc or page_num >= len(self.doc):
            return []

        page = self.doc[page_num]
        blocks = []

        # 使用 PyMuPDF 的字典模式提取文本和位置
        text_dict = page.get_text("dict")

        line_num = 0
        for block in text_dict.get("blocks", []):
            if block.get("type") == 0:  # 文本块
                for line in block.get("lines", []):
                    line_text = ""
                    bbox_coords = line.get("bbox", [0, 0, 0, 0])
                    font_size = 0.0

                    for span in line.get("spans", []):
                        line_text += span.get("text", "")
                        font_size = max(font_size, span.get("size", 0.0))

                    if line_text.strip():
                        bbox = BBox(
                            x0=bbox_coords[0],
                            y0=bbox_coords[1],
                            x1=bbox_coords[2],
                            y1=bbox_coords[3],
                            page=page_num
                        )

                        blocks.append(TextBlock(
                            page_num=page_num,
                            bbox=bbox,
                            text=line_text.strip(),
                            font_size=font_size,
                            line_num=line_num,
                            block_type="text"
                        ))
                        line_num += 1

        return blocks

    def extract_all_text_blocks(self) -> List[TextBlock]:
        """提取所有页面的文本块"""
        all_blocks = []
        if not self.doc:
            return all_blocks

        for page_num in range(len(self.doc)):
            blocks = self.extract_text_blocks(page_num)
            all_blocks.extend(blocks)

        return all_blocks

    def render_page_image(self, page_num: int, bbox: BBox = None, zoom: float = 2.0) -> bytes:
        """渲染页面为图片（用于多模态 AI 复核）"""
        if not self.doc or page_num >= len(self.doc):
            return b""

        page = self.doc[page_num]

        # 设置缩放矩阵
        mat = fitz.Matrix(zoom, zoom)

        if bbox:
            # 如果指定了 bbox，只渲染该区域
            clip_rect = fitz.Rect(bbox.x0, bbox.y0, bbox.x1, bbox.y1)
            pix = page.get_pixmap(matrix=mat, clip=clip_rect)
        else:
            # 渲染整个页面
            pix = page.get_pixmap(matrix=mat)

        return pix.tobytes("png")

    def save_page_image(self, page_num: int, output_path: str, bbox: BBox = None, zoom: float = 2.0):
        """保存页面图片到文件"""
        img_bytes = self.render_page_image(page_num, bbox, zoom)
        if img_bytes:
            with open(output_path, "wb") as f:
                f.write(img_bytes)
