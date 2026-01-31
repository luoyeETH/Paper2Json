# 自动化试题抽取与结构化系统 - 设计方案

## 一、系统整体架构

```
┌─────────────────────────────────────────────────────────────┐
│                        任务调度层                             │
│  - 任务队列管理  - 断点续跑  - 重试策略  - 并发控制          │
└──────────────────────┬──────────────────────────────────────┘
                       │
┌──────────────────────▼──────────────────────────────────────┐
│                     文档输入层                                │
│  - PDF Reader  - Format Detector  - Batch Loader             │
└──────────────────────┬──────────────────────────────────────┘
                       │
┌──────────────────────▼──────────────────────────────────────┐
│                  版面与文本抽取层                             │
│  - Layout Parser  - Text Extractor  - Coordinate Keeper      │
└──────────────────────┬──────────────────────────────────────┘
                       │
┌──────────────────────▼──────────────────────────────────────┐
│                    规则解析层 (核心)                          │
│  - 题目切分器  - 选项识别器  - 结构模式匹配                  │
│  - 置信度评估  - 失败标记                                    │
└──────────────┬────────────────────┬─────────────────────────┘
               │                    │
        [成功] │                    │ [失败/低置信度]
               │                    │
               ▼                    ▼
    ┌──────────────────┐   ┌──────────────────┐
    │  规范化与校验层   │   │   AI 处理层      │
    │  - 字段验证      │   │  - 结构修复      │
    │  - 格式标准化    │   │  - 语义补全      │
    └────────┬─────────┘   │  - 严格约束      │
             │              └────────┬─────────┘
             │                       │
             └───────────┬───────────┘
                         │
              ┌──────────▼──────────┐
              │   质量检查层         │
              │  - 完整性检查        │
              │  - 去重              │
              │  - 异常检测          │
              └──────────┬──────────┘
                         │
              ┌──────────▼──────────┐
              │  输出与存储层        │
              │  - JSON Writer       │
              │  - DB Adapter        │
              │  - 失败记录归档      │
              └─────────────────────┘
```

### 设计原则

1. **分层解耦**：每层职责单一，可独立测试与替换
2. **规则优先**：80%+ 场景由规则处理，AI 仅用于边界情况
3. **可观测性**：每个环节记录日志、置信度、耗时
4. **容错设计**：局部失败不影响全局，所有中间产物可追溯

---

## 二、模块划分与职责说明

### 2.1 任务调度层

**职责**：
- 管理文档处理队列（支持优先级、去重）
- 状态管理：pending / processing / success / failed / retry
- 断点续跑：记录进度到持久化存储（如 SQLite）
- 重试策略：指数退避、最大重试次数、失败隔离

**输出**：
```json
{
  "task_id": "uuid",
  "file_path": "path/to/file.pdf",
  "status": "processing",
  "retry_count": 0,
  "created_at": "timestamp",
  "updated_at": "timestamp"
}
```

---

### 2.2 文档输入层

**职责**：
- 自动检测文档格式（PDF / DOCX / 图片）
- 提供统一的文档读取接口
- 文件完整性校验（hash、文件损坏检测）

**技术选型建议**：
- PDF：`PyMuPDF` (fitz) 或 `pdfplumber`（保留坐标）
- DOCX：`python-docx`
- OCR：`paddleocr` 或 `tesseract`（当 PDF 为图片型）

**输出**：
```python
{
    "file_hash": "sha256",
    "total_pages": 10,
    "format": "pdf",
    "metadata": {...}
}
```

---

### 2.3 版面与文本抽取层

**职责**：
- 提取文本内容 + 位置信息（bbox）
- 保留页码、行序、段落关系
- 识别版面区域（多栏、表格、图片）

**关键数据结构**：
```python
class TextBlock:
    page_num: int
    bbox: tuple[float, float, float, float]  # (x0, y0, x1, y1)
    text: str
    font_size: float
    line_num: int  # 全局行号
    block_type: str  # "text" | "table" | "image"
```

**输出**：
```python
[
    TextBlock(page=1, bbox=(50, 100, 500, 120), text="1. 题干内容...", ...),
    TextBlock(page=1, bbox=(50, 130, 500, 150), text="A. 选项A", ...),
    ...
]
```

---

### 2.4 规则解析层（核心模块）

