"""
welcome_panel.py — Karşılama Ekranı (Purus / TIF Port Tasarım Standardı)

Açık belge yokken tam genişlikte görünen modern karşılama ekranı:
- Kompakt marka başlığı (HiDPI logo + başlık + alt başlık)
- İki ana eylem kartı (EYP/EML/KEP Aç + UYAP UDF Aç)
- Kesikli sürükle-bırak alanı ve desteklenen format rozetleri
- Son Açılan Belgeler kartı (tıkla-aç, tekil kaldır, tümünü temizle)
- Yerel gizlilik/güven alt bilgisi
"""

import os

from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QFrame, QScrollArea, QSizePolicy, QToolButton, QGraphicsDropShadowEffect
)
from PySide6.QtCore import Signal, Qt, QSize
from PySide6.QtGui import (
    QDragEnterEvent, QDropEvent, QPixmap, QPainter, QPainterPath,
    QColor, QFontMetrics
)

from ..utils.lucide_icons import get_icon, get_pixmap
from ..utils.paths import assets_dir
from ..utils.theme_manager import ThemeManager


class _HeroActionCard(QFrame):
    """Purus / TIF Port tarzı tıklanabilir birincil/ikincil eylem kartı."""

    clicked = Signal()

    def __init__(
        self,
        object_name: str,
        icon_name: str,
        title: str,
        shortcut: str,
        description: str,
        parent=None,
    ):
        super().__init__(parent)
        self.setObjectName(object_name)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setFixedHeight(108)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self._icon_name = icon_name

        # İnce derinlik gölgesi
        shadow = QGraphicsDropShadowEffect(self)
        shadow.setBlurRadius(18)
        shadow.setOffset(0, 4)
        shadow.setColor(QColor(15, 23, 42, 26))
        self.setGraphicsEffect(shadow)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(20, 16, 18, 16)
        layout.setSpacing(14)

        # Sol yarı saydam ikon rozeti
        self.icon_box = QLabel()
        self.icon_box.setObjectName("heroIconBadge")
        self.icon_box.setFixedSize(46, 46)
        self.icon_box.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.icon_box.setPixmap(get_pixmap(icon_name, "#FFFFFF", 22))
        layout.addWidget(self.icon_box, 0, Qt.AlignmentFlag.AlignVCenter)

        # Orta metin sütunu
        text_col = QVBoxLayout()
        text_col.setContentsMargins(0, 0, 0, 0)
        text_col.setSpacing(5)

        title_row = QHBoxLayout()
        title_row.setContentsMargins(0, 0, 0, 0)
        title_row.setSpacing(8)

        self.title_lbl = QLabel(title)
        self.title_lbl.setObjectName("heroTitle")
        title_row.addWidget(self.title_lbl)

        if shortcut:
            self.shortcut_lbl = QLabel(shortcut)
            self.shortcut_lbl.setObjectName("heroShortcut")
            self.shortcut_lbl.setFixedHeight(20)
            self.shortcut_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            title_row.addWidget(self.shortcut_lbl, 0, Qt.AlignmentFlag.AlignVCenter)
        title_row.addStretch(1)
        text_col.addLayout(title_row)

        self.desc_lbl = QLabel(description)
        self.desc_lbl.setObjectName("heroDesc")
        self.desc_lbl.setWordWrap(True)
        text_col.addWidget(self.desc_lbl)

        layout.addLayout(text_col, 1)

        # Sağ yuvarlak ok göstergesi
        self.arrow_badge = QLabel()
        self.arrow_badge.setObjectName("heroArrowBadge")
        self.arrow_badge.setFixedSize(30, 30)
        self.arrow_badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.arrow_badge.setPixmap(get_pixmap("arrow-right", "#FFFFFF", 15))
        layout.addWidget(self.arrow_badge, 0, Qt.AlignmentFlag.AlignVCenter)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and self.rect().contains(event.pos()):
            self.clicked.emit()
        super().mouseReleaseEvent(event)

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            self.clicked.emit()
            event.accept()
            return
        super().keyPressEvent(event)


