from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QLabel, QTreeWidget, QTreeWidgetItem,
    QHBoxLayout, QFrame, QPushButton
)
from PySide6.QtCore import Signal, Qt, QSize, QTimer
from PySide6.QtGui import QFont, QColor, QIcon, QPixmap

from ..core.models import EYPPackage, EYPAttachment
from ..core.eyp_handler import EYPHandler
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
    'sig_card': ('shield-check','#059669', 'İMZA BİLGİSİ'), # Yeni kategori
    'eyp':      ('folder',     '#F59E0B', 'PAKET'), 
    'eml':      ('mail',       '#0891B2', 'İLETİ'), # Mail içeriği için özel kategori
    'generic':  ('file',       '#64748B', 'FILE'),
}

class FileTree(QWidget):
    """Paket dosyalarının ağaç (hierarchical) görünümü."""
    
    file_clicked = Signal(object)  # EYPAttachment
    auto_open_requested = Signal(object) # EYPAttachment
    
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("fileTree")
        self._handler = EYPHandler()
        self._current_package: EYPPackage | None = None
        self._setup_ui()
    
    def _setup_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        
        # Başlık
        self.header_label = QLabel("EKLER")
        self.header_label.setObjectName("fileTreeHeader")
        self.header_label.setFont(QFont("Segoe UI", 9, QFont.Weight.Bold))
        self.header_label.setFixedHeight(30)
        self.header_label.setContentsMargins(12, 8, 12, 4)
        layout.addWidget(self.header_label)
        
        # Ağaç Görünümü
        self.tree = QTreeWidget()
        self.tree.setHeaderHidden(True)
        self.tree.setIndentation(0)
        self.tree.setAnimated(True)
        self.tree.setObjectName("fileTreeWidget")
        self.tree.itemClicked.connect(self._on_item_clicked)
        
        # Tasarımı bozan varsayılan seçim efektlerini temizleyelim
        self.tree.setStyleSheet("""
            QTreeWidget {
                border: none;
                background: transparent;
                outline: none;
            }
            QTreeWidget::item {
                padding: 0px;
                border: none;
            }
            QTreeWidget::item:selected, QTreeWidget::item:hover {
                background: transparent;
                border: none;
                outline: none;
            }
        """)
        layout.addWidget(self.tree)
    
    def update_files(self, package: EYPPackage):
        """Dosya listesini günceller."""
        self._current_package = package
        self.tree.clear()
        
        if package.main_document:
            self._add_attachment_item(self.tree, package.main_document, is_main=True)
            
        # İmzalı dosyaları (.imz, .p7s vb.) filtrele
        filtered_attachments = [
            a for a in package.attachments 
            if not any(a.name.lower().endswith(s) for s in ['.imz', '.p7s', '.p7m', '.rels', '.psmdcp', '.psm', '.dcp'])
        ]
        
        sorted_attachments = sorted(
            filtered_attachments,
            key=lambda a: (self._get_sort_priority(a, package), a.name.lower())
        )
        
        first_useful_document = None
        for att in sorted_attachments:
            if package.main_document and att.path == package.main_document.path:
                continue
            item = self._add_attachment_item(self.tree, att)
            
            # Otomatik Genişleme ve Alt Paket İçeriğini Yakalama
            if att.name.lower().endswith(".eyp"):
                sub_pkg = self._expand_eyp_package(item, att)
                item.setExpanded(True)
                
                # Eğer ana paketin üst yazısı yoksa, ilk bulduğumuz alt paketin üst yazısını açalım
                if not package.main_document and sub_pkg and sub_pkg.main_document and not first_useful_document:
                    first_useful_document = sub_pkg.main_document
            
            
        # Eğer otomatik bir belge açmamız gerekiyorsa sinyal gönder
        if first_useful_document:
            QTimer.singleShot(100, lambda: self._auto_select_and_open(first_useful_document))
            
        # En sona "Paraf-İmza-Mühür" sanal öğesini ekle (EYP, KEP veya EML için)
        if package.package_type in ["eyp", "kep", "eml"]:
            sig_card = EYPAttachment(
                name="Paraf-İmza-Mühür",
                path=f"__SIGNATURE_CARD___{package.file_path}",
                category="sig_card",
                is_signed=True
            )
            self._add_attachment_item(self.tree, sig_card)

        # Başlık güncelleme (Filtrelenmiş sayı + Sanal öğe)
        display_count = len(filtered_attachments) + (1 if package.main_document else 0) + 1
        self.header_label.setText(f"EKLER ({display_count} Adet)")
        self.header_label.setVisible(package.package_type != "udf")

    def _get_sort_priority(self, attachment: EYPAttachment, package: EYPPackage) -> int:
        lower_name = attachment.name.lower()
        if package.main_document and attachment.path == package.main_document.path: return 0
        if "ileti metni" in lower_name: return 0
        if attachment.category == "eyp": return 1
        if any(lower_name.endswith(s) for s in ['.imz', '.rels', '.psm', '.dcp', '.p7s', '.p7m']): return 5
        cat = attachment.category
        if cat in ['pdf', 'udf']: return 1
        if cat == 'image': return 2
        return 4

    def _add_attachment_item(self, parent, attachment: EYPAttachment, is_main: bool = False):
        item = QTreeWidgetItem(parent)
        item.setData(0, Qt.ItemDataRole.UserRole, attachment)
        
        category = attachment.category
        lower_name = attachment.name.lower()
        if lower_name.endswith(".eyp"): category = "eyp"
        if "ileti metni" in lower_name: category = "eml"
        
        category_info = FILE_CATEGORY_MAP.get(category, FILE_CATEGORY_MAP['generic'])
        icon_name, color, type_label = category_info
        
        item_widget = FileItemWidget(
            attachment=attachment,
            icon_name=icon_name,
            color=color,
            type_label=type_label,
            is_main=is_main
        )
        
        self.tree.setItemWidget(item, 0, item_widget)
        return item

    def _on_item_clicked(self, item: QTreeWidgetItem, column: int):
        attachment = item.data(0, Qt.ItemDataRole.UserRole)
        if not attachment: return
        
        # 1. Seçim görselini güncelle
        for i in range(self.tree.topLevelItemCount()):
            self._update_item_selection(self.tree.topLevelItem(i), item)

        # 2. .eyp ise tıklanmasın (dosya olarak açılmasın), sadece genişlesin/kapansın
        if attachment.name.lower().endswith(".eyp"):
            if item.childCount() == 0:
                self._expand_eyp_package(item, attachment)
            item.setExpanded(not item.isExpanded())
            return # Sinyal gönderme, dosya açılmasın
            
        # 3. Normal dosya tıklaması
        self.file_clicked.emit(attachment)

    def _update_item_selection(self, item: QTreeWidgetItem, selected_item: QTreeWidgetItem):
        widget = self.tree.itemWidget(item, 0)
        if isinstance(widget, FileItemWidget):
            widget.set_selected(item == selected_item)
        
        for i in range(item.childCount()):
            self._update_item_selection(item.child(i), selected_item)

    def _expand_eyp_package(self, parent_item: QTreeWidgetItem, attachment: EYPAttachment):
        """EYP paketini açar ve içindeki dosyaları alt öğe olarak ekler."""
        try:
            sub_package = self._handler.open_package(attachment.path)
            if sub_package:
                if sub_package.main_document:
                    self._add_attachment_item(parent_item, sub_package.main_document, is_main=True)
                for sub_att in sub_package.attachments:
                    if sub_package.main_document and sub_att.path == sub_package.main_document.path:
                        continue
                    self._add_attachment_item(parent_item, sub_att)
                return sub_package
        except Exception as e:
            print(f"[FileTree] Alt paket açma hatası: {e}")
        return None

    def _auto_select_and_open(self, attachment: EYPAttachment):
        """Belgeyi hem ağaçta seçer hem de açılmasını sağlar."""
        # 1. Ağaçta bul ve seç
        found_item = self._find_item_by_attachment(attachment)
        if found_item:
            self._on_item_clicked(found_item, 0)
        else:
            # Bulunamazsa bile en azından açmaya çalış
            self.file_clicked.emit(attachment)

    def _find_item_by_attachment(self, attachment: EYPAttachment, parent_item=None) -> QTreeWidgetItem | None:
        """Verilen eki barındıran tree item'ı recursive olarak arar."""
        root = parent_item if parent_item else self.tree.invisibleRootItem()
        for i in range(root.childCount()):
            item = root.child(i)
            item_data = item.data(0, Qt.ItemDataRole.UserRole)
            if item_data and hasattr(item_data, 'path') and item_data.path == attachment.path:
                return item
            
            res = self._find_item_by_attachment(attachment, item)
            if res:
                return res
        return None

