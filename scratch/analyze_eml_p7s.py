import os
import email
from email import policy

def analyze_eml(file_path):
    print(f"Analyzing: {file_path}")
    with open(file_path, 'rb') as f:
        msg = email.message_from_binary_file(f, policy=policy.default)
    
    for part in msg.walk():
        filename = part.get_filename()
        if filename and filename.lower().endswith('.p7s'):
            print(f"\nFound signature file: {filename}")
            data = part.get_payload(decode=True)
            analyze_p7s(data)

def analyze_p7s(data):
    print(f"P7S Size: {len(data)} bytes")
    
    # Dump all strings longer than 3 chars
    import string
    printable = set(string.printable)
    
    current_str = []
    found_strings = []
    for b in data:
        char = chr(b)
        if char in printable and b >= 32:
            current_str.append(char)
        else:
            if len(current_str) >= 3:
                found_strings.append("".join(current_str))
            current_str = []
    
    print("\nAll strings found in binary:")
    for s in found_strings:
        # Filter out short or likely garbage strings
        if len(s) > 5:
            print(f" - {s}")

if __name__ == "__main__":
    eml_path = r"C:\Users\Baskan\Downloads\11457 Ada 64 Parsel (1).eml"
    analyze_eml(eml_path)
