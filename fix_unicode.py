"""Fix all problematic Unicode characters in app.py"""

filepath = r'c:\Users\admin\Desktop\HRMSfinal 2\HRMSFinal\app.py'

with open(filepath, 'r', encoding='utf-8') as f:
    content = f.read()

# Map of problematic Unicode -> safe ASCII replacements
replacements = {
    '\u2019': "'",   # RIGHT SINGLE QUOTATION MARK -> apostrophe
    '\u2018': "'",   # LEFT SINGLE QUOTATION MARK -> apostrophe
    '\u201c': '"',   # LEFT DOUBLE QUOTATION MARK
    '\u201d': '"',   # RIGHT DOUBLE QUOTATION MARK
    '\u2014': '--',  # EM DASH
    '\u2013': '-',   # EN DASH
    '\u2026': '...', # HORIZONTAL ELLIPSIS
}

total = 0
for old, new in replacements.items():
    count = content.count(old)
    if count > 0:
        print(f"  Replacing U+{ord(old):04X} ({repr(old)}) x{count} -> {repr(new)}")
        content = content.replace(old, new)
        total += count

with open(filepath, 'w', encoding='utf-8') as f:
    f.write(content)

print(f"\nDone! Fixed {total} problematic characters.")
