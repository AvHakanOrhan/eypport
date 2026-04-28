import os
import email
from email import policy

def list_eml_files(file_path):
    print(f"Listing all files in: {file_path}")
    with open(file_path, 'rb') as f:
        msg = email.message_from_binary_file(f, policy=policy.default)
    
    for i, part in enumerate(msg.walk()):
        filename = part.get_filename()
        content_type = part.get_content_type()
        print(f"Part {i}: {content_type} | Filename: {filename}")

if __name__ == "__main__":
    eml_path = r"C:\Users\Baskan\Downloads\11457 Ada 64 Parsel (1).eml"
    list_eml_files(eml_path)
