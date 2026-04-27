"""
file_tree.py — Paket Dosyaları Listesi

Ana belge sabitlenmiş, ekler uzantıya göre ikonlanmış dosya listesi.
Her dosya için boyut ve imza rozeti gösterir.
"""

from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QLabel, QListWidget, QListWidgetItem,
    QHBoxLayout, QFrame, QSizePolicy, QPushButton
)
from PySide6.QtCore import Signal, Qt, QSize
from PySide6.QtGui import QFont, QColor, QIcon, QPixmap

from ..core.models import EYPPackage, EYPAttachment
from ..utils.lucide_icons import get_icon, get_pixmap
from ..utils.file_utils import format_file_size
from ..utils.paths import assets_dir


# Dosya kategorisi → (ikon adı, renk, etiket)
FILE_CATEGORY_MAP = {
    'pdf':      ('file-text',  '#DC2626', 'PDF'),
    'image':    ('image',      '#16A34A', 'IMG'),
    'document': ('file-text',  '#2563EB', 'DOC'),
    'udf':      ('lock',       '#7C3AED', 'UDF'),
    'xml':      ('file',       '#EA580C', 'XML'),
    'signature':('lock',       '#B45309', 'IMZA'),
    'generic':  ('file',       '#64748B', 'FILE'),
}


