"""
metadata_panel.py — Kompakt Sol Yazışma Bilgileri ve Belgeler Paneli

TIF PORT tasarım standardı:
- Varsayılan genişlik 290 px, daraltılabilir ve yeniden boyutlandırılabilir
- Büyük kartlar ve giriş kutusu görünümleri kaldırıldı
- Salt okunur, seçilebilir, kopyalanabilir kompakt yazışma alanları
- Belge türüne göre uygulanabilir olmayan alanlar gizlenir
- Alt bölümde Belgeler ve Ekler listesi (FileTree)
"""

import re

from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QLabel, QHBoxLayout,
    QFrame, QPushButton, QScrollArea, QSizePolicy,
    QApplication, QDialog, QListWidget, QListWidgetItem,
    QAbstractItemView, QToolButton
)
from PySide6.QtCore import Signal, Qt, QSize, QTimer
from PySide6.QtGui import QFont

from ..core.models import EYPPackage
from ..utils.lucide_icons import get_icon
from ..utils.file_utils import format_eyp_date
from ..utils.theme_manager import ThemeManager
from .file_tree import FileTree


class ReceiversDialog(QDialog):
    """Tüm alıcıları (Dağıtım Listesi) gösteren tema uyumlu diyalog."""

    def __init__(self, receivers: list[str], parent=None):
        super().__init__(parent)
        self.setWindowTitle("EYP Port — Dağıtım Listesi")
        self.setMinimumSize(480, 360)
        self.setModal(True)

        c = ThemeManager.instance().colors
        self.setStyleSheet(f"""
            QDialog {{
                background-color: {c['BG_MAIN']};
            }}
            QListWidget {{
                border: 1px solid {c['BORDER']};
                border-radius: 6px;
                background-color: {c['BG_CARD']};
                padding: 4px;
            }}
            QListWidget::item {{
                padding: 8px 10px;
                border-bottom: 1px solid {c['BORDER']};
                color: {c['TEXT_MAIN']};
            }}
            QListWidget::item:selected {{
                background-color: {c['BG_SELECTED']};
                color: {c['TEXT_MAIN']};
            }}
            QPushButton {{
                background-color: {c['ACCENT']};
                color: #FFFFFF;
                border: none;
                border-radius: 6px;
                padding: 6px 18px;
                font-weight: 600;
            }}
            QPushButton:hover {{
                background-color: {c['ACCENT_HOVER']};
            }}
        """)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(10)

        header = QLabel(f"Dağıtım Listesi ({len(receivers)} alıcı)")
        header.setFont(QFont("Segoe UI", 10, QFont.Weight.Bold))
        header.setStyleSheet(f"color: {c['NAVY']};")
        layout.addWidget(header)

        self.list_widget = QListWidget()
        self.list_widget.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        for r in receivers:
            self.list_widget.addItem(QListWidgetItem(r))
        layout.addWidget(self.list_widget)

        btn_layout = QHBoxLayout()
        btn_layout.addStretch()
        ok_btn = QPushButton("Kapat")
        ok_btn.setFixedWidth(92)
        ok_btn.clicked.connect(self.accept)
        btn_layout.addWidget(ok_btn)
        layout.addLayout(btn_layout)


COURT_KEYWORDS = (
    "mahkeme",
    "hukuk dairesi",
    "ceza dairesi",
    "dava dairesi",
    "sulh ceza",
    "ağır ceza",
    "asliye",
    "icra dairesi",
    "icra müdürlüğü",
    "başsavcılı",
    "yargıtay",
    "danıştay",
)