**职责**：
- **题目切分**：基于题号模式（如 `^\d+[.、]`）识别题目边界
- **选项识别**：匹配 `A. B. C. D.` 或 `A、B、C、D、` 等模式
- **答案锚点**：识别 "答案：" "【答案】" 等关键词
- **解析锚点**：识别 "解析：" "【解析】" 等
- **置信度评分**：为每个解析结果打分（0-1）

**规则集设计**：
```python
class RuleSet:
    question_patterns: list[regex]  # 题号模式
    option_patterns: list[regex]    # 选项模式
    answer_patterns: list[regex]    # 答案锚点
    analysis_patterns: list[regex]  # 解析锚点

    def match(self, text_blocks) -> tuple[ParsedQuestion, float]:
        # 返回解析结果 + 置信度
        pass
```

**失败判定条件**：
- 无法识别题号（置信度 < 0.3）
- 选项数量不符合逻辑（如单选题只有 1 个选项）
- 题干为空
- 跨页切分失败

**输出**：
```python
{
    "success": True,
    "confidence": 0.92,
    "question": {
        "stem": "题干...",
        "options": ["A. ...", "B. ..."],
        "answer": "A",
        "analysis": "解析...",
        "bbox": {...}
    },
    "failure_reason": None
}
```

---

### 2.5 AI 处理层

**职责**：
- **仅处理规则失败的片段**
- 使用 structured output（如 OpenAI 的 JSON mode 或 function calling）
- 严格约束输出格式（不允许臆造）

**输入**：
```python
{
    "raw_text": "原始文本片段",
    "context_before": "前文",
    "context_after": "后文",
    "failure_reason": "无法识别选项",
    "bbox_info": {...}
}
```

**Prompt 设计要点**：
```
你是一个试题结构化助手。请将以下片段解析为标准格式。

约束：
1. 严格按照 JSON schema 输出
2. 如果信息缺失，对应字段设为 null，不要猜测
3. 不要生成题干、选项、答案中没有的内容

输入：
{raw_text}

输出格式：
{
  "stem": "...",
  "options": ["A. ...", "B. ..."] or null,
  "answer": "..." or null,
  "analysis": "..." or null,
  "confidence": 0.0-1.0
}
```

**输出**：与规则解析层格式一致

---

### 2.6 规范化与校验层

**职责**：
- **字段完整性检查**：必填字段（stem、type）
- **格式标准化**：
  - 选项统一为 `["A. xxx", "B. xxx"]` 格式
  - 答案统一为 `"A"` 或 `"AB"` 格式（去除冗余符号）
- **去重**：基于 `question_id`（由 hash(stem + options) 生成）
- **异常检测**：如选项数过多、题干过短等

**规则示例**：
```python
def validate_question(q):
    errors = []
    if not q.stem or len(q.stem) < 5:
        errors.append("题干过短")
    if q.type == "单选" and len(q.options or []) < 2:
        errors.append("单选题选项不足")
    if q.answer and q.answer not in extract_option_labels(q.options):
        errors.append("答案与选项不匹配")
    return errors
```

---

### 2.7 输出与存储层

**职责**：
- JSON/JSONL 写入
- 数据库批量插入（设计阶段定义 schema）
- 失败记录归档（包含原始文本、失败原因、bbox）

**数据库 Schema 设计**：
```sql
CREATE TABLE questions (
    id VARCHAR(64) PRIMARY KEY,  -- hash-based ID
    source_file VARCHAR(255),
    source_page INT,
    question_type VARCHAR(20),
    stem TEXT NOT NULL,
    options JSON,
    answer VARCHAR(50),
    analysis TEXT,
    tags JSON,
    bbox JSON,
    confidence FLOAT,
    created_at TIMESTAMP,
    INDEX idx_source (source_file),
    INDEX idx_type (question_type)
);

CREATE TABLE failed_extractions (
    id SERIAL PRIMARY KEY,
    source_file VARCHAR(255),
    source_page INT,
    raw_text TEXT,
    failure_reason TEXT,
    bbox JSON,
    created_at TIMESTAMP
);
```

---

## 三、数据流设计

### 3.1 完整数据流

```
PDF 文件
  ↓
[文档输入层] → 文件元信息 (hash, pages)
  ↓
[版面抽取层] → TextBlock[] (含 bbox)
  ↓
[规则解析层] → 尝试匹配规则
  ↓
  ├─ 成功 (confidence >= 0.7)
  │    ↓
  │  [规范化层] → 标准化字段
  │    ↓
  │  [质量检查] → 完整性验证
  │    ↓
  │  [输出层] → JSON + DB
  │
  └─ 失败 (confidence < 0.7)
       ↓
     [AI 处理层] → 结构化修复
       ↓
       ├─ 成功 → [规范化层]
       └─ 失败 → [失败归档]
```

