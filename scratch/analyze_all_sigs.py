import os
import email
from email import policy

def analyze_eml_all_sigs(file_path):
    print(f"Analyzing: {file_path}")
    with open(file_path, 'rb') as f:
        msg = email.message_from_binary_file(f, policy=policy.default)
    
    for part in msg.walk():
        filename = part.get_filename()
        if filename and (filename.lower().endswith('.p7s') or filename.lower().endswith('.imz')):
            print(f"\nFound signature file: {filename}")
            data = part.get_payload(decode=True)
            analyze_p7s_advanced(data)

def analyze_p7s_advanced(data):
    oids = {
        b"\x55\x04\x03": "CN",
        b"\x55\x04\x0A": "O",
        b"\x55\x04\x05": "Serial",
        b"\x2A\x86\x48\x86\xF7\x0D\x01\x09\x05": "SigningTime"
    }
    for oid, name in oids.items():
        pos = 0
        while True:
            pos = data.find(oid, pos)
            if pos == -1: break
            for i in range(pos + len(oid), pos + len(oid) + 15):
                if i >= len(data): break
                tag = data[i]
                if tag in (0x0C, 0x13, 0x17, 0x18, 0x1E):
                    length = data[i+1]
                    val = data[i+2:i+2+length]
                    print(f"  {name}: {val.decode('utf-8', errors='ignore')}")
                    break
            pos += 1

if __name__ == "__main__":
    eml_path = r"C:\Users\Baskan\Downloads\11457 Ada 64 Parsel (1).eml"
    analyze_eml_all_sigs(eml_path)
