import os
import email
from email import policy

def analyze_p7s_advanced(data):
    # Search for common ASN.1 tags (0x0C, 0x13, 0x1E) and print their context
    print(f"Total Size: {len(data)}")
    
    # OID mapping
    oids = {
        b"\x55\x04\x03": "CN",
        b"\x55\x04\x0A": "O",
        b"\x55\x04\x0B": "OU",
        b"\x55\x04\x05": "Serial",
        b"\x55\x04\x07": "L (Locality)",
        b"\x55\x04\x08": "ST (State)",
        b"\x55\x04\x0C": "Title",
        b"\x2A\x86\x48\x86\xF7\x0D\x01\x09\x01": "Email",
        b"\x2A\x86\x48\x86\xF7\x0D\x01\x09\x05": "SigningTime"
    }
    
    for oid, name in oids.items():
        pos = 0
        while True:
            pos = data.find(oid, pos)
            if pos == -1: break
            
            print(f"\nOID {name} found at {pos}:")
            # Look ahead for string
            for i in range(pos + len(oid), pos + len(oid) + 10):
                tag = data[i]
                if tag in (0x0C, 0x13, 0x17, 0x18, 0x1E):
                    length = data[i+1]
                    val = data[i+2:i+2+length]
                    try:
                        text = val.decode('utf-8')
                    except:
                        try:
                            text = val.decode('windows-1254')
                        except:
                            text = str(val)
                    print(f"  Value (Tag {hex(tag)}): {text}")
                    break
            pos += 1

if __name__ == "__main__":
    eml_path = r"C:\Users\Baskan\Downloads\11457 Ada 64 Parsel (1).eml"
    with open(eml_path, 'rb') as f:
        msg = email.message_from_binary_file(f, policy=policy.default)
    for part in msg.walk():
        filename = part.get_filename()
        if filename and filename.lower().endswith('.p7s'):
            data = part.get_payload(decode=True)
            analyze_p7s_advanced(data)