### 3.2 关键中间产物

| 阶段 | 产物 | 用途 |
|------|------|------|
| 版面抽取 | `raw_blocks.json` | 调试、回溯原文 |
| 规则解析 | `parsed_questions.json` | 人工抽查、规则调优 |
| AI 处理 | `ai_repaired.json` | AI 效果评估 |
| 最终输出 | `final_questions.jsonl` | 入库、训练数据 |
| 失败归档 | `failed_extractions.jsonl` | 人工复核、规则改进 |

---

## 四、规则解析与 AI 协作的推荐模式

### 4.1 决策树

```
输入 TextBlocks
  ↓
规则匹配
  ↓
置信度评估
  ↓
  ├─ confidence >= 0.8 → 直接输出
  ├─ 0.5 <= confidence < 0.8 → AI 验证（可选）
  └─ confidence < 0.5 → AI 修复
       ↓
       ├─ AI 成功 → 输出（标记来源）
       └─ AI 失败 → 归档到失败队列
```

### 4.2 规则优先的实现策略

**阶段一：规则覆盖率优化**
1. 先用规则处理 10-20 个 PDF
2. 统计失败模式（如"答案：A"识别失败）
3. 针对性添加规则
4. 目标：规则覆盖率 > 80%

**阶段二：AI 兜底**
1. 对规则失败的片段，记录原始文本
2. 使用 few-shot prompt + JSON schema
3. 验证 AI 输出的正确性（与规则输出对比）

**阶段三：混合验证**
1. 对规则输出的中等置信度结果，用 AI 二次验证
2. 如果 AI 与规则一致，提升置信度
3. 如果不一致，标记为需要人工复核

### 4.3 AI 调用的成本控制

- **批量处理**：累积 10-50 个失败片段后批量调用
- **缓存机制**：相同文本片段不重复调用
- **降级策略**：AI 服务不可用时，降级为规则 + 失败归档
- **模型选择**：
  - 简单修复：使用 `gpt-4o-mini` 或 `claude-3-haiku`
  - 复杂语义：使用 `gpt-4o` 或 `claude-3.5-sonnet`

---

## 五、错误处理与可维护性设计

### 5.1 失败隔离机制

```python
class ProcessingResult:
    success: bool
    data: dict | None
    error: Exception | None
    stage: str  # "layout" | "rule" | "ai" | "validation"

def process_document(file_path):
    results = []
    for page in pages:
        try:
            blocks = extract_layout(page)  # 可能失败
            questions = parse_rules(blocks)  # 可能失败
            results.append(questions)
        except Exception as e:
            # 记录失败但继续处理下一页
            log_failure(page, stage="layout", error=e)
            continue
    return results
```

### 5.2 可追溯性设计

**每个试题对象包含**：
```python
{
    "question_id": "uuid",
    "source": {
        "file": "exam_2024.pdf",
        "file_hash": "sha256...",
        "page": 5,
        "bbox": [100, 200, 500, 400]
    },
    "processing_metadata": {
        "extracted_by": "rule_v1.2",  # 或 "ai_gpt4o"
        "confidence": 0.95,
        "timestamp": "2024-01-01T10:00:00Z",
        "processing_time_ms": 120
    }
}
```

### 5.3 人工复核接口

**失败记录格式**：
```json
{
  "failure_id": "uuid",
  "source_file": "exam.pdf",
  "page": 5,
  "bbox": [100, 200, 500, 400],
  "raw_text": "原始文本...",
  "failure_reason": "无法识别答案",
  "attempted_methods": ["rule_v1", "ai_gpt4o"],
  "review_url": "http://localhost:8000/review/uuid"
}
```

**复核工具功能**：
- 显示原文 PDF 截图（基于 bbox）
- 显示解析结果
- 允许人工修正并保存
- 修正结果用于规则改进

### 5.4 重新解析（Reprocess）

**场景**：
- 规则升级后，重新处理历史失败记录
- AI 模型升级后，重新处理低置信度记录

**实现**：
```python
def reprocess_failed(
    failure_ids: list[str],
    method: str = "rule_v2"  # 或 "ai_gpt4_turbo"
):
    for fid in failure_ids:
        record = load_failure(fid)
        result = process_with_method(record.raw_text, method)
        if result.success:
            save_question(result.data)
            mark_failure_resolved(fid)
```

---