class _RecentFileRow(QFrame):
    """Son açılan belgeler listesindeki tek satır."""

    clicked = Signal(str)
    remove_clicked = Signal(str)

    def __init__(self, file_path: str, parent=None):
        super().__init__(parent)
        self.file_path = file_path
        self.setObjectName("recentFileRow")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedHeight(46)
        self.setToolTip(file_path)

        ext = os.path.splitext(file_path)[1].lower()
        self._ext = ext
        self._icon_name, badge_text = self._resolve_file_visuals(ext)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(12, 6, 10, 6)
        layout.setSpacing(10)

        # Sol ikon
        self.icon_lbl = QLabel()
        self.icon_lbl.setFixedSize(28, 28)
        self.icon_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.icon_lbl, 0, Qt.AlignmentFlag.AlignVCenter)

        # Dosya adı + klasör yolu
        info_col = QVBoxLayout()
        info_col.setContentsMargins(0, 0, 0, 0)
        info_col.setSpacing(1)

        file_name = os.path.basename(file_path) or file_path
        dir_name = os.path.dirname(file_path)

        self.name_lbl = QLabel(file_name)
        self.name_lbl.setObjectName("recentFileName")
        self.name_lbl.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        info_col.addWidget(self.name_lbl)

        self.path_lbl = QLabel(dir_name)
        self.path_lbl.setObjectName("recentFilePath")
        self.path_lbl.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        info_col.addWidget(self.path_lbl)

        layout.addLayout(info_col, 1)

        # Format rozeti
        self.badge_lbl = QLabel(badge_text)
        self.badge_lbl.setObjectName("recentExtBadge")
        self.badge_lbl.setProperty("extType", badge_text.lower())
        self.badge_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.badge_lbl, 0, Qt.AlignmentFlag.AlignVCenter)

        # Listeden kaldır butonu
        self.btn_remove = QToolButton()
        self.btn_remove.setObjectName("recentRemoveBtn")
        self.btn_remove.setFixedSize(24, 24)
        self.btn_remove.setIconSize(QSize(12, 12))
        self.btn_remove.setToolTip("Listeden Kaldır")
        self.btn_remove.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_remove.clicked.connect(lambda: self.remove_clicked.emit(self.file_path))
        layout.addWidget(self.btn_remove, 0, Qt.AlignmentFlag.AlignVCenter)

        self._raw_name = file_name
        self._raw_dir = dir_name
        self.refresh_theme()

    @staticmethod
    def _resolve_file_visuals(ext: str) -> tuple[str, str]:
        if ext == ".udf":
            return "file-text", "UDF"
        if ext == ".eml":
            return "mail", "EML"
        if ext == ".imz":
            return "shield", "IMZ"
        if ext == ".zip":
            return "folder-open", "ZIP"
        return "folder-open", "EYP"

    def resizeEvent(self, event):
        super().resizeEvent(event)
        avail = max(120, self.width() - 150)
        fm_name = QFontMetrics(self.name_lbl.font())
        self.name_lbl.setText(fm_name.elidedText(self._raw_name, Qt.TextElideMode.ElideMiddle, avail))
        fm_path = QFontMetrics(self.path_lbl.font())
        self.path_lbl.setText(fm_path.elidedText(self._raw_dir, Qt.TextElideMode.ElideMiddle, avail))

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            child = self.childAt(event.pos())
            if child is not self.btn_remove:
                self.clicked.emit(self.file_path)
        super().mouseReleaseEvent(event)

    def refresh_theme(self):
        c = ThemeManager.instance().colors
        icon_color = "#0D9488" if self._ext == ".udf" else c["ACCENT"]
        self.icon_lbl.setPixmap(get_pixmap(self._icon_name, icon_color, 18))
        self.btn_remove.setIcon(get_icon("x", c["TEXT_DIM"], 12))


