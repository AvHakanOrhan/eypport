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
    QApplication, QToolTip
)
from PySide6.QtCore import Signal, Qt
from PySide6.QtGui import QFont, QCursor

from ..core.models import EYPPackage
from ..utils.lucide_icons import get_icon
from .file_tree import FileTree


class MetadataPanel(QWidget):
    """Sol panel — Paket metadata ve dosya listesi."""
    
    file_selected = Signal(object)  # EYPAttachment
    
    PANEL_WIDTH = 300
    
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("metadataPanel")
        self.setFixedWidth(self.PANEL_WIDTH)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Expanding)
        self._setup_ui()
    
    def _setup_ui(self):
        # Scroll area ile sarmalayalım (çok fazla metadata olabilir)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setObjectName("metadataScroll")
        
        inner = QWidget()
        layout = QVBoxLayout(inner)
        layout.setContentsMargins(12, 12, 12, 8)
        layout.setSpacing(6)
        
        # ═══════════════════════════════════════
        # GÖNDEREN BÖLÜMÜ (Gönderici Kurum)
        # ═══════════════════════════════════════
        gonderilen_header = self._create_section_header("GÖNDEREN")
        layout.addWidget(gonderilen_header)
        
        # Gönderen makam kutusu
        self.sender_label = QLabel("—")
        self.sender_label.setObjectName("senderBox")
        self.sender_label.setWordWrap(True)
        font_sender = QFont("Segoe UI", 12, QFont.Weight.DemiBold)
        self.sender_label.setFont(font_sender)
        self.sender_label.setMinimumHeight(36)
        layout.addWidget(self.sender_label)
        
        # Gönderici DETSİS kodu
        self.sender_detsis_label = QLabel("")
        self.sender_detsis_label.setObjectName("detsisLabel")
        self.sender_detsis_label.setFont(QFont("Consolas", 8))
        self.sender_detsis_label.setVisible(False)
        layout.addWidget(self.sender_detsis_label)
        
        # ── Belge ID (UUID) — Kopyalanabilir ──
        belge_id_row = QHBoxLayout()
        belge_id_header = QLabel("Belge ID")
        belge_id_header.setObjectName("infoLabel")
        belge_id_header.setFont(QFont("Segoe UI", 8, QFont.Weight.Bold))
        belge_id_header.setFixedWidth(55)
        belge_id_row.addWidget(belge_id_header)
        
        self.belge_id_value = QLabel("—")
        self.belge_id_value.setObjectName("belgeIdValue")
        self.belge_id_value.setFont(QFont("Consolas", 8))
        self.belge_id_value.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.belge_id_value.setWordWrap(True)
        belge_id_row.addWidget(self.belge_id_value, 1)
        
        self.copy_id_btn = QPushButton()
        self.copy_id_btn.setIcon(get_icon("copy", "#94A3B8", 12))
        self.copy_id_btn.setFixedSize(20, 20)
        self.copy_id_btn.setToolTip("Belge ID kopyala")
        self.copy_id_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.copy_id_btn.setObjectName("copyButton")
        self.copy_id_btn.clicked.connect(self._copy_belge_id)
        belge_id_row.addWidget(self.copy_id_btn)
        
        layout.addLayout(belge_id_row)
        
        # ── Sayı satırı (Evrak Sayısı — Kopyalanabilir) ──
        sayi_row = QHBoxLayout()
        sayi_label = QLabel("Sayı")
        sayi_label.setObjectName("infoLabel")
        sayi_label.setFont(QFont("Segoe UI", 10, QFont.Weight.Bold))
        sayi_label.setFixedWidth(55)
        sayi_row.addWidget(sayi_label)
        
        self.sayi_value = QLabel("—")
        self.sayi_value.setObjectName("infoValue")
        self.sayi_value.setFont(QFont("Segoe UI", 11))
        self.sayi_value.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        sayi_row.addWidget(self.sayi_value, 1)
        
        self.copy_sayi_btn = QPushButton()
        self.copy_sayi_btn.setIcon(get_icon("copy", "#94A3B8", 12))
        self.copy_sayi_btn.setFixedSize(20, 20)
        self.copy_sayi_btn.setToolTip("Sayiyi kopyala")
        self.copy_sayi_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.copy_sayi_btn.setObjectName("copyButton")
        self.copy_sayi_btn.clicked.connect(self._copy_sayi)
        sayi_row.addWidget(self.copy_sayi_btn)
        
        layout.addLayout(sayi_row)
        
        # ── Tarih satırı ──
        tarih_row = QHBoxLayout()
        tarih_label = QLabel("Tarih")
        tarih_label.setObjectName("infoLabel")
        tarih_label.setFont(QFont("Segoe UI", 10, QFont.Weight.Bold))
        tarih_label.setFixedWidth(55)
        tarih_row.addWidget(tarih_label)
        
        self.tarih_value = QLabel("—")
        self.tarih_value.setObjectName("infoValue")
        self.tarih_value.setFont(QFont("Segoe UI", 11))
        tarih_row.addWidget(self.tarih_value, 1)
        tarih_row.addSpacing(20)  # Kopyala butonu ile hizalama
        
        layout.addLayout(tarih_row)
        
        # ── İvedilik rozeti ──
        self.urgency_badge = QLabel("NORMAL")
        self.urgency_badge.setObjectName("urgencyBadge")
        self.urgency_badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.urgency_badge.setFixedHeight(22)
        self.urgency_badge.setFont(QFont("Segoe UI", 8, QFont.Weight.Bold))
        self.urgency_badge.setVisible(False)  # Sadece Acele/Günlü durumda göster
        layout.addWidget(self.urgency_badge)
        
        # ── Konu ──
        self.subject_label = QLabel("")
        self.subject_label.setObjectName("subjectLabel")
        self.subject_label.setWordWrap(True)
        self.subject_label.setFont(QFont("Segoe UI", 9))
        self.subject_label.setVisible(False)
        layout.addWidget(self.subject_label)
        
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
        
        # ── Ayırıcı ──
        separator2 = QFrame()
        separator2.setFrameShape(QFrame.Shape.HLine)
        separator2.setObjectName("panelSeparator")
        layout.addWidget(separator2)
        
        # ═══════════════════════════════════════
        # ALICI BÖLÜMÜ
        # ═══════════════════════════════════════
        alici_header = self._create_section_header("Evrakı Gönderen")
        layout.addWidget(alici_header)
        
        self.receiver_label = QLabel("—")
        self.receiver_label.setObjectName("receiverBox")
        self.receiver_label.setWordWrap(True)
        self.receiver_label.setFont(QFont("Segoe UI", 10))
        layout.addWidget(self.receiver_label)
        
        # Alıcı DETSİS kodu
        self.receiver_detsis_label = QLabel("")
        self.receiver_detsis_label.setObjectName("detsisLabel")
        self.receiver_detsis_label.setFont(QFont("Consolas", 8))
        self.receiver_detsis_label.setVisible(False)
        layout.addWidget(self.receiver_detsis_label)
        
        # Scroll area'yı ana layout'a ekle
        scroll.setWidget(inner)
        
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.addWidget(scroll)
    
    def _create_section_header(self, text: str) -> QLabel:
        """Bölüm başlığı oluşturur."""
        label = QLabel(text)
        label.setObjectName("sectionHeader")
        label.setFont(QFont("Segoe UI", 9, QFont.Weight.Bold))
        label.setFixedHeight(22)
        return label
    
    def update_data(self, package: EYPPackage):
        """Paket verileriyle metadata panelini günceller."""
        meta = package.metadata
        
        # ── Gönderen (resimde üstte) ──
        # Alici kurum bilgisi gönderilen kurumu temsil eder
        self.sender_label.setText(meta.receiver or "—")
        
        # Gönderen DETSİS
        if meta.receiver_detsis:
            self.sender_detsis_label.setText(f"DETSİS: {meta.receiver_detsis}")
            self.sender_detsis_label.setVisible(True)
        else:
            self.sender_detsis_label.setVisible(False)
        
        # ── Belge ID (UUID) ──
        if meta.document_id:
            self.belge_id_value.setText(meta.document_id)
        else:
            self.belge_id_value.setText("—")
        
        # ── Sayı ve Tarih ──
        self.sayi_value.setText(meta.document_no or "—")
        self.tarih_value.setText(meta.date or "—")
        
        # ── İvedilik ──
        urgency = meta.urgency.lower() if meta.urgency else "normal"
        if "acele" in urgency:
            self.urgency_badge.setText("ACELE")
            self.urgency_badge.setStyleSheet(
                "background-color: #FEE2E2; color: #DC2626; "
                "border-radius: 4px; padding: 2px 8px;"
            )
            self.urgency_badge.setVisible(True)
        elif "gunlu" in urgency or "günlü" in urgency:
            self.urgency_badge.setText("GUNLU")
            self.urgency_badge.setStyleSheet(
                "background-color: #FEF3C7; color: #D97706; "
                "border-radius: 4px; padding: 2px 8px;"
            )
            self.urgency_badge.setVisible(True)
        else:
            self.urgency_badge.setVisible(False)
        
        # ── Konu ──
        if meta.subject:
            self.subject_label.setText(f"Konu: {meta.subject}")
            self.subject_label.setVisible(True)
        else:
            self.subject_label.setVisible(False)
        
        # ── Dosya listesi (Ekler) ──
        self.file_tree.update_files(package)
        
        # ── Evrakı Gönderen (gönderici kurum) ──
        self.receiver_label.setText(meta.sender or "—")
        
        # Gönderici DETSİS
        if meta.sender_detsis:
            self.receiver_detsis_label.setText(f"DETSİS: {meta.sender_detsis}")
            self.receiver_detsis_label.setVisible(True)
        else:
            self.receiver_detsis_label.setVisible(False)
    
    def clear_data(self):
        """Paneli temizler."""
        self.sender_label.setText("—")
        self.sender_detsis_label.setVisible(False)
        self.belge_id_value.setText("—")
        self.sayi_value.setText("—")
        self.tarih_value.setText("—")
        self.urgency_badge.setVisible(False)
        self.subject_label.setVisible(False)
        self.file_tree.clear_files()
        self.receiver_label.setText("—")
        self.receiver_detsis_label.setVisible(False)
    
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
