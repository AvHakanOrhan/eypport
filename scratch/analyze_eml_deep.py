import os
import email
from email import policy
import zipfile
import tempfile

def analyze_eml_deep(file_path):
    print(f"Deep analyzing: {file_path}")
    with open(file_path, 'rb') as f:
        msg = email.message_from_binary_file(f, policy=policy.default)
    
    for part in msg.walk():
        filename = part.get_filename()
        if not filename: continue
        
        data = part.get_payload(decode=True)
        if filename.lower().endswith('.p7s') or filename.lower().endswith('.imz'):
            print(f"\n--- Signature found in EML: {filename} ---")
            analyze_p7s_advanced(data)
        elif filename.lower().endswith('.eyp') or filename.lower().endswith('.zip'):
            print(f"\n--- EYP/ZIP found: {filename}, extracting... ---")
            with tempfile.TemporaryDirectory() as tmp:
                temp_zip = os.path.join(tmp, "temp.zip")
                with open(temp_zip, 'wb') as fz:
                    fz.write(data)
                
                if zipfile.is_zipfile(temp_zip):
                    with zipfile.ZipFile(temp_zip, 'r') as zf:
                        for zname in zf.namelist():
                            if zname.lower().endswith('.p7s') or zname.lower().endswith('.imz'):
                                print(f"\n  [Inside {filename}] Found: {zname}")
                                analyze_p7s_advanced(zf.read(zname))

def analyze_p7s_advanced(data):
    oids = {
        b"\x55\x04\x03": "CN",
        b"\x55\x04\x0A": "O",
        b"\x55\x04\x0B": "OU",
        b"\x55\x04\x05": "Serial",
        b"\x55\x04\x0C": "Title",
        b"\x55\x04\x04": "Surname",
        b"\x55\x04\x2A": "GivenName",
        b"\x2A\x86\x48\x86\xF7\x0D\x01\x09\x01": "Email",
    }
    for oid, name in oids.items():
        pos = 0
        while True:
            pos = data.find(oid, pos)
            if pos == -1: break
            # Search context
            for i in range(pos + len(oid), pos + len(oid) + 15):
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
                    print(f"    {name}: {text}")
                    break
            pos += 1

if __name__ == "__main__":
    eml_path = r"C:\Users\Baskan\Downloads\11457 Ada 64 Parsel (1).eml"
    analyze_eml_deep(eml_path)