class WelcomePanel(QWidget):
    """Karşılama ekranı — Purus / TIF Port kartlı düzen + sürükle-bırak + son açılan belgeler."""

    file_dropped = Signal(str)
    file_browse_requested = Signal()
    udf_browse_requested = Signal()
    recent_file_clicked = Signal(str)
    recent_file_removed = Signal(str)
    clear_recent_requested = Signal()

    _ACCEPTED_EXTS = (".eyp", ".eml", ".imz", ".zip", ".udf")
    _DEFAULT_VISIBLE_RECENTS = 5

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("welcomePanel")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setAcceptDrops(True)
        self._recent_paths: list[str] = []
        self._show_all_recents: bool = False
        self._recent_rows: list[_RecentFileRow] = []
        self._setup_ui()

    def _setup_ui(self):
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        # Kaydırılabilir alan (küçük ekranlarda taşmayı önler)
        self.scroll_area = QScrollArea()
        self.scroll_area.setObjectName("welcomeScroll")
        self.scroll_area.setWidgetResizable(True)
        self.scroll_area.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll_area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        outer.addWidget(self.scroll_area)

        scroll_body = QWidget()
        scroll_body.setObjectName("welcomeScrollBody")
        scroll_body.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.scroll_area.setWidget(scroll_body)

        body_layout = QVBoxLayout(scroll_body)
        body_layout.setContentsMargins(28, 20, 28, 16)
        body_layout.setSpacing(0)
        body_layout.addStretch(1)

        # Ortalanmış sabit azami genişlikli konteyner
        self.content_container = QWidget()
        self.content_container.setObjectName("welcomeContainer")
        self.content_container.setMaximumWidth(780)
        self.content_container.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Maximum)
        c_layout = QVBoxLayout(self.content_container)
        c_layout.setContentsMargins(0, 0, 0, 0)
        c_layout.setSpacing(14)

        # ── 1. Marka Başlığı (Logo + Başlık + Alt Başlık) ──
        brand_row = QHBoxLayout()
        brand_row.setContentsMargins(0, 0, 0, 4)
        brand_row.setSpacing(16)
        brand_row.addStretch(1)

        self.brand_icon = QLabel()
        self.brand_icon.setFixedSize(62, 62)
        self.brand_icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._load_brand_logo()
        brand_row.addWidget(self.brand_icon, 0, Qt.AlignmentFlag.AlignVCenter)

        brand_text = QVBoxLayout()
        brand_text.setContentsMargins(0, 0, 0, 0)
        brand_text.setSpacing(3)

        self.title_lbl = QLabel("EYP Port")
        self.title_lbl.setObjectName("welcomeBrandTitle")
        brand_text.addWidget(self.title_lbl)

        self.subtitle_lbl = QLabel("E-Yazışma, KEP, EML ve UYAP UDF Belge Görüntüleyici")
        self.subtitle_lbl.setObjectName("welcomeBrandSub")
        brand_text.addWidget(self.subtitle_lbl)

        brand_row.addLayout(brand_text)
        brand_row.addStretch(1)
        c_layout.addLayout(brand_row)

        # ── 2. İki Ana Eylem Kartı (Purus / TIF Port çizgisi) ──
        cards_row = QHBoxLayout()
        cards_row.setContentsMargins(0, 0, 0, 0)
        cards_row.setSpacing(16)

        self.card_open_eyp = _HeroActionCard(
            object_name="heroCardPrimary",
            icon_name="folder-open",
            title="EYP / EML / KEP Aç",
            shortcut="Ctrl+O",
            description="E-Yazışma paketi, KEP iletisi veya e-posta eklerini inceleyin.",
        )
        self.card_open_eyp.clicked.connect(self.file_browse_requested.emit)
        cards_row.addWidget(self.card_open_eyp, 1)

        self.card_open_udf = _HeroActionCard(
            object_name="heroCardSecondary",
            icon_name="file-text",
            title="UYAP UDF Belgesi Aç",
            shortcut="Ctrl+U",
            description="UYAP UDF belgelerini gerçek sayfa düzeniyle görüntüleyin ve yazdırın.",
        )
        self.card_open_udf.clicked.connect(self.udf_browse_requested.emit)
        cards_row.addWidget(self.card_open_udf, 1)

        c_layout.addLayout(cards_row)

        # ── 3. Kesikli Sürükle-Bırak Kartı ──
        self.drop_zone = QFrame()
        self.drop_zone.setObjectName("dropZoneCard")
        self.drop_zone.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.drop_zone.setCursor(Qt.CursorShape.PointingHandCursor)
        self.drop_zone.mouseReleaseEvent = self._on_drop_zone_clicked

        dz_layout = QVBoxLayout(self.drop_zone)
        dz_layout.setContentsMargins(20, 18, 20, 18)
        dz_layout.setSpacing(10)

        dz_top = QHBoxLayout()
        dz_top.setSpacing(8)
        dz_top.addStretch(1)

        self.drop_icon = QLabel()
        self.drop_icon.setFixedSize(20, 20)
        self.drop_icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        dz_top.addWidget(self.drop_icon)

        dz_title = QLabel("Belge veya paketinizi buraya sürükleyip bırakın.")
        dz_title.setObjectName("dropZoneTitle")
        dz_top.addWidget(dz_title)
        dz_top.addStretch(1)
        dz_layout.addLayout(dz_top)

        dz_hint = QLabel("Tekli ya da çoklu dosyaları doğrudan pencereye bırakarak anında açabilirsiniz.")
        dz_hint.setObjectName("dropZoneHint")
        dz_hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        dz_layout.addWidget(dz_hint)

        chips_row = QHBoxLayout()
        chips_row.setSpacing(8)
        chips_row.addStretch(1)
        for chip_text in ("EYP (.eyp)", "UYAP (.udf)", "KEP / EML (.eml)", "İmza (.imz)", "Arşiv (.zip)"):
            chip = QLabel(chip_text)
            chip.setObjectName("formatChip")
            chip.setAlignment(Qt.AlignmentFlag.AlignCenter)
            chips_row.addWidget(chip)
        chips_row.addStretch(1)
        dz_layout.addLayout(chips_row)

        c_layout.addWidget(self.drop_zone)

        # ── 4. Son Açılan Belgeler Kartı ──
        self.recent_card = QFrame()
        self.recent_card.setObjectName("recentCard")
        self.recent_card.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        rc_layout = QVBoxLayout(self.recent_card)
        rc_layout.setContentsMargins(16, 12, 16, 12)
        rc_layout.setSpacing(8)

        rc_header = QHBoxLayout()
        rc_header.setContentsMargins(2, 0, 2, 2)
        rc_header.setSpacing(8)

        self.recent_clock_icon = QLabel()
        self.recent_clock_icon.setFixedSize(16, 16)
        rc_header.addWidget(self.recent_clock_icon)

        rc_title = QLabel("Son Açılan Belgeler")
        rc_title.setObjectName("recentHeaderTitle")
        rc_header.addWidget(rc_title)

        self.recent_count_badge = QLabel("0")
        self.recent_count_badge.setObjectName("recentCountBadge")
        self.recent_count_badge.setVisible(False)
        rc_header.addWidget(self.recent_count_badge)

        rc_header.addStretch(1)

        self.btn_toggle_all_recents = QPushButton("Tümünü Göster")
        self.btn_toggle_all_recents.setObjectName("recentActionLink")
        self.btn_toggle_all_recents.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_toggle_all_recents.setVisible(False)
        self.btn_toggle_all_recents.clicked.connect(self._toggle_show_all_recents)
        rc_header.addWidget(self.btn_toggle_all_recents)

        self.btn_clear_recents = QPushButton("Temizle")
        self.btn_clear_recents.setObjectName("recentActionLink")
        self.btn_clear_recents.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_clear_recents.setVisible(False)
        self.btn_clear_recents.clicked.connect(self.clear_recent_requested.emit)
        rc_header.addWidget(self.btn_clear_recents)

        rc_layout.addLayout(rc_header)

        self.recent_divider = QFrame()
        self.recent_divider.setObjectName("recentDivider")
        self.recent_divider.setFixedHeight(1)
        rc_layout.addWidget(self.recent_divider)

        self.recent_list_layout = QVBoxLayout()
        self.recent_list_layout.setContentsMargins(0, 2, 0, 0)
        self.recent_list_layout.setSpacing(4)
        rc_layout.addLayout(self.recent_list_layout)

        self.recent_empty_lbl = QLabel(
            "Henüz açılmış bir belge yok. Açtığınız EYP, EML, KEP ve UDF dosyaları hızlı erişim için burada listelenir."
        )
        self.recent_empty_lbl.setObjectName("recentEmptyLabel")
        self.recent_empty_lbl.setWordWrap(True)
        rc_layout.addWidget(self.recent_empty_lbl)

        c_layout.addWidget(self.recent_card)

        # ── 5. Alt Yerel İşleme / Güven Notu ──
        trust_row = QHBoxLayout()
        trust_row.setContentsMargins(0, 4, 0, 0)
        trust_row.setSpacing(6)
        trust_row.addStretch(1)

        self.trust_icon = QLabel()
        self.trust_icon.setFixedSize(14, 14)
        trust_row.addWidget(self.trust_icon)

        self.trust_lbl = QLabel("Yerel belge işleme · Verileriniz yalnızca cihazınızda işlenir ve dışarıya aktarılmaz.")
        self.trust_lbl.setObjectName("welcomeTrustLabel")
        trust_row.addWidget(self.trust_lbl)

        trust_row.addStretch(1)
        c_layout.addLayout(trust_row)

        center_row = QHBoxLayout()
        center_row.setContentsMargins(0, 0, 0, 0)
        center_row.addStretch(1)
        center_row.addWidget(self.content_container, 1)
        center_row.addStretch(1)
        body_layout.addLayout(center_row)
        body_layout.addStretch(2)

        self.refresh_theme()

    def _load_brand_logo(self):
        """HiDPI uyumlu yuvarlatılmış uygulama logosunu yükler."""
        app_icon_path = assets_dir() / "app_icon.png"
        home_logo_path = assets_dir() / "home_logo.png"
        icon_path = str(app_icon_path if app_icon_path.exists() else home_logo_path)
        pix = QPixmap(icon_path)

        size = 58
        dpr = max(2.0, self.devicePixelRatioF())
        phys = int(round(size * dpr))

        if not pix.isNull():
            scaled = pix.scaled(
                phys, phys,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
            target = QPixmap(phys, phys)
            target.fill(Qt.GlobalColor.transparent)
            painter = QPainter(target)
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            path = QPainterPath()
            path.addRoundedRect(0, 0, phys, phys, phys * 0.20, phys * 0.20)
            painter.setClipPath(path)
            dx = (phys - scaled.width()) // 2
            dy = (phys - scaled.height()) // 2
            painter.drawPixmap(dx, dy, scaled)
            painter.end()
            target.setDevicePixelRatio(dpr)
            self.brand_icon.setPixmap(target)
        else:
            c = ThemeManager.instance().colors
            self.brand_icon.setPixmap(get_pixmap("folder-open", c["ACCENT"], 40))

    def _on_drop_zone_clicked(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.file_browse_requested.emit()

    # ── Son Açılan Belgeler Yönetimi ──
    def set_recent_files(self, file_paths: list[str]):
        """Son açılan belgeler listesini yeniler."""
        self._recent_paths = list(file_paths or [])
        self._rebuild_recent_list()

    def _toggle_show_all_recents(self):
        self._show_all_recents = not self._show_all_recents
        self._rebuild_recent_list()

    def _rebuild_recent_list(self):
        while self.recent_list_layout.count():
            item = self.recent_list_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.hide()
                widget.setParent(None)
                widget.deleteLater()
        self._recent_rows.clear()

        total = len(self._recent_paths)
        has_items = total > 0
        self.recent_empty_lbl.setVisible(not has_items)
        self.recent_count_badge.setVisible(has_items)
        self.recent_count_badge.setText(str(total))
        self.btn_clear_recents.setVisible(has_items)

        has_more = total > self._DEFAULT_VISIBLE_RECENTS
        self.btn_toggle_all_recents.setVisible(has_more)
        if has_more:
            self.btn_toggle_all_recents.setText(
                "Daha Az Göster" if self._show_all_recents else f"Tümünü Göster ({total})"
            )

        if not has_items:
            return

        shown = self._recent_paths if self._show_all_recents else self._recent_paths[:self._DEFAULT_VISIBLE_RECENTS]
        for path in shown:
            row = _RecentFileRow(path, self.recent_card)
            row.clicked.connect(self.recent_file_clicked.emit)
            row.remove_clicked.connect(self.recent_file_removed.emit)
            self.recent_list_layout.addWidget(row)
            self._recent_rows.append(row)

    def refresh_theme(self):
        """Tema değiştiğinde karşılama ekranı ikonlarını günceller."""
        c = ThemeManager.instance().colors
        self.drop_icon.setPixmap(get_pixmap("upload", c["ACCENT"], 18))
        self.recent_clock_icon.setPixmap(get_pixmap("clock", c["TEXT_MUTED"], 15))
        self.trust_icon.setPixmap(get_pixmap("shield-check", c["SUCCESS"], 14))
        for row in self._recent_rows:
            row.refresh_theme()

    # ── Sürükle-Bırak ──
    def _set_drag_state(self, active: bool):
        self.setProperty("dragOver", active)
        self.drop_zone.setProperty("dragOver", active)
        self.style().unpolish(self.drop_zone)
        self.style().polish(self.drop_zone)
        self.drop_zone.update()

    def dragEnterEvent(self, event: QDragEnterEvent):
        if event.mimeData().hasUrls():
            for url in event.mimeData().urls():
                path = url.toLocalFile().lower()
                if path.endswith(self._ACCEPTED_EXTS):
                    event.acceptProposedAction()
                    self._set_drag_state(True)
                    return
        event.ignore()

    def dragLeaveEvent(self, event):
        self._set_drag_state(False)

    def dropEvent(self, event: QDropEvent):
        self._set_drag_state(False)
        accepted = False
        for url in event.mimeData().urls():
            path = url.toLocalFile()
            if path and path.lower().endswith(self._ACCEPTED_EXTS):
                accepted = True
                self.file_dropped.emit(path)
        if accepted:
            event.acceptProposedAction()
        else:
            event.ignore()