def _format_court_subject_and_doc_no(sender: str, subject: str, doc_no: str) -> tuple[str, str]:
    """
    Mahkemeden gelen UYAP EYP paketlerinde:
      'Maçka Asliye Hukuk Mahkemesi [2025/139] [Maçka Asliye Hukuk Mahkemesi-500334...-0-2025/139]'
    gibi çift mahkeme adlı ve köşeli parantezli konu metnini temizler:
      - Konu: yalnızca Mahkeme adı ('Maçka Asliye Hukuk Mahkemesi')
      - Sayı: ayrıştırılan dosya numarası ('2025/139') (Sayı boşsa)
    """
    combined = f"{sender} {subject}".casefold()
    is_court = any(kw in combined for kw in COURT_KEYWORDS)
    if not is_court or not subject:
        return subject, doc_no

    extracted_no = ""
    # 1. Önce [2025/139] veya [2025/139 Esas] biçimindeki dosya numarasını ara
    m_bracket = re.search(r"\[\s*(\d{4}\s*/\s*\d+(?:\s+[A-Za-zÇĞİÖŞÜçğıöşü\.]+)?)\s*\]", subject)
    if m_bracket:
        extracted_no = re.sub(r"\s*/\s*", "/", m_bracket.group(1).strip())
    else:
        # 2. [Mahkeme-500334...-0-2025/139] içindeki sondaki dosya numarasını ara
        m_tail = re.search(r"-\s*(\d{4}\s*/\s*\d+)\s*\]", subject)
        if m_tail:
            extracted_no = re.sub(r"\s*/\s*", "/", m_tail.group(1).strip())

    # Yalnızca UYAP köşeli parantezli mahkeme biçimi varsa veya çift mahkeme adı içeriyorsa sadeleştir
    has_brackets = "[" in subject and "]" in subject
    if has_brackets:
        clean_subject = re.sub(r"\s*\[[^\]]*\]", "", subject).strip(" -–—:;")
        # Köşeli parantezler kalkınca metin boş kaldıysa gönderen (mahkeme) adını veya parantez içi mahkeme adını al
        if not clean_subject:
            m_inner = re.search(r"\[\s*([^\[\]-]+?)\s*-\s*\d+", subject)
            clean_subject = (m_inner.group(1).strip() if m_inner else sender) or subject
        # Çift mahkeme adı tekrarını temizle (örn. "X Mahkemesi - X Mahkemesi")
        parts = [p.strip() for p in re.split(r"\s*[-–—|/]\s*", clean_subject) if p.strip()]
        if len(parts) >= 2 and parts[0].casefold() == parts[1].casefold():
            clean_subject = parts[0]
        subject = clean_subject

    if extracted_no and not doc_no:
        doc_no = extracted_no

    return subject, doc_no


URGENCY_CODE_MAP = {
    "nrm": ("Normal", "neutral"),
    "normal": ("Normal", "neutral"),
    "gnl": ("Günlüdür", "warn"),
    "gunludur": ("Günlüdür", "warn"),
    "günlüdür": ("Günlüdür", "warn"),
    "acl": ("Acele", "warn"),
    "acele": ("Acele", "warn"),
    "ivd": ("İvedi", "warn"),
    "ivedi": ("İvedi", "warn"),
    "i̇vedi": ("İvedi", "warn"),
    "civ": ("Çok İvedi", "error"),
    "cokivd": ("Çok İvedi", "error"),
    "cok ivedi": ("Çok İvedi", "error"),
    "çok ivedi": ("Çok İvedi", "error"),
    "çok acele": ("Çok Acele", "error"),
}


