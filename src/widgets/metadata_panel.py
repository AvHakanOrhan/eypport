"""
metadata_panel.py — Veri ve Keşif Paneli (Sol Panel)

EYP 2.0 standart alanları:
- GÖNDEREN: Kurum adı + DETSİS kodu
- BelgeId: UUID (kopyalanabilir)
- Sayı: Evrak sayısı (kopyalanabilir)
- Tarih: nihai_ustveri >> ustveri
- İvedilik rozeti
- Konu
- EKLER listesi (FileTree) — UDF özel etiketli
- ALICI: Kurum adı + DETSİS kodu
"""

from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QLabel, QHBoxLayout,
    QFrame, QPushButton, QScrollArea, QSizePolicy,
    QApplication, QToolTip, QDialog, QListWidget, QListWidgetItem,
    QDialogButtonBox, QAbstractItemView
)
from PySide6.QtCore import Signal, Qt
from PySide6.QtGui import QFont, QCursor

from ..core.models import EYPPackage
from ..utils.lucide_icons import get_icon
from ..utils.file_utils import format_eyp_date
from .file_tree import FileTree


class ReceiversDialog(QDialog):
    """Tüm alıcıları listeler."""
    def __init__(self, receivers: list[str], parent=None):
        super().__init__(parent)
        self.setWindowTitle("Dağıtım Listesi (Tüm Alıcılar)")
        self.setMinimumSize(500, 400)
        self.setModal(True)
        
        layout = QVBoxLayout(self)
        layout.setContentsMargins(15, 15, 15, 15)
        layout.setSpacing(10)
        
        header = QLabel(f"Bu pakette toplam {len(receivers)} alıcı bulunuyor:")
        header.setFont(QFont("Segoe UI", 10, QFont.Weight.Bold))
        header.setStyleSheet("color: #1E293B;")
        layout.addWidget(header)
        
        self.list_widget = QListWidget()
        self.list_widget.setObjectName("receiversList")
        self.list_widget.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.list_widget.setStyleSheet("""
            QListWidget {
                border: 1px solid #E2E8F0;
                border-radius: 8px;
                background-color: #FFFFFF;
                padding: 5px;
            }
            QListWidget::item {
                padding: 10px;
                border-bottom: 1px solid #F1F5F9;
                color: #334155;
            }
            QListWidget::item:selected {
                background-color: #EFF6FF;
                color: #1E40AF;
            }
        """)
        
        for r in receivers:
            item = QListWidgetItem(r)
            self.list_widget.addItem(item)
            
        layout.addWidget(self.list_widget)
        
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok)
        buttons.accepted.connect(self.accept)
        layout.addWidget(buttons)


