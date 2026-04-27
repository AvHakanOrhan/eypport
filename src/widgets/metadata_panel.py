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
    QDialogButtonBox, QAbstractItemView, QGridLayout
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
    
    PANEL_WIDTH = 460
    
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
        style_base = "padding: 3px 10px; border-radius: 5px; font-weight: bold; font-size: 10px; color: white;"
        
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
        # Ana widget için layout oluşturalım
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(0, 0, 0, 0)
        
        # Scroll area ile sarmalayalım
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setObjectName("metadataScroll")
        
        inner = QWidget()
        layout = QVBoxLayout(inner)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(8)
        
        # ═══════════════════════════════════════
        # CARD 1: TARAFLAR & KONU
        # ═══════════════════════════════════════
        taraflar_layout = QVBoxLayout()
        taraflar_layout.setSpacing(6)
        
        # 1. GÖNDEREN
        self.sender_label, _ = self._add_info_block(taraflar_layout, "GÖNDEREN", "senderBox")

        # 2. ALICI
        self.receiver_label, self.more_alici_btn = self._add_info_block(
            taraflar_layout, "ALICI", "receiverBox", is_more_btn=True
        )
        self.more_alici_btn.clicked.connect(self._show_receivers_dialog)
        
        # 3. KONU
        konu_header = QLabel("KONU")
        konu_header.setObjectName("sectionHeader")
        taraflar_layout.addWidget(konu_header)
        
        self.subject_label = QLabel("—")
        self.subject_label.setObjectName("subjectLabel")
        self.subject_label.setWordWrap(True)
        self.subject_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        taraflar_layout.addWidget(self.subject_label)
        
        layout.addWidget(self._create_card("TARAFLAR & KONU", taraflar_layout))
        
        # ═══════════════════════════════════════
        # CARD 2: BELGE KİMLİĞİ
        # ═══════════════════════════════════════
        kimlik_widget = QWidget()
        kimlik_grid = QGridLayout(kimlik_widget)
        kimlik_grid.setContentsMargins(0, 0, 0, 0)
        kimlik_grid.setHorizontalSpacing(10)
        kimlik_grid.setVerticalSpacing(8)
        
        # 4. İLETİ ID
        self.hdr_id = QLabel("İLETİ ID :")
        self.hdr_id.setObjectName("hdr_belgeIdValue")
        self.hdr_id.setFixedWidth(100)
        kimlik_grid.addWidget(self.hdr_id, 0, 0)
        
        self.belge_id_value, self.copy_id_btn = self._add_info_block_to_grid(
            kimlik_grid, 0, 1, "belgeIdValue", is_copyable=True
        )
        self.copy_id_btn.clicked.connect(self._copy_belge_id)
        
        # 5. TARİH
        self.hdr_tarih = QLabel("TARİH :")
        self.hdr_tarih.setObjectName("hdr_tarihValue")
        self.hdr_tarih.setFixedWidth(100)
        kimlik_grid.addWidget(self.hdr_tarih, 1, 0)
        
        self.tarih_value, _ = self._add_info_block_to_grid(
            kimlik_grid, 1, 1, "tarihValue"
        )
        
        # İvedilik Rozeti (3. Sütun)
        self.urgency_badge = QLabel("NORMAL")
        self.urgency_badge.setObjectName("urgencyBadge")
        self.urgency_badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.urgency_badge.setFixedHeight(24)
        self.urgency_badge.setFixedWidth(80)
        self.urgency_badge.setFont(QFont("Segoe UI", 9, QFont.Weight.Bold))
        self.urgency_badge.setVisible(False)
        kimlik_grid.addWidget(self.urgency_badge, 1, 2)
        
        # 6. SAYI
        self.hdr_sayi = QLabel("SAYI :")
        self.hdr_sayi.setObjectName("hdr_sayiValue")
        self.hdr_sayi.setFixedWidth(100)
        kimlik_grid.addWidget(self.hdr_sayi, 2, 0)
        
        self.sayi_value, self.copy_sayi_btn = self._add_info_block_to_grid(
            kimlik_grid, 2, 1, "sayiValue", is_copyable=True
        )
        self.copy_sayi_btn.clicked.connect(self._copy_sayi)
        
        kimlik_grid.setColumnStretch(1, 1)
        layout.addWidget(self._create_card("BELGE KİMLİĞİ", kimlik_widget))
        
        # ═══════════════════════════════════════
        # CARD 3: EKLER
        # ═══════════════════════════════════════
        ekler_layout = QVBoxLayout()
        ekler_layout.setContentsMargins(0, 0, 0, 0)
        
        self.file_tree = FileTree()
        self.file_tree.file_clicked.connect(self.file_selected.emit)
        ekler_layout.addWidget(self.file_tree)
        
        self.ekler_card = self._create_card("EKLER", ekler_layout)
        layout.addWidget(self.ekler_card, 1)
        
        # Scroll area'yı ana layout'a ekle
        scroll.setWidget(inner)
        self.layout().addWidget(scroll)

    def _add_info_block_to_grid(self, grid: QGridLayout, row: int, col: int, object_name: str, is_copyable=False):
        """Grid içine bilgi bloğu ekler (Sabit Boyutlu - UDF Standartı)."""
        container = QFrame()
        container.setObjectName("infoValueBox")
        # UDF'deki o toplu görünüm için sabit genişlik
        container.setFixedWidth(320)
        
        container_layout = QHBoxLayout(container)
        container_layout.setContentsMargins(8, 4, 8, 4)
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
            
        grid.addWidget(container, row, col)
        return value_label, action_btn

    def _create_card(self, title: str, content) -> QFrame:
        """İçeriği beyaz bir kart içine sarmalar (Başlık kaldırıldı)."""
        card = QFrame()
        card.setObjectName("metadataCard")
        
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(10, 8, 10, 8)
        card_layout.setSpacing(2)
        
        # İçerik widget veya layout ise ekle
        from PySide6.QtWidgets import QLayout
        if isinstance(content, QLayout):
            card_layout.addLayout(content)
        elif isinstance(content, QWidget):
            # Widget ise bir layout içine alıp ekleyelim veya doğrudan ekleyelim
            inner_layout = QVBoxLayout()
            inner_layout.setContentsMargins(0, 0, 0, 0)
            inner_layout.addWidget(content)
            card_layout.addLayout(inner_layout)
        
        return card
    
    def _add_info_block(self, parent_layout, label_text, object_name, is_copyable=False, is_horizontal=False, is_more_btn=False):
        """Uniform bir bilgi bloğu oluşturur: Etiket + Kutu (Değer)."""
        target_layout = parent_layout
        if is_horizontal:
            row_widget = QWidget()
            row_layout = QHBoxLayout(row_widget)
            row_layout.setContentsMargins(0, 0, 0, 0)
            row_layout.setSpacing(8)
            
            # Etiket (Yatay modda sonuna : eklenir)
            header = QLabel(f"{label_text} :")
            header.setObjectName(f"hdr_{object_name}")
            header.setFixedWidth(100) # Hizalama için genişletildi
            row_layout.addWidget(header)
            
            # Referansları saklayalım
            if "sender" in object_name: self.hdr_sender = header
            elif "receiver" in object_name: self.hdr_receiver = header
            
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
        container_layout.setContentsMargins(8, 4, 8, 4)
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
        
        # ── Dinamik Etiket Güncellemesi (Standartlaştırıldı) ──
        # Not: self.hdr_sender, self.hdr_receiver ve self.hdr_id artık doğrudan referanslıdır
        if hasattr(self, 'hdr_sender') and self.hdr_sender: self.hdr_sender.setText("GÖNDEREN")
        if hasattr(self, 'hdr_receiver') and self.hdr_receiver: self.hdr_receiver.setText("ALICI")
        if hasattr(self, 'hdr_id') and self.hdr_id: self.hdr_id.setText("İLETİ ID :")
        
        if package.package_type == "kep":
            # KEP'te urgency genelde olmaz
            meta.urgency = ""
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