## 六、后续接入真实 PDF 测试时的迭代策略

### 6.1 第一轮迭代：规则基线建立

**目标**：建立规则解析的基线能力

**步骤**：
1. 选择 3-5 份代表性 PDF（不同来源、排版）
2. 运行版面抽取层，人工查看 TextBlocks 是否完整
3. 设计初版规则（题号、选项、答案锚点）
4. 统计规则覆盖率、准确率
5. 修复明显 bug

**产出**：
- 规则配置文件 `rules_v1.yaml`
- 测试集标注数据（ground truth）
- 失败案例集 `failed_cases_v1.json`

---

### 6.2 第二轮迭代：规则优化 + AI 接入

**目标**：覆盖 80% 场景，引入 AI 处理边界情况

**步骤**：
1. 分析失败案例，提取高频失败模式
2. 针对性添加规则（如识别"正确答案："等变体）
3. 对规则无法处理的场景，设计 AI prompt
4. 验证 AI 输出的准确性（与人工标注对比）

**产出**：
- `rules_v2.yaml`
- AI prompt 模板 `prompts/question_repair.txt`
- AI 处理准确率报告

---

### 6.3 第三轮迭代：质量保障 + 批量测试

**目标**：验证系统稳定性，建立质量指标

**步骤**：
1. 批量处理 50-100 份 PDF
2. 统计关键指标：
   - 规则处理比例
   - AI 调用次数
   - 平均处理时间
   - 失败率
3. 建立质量检查规则（如答案与选项不匹配检测）
4. 实现去重与一致性校验

**产出**：
- 质量指标 dashboard
- 自动化测试套件
- 性能优化报告

---

### 6.4 第四轮迭代：扩展性验证

**目标**：验证系统对新场景的适应能力

**测试场景**：
- 多栏排版
- 跨页材料题
- 图片型 PDF（需 OCR）
- 包含公式的试题

**策略**：
- 不修改核心架构，通过扩展规则 / 增强 AI prompt 适配
- 记录无法处理的场景，作为未来优化方向

---

## 七、技术栈推荐（供参考）

| 层次 | 推荐技术 | 备选方案 |
|------|----------|----------|
| 编程语言 | Python 3.10+ | - |
| PDF 解析 | PyMuPDF, pdfplumber | pypdf |
| 规则引擎 | 正则表达式 + 状态机 | spaCy (NLP) |
| AI 调用 | OpenAI API / Anthropic API | 本地 LLM (Ollama) |
| 任务队列 | Celery + Redis | RQ |
| 数据库 | PostgreSQL | SQLite (开发) |
| 配置管理 | YAML + Pydantic | TOML |
| 日志 | structlog | loguru |
| 测试 | pytest | unittest |

---

## 八、项目启动建议

### 阶段 0：原型验证（1-2 天）
- 用 1 份 PDF 验证技术路线
- 确认版面抽取质量
- 验证规则匹配可行性

### 阶段 1：核心实现（1 周）
- 实现任务调度层
- 实现版面抽取层
- 实现规则解析层（初版）
- 实现 JSON 输出

### 阶段 2：AI 集成（3-5 天）
- 接入 AI API
- 设计 prompt
- 实现混合处理流程

### 阶段 3：质量保障（1 周）
- 实现规范化层
- 实现去重与校验
- 建立测试集

### 阶段 4：生产化（按需）
- 数据库集成
- API 服务封装
- 监控与告警

---

## 九、风险与应对

| 风险 | 影响 | 应对措施 |
|------|------|----------|
| PDF 版面复杂度高 | 规则失效 | 增强版面分析，引入 layout detection 模型 |
| AI 成本过高 | 预算超支 | 控制 AI 调用比例 < 20%，使用缓存 |
| 数据质量参差不齐 | 准确率低 | 建立质量分级机制，低质量数据标记为待复核 |
| 题型多样性 | 规则难以覆盖 | 采用题型分类器，针对不同题型用不同规则 |

---

## 总结

本设计方案的核心优势：

1. **规则优先，成本可控**：大部分场景用规则处理，AI 仅用于边界情况
2. **模块化设计，易于扩展**：每层职责清晰，可独立升级
3. **全流程可追溯**：保留 bbox、置信度、处理方法等元数据
4. **容错与自愈**：失败隔离、断点续跑、支持重新解析
5. **数据驱动迭代**：通过失败案例不断优化规则与 prompt

后续提供 PDF 文档后，可按照"第六章"的迭代策略逐步落地实现。
