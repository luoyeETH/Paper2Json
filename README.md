# Paper2Json - 试题提取系统

智能提取PDF试卷题目和答案的系统，使用AI多模态识别和语义匹配。

## 📁 文件说明

### 核心程序
- **`streaming_processor.py`** - 主程序（推荐）
  - 流式处理架构
  - 渐进式AI匹配（1→5→20题窗口）
  - 断点续传（题目、答案、匹配状态全部持久化）
  - 自动跨页拼接
  - 自动跳过目录/封面

- **`run_final_extraction.py`** - 旧版批次处理（备用）
  - 批次处理模式
  - 基础AI匹配

### 辅助工具
- **`monitor_streaming.py`** - 进度监控脚本
- **`requirements.txt`** - Python依赖

### 数据目录
- **`src/`** - 源代码模块
  - `ai/` - AI处理模块（多模态识别、匹配器）
  - `document/` - PDF处理
  - `models.py` - 数据模型
  - `config.py` - 配置管理

- **`output/`** - 输出目录
  - `*_questions_streaming.json` - 提取的题目
  - `*_state.json` - 处理状态（断点续传）
  - `*_answers_cache.json` - 答案缓存

## 🚀 快速开始

### 1. 安装依赖
```bash
pip install -r requirements.txt
```

### 2. 配置环境变量
创建 `.env` 文件：
```
AI_API_KEY=your_api_key
AI_BASE_URL=https://api.openai.com/v1
AI_MODEL=gpt-4o
OUTPUT_DIR=output
```

### 3. 运行提取
```bash
# 启动流式处理（推荐）
python3 -u streaming_processor.py > streaming.log 2>&1 &

# 查看实时进度
tail -f streaming.log

# 或使用监控脚本
python3 monitor_streaming.py
```

### 4. 断点续传
程序意外中断？直接重新启动即可：
```bash
python3 streaming_processor.py
```
会自动从上次位置继续处理。

## ✨ 核心特性

### 渐进式匹配
- **1题窗口**：快速匹配（正常情况）
- **5题窗口**：小范围搜索（首次失败）
- **20题窗口**：大范围搜索（二次失败）
- **自动纠偏**：偏移+1继续尝试（三次失败）

### 智能处理
- **页面类型识别**：自动跳过目录、封面、空白页
- **跨页拼接**：AI判断内容完整性，自动拼接
- **语义匹配**：不依赖题号，基于解析内容匹配

### 断点续传
- 题目提取进度
- 答案提取进度
- 匹配位置和偏移量
- 未匹配答案缓存

## 📊 输出格式

提取的题目保存为JSON格式，每道题包含：
- question_id: 题号
- stem: 题干内容
- question_type: 题型（单选/多选/判断等）
- options: 选项列表
- answer: 答案
- analysis: 解析
- accuracy_rate: 正确率
- source_file: 来源文件
- source_page: 来源页码

## 🛠️ 常见问题

**Q: 匹配准确率低怎么办？**
A: 渐进式匹配会自动扩大窗口，偏移量会自动调整。

**Q: 如何清除进度重新开始？**
```bash
rm output/*.json
python3 streaming_processor.py
```

**Q: 如何只清除答案缓存？**
```bash
rm output/*_answers_cache.json
```

---

🤖 Powered by AI Multimodal Recognition