class MetadataPanel(QWidget):
    """Sol panel — Kompakt Bilgi Kutuları (Yazışma Bilgileri) + Belgeler ve Ekler."""

    file_selected = Signal(object)  # EYPAttachment
    collapse_requested = Signal()

    DEFAULT_WIDTH = 290

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("metadataPanel")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setMinimumWidth(230)
        self.setMaximumWidth(460)
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Expanding)
        self._current_receivers: list[str] = []
        self._urgency_level: str = "neutral"
        self._setup_ui()

    def _setup_ui(self):
        c = ThemeManager.instance().colors

        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(0)

        # ── Üst Panel Başlığı + Daraltma Butonu ──
        header_bar = QFrame()
        header_bar.setObjectName("panelTopHeader")
        header_bar.setFixedHeight(34)
        h_layout = QHBoxLayout(header_bar)
        h_layout.setContentsMargins(12, 0, 6, 0)
        h_layout.setSpacing(4)

        self.panel_title = QLabel("Yazışma Bilgileri")
        self.panel_title.setObjectName("panelHeaderTitle")
        h_layout.addWidget(self.panel_title)
        h_layout.addStretch()

        self.btn_collapse = QToolButton()
        self.btn_collapse.setObjectName("toolbarIconBtn")
        self.btn_collapse.setFixedSize(24, 24)
        self.btn_collapse.setIcon(get_icon("chevron-left", c["TEXT_MUTED"], 14))
        self.btn_collapse.setIconSize(QSize(14, 14))
        self.btn_collapse.setToolTip("Paneli Daralt")
        self.btn_collapse.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_collapse.clicked.connect(self.collapse_requested.emit)
        h_layout.addWidget(self.btn_collapse)

        main_layout.addWidget(header_bar)

        # ── Üstveri Bölümü (Kompakt Bilgi Kutuları) ──
        self.meta_scroll = QScrollArea()
        self.meta_scroll.setObjectName("metadataScroll")
        self.meta_scroll.setWidgetResizable(True)
        self.meta_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.meta_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.meta_scroll.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

        self.meta_container = QWidget()
        self.meta_container.setStyleSheet("background: transparent;")
        self._meta_layout = QVBoxLayout(self.meta_container)
        self._meta_layout.setContentsMargins(10, 8, 10, 8)
        self._meta_layout.setSpacing(6)

        # 1. Gönderen (tam genişlik, yarı kalın kurum adı)
        self.sender_block, self.sender_label, _, _ = self._create_info_card(
            "Gönderen", value_object_name="metaSenderValue"
        )
        self._meta_layout.addWidget(self.sender_block)

        # 2. Alıcı (tam genişlik + çoklu alıcı bağlantısı)
        self.receiver_block, self.receiver_label, self.more_alici_btn, _ = self._create_info_card(
            "Alıcı", with_more_button=True
        )
        self.more_alici_btn.clicked.connect(self._show_receivers_dialog)
        self._meta_layout.addWidget(self.receiver_block)

        # 3. Konu (tam genişlik)
        self.subject_block, self.subject_label, _, _ = self._create_info_card("Konu")
        self._meta_layout.addWidget(self.subject_block)

        # 4. Tarih ve Sayı (eşit genişlikte yan yana iki ayrı kutu)
        self.date_no_row = QWidget()
        self.date_no_row.setStyleSheet("background: transparent;")
        dn_layout = QHBoxLayout(self.date_no_row)
        dn_layout.setContentsMargins(0, 0, 0, 0)
        dn_layout.setSpacing(6)

        self.tarih_row, self.tarih_value, _, _ = self._create_info_card("Tarih")
        self.tarih_row.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        dn_layout.addWidget(self.tarih_row, 1)

        self.sayi_row, self.sayi_value, _, self.copy_sayi_btn = self._create_info_card("Sayı", copyable=True)
        self.sayi_row.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.copy_sayi_btn.setToolTip("Sayı Bilgisini Kopyala")
        self.copy_sayi_btn.clicked.connect(self._copy_sayi)
        dn_layout.addWidget(self.sayi_row, 1)

        self._meta_layout.addWidget(self.date_no_row)

        # 5. İleti ID (tam genişlik + kopyala)
        self.id_row, self.belge_id_value, _, self.copy_id_btn = self._create_info_card("İleti ID", copyable=True)
        self.copy_id_btn.setToolTip("İleti ID'yi Kopyala")
        self.copy_id_btn.clicked.connect(self._copy_belge_id)
        self._meta_layout.addWidget(self.id_row)

        # 6. İvedilik / Öncelik (NRM vb. paket kodlarının gerçek anlamıyla ayrı bilgi satırı)
        self.urgency_card = QFrame()
        self.urgency_card.setObjectName("metaInfoCard")
        self.urgency_card.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        u_layout = QHBoxLayout(self.urgency_card)
        u_layout.setContentsMargins(8, 7, 8, 7)
        u_layout.setSpacing(8)

        u_lbl = QLabel("İvedilik")
        u_lbl.setObjectName("metaFieldLabel")
        u_layout.addWidget(u_lbl)
        u_layout.addStretch()

        self.urgency_value = QLabel("Normal")
        self.urgency_value.setObjectName("metaRowValue")
        self.urgency_value.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        u_layout.addWidget(self.urgency_value)

        self.urgency_card.setVisible(False)
        self._meta_layout.addWidget(self.urgency_card)

        # Boş durum bildirimi (henüz dosya açılmadığında)
        self.empty_meta_label = QLabel("Bir paket veya belge açıldığında yazışma bilgileri burada görünür.")
        self.empty_meta_label.setObjectName("metaFieldLabel")
        self.empty_meta_label.setWordWrap(True)
        self._meta_layout.addWidget(self.empty_meta_label)

        self.meta_scroll.setWidget(self.meta_container)
        main_layout.addWidget(self.meta_scroll)

        # ── Bölüm Ayırıcısı ──
        self.section_divider = QFrame()
        self.section_divider.setObjectName("metaDivider")
        self.section_divider.setFixedHeight(1)
        main_layout.addWidget(self.section_divider)

        # ── Belgeler ve Ekler Paneli (mevcut tasarım korunur) ──
        self.file_tree = FileTree()
        self.file_tree.file_clicked.connect(self.file_selected.emit)
        main_layout.addWidget(self.file_tree, 1)

        # Başlangıçta boş durum
        self._set_meta_fields_visible(False)
        QTimer.singleShot(0, self._adjust_meta_height)

    def _create_info_card(
        self,
        title: str,
        with_more_button: bool = False,
        copyable: bool = False,
        value_object_name: str = "metaFieldValue",
    ):
        """Kompakt, salt okunur ve seçilebilir bilgi kutusu (#F8FAFC, 1px #E2E8F0, 8px iç boşluk)."""
        card = QFrame()
        card.setObjectName("metaInfoCard")
        card.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        card.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)

        layout = QVBoxLayout(card)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.setSpacing(2)

        hdr_row = QHBoxLayout()
        hdr_row.setContentsMargins(0, 0, 0, 0)
        hdr_row.setSpacing(4)

        lbl = QLabel(title)
        lbl.setObjectName("metaFieldLabel")
        hdr_row.addWidget(lbl)
        hdr_row.addStretch()

        more_btn = None
        if with_more_button:
            more_btn = QPushButton("")
            more_btn.setObjectName("moreLinkButton")
            more_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            more_btn.setVisible(False)
            hdr_row.addWidget(more_btn)

        copy_btn = None
        if copyable:
            c = ThemeManager.instance().colors
            copy_btn = QPushButton()
            copy_btn.setObjectName("copyButton")
            copy_btn.setIcon(get_icon("copy", c["TEXT_MUTED"], 13))
            copy_btn.setIconSize(QSize(13, 13))
            copy_btn.setFixedSize(18, 18)
            copy_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            copy_btn.setVisible(False)
            hdr_row.addWidget(copy_btn)

        layout.addLayout(hdr_row)

        val = QLabel("—")
        val.setObjectName(value_object_name)
        val.setWordWrap(True)
        val.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        layout.addWidget(val)

        return card, val, more_btn, copy_btn

    def _set_meta_fields_visible(self, has_data: bool):
        self.empty_meta_label.setVisible(not has_data)
        if not has_data:
            self.sender_block.setVisible(False)
            self.receiver_block.setVisible(False)
            self.subject_block.setVisible(False)
            self.date_no_row.setVisible(False)
            self.id_row.setVisible(False)
            self.urgency_card.setVisible(False)

    def _update_urgency_ui(self, urgency: str):
        """NRM gibi paket üst veri kodlarını gerçek Türkçe anlamlarıyla ayrı satırda gösterir."""
        raw = (urgency or "").strip()
        if not raw:
            self.urgency_card.setVisible(False)
            self._urgency_level = "neutral"
            return

        key = raw.lower()
        if key in URGENCY_CODE_MAP:
            label_text, level = URGENCY_CODE_MAP[key]
        else:
            label_text = raw
            if any(x in key for x in ("çok", "civ")):
                level = "error"
            elif any(x in key for x in ("acele", "ivedi", "acl", "ivd", "günlü", "gnl")):
                level = "warn"
            else:
                level = "neutral"

        self._urgency_level = level
        self.urgency_value.setText(label_text)
        self.urgency_value.setToolTip(f"{label_text} ({raw})" if raw.lower() != label_text.lower() else label_text)
        self._apply_urgency_color()
        self.urgency_card.setVisible(True)

    def _apply_urgency_color(self):
        c = ThemeManager.instance().colors
        if self._urgency_level == "error":
            col = c["ERROR"]
            weight = "600"
        elif self._urgency_level == "warn":
            col = c["WARN"]
            weight = "600"
        else:
            col = c["TEXT_MAIN"]
            weight = "500"
        self.urgency_value.setStyleSheet(
            f"color: {col}; font-size: 13px; font-weight: {weight}; background: transparent;"
        )

    def update_data(self, package: EYPPackage):
        """Paket verileriyle Yazışma Bilgileri kutularını günceller."""
        meta = package.metadata

        # Standalone UDF belgesinde yazışma üstverisi uygulanabilir değilse üst bölümü gizle
        is_udf = package.package_type == "udf"

        sender = (meta.sender or "").strip()
        receiver = (meta.receiver or "").strip()
        raw_subject = (meta.subject or "").strip()
        date_fmt = format_eyp_date(meta.date) if meta.date else ""
        if date_fmt == "—":
            date_fmt = ""
        doc_no = (meta.document_no or "").strip()
        if doc_no == "—":
            doc_no = ""
        doc_id = (meta.document_id or "").strip()
        if doc_id == "—":
            doc_id = ""

        # Mahkeme EYP paketlerinde çift mahkeme adını temizle ve dosya numarasını Sayı alanına ayır
        if package.package_type == "eyp":
            subject, doc_no = _format_court_subject_and_doc_no(sender, raw_subject, doc_no)
        else:
            subject = raw_subject

        self.meta_scroll.setVisible(not is_udf)
        self.section_divider.setVisible(not is_udf)

        if is_udf:
            self.panel_title.setText("Belge Paneli")
            self._set_meta_fields_visible(False)
            self.empty_meta_label.setVisible(False)
        else:
            self.panel_title.setText("Yazışma Bilgileri")
            self.empty_meta_label.setVisible(False)

            is_eyp = package.package_type == "eyp"

            # 1. Gönderen
            self.sender_block.setVisible(bool(sender) or is_eyp)
            self.sender_label.setText(sender or "—")
            self.sender_label.setToolTip(sender or "")

            # 2. Alıcı
            self.receiver_block.setVisible(bool(receiver) or is_eyp)
            self.receiver_label.setText(receiver or "—")
            self.receiver_label.setToolTip(receiver or "")

            self._current_receivers = meta.receivers or []
            if len(self._current_receivers) > 1:
                self.more_alici_btn.setText(f"+{len(self._current_receivers) - 1} alıcı")
                self.more_alici_btn.setVisible(True)
            else:
                self.more_alici_btn.setVisible(False)

            # 3. Konu
            self.subject_block.setVisible(bool(subject) or is_eyp)
            self.subject_label.setText(subject or "—")
            self.subject_label.setToolTip(raw_subject or subject or "")

            # 4. Tarih ve Sayı (yan yana eşit genişlikte iki kutu)
            show_tarih = bool(date_fmt) or is_eyp
            show_sayi = bool(doc_no) or is_eyp
            self.tarih_row.setVisible(show_tarih)
            self.tarih_value.setText(date_fmt or "—")
            self.tarih_value.setToolTip(date_fmt or "")

            self.sayi_row.setVisible(show_sayi)
            self.sayi_value.setText(doc_no or "—")
            self.sayi_value.setToolTip(doc_no or "")
            # Veri yoksa kopyala ikonunu gizle
            self.copy_sayi_btn.setVisible(bool(doc_no))

            self.date_no_row.setVisible(show_tarih or show_sayi)

            # 5. İleti ID (tam genişlik kutu)
            show_id = bool(doc_id) or is_eyp
            self.id_row.setVisible(show_id)
            self.belge_id_value.setText(doc_id or "—")
            self.belge_id_value.setToolTip(doc_id or "")
            # Veri yoksa kopyala ikonunu gizle
            self.copy_id_btn.setVisible(bool(doc_id))

            # 6. İvedilik / Öncelik (gerçek anlamıyla ayrı bilgi satırı)
            urgency = "" if package.package_type in ("kep", "eml") else (meta.urgency or "")
            self._update_urgency_ui(urgency)

        self.file_tree.update_files(package)
        self._adjust_meta_height()
        QTimer.singleShot(0, self._adjust_meta_height)

    def _adjust_meta_height(self):
        """Yazışma Bilgileri bölümünü içeriğin tam görüneceği kompakt yüksekliğe ayarlar."""
        if not self.meta_scroll.isVisible():
            return
        avail_w = self.meta_scroll.viewport().width()
        if avail_w < 160:
            avail_w = max(210, self.width() - 4)
        self.meta_container.setFixedWidth(avail_w)
        self._meta_layout.invalidate()
        self._meta_layout.activate()
        if self._meta_layout.hasHeightForWidth():
            needed_h = self._meta_layout.heightForWidth(avail_w)
        else:
            needed_h = self.meta_container.sizeHint().height()
        self.meta_container.setMinimumWidth(0)
        self.meta_container.setMaximumWidth(16777215)
        max_h = max(320, int(self.height() * 0.62)) if self.height() > 200 else 420
        target_h = max(48, min(needed_h + 6, max_h))
        self.meta_scroll.setMinimumHeight(target_h)
        self.meta_scroll.setMaximumHeight(target_h)
        self.meta_scroll.updateGeometry()
        if self.layout():
            self.layout().invalidate()
            self.layout().activate()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._adjust_meta_height()

    def clear_data(self):
        """Paneli başlangıç durumuna döndürür."""
        self.panel_title.setText("Yazışma Bilgileri")
        self._current_receivers = []
        self.more_alici_btn.setVisible(False)
        self.urgency_card.setVisible(False)
        self.copy_id_btn.setVisible(False)
        self.copy_sayi_btn.setVisible(False)
        self.meta_scroll.setVisible(True)
        self.section_divider.setVisible(True)
        self._set_meta_fields_visible(False)
        self.file_tree.clear_files()
        self._adjust_meta_height()

    def refresh_theme(self):
        """Tema değiştiğinde kopyala/daralt ikonlarını, ivedilik rengini ve belge listesini günceller."""
        c = ThemeManager.instance().colors
        self.btn_collapse.setIcon(get_icon("chevron-left", c["TEXT_MUTED"], 14))
        if self.copy_id_btn:
            self.copy_id_btn.setIcon(get_icon("copy", c["TEXT_MUTED"], 13))
        if self.copy_sayi_btn:
            self.copy_sayi_btn.setIcon(get_icon("copy", c["TEXT_MUTED"], 13))
        self._apply_urgency_color()
        self.file_tree.refresh_theme()

    def _show_receivers_dialog(self):
        if self._current_receivers:
            dialog = ReceiversDialog(self._current_receivers, self)
            dialog.exec()

    def _copy_belge_id(self):
        text = self.belge_id_value.text()
        if text and text != "—":
            clipboard = QApplication.clipboard()
            if clipboard:
                clipboard.setText(text)
                self.copy_id_btn.setToolTip("Kopyalandı!")
                from .toast_notification import show_success_toast
                show_success_toast(self, "İleti ID panoya kopyalandı.")
                QTimer.singleShot(1500, self, lambda: self.copy_id_btn.setToolTip("İleti ID'yi Kopyala"))

    def _copy_sayi(self):
        text = self.sayi_value.text()
        if text and text != "—":
            clipboard = QApplication.clipboard()
            if clipboard:
                clipboard.setText(text)
                self.copy_sayi_btn.setToolTip("Kopyalandı!")
                from .toast_notification import show_success_toast
                show_success_toast(self, "Sayı bilgisi panoya kopyalandı.")
                QTimer.singleShot(1500, self, lambda: self.copy_sayi_btn.setToolTip("Sayı Bilgisini Kopyala"))
