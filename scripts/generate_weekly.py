#!/usr/bin/env python3
"""扬州英语考题周报 - 每周自动生成脚本"""

import json, random, re, os
from datetime import datetime, timedelta

REPO_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BANK_FILE = os.path.join(REPO_DIR, "questions_bank.json")
USED_FILE = os.path.join(REPO_DIR, "used_questions.json")
INDEX_FILE = os.path.join(REPO_DIR, "index.html")

def load_bank():
    with open(BANK_FILE, "r", encoding="utf-8") as f:
        return json.load(f)

def load_used():
    if os.path.exists(USED_FILE):
        with open(USED_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    return []

def save_used(ids):
    with open(USED_FILE, "w", encoding="utf-8") as f:
        json.dump(ids, f, ensure_ascii=False)

# 题库里「答案与解析互相矛盾」的题：不改 questions_bank.json，只在选题目时跳过。
# 例：题干 "They use ________ to take photos" 应填宾格 them(B)，题库标 C their，
#     解析却写「修饰名词 smart phones 需用形容词性物主代词」——与题干不符。
EXCLUDED = {
    ("2026", "— Why do people take so many smart phones when travelling?"),
}

def is_excluded(q):
    for year, head in EXCLUDED:
        if str(q.get("year")) == year and str(q.get("question", "")).strip().startswith(head):
            return True
    return False


def has_complete_options(q):
    """单项选择的选项是否四项齐全；选项被截断且无法从解析还原的题目不选入周报"""
    if q.get("type") != "单项选择":
        return True
    opts = parse_options(render_options(q))
    return len(opts) == 4 and all(len(t) >= 2 for _, t in opts)

def has_answer(q):
    """题库中有少量题缺答案，渲染出来是空白答案卡，不选入周报"""
    return bool(str(q.get("answer", "")).strip()) or bool(str(q.get("explanation", "")).strip())

def pick_questions(bank, used_ids):
    """按题型选，每题尽量分布在不同年份"""
    used_set = set(used_ids)
    available = [i for i in range(len(bank)) if i not in used_set and has_answer(bank[i]) and not is_excluded(bank[i])]
    
    # 按题型选
    picks = {"单项选择": 5, "词汇运用": 5, "句子翻译": 5, "书面表达": 1}
    selected_indices = []
    
    for qtype, count in picks.items():
        # 收集该题型各年份的可用题目
        by_year = {}
        years = ["2022","2023","2024","2025","2026"]
        for i in available:
            q = bank[i]
            if q["type"] == qtype and q["year"] in years:
                by_year.setdefault(q["year"], []).append(i)
        
        # 优先选选项齐全的题目（题库里选项被截断又无法还原的不进周报）
        # 该年若没有齐全的题，直接清空，避免主循环从残缺题里挑
        if qtype == "单项选择":
            for yr in list(by_year):
                by_year[yr] = [i for i in by_year[yr] if has_complete_options(bank[i])]
        
        # 尽量每年选至少一题，不够的从随机年份补
        chosen = []
        for yr in years:
            if yr in by_year and by_year[yr]:
                idx = random.choice(by_year[yr])
                chosen.append(idx)
                by_year[yr].remove(idx)
                if len(chosen) >= count:
                    break
        
        # 不够就从剩余里随机补（包括重用已选题）
        if len(chosen) < count:
            # 先尝试未用过的（单选题必须选项齐全，避免 D 项被截断成单个字母的题漏进周报）
            remaining = []
            for yr in years:
                remaining.extend([i for i in by_year.get(yr, []) if has_complete_options(bank[i])])
            if len(remaining) >= count - len(chosen):
                chosen.extend(random.sample(remaining, count - len(chosen)))
            else:
                # 不够 —— 从全部题目中补（包括已用的）
                chosen_from_remaining = len(remaining)
                if remaining:
                    chosen.extend(remaining)
                still_need = count - len(chosen)
                if still_need > 0:
                    all_type = [i for i in range(len(bank)) if bank[i]["type"] == qtype and i not in chosen and has_complete_options(bank[i]) and has_answer(bank[i]) and not is_excluded(bank[i])]
                    if all_type:
                        chosen.extend(random.sample(all_type, min(still_need, len(all_type))))
        
        selected_indices.extend(chosen)
    
    return [bank[i] for i in selected_indices], selected_indices

def clean_text(s):
    """清理文本中的多余空白和换行"""
    # 题库里 2024 单选第 75 题题干被拆成「—T\n\nhey have…」，空白行把一个单词切成两半。
    # 仅修复「边界 + 单个大写字母 + 空行 + 小写词」这种确证的断裂，正常段落分隔不受影响。
    s = re.sub(r"(^|[\s—–\-'\"(])[ \t]*([A-Z])[ \t]*\n[ \t]*\n[ \t]*([a-z]{2,})", r"\1\2\3", s)
    s = re.sub(r'\n+', ' ', s)
    s = re.sub(r'\s{2,}', ' ', s)
    return s.strip()

LEAK_MARKER = re.compile(r'[一二三四五六七八九十]+、\s*(?:阅读表达|阅读短文|阅读理解|完形填空|词汇运用|句子翻译|单项选择|书面表达)')

def sanitize_explanation(s):
    """题库有 3 道词汇运用题的解析尾部粘进了下个大题的阅读短文（最长 2000 字），
    渲染时从下个「五、阅读表达」这类大题标题处截断。只改渲染层，不动题库。"""
    m = LEAK_MARKER.search(s)
    if m:
        s = s[:m.start()]
    return s.strip()

def parse_options(o):
    """把 'A. xx  B. yy  C. zz  D. ww' 拆成 [('A','xx'),('B','yy'),...]"""
    return [(l, t.strip()) for l, t in re.findall(r'([A-D])\.\s*(.*?)(?=\s*[A-D]\.|$)', o)]

LATIN_RUN = r"([A-Za-z][A-Za-z\-\'\u2019,;\./]*(?:\s+[A-Za-z][A-Za-z\-\'\u2019,;\./]*)*)"

def recover_last_option(q, opts):
    """题库 options 里 D 项被截断成单个字母时，用解析中按序出现的四个选项英文原词还原。
    只有结构上可确证才返回，否则返回 None —— 绝不猜测。"""
    last_t = opts[-1][1]
    exp = re.sub(r'\s+', ' ', q.get("explanation", ""))
    abc = [t for _, t in opts[:3]]
    if any((not t) or re.search(r'[\u4e00-\u9fff]', t) for t in abc):
        return None
    cur = 0
    for t in abc:
        p = exp.find(t, cur)
        if p < 0:
            return None
        cur = p + len(t)
    m = re.search(LATIN_RUN + r"\s*(?=[\u4e00-\u9fff。，；：“”（）()])", exp[cur:cur + 100])
    if not m:
        return None
    cand = m.group(1).strip()
    if not (2 <= len(cand) <= 30) or cand[0].lower() != last_t.lower():
        return None
    return cand

def render_options(q):
    """统一选项分隔空格；D 项被截断且能从解析确证时补全。解析不动题库文件。"""
    o = q.get("options", "")
    opts = parse_options(o)
    lossless = (len(opts) == 4 and
                re.sub(r'\s', '', o) == re.sub(r'\s', '', "".join(l + "." + t for l, t in opts)))
    if not lossless:
        return o
    if len(opts[-1][1]) <= 1:
        fixed = recover_last_option(q, opts)
        if fixed:
            opts[-1] = (opts[-1][0], fixed)
    return "  ".join(f"{l}. {t}" for l, t in opts)

def generate_card(q, idx):
    """生成题目卡片 HTML"""
    qtype = q["type"]
    year = q["year"]
    source = q.get("source", f"{year}年扬州中考真题")
    question = clean_text(q["question"])
    answer = clean_text(q.get("answer", ""))
    explanation = sanitize_explanation(clean_text(q.get("explanation", "")))
    
    if qtype == "单项选择":
        options = render_options(q)
        q_body = f'<div class="card-header"><span class="q-number">Q{idx}</span><span class="q-text">{question}</span></div>'
        q_body += f'<div style="font-size:15px;color:var(--text-muted);margin:8px 0 0 36px;line-height:2.2;">{options}</div>'
    else:
        q_body = f'<div class="card-header"><span class="q-number">Q{idx}</span><span class="q-text">{question}</span></div>'
    
    meta = f'<div class="card-meta"><span class="meta-tag">{year}年</span><span class="meta-tag type-tag">{qtype}</span><span class="meta-tag source">来源：{source}</span></div>'
    hint = '<div class="expand-hint">💡 点击查看答案与解析</div>'
    
    answer_label = "✅ 答案" if qtype != "书面表达" else "✅ 参考范文"
    answer_section = f'<div class="answer-section"><div class="answer-box"><div class="answer-label">{answer_label}</div><div class="answer-content">{answer}</div></div>'
    exp_section = f'<div class="explanation-box"><div class="explanation-label">📖 解析</div><div class="explanation-content">{explanation}</div></div></div>'
    
    return f'<div class="question-card" data-type="{qtype}" data-year="{year}">{q_body}{meta}{hint}{answer_section}{exp_section}</div>'

def generate_week_section(questions, week_num):
    """生成一周的 HTML"""
    # 分组
    groups = {"单项选择": [], "词汇运用": [], "句子翻译": [], "书面表达": []}
    for q in questions:
        groups[q["type"]].append(q)
    
    now = datetime.now()
    week_start = now - timedelta(days=now.weekday())
    week_end = week_start + timedelta(days=6)
    date_range = f"{week_start.strftime('%Y.%m.%d')} - {week_end.strftime('%Y.%m.%d')}"
    
    html = f'  <div class="week-section" data-week="week-{week_num}">\n'
    html += '    <div class="week-header">\n'
    html += '      <span class="week-dot"></span>\n'
    html += f'      <h2>第{week_num}周考题精选</h2>\n'
    html += f'      <span class="week-badge">{date_range}</span>\n'
    html += '    </div>\n'
    html += f'    <div class="grade-section" data-grade="grade9">\n'
    html += f'      <div class="grade-label g9">📕 扬州中考英语真题 · 第{week_num}期</div>\n'
    
    type_labels = {
        "单项选择": "单项选择（5题）· 2022-2026随机选题",
        "词汇运用": "词汇运用（5题）· 2022-2026随机选题",
        "句子翻译": "句子翻译（5题）· 2022-2026随机选题",
        "书面表达": "书面表达（1题）· 2022-2026随机选题",
    }
    
    q_idx = 0
    for qtype in ["单项选择", "词汇运用", "句子翻译", "书面表达"]:
        items = groups.get(qtype, [])
        if not items:
            continue
        html += f'      <div class="type-group" data-type="{qtype}">\n'
        html += f'        <div class="type-label">{type_labels[qtype]}</div>\n'
        html += '        <div class="questions-grid">\n'
        for q in items:
            q_idx += 1
            html += f'          {generate_card(q, q_idx)}\n'
        html += '        </div>\n'
        html += '      </div>\n'
    
    html += '    </div>\n'
    html += '  </div>\n'
    
    return html

def update_index_html(week_html, week_num):
    """更新 index.html"""
    with open(INDEX_FILE, "r", encoding="utf-8") as f:
        content = f.read()
    
    # 插入新周报内容（在 WEEKLY_CONTENT_END 之前）
    marker = "<!-- WEEKLY_CONTENT_END -->"
    insert_pos = content.find(marker)
    if insert_pos < 0:
        print("ERROR: Cannot find WEEKLY_CONTENT_END marker")
        return False
    
    new_content = content[:insert_pos] + week_html + content[insert_pos:]
    
    # 更新周次筛选器 - 添加新周的 chip
    new_content = re.sub(
        r'(<span class="filter-chip active" data-filter="week" data-value="all">全部</span>)',
        r'\1\n    <span class="filter-chip" data-filter="week" data-value="week-' + str(week_num) + r'">第' + str(week_num) + r'周</span>',
        new_content
    )
    
    with open(INDEX_FILE, "w", encoding="utf-8") as f:
        f.write(new_content)
    
    return True

def main():
    print("=== 扬州英语考题周报生成器 ===")
    
    # 加载题库
    bank = load_bank()
    print(f"题库: {len(bank)} 题")
    
    # 加载已用题目
    used_ids = load_used()
    
    # 确定周次
    week_num = len(used_ids) // 16 + 1 if used_ids else 1
    # 从 index.html 中读取当前最大周次
    with open(INDEX_FILE, "r", encoding="utf-8") as f:
        html = f.read()
    existing_weeks = re.findall(r'week-(\d+)', html)
    if existing_weeks:
        max_week = max(int(w) for w in existing_weeks)
        week_num = max_week + 1
    
    print(f"生成第 {week_num} 周")
    
    # 随机选题
    questions, selected_indices = pick_questions(bank, used_ids)
    
    # 更新已用列表
    new_used = used_ids + selected_indices
    if len(new_used) > len(bank) * 0.9:
        print("题库快用完了，重置已用列表")
        save_used(selected_indices)  # 只保留本周的
    else:
        save_used(new_used)
    
    # 生成 HTML
    week_html = generate_week_section(questions, week_num)
    
    # 更新 index.html
    if update_index_html(week_html, week_num):
        print(f"✅ index.html 已更新")
    else:
        print("❌ 更新失败")
        return 1
    
    # 统计
    types = {}
    for q in questions:
        types[q["type"]] = types.get(q["type"], 0) + 1
    print(f"选题: {types}")
    
    return 0

if __name__ == "__main__":
    exit(main())