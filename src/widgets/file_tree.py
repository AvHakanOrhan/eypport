"""
file_tree.py — Belgeler ve Ekler Listesi

TIF PORT tasarım standardı:
- Başlık: "Belgeler ve Ekler" + dinamik öğe sayısı etiketi
- 42 px kompakt liste satırları, aktif seçimde #EDF3FF vurgu
- Gerçek ek dosyaları için dosya türü ikonu, ad ve gerçek boyut
- Sanal "Paraf, İmza ve Mühür" bilgi öğesi ince ayırıcıyla ayrılır,
  dosya boyutu göstermez ve gerçek doğrulama sonucuna göre dürüst durum gösterir
"""

from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QLabel, QTreeWidget, QTreeWidgetItem,
    QHBoxLayout, QFrame
)
from PySide6.QtCore import Signal, Qt, QTimer
from PySide6.QtGui import QFont, QPixmap

from ..core.models import EYPPackage, EYPAttachment
from ..core.eyp_handler import EYPHandler
from ..utils.lucide_icons import get_pixmap
from ..utils.file_utils import format_file_size
from ..utils.paths import assets_dir
from ..utils.theme_manager import ThemeManager

# Dosya kategorisi → (ikon adı, renk, etiket)
FILE_CATEGORY_MAP = {
    'pdf':      ('file-text',  '#DC2626', 'PDF'),
    'image':    ('image',      '#059669', 'IMG'),
    'document': ('file-text',  '#234A83', 'DOC'),
    'udf':      ('lock',       '#6D28D9', 'UDF'),
    'xml':      ('file',       '#D97706', 'XML'),
    'signature':('lock',       '#B45309', 'IMZA'),
    'sig_card': ('shield',     '#64748B', 'İMZA'),  # Nötr varsayılan — gerçek duruma göre değişir
    'eyp':      ('folder',     '#D97706', 'PAKET'),
    'eml':      ('mail',       '#0891B2', 'İLETİ'),
    'generic':  ('file',       '#64748B', 'FILE'),
}


def _resolve_signature_indicator(package: EYPPackage) -> tuple[str, str, str]:
    """
    Paketin gerçek teknik doğrulama durumuna göre (ikon, renk, alt metin) döndürür.
    Kriptografik doğrulama yapılmadan 'Elektronik imza doğrulandı' demez.
    """
    c = ThemeManager.instance().colors
    status_lower = (package.signature_status or "").lower()
    meta = package.metadata
    has_sig_info = bool(
        meta.signer_certs or meta.sealer_certs or meta.paraf_certs
        or meta.signer_name or meta.sealer_name or meta.paraphers
    )

    if "uyuşmazlığ" in status_lower or "hata" in status_lower:
        return ("shield-x", c["ERROR"], "Bütünlük uyuşmazlığı")

    if package.package_type == "eyp" and package.is_valid and ("doğrulandı" in status_lower or "verified" in status_lower):
        return ("shield-check", c["SUCCESS"], "Bütünlük doğrulandı")

    if has_sig_info:
        return ("shield", c["TEXT_MUTED"], "İmza bilgisi mevcut")

    return ("shield", c["TEXT_MUTED"], "Doğrulama bilgisi")