class FileItemWidget(QFrame):
    """Modern dosya listesi öğesi."""
    def __init__(self, attachment: EYPAttachment, icon_name: str, color: str, type_label: str, is_main: bool = False, parent=None):
        super().__init__(parent)
        self.setObjectName("fileItemContainer")
        self.setFixedHeight(42)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        
        # Stil tanımlama (Hover: #E2E8F0)
        self.setStyleSheet("""
            QFrame#fileItemContainer {
                background: transparent;
                border: none;
                border-radius: 6px;
                margin: 1px 4px;
            }
            QFrame#fileItemContainer:hover {
                background: #F1F5F9;
            }
            QFrame#fileItemContainer[selected="true"] {
                background: #DBEAFE;
            }
        """)
        
        layout = QHBoxLayout(self)
        layout.setContentsMargins(8, 2, 8, 2)
        layout.setSpacing(10)
        
        # İkon
        icon_label = QLabel()
        icon_label.setFixedSize(24, 24)
        asset_found = False
        try:
            if attachment.category == 'pdf':
                pix = QPixmap(str(assets_dir() / "PDF_file_icon.svg.png"))
                if not pix.isNull():
                    icon_label.setPixmap(pix.scaled(20, 20, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))
                    asset_found = True
            elif attachment.category == 'udf':
                pix = QPixmap(str(assets_dir() / "UDF_file_icon.png"))
                if not pix.isNull():
                    icon_label.setPixmap(pix.scaled(20, 20, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))
                    asset_found = True
        except Exception: pass
            
        if not asset_found:
            icon_label.setPixmap(get_pixmap(icon_name, color, 18))
        layout.addWidget(icon_label)
        
        # Metin grubu
        text_container = QWidget()
        text_layout = QVBoxLayout(text_container)
        text_layout.setContentsMargins(0, 0, 0, 0)
        text_layout.setSpacing(0)
        
        name = attachment.name
        if is_main:
            if "ileti metni" in name.lower(): name = "İleti Metni (Mail)"
            elif not name.lower().endswith(".udf"): name = "Üst Yazı"
        
        name_label = QLabel(name)
        name_label.setFont(QFont("Segoe UI", 9, QFont.Weight.DemiBold if is_main else QFont.Weight.Normal))
        name_label.setStyleSheet("color: #1E293B;")
        text_layout.addWidget(name_label)
        
        size_label = QLabel(format_file_size(attachment.size_bytes))
        size_label.setStyleSheet("color: #64748B; font-size: 10px;")
        text_layout.addWidget(size_label)
        
        layout.addWidget(text_container)
        layout.addStretch()
        
        if attachment.hash_valid is True:
            badge = QLabel("✓")
            badge.setStyleSheet("color: #16A34A; font-weight: bold;")
            layout.addWidget(badge)

    def set_selected(self, selected: bool):
        self.setProperty("selected", selected)
        self.style().unpolish(self)
        self.style().polish(self)
