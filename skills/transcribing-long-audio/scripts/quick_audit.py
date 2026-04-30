"""快速审计转录结果"""
import json, sys
from pathlib import Path
from collections import Counter

def fmt(s):
    h = int(s // 3600)
    m = int((s % 3600) // 60)
    sec = int(s % 60)
    return f"{h}:{m:02d}:{sec:02d}"

data = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
utts = data.get("utterances", [])
meta = data.get("provider_meta", {})

print("=" * 60)
print(f"转录审计: {Path(sys.argv[1]).name}")
print("=" * 60)

# 基本统计
print(f"\nUtterances: {len(utts)}")
print(f"文本量: {sum(len(u.get('text','')) for u in utts)} 字符")
print(f"模式: {meta.get('mode')}, Chunks: {meta.get('chunk_count')}, Jobs: {meta.get('chunk_jobs')}")
if utts:
    print(f"时间范围: {fmt(utts[0]['start'])} -> {fmt(utts[-1]['end'])}")

# 说话人
speakers = Counter(u.get("speaker", "?") for u in utts)
print(f"\n说话人数: {len(speakers)}")
for s, c in speakers.most_common():
    print(f"  {s}: {c} 条")

# 说话人编号连续性
all_s = sorted(set(u["speaker"] for u in utts))
nums = []
for s in all_s:
    parts = s.split()
    if len(parts) == 2 and parts[1].isdigit():
        nums.append(int(parts[1]))
if nums:
    missing = [n for n in range(1, max(nums)+1) if n not in nums]
    if missing:
        print(f"  编号不连续! 缺失: {['Speaker '+str(n) for n in missing]}")
    else:
        print(f"  编号连续: 1-{max(nums)} ✅")

# 时间戳偏移
actual = data.get("duration_seconds")
if actual and utts:
    drift = utts[-1]["end"] - actual
    print(f"\n时间戳偏移: {drift:+.1f}s (录音时长 {fmt(actual)}, 最终标记 {fmt(utts[-1]['end'])})")
    if abs(drift) <= 10:
        print(f"  偏移 <10s ✅")
    else:
        print(f"  偏移 >10s ⚠️")

# 跳过的 chunks
chunks_meta = meta.get("chunks", [])
skipped = [c for c in chunks_meta if c.get("provider_meta", {}).get("skipped")]
print(f"\n跳过chunks: {len(skipped)}")

# 重复检测
dup = 0
for i in range(1, len(utts)):
    if utts[i]["text"] == utts[i-1]["text"] and abs(utts[i]["start"] - utts[i-1]["start"]) < 2:
        dup += 1
        if dup <= 3:
            print(f"  DUP: [{fmt(utts[i]['start'])}] {utts[i]['text'][:40]}")
print(f"逐字重复: {dup}")

# 30s+ 间隙
gaps = 0
for i in range(1, len(utts)):
    gap = utts[i]["start"] - utts[i-1]["end"]
    if gap > 30:
        gaps += 1
print(f"30s+间隙: {gaps}")

print("=" * 60)
