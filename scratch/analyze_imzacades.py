import os
import email
from email import policy
import zipfile
import tempfile

def analyze_targeted(file_path):
    with open(file_path, 'rb') as f:
        msg = email.message_from_binary_file(f, policy=policy.default)
    
    for part in msg.walk():
        filename = part.get_filename()
        if filename and filename.lower().endswith('.eyp'):
            data = part.get_payload(decode=True)
            with tempfile.TemporaryDirectory() as tmp:
                temp_zip = os.path.join(tmp, "temp.zip")
                with open(temp_zip, 'wb') as fz:
                    fz.write(data)
                
                with zipfile.ZipFile(temp_zip, 'r') as zf:
                    for zname in zf.namelist():
                        if "ImzaCades.imz" in zname:
                            print(f"\n--- Targeted Analysis: {zname} ---")
                            analyze_p7s_full(zf.read(zname))

def analyze_p7s_full(data):
    # OID mapping including common Turkish ones
    oids = {
        b"\x55\x04\x03": "CN",
        b"\x55\x04\x0A": "O",
        b"\x55\x04\x0B": "OU",
        b"\x55\x04\x0C": "Title",
        b"\x55\x04\x05": "Serial",
        b"\x55\x04\x0D": "Description",
        b"\x55\x04\x07": "L (City)",
        b"\x2A\x86\x48\x86\xF7\x0D\x01\x09\x01": "Email",
    }
    
    found = []
    for oid, name in oids.items():
        pos = 0
        while True:
            pos = data.find(oid, pos)
            if pos == -1: break
            for i in range(pos + len(oid), pos + len(oid) + 20):
                if i >= len(data): break
                tag = data[i]
                if tag in (0x0C, 0x13, 0x1E):
                    length = data[i+1]
                    val = data[i+2:i+2+length]
                    try:
                        text = val.decode('utf-8')
                    except:
                        try:
                            text = val.decode('cp1254')
                        except:
                            text = str(val)
                    found.append((name, text))
                    break
            pos += 1
    
    # Sort and deduplicate
    for n, v in sorted(list(set(found))):
        print(f"  {n}: {v}")

if __name__ == "__main__":
    eml_path = r"C:\Users\Baskan\Downloads\11457 Ada 64 Parsel (1).eml"
    analyze_targeted(eml_path)