class FileTree(QWidget):
    """Paket dosyalarının liste görünümü."""
    
    file_clicked = Signal(object)  # EYPAttachment
    
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("fileTree")
        self._current_package: EYPPackage | None = None
        self._attachments: list[EYPAttachment] = []
        self._show_signature_package_info = False
        self._hidden_signature_package_count = 0
        self._setup_ui()
    
    def _setup_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        
        # Başlık
        self.header_label = QLabel("EKLER")
        self.header_label.setObjectName("fileTreeHeader")
        font = QFont("Segoe UI", 9, QFont.Weight.Bold)
        self.header_label.setFont(font)
        self.header_label.setFixedHeight(30)
        self.header_label.setContentsMargins(12, 8, 12, 4)
        layout.addWidget(self.header_label)

        self.details_button = QPushButton()
        self.details_button.setObjectName("signaturePackageToggle")
        self.details_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.details_button.setFlat(True)
        self.details_button.setVisible(False)
        self.details_button.clicked.connect(self._toggle_signature_package_files)
        self.details_button.setStyleSheet("""
            QPushButton {
                color: #64748B;
                background: transparent;
                border: none;
                text-align: left;
                padding: 2px 12px 6px 12px;
                font: 9px "Segoe UI";
            }
            QPushButton:hover {
                color: #2563EB;
                text-decoration: underline;
            }
        """)
        layout.addWidget(self.details_button)
        
        # Dosya listesi
        self.file_list = QListWidget()
        self.file_list.setObjectName("fileListWidget")
        self.file_list.setSpacing(3)
        self.file_list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.file_list.itemClicked.connect(self._on_item_clicked)
        layout.addWidget(self.file_list)
    
    def update_files(self, package: EYPPackage):
        """Dosya listesini günceller ve akıllı sıralama uygular."""
        self._current_package = package
        self.file_list.clear()
        self._attachments.clear()
        self._hidden_signature_package_count = 0
        
        # 1. Tüm ekleri topla ve sırala
        all_items = []
        if package.main_document:
            all_items.append((package.main_document, True))
        
        # Diğer ekleri önceliklendirerek sırala
        sorted_attachments = sorted(
            package.attachments,
            key=lambda a: (self._get_sort_priority(a, package), a.name.lower())
        )
        
        for att in sorted_attachments:
            # Main document zaten eklendiyse tekrar ekleme (bazı paketlerde her iki listede olabilir)
            if package.main_document and att.path == package.main_document.path:
                continue
            if self._is_signature_package_info_file(att) and not self._show_signature_package_info:
                self._hidden_signature_package_count += 1
                continue
            all_items.append((att, False))
            
        # 2. Listeye ekle
        for att, is_main in all_items:
            self._add_file_item(att, is_main=is_main)
            self._attachments.append(att)
            
        # Başlık güncelle
        self.header_label.setText(f"EKLER ({len(all_items)} Adet)")
        
        # Sadece UDF dosyalarında "EKLER (n ADET)" yazısını gizle (Tasarım bozulmaması için sadece yazı kalkar)
        if package.package_type == "udf":
            self.header_label.setVisible(False)
        else:
            self.header_label.setVisible(True)
            
        self._update_signature_package_toggle()

    def _toggle_signature_package_files(self):
        """Imza ve paket bilgileri grubunu goster/gizle."""
        self._show_signature_package_info = not self._show_signature_package_info
        if self._current_package:
            self.update_files(self._current_package)

    def _update_signature_package_toggle(self):
        """Gizlenen imza/paket dosyalari icin kullanici dostu anahtari gunceller."""
        if self._show_signature_package_info:
            self.details_button.setText("İmza ve paket bilgilerini gizle")
            self.details_button.setVisible(True)
        elif self._hidden_signature_package_count > 0:
            self.details_button.setText(
                f"{self._hidden_signature_package_count} imza ve paket bilgisi gizlendi. Göster"
            )
            self.details_button.setVisible(True)
        else:
            self.details_button.setVisible(False)

    def _is_signature_package_info_file(self, attachment: EYPAttachment) -> bool:
        """Avukat icin gunluk listede gizlenebilecek imza/paket destek dosyalari."""
        name = attachment.name.lower().replace("\\", "/")
        signature_package_exts = (
            ".imz",
            ".sgn",
            ".p7s",
            ".p7m",
            ".rels",
            ".xml.rels",
        )
        if any(name.endswith(ext) for ext in signature_package_exts):
            return True
        if name.endswith(".xml") and attachment.category == "xml":
            return True
        return "[content_types].xml" in name

    def _get_sort_priority(self, attachment: EYPAttachment, package: EYPPackage) -> int:
        """
        Dosya sıralama önceliği döndürür (Düşük sayı = Daha üstte).
        0: Üst Yazı
        1: PDF, UDF
        2: Görseller
        3: Veri/Metin
        4: Diğer
        5: Sistem/İmza Dosyaları
        """
        # Ana belge kontrolü
        if package.main_document and attachment.path == package.main_document.path:
            return 0
            
        ext = attachment.name.lower()
        
        # Sistem / İmza dosyaları (En son)
        system_exts = ['.imz', '.rels', '.psm', '.dcp', '.p7s', '.p7m', '.xml.rels']
        if any(ext.endswith(s) for s in system_exts) or '[content_types].xml' in ext:
            return 5
            
        # Kategorilere göre
        cat = attachment.category
        if cat in ['pdf', 'udf']:
            return 1
        if cat == 'image':
            return 2
        if cat in ['xml', 'text', 'document', 'signature']:
            return 3
            
        return 4
    
    def _add_file_item(self, attachment: EYPAttachment, is_main: bool = False):
        """Dosya listesine öğe ekler."""
        category_info = FILE_CATEGORY_MAP.get(attachment.category, FILE_CATEGORY_MAP['generic'])
        icon_name, color, type_label = category_info
        
        # Liste öğesi widget'ı oluştur
        item_widget = FileItemWidget(
            attachment=attachment,
            icon_name=icon_name,
            color=color,
            type_label=type_label,
            is_main=is_main,
        )
        
        # QListWidgetItem
        item = QListWidgetItem()
        item.setSizeHint(item_widget.sizeHint())
        item.setData(Qt.ItemDataRole.UserRole, len(self._attachments))  # index
        
        self.file_list.addItem(item)
        self.file_list.setItemWidget(item, item_widget)
    
    def _on_item_clicked(self, item: QListWidgetItem):
        """Dosya tıklandığında sinyal gönderir."""
        index = item.data(Qt.ItemDataRole.UserRole)
        if index is not None and 0 <= index < len(self._attachments):
            self.file_clicked.emit(self._attachments[index])
    
    def clear_files(self):
        """Listeyi temizler."""
        self.file_list.clear()
        self._attachments.clear()
        self._current_package = None
        self._hidden_signature_package_count = 0
        self.details_button.setVisible(False)
        self.header_label.setText("EKLER")
        self.header_label.setVisible(True)


