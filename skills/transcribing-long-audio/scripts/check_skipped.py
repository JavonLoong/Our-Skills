"""检查 skipped chunks 的详情"""
import json, sys
from pathlib import Path

def fmt(s):
    h = int(s // 3600)
    m = int((s % 3600) // 60)
    sec = int(s % 60)
    return f"{h}:{m:02d}:{sec:02d}"

data = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
chunks = data.get("provider_meta", {}).get("chunks", [])

print("=" * 60)
print("Chunk 详情")
print("=" * 60)

for c in chunks:
    pm = c.get("provider_meta", {})
    skipped = pm.get("skipped", False)
    idx = c["index"]
    start = c["start"]
    end = c["end"]
    utt_count = c.get("utterance_count", 0)

    if skipped:
        reason = pm.get("reason", "unknown")
        print(f"\n{'!'*60}")
        print(f"SKIPPED Chunk {idx}: {fmt(start)} -> {fmt(end)}")
        print(f"  Reason: {reason}")
        print(f"  Duration: {end - start:.0f}s")
        print(f"  This means ~{(end-start)/60:.0f} minutes of content is MISSING")
        print(f"{'!'*60}")
    else:
        print(f"  OK Chunk {idx}: {fmt(start)} -> {fmt(end)} | {utt_count} utts")

print()
skipped_list = [c for c in chunks if c.get("provider_meta", {}).get("skipped")]
print(f"Total: {len(chunks)} chunks, {len(skipped_list)} skipped")
