"""Helper: insert is_dava_xml + get_dava_bilgileri_html into document_session.py"""

NEW_METHODS = r'''
    @property
    def is_dava_xml(self) -> bool:
        """Dosya bilgileri XML'i <dava> koklu UYAP formatinda mi?"""
        if not self.is_xml:
            return False
        try:
            with open(self.file_path, "rb") as f:
                first_bytes = f.read(512).decode("utf-8", errors="replace")
            return "<dava>" in first_bytes.lower()
        except Exception:
            return False

    def get_dava_bilgileri_html(self) -> str:
        """<dava> koklu dosya bilgileri XML'ini HTML kart gorunumune cevirir."""
        import xml.etree.ElementTree as _ET
        from html import escape as _esc
        try:
            tree = _ET.parse(self.file_path)
            root = tree.getroot()

            def txt(path):
                e = root.find(path)
                return _esc(e.text.strip()) if e is not None and e.text else "\u2014"

            mahkeme   = txt("birim/adi")
            dosya_no  = txt("dosyabilgileri/dosyano")
            dosya_tur = txt("dosyabilgileri/dosyatur")
            barkod    = txt("barkodNo")

            rol_renk = {
                "davaci":   ("#1D4ED8", "#EFF6FF"),
                "davali":   ("#B45309", "#FFFBEB"),
                "alacakli": ("#1D4ED8", "#EFF6FF"),
                "borclu":   ("#B45309", "#FFFBEB"),
                "vekil":    ("#059669", "#ECFDF5"),
                "mudahil":  ("#7C3AED", "#F5F3FF"),
            }

            def rol_stil(rol_raw):
                key = rol_raw.lower()
                for fr, to in [("\u0131","i"),("\u00fc","u"),("\u00f6","o"),("\u015f","s"),("\u011f","g"),("\u00e7","c")]:
                    key = key.replace(fr, to)
                key = key.replace(" ", "")
                for k, (fg, bg) in rol_renk.items():
                    if k in key:
                        return fg, bg
                return "#475569", "#F1F5F9"

            taraf_rows = ""
            for taraf in root.findall(".//taraf"):
                ad_e  = taraf.find("tarafadi")
                rol_e = taraf.find("tarafrolu")
                ad  = _esc(ad_e.text.strip())  if ad_e  is not None and ad_e.text  else "\u2014"
                rol = _esc(rol_e.text.strip()) if rol_e is not None and rol_e.text else "\u2014"
                fg, bg = rol_stil(rol)
                taraf_rows += (
                    f"<tr>"
                    f'<td style="padding:9px 14px;border-bottom:1px solid #F1F5F9;font-weight:600;color:#0F172A">{ad}</td>'
                    f'<td style="padding:9px 14px;border-bottom:1px solid #F1F5F9;">'
                    f'<span style="background:{bg};color:{fg};padding:2px 10px;border-radius:12px;font-size:11px;font-weight:700">{rol}</span>'
                    f"</td></tr>"
                )

            css = (
                "body{margin:0;padding:24px;background:#F1F5F9;"
                "font-family:'Segoe UI',Inter,sans-serif;color:#1E293B;font-size:13px}"
                ".card{background:#fff;border:1px solid #E2E8F0;border-radius:12px;"
                "padding:20px 24px;margin-bottom:16px;box-shadow:0 2px 8px rgba(15,23,42,.06)}"
                ".card-title{font-size:10px;font-weight:800;letter-spacing:1px;color:#94A3B8;"
                "text-transform:uppercase;margin-bottom:14px}"
                ".row{display:flex;align-items:flex-start;margin-bottom:10px;gap:12px}"
                ".lbl{min-width:110px;font-size:11px;font-weight:700;color:#64748B;"
                "text-transform:uppercase;letter-spacing:.4px;padding-top:4px}"
                ".val{flex:1;background:#F8FAFC;border:1px solid #E2E8F0;border-radius:6px;"
                "padding:6px 12px;font-size:12px;color:#0F172A}"
                "table{width:100%;border-collapse:collapse}"
                "th{text-align:left;font-size:10px;font-weight:700;color:#94A3B8;"
                "text-transform:uppercase;letter-spacing:.5px;padding:0 14px 8px;"
                "border-bottom:2px solid #E2E8F0}"
            )
            return (
                f'<!DOCTYPE html><html><head><meta charset="utf-8">'
                f"<style>{css}</style></head><body>"
                f'<div class="card">'
                f'<div class="card-title">Dosya Bilgileri</div>'
                f'<div class="row"><span class="lbl">Mahkeme</span><span class="val">{mahkeme}</span></div>'
                f'<div class="row"><span class="lbl">Dosya No</span><span class="val">{dosya_no}</span></div>'
                f'<div class="row"><span class="lbl">Tur</span><span class="val">{dosya_tur}</span></div>'
                f'<div class="row"><span class="lbl">Barkod</span><span class="val">{barkod}</span></div>'
                f"</div>"
                f'<div class="card">'
                f'<div class="card-title">Taraflar</div>'
                f"<table><tr><th>Ad Soyad / Unvan</th><th>Rolu</th></tr>"
                f"{taraf_rows}"
                f"</table></div>"
                f"</body></html>"
            )
        except Exception as e:
            return f"<pre>Dosya bilgileri okunamadi: {e}</pre>"

'''

def main():
    path = "src/core/document_session.py"
    content = open(path, "r", encoding="utf-8", errors="replace").read()
    marker = "    def get_text_content(self)"
    idx = content.find(marker)
    if idx == -1:
        print("MARKER NOT FOUND")
        return
    new_content = content[:idx] + NEW_METHODS + content[idx:]
    open(path, "w", encoding="utf-8").write(new_content)
    print(f"SUCCESS - inserted {len(NEW_METHODS)} chars at index {idx}")

if __name__ == "__main__":
    main()
