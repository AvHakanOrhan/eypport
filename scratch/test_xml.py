import xml.etree.ElementTree as ET
import os

def test_parse():
    xml_path = r"C:\Users\HakanBey\Desktop\yeniornek\Ustveri\Ustveri.xml"
    if not os.path.exists(xml_path):
        print("File not found")
        return

    tree = ET.parse(xml_path)
    root = tree.getroot()
    
    # Try findall with wildcard namespace
    nodes = root.findall(".//{*}Dagitim")
    print(f"Found {len(nodes)} Dagitim nodes with wildcard namespace")
    
    # Try direct tag names if possible (though namespaces usually prevent this)
    nodes2 = root.findall(".//Dagitim")
    print(f"Found {len(nodes2)} Dagitim nodes without wildcard")

    # Let's see the root tag
    print(f"Root tag: {root.tag}")
    
    # Let's iterate and see tags
    count = 0
    for elem in root.iter():
        if "Dagitim" in elem.tag:
            count += 1
    print(f"Total elements containing 'Dagitim' in tag: {count}")

if __name__ == "__main__":
    test_parse()
