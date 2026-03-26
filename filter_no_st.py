#!/usr/bin/env python3
"""过滤掉 ST 股票，生成新的股票列表"""

import csv
from pathlib import Path

ROOT = Path(__file__).parent
stocklist = ROOT / "pipeline" / "stocklist.csv"
output = ROOT / "pipeline" / "stocklist_no_st.csv"

count_total = 0
count_st = 0
count_kept = 0

with open(stocklist, 'r', encoding='utf-8') as f_in, \
     open(output, 'w', encoding='utf-8', newline='') as f_out:
    
    reader = csv.DictReader(f_in)
    fieldnames = reader.fieldnames
    writer = csv.DictWriter(f_out, fieldnames=fieldnames)
    writer.writeheader()
    
    for row in reader:
        count_total += 1
        name = row.get('name', '')
        
        # 排除名称中包含 *ST 或 ST 的股票
        if '*ST' in name or 'ST' in name:
            count_st += 1
            continue
        
        writer.writerow(row)
        count_kept += 1

print(f"总计：{count_total} 支股票")
print(f"排除 ST: {count_st} 支")
print(f"保留：{count_kept} 支")
print(f"输出文件：{output}")
