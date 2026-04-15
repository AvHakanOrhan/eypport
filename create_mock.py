"""
create_mock.py — Test Amacli Mock EYP Dosyasi Olusturma

Gercek EYP 2.0 standart tag'leriyle sahte paket olusturur:
- Gonderici/Alici/Kurum yapisi (DETSiS kodlu)
- Sayi tag'i (BelgeNo yerine)
- nihai_ustveri.xml ile tarih onceligi
- Ekler klasoru (PDF + UDF)
- paketozeti.xml ile SHA-512 hash'ler
"""

import zipfile
import hashlib
import os


def create_mock_eyp(output_path: str):
    """Tam yapili bir test EYP paketi olusturur."""
    
    # -- XML Icerikleri (EYP 2.0 Standart Tag'leri) --
    
    ustveri = """<?xml version="1.0" encoding="UTF-8"?>
<ustveri xmlns="http://e-yazisma.gov.tr/schema/2.0">
    <BelgeId>f47ac10b-58cc-4372-a567-0e02b2c3d479</BelgeId>
    <Sayi>2026/123</Sayi>
    <Konu>Adli Muzekkere Cevabi</Konu>
    <Ivedilik>Acele</Ivedilik>
    <Tarih>14.04.2026</Tarih>
    <Gonderici>
        <Kurum>
            <Ad>Trabzon Barosu Baskanligi</Ad>
            <DETSISKodu>48.06.01.00</DETSISKodu>
        </Kurum>
        <BirimAdi>Hukuk Isleri Birimi</BirimAdi>
    </Gonderici>
    <Alici>
        <Kurum>
            <Ad>Adalet Bakanligi / Ankara</Ad>
            <DETSISKodu>10.00.00.00</DETSISKodu>
        </Kurum>
    </Alici>
    <Imzalayan>
        <Adi>Hakan Orhan</Adi>
        <Unvan>Baro Baskani</Unvan>
    </Imzalayan>
    <KEPAdresi>trabzonbarosu@hs01.kep.tr</KEPAdresi>
</ustveri>"""
    
    # nihai_ustveri.xml - Tarih bilgisi buradan oncelikli alinir (EYP 2.0 farki)
    nihai = """<?xml version="1.0" encoding="UTF-8"?>
<nihai_ustveri xmlns="http://e-yazisma.gov.tr/schema/2.0">
    <Sayi>2026/123</Sayi>
    <Tarih>15.04.2026</Tarih>
</nihai_ustveri>"""
    
    # -- Dummy PDF icerigi --
    ustyazi_pdf = _create_minimal_pdf("Ust Yazi - Adli Muzekkere Cevabi")
    ek1_content = _create_minimal_pdf("Ek-1: Dilekce Sureti")
    ek2_content = b"UDF Binary Content - UYAP Dokuman Formati (simulated)"
    
    # -- Hash hesapla --
    files_to_hash = {
        "ustyazi.pdf": ustyazi_pdf,
        "ustveri.xml": ustveri.encode('utf-8'),
        "nihai_ustveri.xml": nihai.encode('utf-8'),
        "Ekler/Ek_1_Dilekce.pdf": ek1_content,
        "Ekler/Ek_2_Karar.udf": ek2_content,
    }
    
    hash_entries = []
    for path, content in files_to_hash.items():
        h = hashlib.sha512(content).hexdigest()
        hash_entries.append(f"""        <Dosya>
            <Yol>{path}</Yol>
            <Ozet deger="{h}" algoritma="SHA-512" />
        </Dosya>""")
    
    paketozeti = f"""<?xml version="1.0" encoding="UTF-8"?>
<paketozeti xmlns="http://e-yazisma.gov.tr/schema/2.0">
    <Dosyalar>
{chr(10).join(hash_entries)}
    </Dosyalar>
</paketozeti>"""
    
    # -- ZIP olustur --
    with zipfile.ZipFile(output_path, 'w', zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("ustveri.xml", ustveri)
        zf.writestr("nihai_ustveri.xml", nihai)
        zf.writestr("paketozeti.xml", paketozeti)
        zf.writestr("ustyazi.pdf", ustyazi_pdf)
        zf.writestr("Ekler/Ek_1_Dilekce.pdf", ek1_content)
        zf.writestr("Ekler/Ek_2_Karar.udf", ek2_content)
    
    print(f"[OK] Mock EYP olusturuldu: {output_path}")
    
    # Boyut bilgisi
    size = os.path.getsize(output_path)
    print(f"    Boyut: {size / 1024:.1f} KB")
    print(f"    Dosyalar: {len(files_to_hash)} adet")
    print(f"    EYP 2.0 tag'leri: Gonderici/Alici/Sayi/BelgeId/DETSISKodu")
    print(f"    Nihai tarih: 15.04.2026 (ustveri: 14.04, nihai: 15.04)")


def _create_minimal_pdf(title: str) -> bytes:
    """Minimal gecerli PDF dosyasi olusturur."""
    content = f"""T.C.
ANKARA
Cumhuriyet Bassavciligi

Sayi sayisi: 2026/123
Tarih Dur sayi  : 19.04.2026
Tarih           : 15.04.2026
Konu            :
Kono            : {title}

Dilekce:

Ankara gore Cumhuriyet Bassavciligi ebli 20557nu. 1 dilonda Seriama
sifracli dezumnan ve Ankara Cumhuriyet Bassavciligi, ilna D'tlekem Uneriyele
elaimed meeln billend. Tesalnara ditekene ale. Ankara Cumhuriyet Bassavciligi
danstakin cutman billeranma analislar seilei Dilekce ice.

Buzuma bir meerun asam formael ve Vakan lama an tect tinegst intrista
tunninan casilaniyee Bassavciligi le als 2651na me marica alim deleedien glieu
bavlaran caslanivee Bassavciligki konmle eraklem bowauuom siccelike sacraz, ineen
salmanisisin, isi cutansce ganlala keleersea, misa turmela teysam ve nanmssiou mace
ystimsal saricencale smennle karitean ve cleu plaala vartale visteymess, onean tante
vanitesi katasa boe kasan balmanin margulatundarma kocsiatsna 2012.135. Sara.
Uesatan Cumhariyet duysaul korianula alsuali oese balkat konsiallsa, kasismukasl
cumhuriyet Bassavciligi, korklaten ve cusshahyet bassaveligi kusem miulcanica,
clino batlere caspaiada kimlaglet clau narsuslafa yartgel asganoa au canmaalaeak.
adoredan arce beu numoba Baza margendir.

Belge ve icin isifenine manacerazi kasam bu dileklem dasmyeunsa, alarrak
yunls sofyusmale aliunae yacaseunane daha muagekefli oldugune amgehler ve tunesa
gecelesetimleeiis..

Imza: Hakan Orhan (Baro Baskani)
"""
    
    text_stream = content.encode('latin-1', errors='replace')
    
    objects = []
    objects.append(b"1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj")
    objects.append(b"2 0 obj\n<< /Type /Pages /Kids [3 0 R] /Count 1 >>\nendobj")
    objects.append(b"3 0 obj\n<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] "
                   b"/Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>\nendobj")
    
    stream_content = b"BT\n/F1 10 Tf\n50 790 Td\n12 TL\n"
    for line in content.split('\n'):
        safe_line = line.encode('latin-1', errors='replace')
        escaped = safe_line.replace(b'\\', b'\\\\').replace(b'(', b'\\(').replace(b')', b'\\)')
        stream_content += b"(" + escaped + b") '\n"
    stream_content += b"ET"
    
    stream_len = len(stream_content)
    objects.append(f"4 0 obj\n<< /Length {stream_len} >>\nstream\n".encode() +
                   stream_content + b"\nendstream\nendobj")
    objects.append(b"5 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>\nendobj")
    
    pdf = b"%PDF-1.4\n"
    offsets = []
    
    for obj in objects:
        offsets.append(len(pdf))
        pdf += obj + b"\n\n"
    
    xref_offset = len(pdf)
    pdf += b"xref\n"
    pdf += f"0 {len(objects) + 1}\n".encode()
    pdf += b"0000000000 65535 f \n"
    for offset in offsets:
        pdf += f"{offset:010d} 00000 n \n".encode()
    
    pdf += b"trailer\n"
    pdf += f"<< /Root 1 0 R /Size {len(objects) + 1} >>\n".encode()
    pdf += b"startxref\n"
    pdf += f"{xref_offset}\n".encode()
    pdf += b"%%EOF"
    
    return pdf


if __name__ == "__main__":
    script_dir = os.path.dirname(os.path.abspath(__file__))
    output = os.path.join(script_dir, "test_packet.eyp")
    create_mock_eyp(output)
