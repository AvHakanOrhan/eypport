"""
models.py — EYP Veri Modelleri

E-Yazışma Paketi yapısını temsil eden dataclass modeller.
EYP 2.0 standart alanları desteklenir.
"""

from dataclasses import dataclass, field
from typing import Optional


@dataclass
class EYPAttachment:
    """Paket içindeki bir dosyayı temsil eder."""
    name: str                                # Dosya adı
    path: str                                # Geçici dizindeki tam yol
    relative_path: str = ""                  # Paket içindeki göreceli yol
    mime_type: str = ""                      # MIME türü
    size_bytes: int = 0                      # Dosya boyutu
    is_signed: bool = False                  # İmzalı mı?
    hash_valid: Optional[bool] = None        # Hash doğrulama sonucu (None=kontrol edilmedi)
    category: str = "generic"                # pdf, image, document, udf, xml, generic


@dataclass
class EYPMetadata:
    """Paketin üstveri bilgileri (ustveri.xml + nihai_ustveri.xml)."""
    version: str = "2.0"                      # EYP Versiyonu (1.3, 2.0, 2.1 vb.)
    
    # Belge Kimliği
    document_id: str = ""                    # BelgeId (UUID formatı, kopyalanabilir)
    document_no: str = ""                    # Sayı / Evrak Sayısı (ör: 2026/123)
    
    # Belge Bilgileri
    subject: str = ""                        # Konu
    date: str = ""                           # Tarih (nihai_ustveri >> ustveri)
    urgency: str = "Normal"                  # Acele / Günlü / Normal
    
    # Gönderici Kurum
    sender: str = ""                         # Gönderen makam (kurum + birim + kişi)
    sender_detsis: str = ""                  # Gönderici DETSİS kodu
    
    # Alıcı Kurum
    receiver: str = ""                       # İlk / Ana alıcı makam
    receiver_detsis: str = ""                # Alıcı DETSİS kodu
    receivers: list[str] = field(default_factory=list)  # Tüm alıcılar (Dağıtım Listesi)
    
    # İmzacı
    signer_name: str = ""                    # İmzacı adı
    signer_title: str = ""                   # İmzacı unvanı
    signer_tckn: str = ""                    # İmzacı TCKN
    
    # Gelişmiş İmza ve Rol Bilgileri (Unified Card için)
    preparer_name: str = ""                  # Hazırlayan adı
    preparer_tckn: str = ""                  # Hazırlayan TCKN
    preparer_title: str = ""                 # Hazırlayan unvan
    
    paraphers: list[dict] = field(default_factory=list)   # [{name, title, date, tckn}, ...]
    
    sealer_name: str = ""                    # Mühürleyen kurum/makam
    sealer_serial: str = ""                  # Mühür sertifika seri no
    
    # Sertifika Tabanlı Listeler (IMZ dosyalarından çekilen)
    signer_certs: list[dict] = field(default_factory=list)  # [{name, issuer, serial, date}, ...]
    paraf_certs: list[dict] = field(default_factory=list)   # [{name, issuer, serial, date}, ...]
    sealer_certs: list[dict] = field(default_factory=list)  # [{name, issuer, serial, date}, ...]
    
    cert_info: dict = field(default_factory=dict)         # Sertifika detayları
    
    # Teknik Doğrulama (Digest)
    digests: dict[str, str] = field(default_factory=dict)  # {file_name: digest_value}
    rels: dict[str, str] = field(default_factory=dict)     # {rel_type: target_path}
    
    # Ek Bilgiler
    kep_address: str = ""                    # KEP adresi
    category: str = ""                       # Kategori (ör: RESMIYAZISMA)
    content_type: str = ""                   # İçerik Tipi (ör: application/eyazisma)
    revision: str = ""                       # Revizyon / Teknik Bilgi
    
    interests: list[dict] = field(default_factory=list)  # İlgiler [{date, no, label, id}]
    sdp_code: str = ""                       # SDP Kodu
    sdp_name: str = ""                       # SDP Adı
    verification_url: str = ""                # Doğrulama Adresi
    security_category: str = "YOK"           # Güvenlik Kodu (YOK, KİŞİYE ÖZEL vb.)
    receiver_tckn: str = ""                  # Alıcı TCKN
    receiver_address: str = ""               # Alıcı Adresi
    
    # Dava Bilgileri (dava.xml'den - UYAP paketleri)
    dava_dosya_no: str = ""                  # Dosya No (ör: 2026/503)
    dava_mahkeme: str = ""                   # Mahkeme adı
    dava_turu: str = ""                      # Dosya türü
    dava_taraflar: list = field(default_factory=list)  # [(ad, rol), ...]


@dataclass
class EYPPackage:
    """Açılmış EYP paketinin tam temsili."""
    file_path: str                           # Orijinal .eyp dosya yolu
    file_name: str = ""                      # Dosya adı
    extract_path: str = ""                   # Geçici çıkartma dizini
    package_type: str = "eyp"                # Paket Tipi: eyp, kep, eml
    metadata: EYPMetadata = field(default_factory=EYPMetadata)
    main_document: Optional[EYPAttachment] = None    # Üst yazı (Ana Evrak)
    attachments: list[EYPAttachment] = field(default_factory=list)  # Ekler
    all_files: list[EYPAttachment] = field(default_factory=list)    # Tüm dosyalar
    is_valid: Optional[bool] = None          # Paket bütünlüğü (True=doğrulandı, False=hata, None=özet yok)
    signature_status: str = "Kontrol Edilmedi"
    version: str = "EYP 2.0"
    total_size_bytes: int = 0
    attachment_count: int = 0

    @property
    def total_size_display(self) -> str:
        """Okunabilir toplam boyut."""
        if self.total_size_bytes < 1024:
            return f"{self.total_size_bytes} B"
        elif self.total_size_bytes < 1024 * 1024:
            return f"{self.total_size_bytes / 1024:.1f} KB"
        else:
            return f"{self.total_size_bytes / (1024 * 1024):.2f} MB"
