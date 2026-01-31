# Paper2Json 工作流程

## 三步提取策略

### 步骤1: 提取题目
```bash
python3 extract_questions_only.py > questions_extraction.log 2>&1 &
```

**功能**：
- 逐页识别题目
- 自动跳过目录/封面
- 自动拼接跨页题目
- 断点续传

**输出**：
- `output/01 常识（题本）_questions_streaming.json` - 题目列表
- `output/01 常识（题本）_questions_streaming_state.json` - 进度状态

**查看进度**：
```bash
tail -f questions_extraction.log
```

---

### 步骤2: 提取答案
```bash
python3 extract_answers_only.py > answers_extraction.log 2>&1 &
```

**功能**：
- 逐页识别答案和解析
- 自动跳过目录/封面
- 断点续传

**输出**：
- `output/01 常识（答案）_answers_extracted.json` - 答案列表
- `output/01 常识（答案）_extract_state.json` - 进度状态

**查看进度**：
```bash
tail -f answers_extraction.log
```

---

### 步骤3: 匹配答案到题目
```bash
python3 match_all.py
```

**功能**：
- 读取所有题目和答案
- 使用AI智能匹配（每个答案对10个候选题目）
- 失败的重试（窗口扩大到20）
- 每10条保存一次进度

**匹配策略**：
1. 遍历每条答案
2. 从未匹配的题目中取10个
3. AI判断答案属于哪道题
4. 匹配成功后更新题目JSON
5. 第一轮失败的，第二轮用20个窗口重试

**输出**：
- 更新 `01 常识（题本）_questions_streaming.json`（添加答案和解析）

---

## 监控工具

### 查看提取进度
```bash
python3 monitor_extraction.py
```

实时显示：
- 已提取题目数量
- 已提取答案数量
- 当前处理页码

### 手动检查
```bash
# 查看题目数量
python3 -c "import json; print(len(json.load(open('output/01 常识（题本）_questions_streaming.json'))))"

# 查看答案数量
python3 -c "import json; print(len(json.load(open('output/01 常识（答案）_answers_extracted.json'))))"

# 查看匹配率
python3 -c "import json; qs=json.load(open('output/01 常识（题本）_questions_streaming.json')); ans=sum(1 for q in qs if q.get('answer')); print(f'{ans}/{len(qs)} = {ans/len(qs)*100:.1f}%')"
```

---

## 断点续传

所有脚本都支持断点续传，意外中断后直接重新运行即可：

```bash
# 继续提取题目
python3 extract_questions_only.py > questions_extraction.log 2>&1 &

# 继续提取答案
python3 extract_answers_only.py > answers_extraction.log 2>&1 &

# 继续匹配（会跳过已匹配的）
python3 match_all.py
```

---

## 常见问题

**Q: 如何清除进度重新开始？**
```bash
rm output/*.json
```

**Q: 如何只重新匹配？**
```bash
# 清除所有答案
python3 -c "import json; qs=json.load(open('output/01 常识（题本）_questions_streaming.json')); [q.update({'answer': None, 'analysis': None, 'accuracy_rate': None}) for q in qs]; json.dump(qs, open('output/01 常识（题本）_questions_streaming.json', 'w'), ensure_ascii=False, indent=2)"

# 重新匹配
python3 match_all.py
```

**Q: 匹配准确率低怎么办？**
- 等待题目和答案都提取完成
- 题目越多，匹配窗口越准确
- 可以手动增加match_all.py中的window_size

---

## 完整流程示例

```bash
# 1. 启动两个提取进程（并行）
python3 extract_questions_only.py > questions_extraction.log 2>&1 &
python3 extract_answers_only.py > answers_extraction.log 2>&1 &

# 2. 监控进度
python3 monitor_extraction.py

# 3. 等待提取完成后，运行匹配
python3 match_all.py

# 4. 查看最终结果
python3 -c "import json; qs=json.load(open('output/01 常识（题本）_questions_streaming.json')); ans=sum(1 for q in qs if q.get('answer')); print(f'完成率: {ans}/{len(qs)} = {ans/len(qs)*100:.1f}%')"
```

---

🎯 **推荐流程**：先让两个提取进程运行完，再一次性运行匹配，这样准确率最高！
