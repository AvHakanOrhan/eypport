from dataclasses import dataclass, field
from typing import List, Optional

@dataclass
class Attachment:
    name: str
    path: str
    mime_type: Optional[str] = None
    is_signed: bool = False
    hash_value: Optional[str] = None

@dataclass
class EYPMetadata:
    document_id: str = ""
    document_no: str = ""
    subject: str = ""
    date: str = ""
    sender: str = ""
    receiver: str = ""
    urgency: str = "Normal"  # Acele, Günlü, Normal
    
@dataclass
class EYPPackage:
    path: str
    metadata: EYPMetadata = field(default_factory=EYPMetadata)
    main_document: Optional[Attachment] = None
    attachments: List[Attachment] = field(default_factory=list)
    is_valid: bool = False
    signature_status: str = "Unknown" # Valid, Invalid, Warning