class FileItemWidget(QWidget):
    """Dosya listesi öğesi widget'ı."""
    
    def __init__(self, attachment: EYPAttachment, icon_name: str,
                 color: str, type_label: str, is_main: bool = False,
                 parent=None):
        super().__init__(parent)
        self.setFixedHeight(50)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        
        # Ana dikey yerleşim (İçerik + Alt Çizgi)
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(0)
        
        # ── İçerik Satırı ──
        content_widget = QWidget()
        layout = QHBoxLayout(content_widget)
        layout.setContentsMargins(12, 6, 12, 6)
        layout.setSpacing(10)
        
        # ── İkon ──
        icon_label = QLabel()
        icon_label.setFixedSize(32, 32)
        icon_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        
        # Özel logo kontrolü (PDF ve UDF için)
        asset_found = False
        try:
            if attachment.category == 'pdf':
                pdf_path = str(assets_dir() / "PDF_file_icon.svg.png")
                pix = QPixmap(pdf_path)
                if not pix.isNull():
                    icon_label.setPixmap(pix.scaled(30, 30, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))
                    asset_found = True
            elif attachment.category == 'udf':
                udf_path = str(assets_dir() / "UDF_file_icon.png")
                pix = QPixmap(udf_path)
                if not pix.isNull():
                    icon_label.setPixmap(pix.scaled(30, 30, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))
                    asset_found = True
        except Exception:
            asset_found = False
            
        if not asset_found:
            icon_label.setPixmap(get_pixmap(icon_name, color, 24))
            
        layout.addWidget(icon_label)
        
        # ── Metin alanı ──
        text_layout = QVBoxLayout()
        text_layout.setContentsMargins(0, 0, 0, 0)
        text_layout.setSpacing(1)
        
        # Dosya adı
        name_text = ""
        if is_main and attachment.category != "udf":
            name_text += "Üst Yazı"
        else:
            # Ek numarası veya orijinal isim
            name_text += attachment.name
        
        name_label = QLabel(name_text)
        name_label.setObjectName("fileItemName")
        name_font = QFont("Segoe UI", 9, QFont.Weight.DemiBold if is_main else QFont.Weight.Normal)
        name_label.setFont(name_font)
        name_label.setWordWrap(False)
        text_layout.addWidget(name_label)
        
        # Boyut bilgisi
        size_text = format_file_size(attachment.size_bytes)
        size_label = QLabel(size_text)
        size_label.setObjectName("fileItemSize")
        size_font = QFont("Segoe UI", 8)
        size_label.setFont(size_font)
        text_layout.addWidget(size_label)
        
        layout.addLayout(text_layout)
        layout.addStretch()
        
        # ── İmza rozeti ──
        if attachment.hash_valid is True:
            badge = QLabel("✓")
            badge.setStyleSheet(f"color: #16A34A; font-weight: bold; font-size: 14px;")
            badge.setToolTip("Hash doğrulandı")
            layout.addWidget(badge)
        elif attachment.hash_valid is False:
            badge = QLabel("✗")
            badge.setStyleSheet(f"color: #DC2626; font-weight: bold; font-size: 14px;")
            badge.setToolTip("Hash uyuşmazlığı")
            layout.addWidget(badge)
            
        main_layout.addWidget(content_widget)
        
        # ── Alt Çizgi ──
        divider = QFrame()
        divider.setFrameShape(QFrame.Shape.HLine)
        divider.setFrameShadow(QFrame.Shadow.Plain)
        divider.setStyleSheet("color: #F1F5F9;") # Çok açık gri çizgi
        divider.setFixedHeight(1)
        main_layout.addWidget(divider)
        
        # Ana belge arka plan vurgusu
        if is_main:
            self.setObjectName("fileItemMain")
        else:
            self.setObjectName("fileItem")
    
    def sizeHint(self):
        return QSize(300, 50)