class FileTree(QWidget):
    """Paket belgeleri ve eklerinin kompakt hiyerarşik listesi."""

    file_clicked = Signal(object)       # EYPAttachment
    auto_open_requested = Signal(object)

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

        # Başlık satırı: "Belgeler ve Ekler" + dinamik sayı rozeti
        header_row = QWidget()
        header_row.setFixedHeight(32)
        h_layout = QHBoxLayout(header_row)
        h_layout.setContentsMargins(12, 6, 12, 4)
        h_layout.setSpacing(6)

        self.header_label = QLabel("Belgeler ve Ekler")
        self.header_label.setObjectName("fileTreeHeader")
        h_layout.addWidget(self.header_label)

        self.count_badge = QLabel("0")
        self.count_badge.setObjectName("fileCountBadge")
        self.count_badge.setVisible(False)
        h_layout.addWidget(self.count_badge)
        h_layout.addStretch()

        self.header_row = header_row
        layout.addWidget(header_row)

        # Ağaç Görünümü
        self.tree = QTreeWidget()
        self.tree.setHeaderHidden(True)
        self.tree.setIndentation(12)
        self.tree.setAnimated(True)
        self.tree.setObjectName("fileTreeWidget")
        self.tree.itemClicked.connect(self._on_item_clicked)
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

        # Teknik dosyaları gizle (.imz, .p7s vb.)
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

            if att.name.lower().endswith(".eyp"):
                sub_pkg = self._expand_eyp_package(item, att)
                item.setExpanded(True)
                if not package.main_document and sub_pkg and sub_pkg.main_document and not first_useful_document:
                    first_useful_document = sub_pkg.main_document

        if first_useful_document:
            QTimer.singleShot(100, lambda: self._auto_select_and_open(first_useful_document))

        # Gerçek belge sayısı (sanal öğe hariç)
        real_doc_count = len(filtered_attachments) + (1 if package.main_document else 0)
        self.count_badge.setText(str(real_doc_count))
        self.count_badge.setVisible(real_doc_count > 0)

        # Sanal "Paraf, İmza ve Mühür" bilgi öğesini ince ayırıcıyla ekle (EYP / KEP / EML)
        if package.package_type in ["eyp", "kep", "eml"]:
            self._add_divider_item()
            sig_card = EYPAttachment(
                name="Paraf, İmza ve Mühür",
                path=f"__SIGNATURE_CARD___{package.file_path}",
                category="sig_card",
                is_signed=False,
            )
            sig_icon, sig_color, sig_subtitle = _resolve_signature_indicator(package)
            self._add_virtual_info_item(sig_card, sig_icon, sig_color, sig_subtitle)

        self.header_row.setVisible(True)

    def clear_files(self):
        """Dosya ağacını ve mevcut paket referansını temizler."""
        self._current_package = None
        self.tree.clear()
        self.count_badge.setText("0")
        self.count_badge.setVisible(False)

    def _add_divider_item(self):
        """Gerçek belgeler ile sanal bilgi öğesi arasına ince ayırıcı satır ekler."""
        div_item = QTreeWidgetItem(self.tree)
        div_item.setFlags(Qt.ItemFlag.NoItemFlags)
        container = QWidget()
        container.setFixedHeight(10)
        v = QVBoxLayout(container)
        v.setContentsMargins(10, 4, 10, 4)
        line = QFrame()
        line.setObjectName("fileTreeDivider")
        line.setFixedHeight(1)
        v.addWidget(line)
        self.tree.setItemWidget(div_item, 0, container)

    def _add_virtual_info_item(self, attachment: EYPAttachment, icon_name: str, color: str, subtitle: str):
        item = QTreeWidgetItem(self.tree)
        item.setData(0, Qt.ItemDataRole.UserRole, attachment)
        item_widget = FileItemWidget(
            attachment=attachment,
            icon_name=icon_name,
            color=color,
            type_label="İMZA",
            is_main=False,
            is_virtual=True,
            subtitle_override=subtitle,
            subtitle_color=color,
        )
        self.tree.setItemWidget(item, 0, item_widget)
        return item

    def _get_sort_priority(self, attachment: EYPAttachment, package: EYPPackage) -> int:
        lower_name = attachment.name.lower()
        if package.main_document and attachment.path == package.main_document.path:
            return 0
        if "ileti metni" in lower_name:
            return 0
        if attachment.category == "eyp":
            return 1
        if any(lower_name.endswith(s) for s in ['.imz', '.rels', '.psm', '.dcp', '.p7s', '.p7m']):
            return 5
        cat = attachment.category
        if cat in ['pdf', 'udf']:
            return 1
        if cat == 'image':
            return 2
        return 4

    def _add_attachment_item(self, parent, attachment: EYPAttachment, is_main: bool = False):
        item = QTreeWidgetItem(parent)
        item.setData(0, Qt.ItemDataRole.UserRole, attachment)

        category = attachment.category
        lower_name = attachment.name.lower()
        if lower_name.endswith(".eyp"):
            category = "eyp"
        if "ileti metni" in lower_name:
            category = "eml"

        category_info = FILE_CATEGORY_MAP.get(category, FILE_CATEGORY_MAP['generic'])
        icon_name, color, type_label = category_info

        item_widget = FileItemWidget(
            attachment=attachment,
            icon_name=icon_name,
            color=color,
            type_label=type_label,
            is_main=is_main,
        )
        self.tree.setItemWidget(item, 0, item_widget)
        return item

    def _on_item_clicked(self, item: QTreeWidgetItem, column: int):
        attachment = item.data(0, Qt.ItemDataRole.UserRole)
        if not attachment:
            return

        for i in range(self.tree.topLevelItemCount()):
            self._update_item_selection(self.tree.topLevelItem(i), item)

        if attachment.name.lower().endswith(".eyp"):
            if item.childCount() == 0:
                self._expand_eyp_package(item, attachment)
            item.setExpanded(not item.isExpanded())
            return

        self.file_clicked.emit(attachment)

    def _update_item_selection(self, item: QTreeWidgetItem, selected_item: QTreeWidgetItem):
        widget = self.tree.itemWidget(item, 0)
        if isinstance(widget, FileItemWidget):
            widget.set_selected(item == selected_item)
        for i in range(item.childCount()):
            self._update_item_selection(item.child(i), selected_item)

    def _expand_eyp_package(self, parent_item: QTreeWidgetItem, attachment: EYPAttachment):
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
        found_item = self._find_item_by_attachment(attachment)
        if found_item:
            self._on_item_clicked(found_item, 0)
        else:
            self.file_clicked.emit(attachment)

    def _find_item_by_attachment(self, attachment: EYPAttachment, parent_item=None) -> QTreeWidgetItem | None:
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
    """Kompakt 42 px dosya veya sanal bilgi satırı."""

    def __init__(
        self,
        attachment: EYPAttachment,
        icon_name: str,
        color: str,
        type_label: str,
        is_main: bool = False,
        is_virtual: bool = False,
        subtitle_override: str = "",
        subtitle_color: str = "",
        parent=None,
    ):
        super().__init__(parent)
        self.setObjectName("fileItemContainer")
        self.setFixedHeight(42)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(8, 3, 8, 3)
        layout.setSpacing(8)

        # İkon (18–20 px)
        icon_label = QLabel()
        icon_label.setFixedSize(20, 20)
        icon_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        asset_found = False
        if not is_virtual:
            try:
                if attachment.category == 'pdf':
                    pix = QPixmap(str(assets_dir() / "PDF_file_icon.svg.png"))
                    if not pix.isNull():
                        icon_label.setPixmap(pix.scaled(18, 18, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))
                        asset_found = True
                elif attachment.category == 'udf':
                    pix = QPixmap(str(assets_dir() / "UDF_file_icon.png"))
                    if not pix.isNull():
                        icon_label.setPixmap(pix.scaled(18, 18, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))
                        asset_found = True
            except Exception:
                pass

        if not asset_found:
            icon_label.setPixmap(get_pixmap(icon_name, color, 17))
        layout.addWidget(icon_label)

        # Metin grubu
        text_container = QWidget()
        text_container.setStyleSheet("background: transparent;")
        text_layout = QVBoxLayout(text_container)
        text_layout.setContentsMargins(0, 0, 0, 0)
        text_layout.setSpacing(1)

        display_name = attachment.name
        if is_main:
            if "ileti metni" in display_name.lower():
                display_name = "İleti Metni"
            elif not display_name.lower().endswith(".udf"):
                display_name = "Üst Yazı"

        colors = ThemeManager.instance().colors
        name_label = QLabel(display_name)
        name_label.setFont(QFont("Segoe UI", 9, QFont.Weight.DemiBold if (is_main or is_virtual) else QFont.Weight.Normal))
        name_label.setStyleSheet(f"color: {colors['TEXT_MAIN']}; background: transparent;")
        name_label.setToolTip(attachment.name)
        text_layout.addWidget(name_label)

        # Alt satır: Gerçek dosya boyutu (sanal öğede dosya boyutu gösterilmez!)
        if is_virtual:
            sub_text = subtitle_override
            sub_col = subtitle_color or colors["TEXT_MUTED"]
        else:
            sub_text = format_file_size(attachment.size_bytes)
            sub_col = colors["TEXT_MUTED"]

        if sub_text:
            sub_label = QLabel(sub_text)
            sub_label.setStyleSheet(f"color: {sub_col}; font-size: 11px; background: transparent;")
            text_layout.addWidget(sub_label)

        layout.addWidget(text_container, 1)

        if not is_virtual and attachment.hash_valid is True:
            badge = QLabel("✓")
            badge.setToolTip("SHA-512 dosya bütünlüğü doğrulandı")
            badge.setStyleSheet(f"color: {colors['SUCCESS']}; font-weight: 700; font-size: 11px; background: transparent;")
            layout.addWidget(badge)
        elif not is_virtual and attachment.hash_valid is False:
            badge = QLabel("!")
            badge.setToolTip("SHA-512 dosya bütünlüğü uyuşmazlığı")
            badge.setStyleSheet(f"color: {colors['ERROR']}; font-weight: 700; font-size: 11px; background: transparent;")
            layout.addWidget(badge)

        self.setToolTip(attachment.name if not is_virtual else f"{attachment.name} — {subtitle_override}")

    def set_selected(self, selected: bool):
        self.setProperty("selected", selected)
        self.style().unpolish(self)
        self.style().polish(self)
