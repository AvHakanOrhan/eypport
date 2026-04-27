"""Fix Turkish uppercase in get_dava_bilgileri_html by removing CSS text-transform and using pre-uppercased strings."""

OLD = (
    "            css = (\n"
    '                "body{margin:0;padding:24px;background:#F1F5F9;"\n'
    '                "font-family:\'Segoe UI\',Inter,sans-serif;color:#1E293B;font-size:13px}"\n'
    '                ".card{background:#fff;border:1px solid #E2E8F0;border-radius:12px;"\n'
    '                "padding:20px 24px;margin-bottom:16px;box-shadow:0 2px 8px rgba(15,23,42,.06)}"\n'
    '                ".card-title{font-size:10px;font-weight:800;letter-spacing:1px;color:#94A3B8;"\n'
    '                "text-transform:uppercase;margin-bottom:14px}"\n'
    '                ".row{display:flex;align-items:flex-start;margin-bottom:10px;gap:12px}"\n'
    '                ".lbl{min-width:110px;font-size:11px;font-weight:700;color:#64748B;"\n'
    '                "text-transform:uppercase;letter-spacing:.4px;padding-top:4px}"\n'
    '                ".val{flex:1;background:#F8FAFC;border:1px solid #E2E8F0;border-radius:6px;"\n'
    '                "padding:6px 12px;font-size:12px;color:#0F172A}"\n'
    '                "table{width:100%;border-collapse:collapse}"\n'
    '                "th{text-align:left;font-size:10px;font-weight:700;color:#94A3B8;"\n'
    '                "text-transform:uppercase;letter-spacing:.5px;padding:0 14px 8px;"\n'
    '                "border-bottom:2px solid #E2E8F0}"\n'
    "            )\n"
    "            return (\n"
    '                f\'<!DOCTYPE html><html><head><meta charset="utf-8">\'\n'
    "                f\"<style>{css}</style></head><body>\"\n"
    '                f\'<div class="card">\'\n'
    '                f\'<div class="card-title">Dosya Bilgileri</div>\'\n'
    '                f\'<div class="row"><span class="lbl">Mahkeme</span><span class="val">{mahkeme}</span></div>\'\n'
    '                f\'<div class="row"><span class="lbl">Dosya No</span><span class="val">{dosya_no}</span></div>\'\n'
    '                f\'<div class="row"><span class="lbl">Tur</span><span class="val">{dosya_tur}</span></div>\'\n'
    '                f\'<div class="row"><span class="lbl">Barkod</span><span class="val">{barkod}</span></div>\'\n'
    "                f\"</div>\"\n"
    '                f\'<div class="card">\'\n'
    '                f\'<div class="card-title">Taraflar</div>\'\n'
    "                f\"<table><tr><th>Ad Soyad / Unvan</th><th>Rolu</th></tr>\"\n"
    "                f\"{taraf_rows}\"\n"
    "                f\"</table></div>\"\n"
    "                f\"</body></html>\"\n"
    "            )\n"
)

NEW = (
    "            css = (\n"
    '                "body{margin:0;padding:24px;background:#F1F5F9;"\n'
    '                "font-family:\'Segoe UI\',Inter,sans-serif;color:#1E293B;font-size:13px}"\n'
    '                ".card{background:#fff;border:1px solid #E2E8F0;border-radius:12px;"\n'
    '                "padding:20px 24px;margin-bottom:16px;box-shadow:0 2px 8px rgba(15,23,42,.06)}"\n'
    '                ".card-title{font-size:10px;font-weight:800;letter-spacing:1px;color:#94A3B8;"\n'
    '                "margin-bottom:14px}"\n'
    '                ".row{display:flex;align-items:flex-start;margin-bottom:10px;gap:12px}"\n'
    '                ".lbl{min-width:110px;font-size:11px;font-weight:700;color:#64748B;"\n'
    '                "letter-spacing:.4px;padding-top:4px}"\n'
    '                ".val{flex:1;background:#F8FAFC;border:1px solid #E2E8F0;border-radius:6px;"\n'
    '                "padding:6px 12px;font-size:12px;color:#0F172A}"\n'
    '                "table{width:100%;border-collapse:collapse}"\n'
    '                "th{text-align:left;font-size:10px;font-weight:700;color:#94A3B8;"\n'
    '                "letter-spacing:.5px;padding:0 14px 8px;"\n'
    '                "border-bottom:2px solid #E2E8F0}"\n'
    "            )\n"
    "            return (\n"
    '                f\'<!DOCTYPE html><html><head><meta charset="utf-8">\'\n'
    "                f\"<style>{css}</style></head><body>\"\n"
    '                f\'<div class="card">\'\n'
    '                f\'<div class="card-title">DOSYA B\u0130LG\u0130LER\u0130</div>\'\n'
    '                f\'<div class="row"><span class="lbl">MAHKEME</span><span class="val">{mahkeme}</span></div>\'\n'
    '                f\'<div class="row"><span class="lbl">DOSYA NO</span><span class="val">{dosya_no}</span></div>\'\n'
    '                f\'<div class="row"><span class="lbl">T\u00dcR\u00dc</span><span class="val">{dosya_tur}</span></div>\'\n'
    '                f\'<div class="row"><span class="lbl">BARKOD</span><span class="val">{barkod}</span></div>\'\n'
    "                f\"</div>\"\n"
    '                f\'<div class="card">\'\n'
    '                f\'<div class="card-title">TARAFLAR</div>\'\n'
    '                f"<table><tr><th>AD SOYAD / UNVAN</th><th>ROL\u00dc</th></tr>"\n'
    "                f\"{taraf_rows}\"\n"
    "                f\"</table></div>\"\n"
    "                f\"</body></html>\"\n"
    "            )\n"
)

path = "src/core/document_session.py"
content = open(path, "r", encoding="utf-8", errors="replace").read()

if OLD in content:
    content = content.replace(OLD, NEW, 1)
    open(path, "w", encoding="utf-8").write(content)
    print("SUCCESS: Turkish uppercase fixed.")
else:
    print("ERROR: Target string not found. Lengths:", len(OLD))
    # Debug: show what's around line 310
    lines = content.splitlines()
    for i, line in enumerate(lines[309:330], start=310):
        print(f"{i}: {repr(line)}")
