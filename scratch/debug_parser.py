import xml.etree.ElementTree as ET
import os

NAMESPACES = [
    'http://e-yazisma.gov.tr/schema/2.0',
    'http://e-yazisma.gov.tr/schema/1.0',
    'urn:dpt:e-yazisma:schema:2.0',
    'urn:dpt:eyazisma:schema:xsd:Ustveri-1',
    'urn:dpt:eyazisma:schema:xsd:Ustveri-2',
    'urn:dpt:eyazisma:schema:xsd:Tipler-1',
    'urn:dpt:eyazisma:schema:xsd:Tipler-2',
    'urn:dpt:eyazisma:schema:xsd:NihaiUstveri-1',
    'urn:dpt:eyazisma:schema:xsd:NihaiUstveri-2',
]

def _find_text(parent, path):
    if parent is None: return None
    for ns in NAMESPACES:
        ns_path = "/".join([f"{{{ns}}}{p}" for p in path.split('/')])
        node = parent.find(ns_path)
        if node is not None and node.text:
            return node.text.strip()
    return None

xml_path = r"C:\Users\Baskan\Downloads\Yeni klasör\EyazismaPaketi (2).eyp\Ustveri\Ustveri.xml"
tree = ET.parse(xml_path)
root = tree.getroot()

dagitim_list = []
for ns in NAMESPACES:
    ns_tag = f"{{{ns}}}Dagitim"
    nodes = root.findall(".//" + ns_tag)
    if nodes:
        print(f"Found {len(nodes)} Dagitim nodes with ns: {ns}")
        for dagitim_node in nodes:
            parts = []
            ad = (
                _find_text(dagitim_node, "Kurum/Ad") or 
                _find_text(dagitim_node, "Kurum/Adi") or
                _find_text(dagitim_node, "KurumKurulus/Ad") or 
                _find_text(dagitim_node, "KurumKurulus/Adi")
            )
            if ad: parts.append(ad)
            
            gs_ad = _find_text(dagitim_node, "GercekSahis/Kisi/IlkAdi")
            gs_soyad = _find_text(dagitim_node, "GercekSahis/Kisi/Soyadi")
            if gs_ad:
                parts.append(f"{gs_ad} {gs_soyad}" if gs_soyad else gs_ad)
                
            full_name = " / ".join(parts)
            if full_name:
                print(f"  -> Found: {full_name}")
                dagitim_list.append(full_name)

print(f"Total entries in dagitim_list: {len(dagitim_list)}")