class MetadataPanel(QWidget):
    """Sol panel — Paket metadata ve dosya listesi."""
    
    file_selected = Signal(object)  # EYPAttachment
    
    PANEL_WIDTH = 420
    
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("metadataPanel")
        self.setFixedWidth(self.PANEL_WIDTH)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Expanding)
        self._setup_ui()
    
    def _update_urgency_ui(self, urgency: str):
        """İvedilik durumuna göre badge stilini günceller."""
        text = urgency or "Normal"
        self.urgency_badge.setText(text.upper())
        self.urgency_badge.setVisible(True)
        
        # Stil belirle
        style_base = "padding: 2px 8px; border-radius: 4px; font-weight: bold; font-size: 10px; color: white;"
        
        lower_text = text.lower()
        if any(x in lower_text for x in ["acele", "ivedi", "çak ivedi", "ivedi", "acl", "ivd", "civ"]):
            color = "#F59E0B" # Amber (Normal acele)
            if "çok" in lower_text or "civ" in lower_text:
                color = "#DC2626" # Koyu Kırmızı (Çok ivedi)
            self.urgency_badge.setStyleSheet(f"{style_base} background-color: {color};")
        else:
            # Normal durumlar için gizleyelim veya gri yapalım
            # Kullanıcı her zaman görmek istemeyebilir, sadece önemliyse öne çıkaralım
            if lower_text == "normal":
                self.urgency_badge.setVisible(False)
            else:
                self.urgency_badge.setStyleSheet(f"{style_base} background-color: #94A3B8; color: #FFFFFF;")

    def _setup_ui(self):
        # Scroll area ile sarmalayalım (çok fazla metadata olabilir)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setObjectName("metadataScroll")
        
        inner = QWidget()
        layout = QVBoxLayout(inner)
        layout.setContentsMargins(10, 8, 10, 4)
        layout.setSpacing(4)
        
        # ═══════════════════════════════════════
        # METADATA BİLGİLERİ (Grup)
        # ═══════════════════════════════════════
        
        # 1. GÖNDEREN
        self.sender_label, _ = self._add_info_block(layout, "GÖNDEREN", "senderBox")

        # 2. ALICI
        self.receiver_label, self.more_alici_btn = self._add_info_block(
            layout, "ALICI", "receiverBox", is_more_btn=True
        )
        self.more_alici_btn.clicked.connect(self._show_receivers_dialog)
        
        # 3. KONU (Single box fix)
        konu_header = QLabel("KONU")
        konu_header.setObjectName("sectionHeader")
        layout.addWidget(konu_header)
        
        self.subject_label = QLabel("—")
        self.subject_label.setObjectName("subjectLabel")
        self.subject_label.setWordWrap(True)
        self.subject_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        layout.addWidget(self.subject_label)
        
        # 4. BELGE ID
        self.belge_id_value, self.copy_id_btn = self._add_info_block(
            layout, "BELGE ID", "belgeIdValue", is_copyable=True, is_horizontal=True
        )
        self.copy_id_btn.clicked.connect(self._copy_belge_id)
        
        # 5. TARİH ve İVEDİLİK (Aynı Satırda)
        tarih_row = QHBoxLayout()
        tarih_row.setSpacing(10)
        
        self.tarih_value, _ = self._add_info_block(
            tarih_row, "TARİH", "tarihValue", is_horizontal=True
        )
        
        self.urgency_badge = QLabel("NORMAL")
        self.urgency_badge.setObjectName("urgencyBadge")
        self.urgency_badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.urgency_badge.setFixedHeight(22)
        self.urgency_badge.setFont(QFont("Segoe UI", 9, QFont.Weight.Bold))
        self.urgency_badge.setVisible(False)
        tarih_row.addWidget(self.urgency_badge)
        
        layout.addLayout(tarih_row)

        # 6. SAYI
        self.sayi_value, self.copy_sayi_btn = self._add_info_block(
            layout, "SAYI", "sayiValue", is_copyable=True, is_horizontal=True
        )
        self.copy_sayi_btn.clicked.connect(self._copy_sayi)

        
        # ── Ayırıcı ──
        separator = QFrame()
        separator.setFrameShape(QFrame.Shape.HLine)
        separator.setObjectName("panelSeparator")
        layout.addWidget(separator)
        
        # ═══════════════════════════════════════
        # EKLER BÖLÜMÜ
        # .udf dosyalar kilit ikonu ile gösterilir
        # ═══════════════════════════════════════
        self.file_tree = FileTree()
        self.file_tree.file_clicked.connect(self.file_selected.emit)
        layout.addWidget(self.file_tree, 1)  # stretch=1 ile esnek
        
        # Scroll area'yı ana layout'a ekle
        scroll.setWidget(inner)
        
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.addWidget(scroll)
    
    def _add_info_block(self, parent_layout, label_text, object_name, is_copyable=False, is_horizontal=False, is_more_btn=False):
        """Uniform bir bilgi bloğu oluşturur: Etiket + Kutu (Değer)."""
        target_layout = parent_layout
        if is_horizontal:
            row_widget = QWidget()
            row_layout = QHBoxLayout(row_widget)
            row_layout.setContentsMargins(0, 0, 0, 0)
            row_layout.setSpacing(10)
            
            # Etiket (Yatay modda sonuna : eklenir)
            header = QLabel(f"{label_text} :")
            header.setObjectName(f"hdr_{object_name}")
            header.setFixedWidth(80) # Hizalama için sabit genişlik
            row_layout.addWidget(header)
            
            target_layout = row_layout
            parent_layout.addWidget(row_widget)
        else:
            # Dikey Etiket (Üstte Link/Buton desteği ile)
            header_row = QWidget()
            h_layout = QHBoxLayout(header_row)
            h_layout.setContentsMargins(0, 0, 0, 0)
            h_layout.setSpacing(4)
            
            header = QLabel(label_text)
            header.setObjectName(f"hdr_{object_name}")
            header.setProperty("is_section_header", True) # CSS için alternatif Selector
            h_layout.addWidget(header)
            
            more_btn = None
            if is_more_btn:
                h_layout.addStretch()
                more_btn = QPushButton("")
                more_btn.setObjectName("moreLinkButton")
                more_btn.setCursor(Qt.CursorShape.PointingHandCursor)
                more_btn.setFixedHeight(18)
                more_btn.setVisible(False)
                # Link stili
                more_btn.setStyleSheet("""
                    QPushButton { 
                        color: #2563EB; border: none; background: transparent; 
                        font-size: 10px; font-weight: bold; text-decoration: underline;
                    }
                    QPushButton:hover { color: #1D4ED8; }
                """)
                h_layout.addWidget(more_btn)

            parent_layout.addWidget(header_row)
        
        # Değer Kutusu
        container = QFrame()
        container.setObjectName("infoValueBox")
        container_layout = QHBoxLayout(container)
        container_layout.setContentsMargins(6, 4, 6, 4)
        container_layout.setSpacing(4)
        
        value_label = QLabel("—")
        value_label.setObjectName(object_name)
        value_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        container_layout.addWidget(value_label, 1)
        
        action_btn = None
        if is_copyable:
            action_btn = QPushButton()
            action_btn.setIcon(get_icon("copy", "#94A3B8", 12))
            action_btn.setFixedSize(18, 18)
            action_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            action_btn.setObjectName("copyButton")
            container_layout.addWidget(action_btn)
        
        target_layout.addWidget(container)
        
        # more_btn dikey modda header_row içindedir, is_more_btn ise onu döndür
        if is_more_btn:
             return value_label, more_btn
             
        return value_label, action_btn
    
    def update_data(self, package: EYPPackage):
        """Paket verileriyle metadata panelini günceller."""
        meta = package.metadata
        
        # ── Gönderen ve Alıcı ──
        self.sender_label.setText(meta.sender or "—")
        self.receiver_label.setText(meta.receiver or "—")
        
        # Çoklu alıcı kontrolü
        self._current_receivers = meta.receivers
        if len(meta.receivers) > 1:
            self.more_alici_btn.setText(f"+{len(meta.receivers) - 1} alıcı daha")
            self.more_alici_btn.setVisible(True)
        else:
            self.more_alici_btn.setVisible(False)
        
        # ── Belge ID, Sayı ve Tarih ──
        self.belge_id_value.setText(meta.document_id or "—")
        self.sayi_value.setText(meta.document_no or "—")
        
        # Tarih formatlama
        self.tarih_value.setText(format_eyp_date(meta.date))
        
        # ── Dinamik Etiket Güncellemesi (EYP vs KEP) ──
        hdr_sender = self.findChild(QLabel, "hdr_senderBox")
        hdr_receiver = self.findChild(QLabel, "hdr_receiverBox")
        hdr_belge_id = self.findChild(QLabel, "hdr_belgeIdValue")
        hdr_sayi = self.findChild(QLabel, "hdr_sayiValue")
        
        if package.package_type == "kep":
            if hdr_sender: hdr_sender.setText("KİMDEN (FROM)")
            if hdr_receiver: hdr_receiver.setText("KİME (TO)")
            if hdr_belge_id: hdr_belge_id.setText("İLETİ ID :")
            # KEP'te urgency genelde olmaz
            meta.urgency = ""
        else:
            if hdr_sender: hdr_sender.setText("GÖNDEREN")
            if hdr_receiver: hdr_receiver.setText("ALICI")
            if hdr_belge_id: hdr_belge_id.setText("BELGE ID :")
        # ── İvedilik (Urgency) UI ──
        self._update_urgency_ui(meta.urgency)
        
        # ── Konu ──
        if meta.subject:
            self.subject_label.setText(meta.subject)
            self.subject_label.setVisible(True)
        else:
            self.subject_label.setText("—")
            self.subject_label.setVisible(True)
        
        # ── Dosya listesi (Ekler) ──
        self.file_tree.update_files(package)
        
        # ── Alıcı (Evrakın ulaştığı makam/kişi) ──
        self.receiver_label.setText(meta.receiver or "—")
    
    def clear_data(self):
        """Paneli temizler."""
        self.sender_label.setText("—")
        self.receiver_label.setText("—")
        self.more_alici_btn.setVisible(False)
        self._current_receivers = []
        self.belge_id_value.setText("—")
        self.sayi_value.setText("—")
        self.tarih_value.setText("—")
        self.urgency_badge.setVisible(False)
        self.subject_label.setText("—")
        self.file_tree.clear_files()
    
    def _show_receivers_dialog(self):
        """Tüm alıcıları gösteren dialogu açar."""
        if hasattr(self, '_current_receivers') and self._current_receivers:
            dialog = ReceiversDialog(self._current_receivers, self)
            dialog.exec()
    
    def _copy_belge_id(self):
        """Belge ID'yi panoya kopyalar."""
        text = self.belge_id_value.text()
        if text and text != "—":
            clipboard = QApplication.clipboard()
            clipboard.setText(text)
            self.copy_id_btn.setToolTip("Kopyalandi!")
    
    def _copy_sayi(self):
        """Sayı numarasını panoya kopyalar."""
        text = self.sayi_value.text()
        if text and text != "—":
            clipboard = QApplication.clipboard()
            clipboard.setText(text)
            self.copy_sayi_btn.setToolTip("Kopyalandi!")
