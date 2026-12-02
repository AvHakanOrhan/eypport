"""
status_bar.py — Alt Araç ve Durum Çubuğu (32 px)

TIF PORT tasarım standardı:
- Sol: Paket türü, belge bilgisi ve gerçek doğrulama durumu (doğrulanmadan olumlu beyan yok)
- Orta: Çok sayfalı belgeler için sayfa navigasyonu (İlk / Önceki / Sayfa X / Y / Sonraki / Son)
- Sağ: Uzaklaştır, Zoom kaydırıcısı, Yakınlaştır, % göstergesi, Ekrana Sığdır
"""

from PySide6.QtWidgets import (
    QWidget, QHBoxLayout, QLabel, QSlider, QToolButton
)
from PySide6.QtCore import Signal, Qt, QSize, QTimer
from PySide6.QtGui import QFont

from ..utils.lucide_icons import get_icon, get_pixmap
from ..utils.theme_manager import ThemeManager


class StatusBar(QWidget):
    """Alt durum ve araç çubuğu (32 px)."""

    zoom_changed = Signal(int)
    fit_screen_requested = Signal()
    first_page_requested = Signal()
    prev_page_requested = Signal()
    next_page_requested = Signal()
    last_page_requested = Signal()

    STATUS_HEIGHT = 32

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("statusBar")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setFixedHeight(self.STATUS_HEIGHT)
        self._status_state: str = "neutral"  # "verified", "error", "neutral"
        self._persistent_text: str = "Hazır"
        self._persistent_valid: bool | None = None
        self._temp_timer = QTimer(self)
        self._temp_timer.setSingleShot(True)
        self._temp_timer.timeout.connect(self._restore_persistent_status)
        self._current_page: int = 0
        self._total_pages: int = 0
        self._zoom_enabled: bool = True
        self._setup_ui()

    def _setup_ui(self):
        layout = QHBoxLayout(self)
        layout.setContentsMargins(10, 0, 10, 0)
        layout.setSpacing(6)

        # ═══ SOL: Durum İkonu + Belge/Doğrulama Bilgisi ═══
        self.status_icon = QLabel()
        self.status_icon.setFixedSize(14, 14)
        self.status_icon.setVisible(False)
        layout.addWidget(self.status_icon)

        self.status_text = QLabel("Hazır")
        self.status_text.setObjectName("statusText")
        self.status_text.setFont(QFont("Segoe UI", 9, QFont.Weight.Medium))
        layout.addWidget(self.status_text)

        layout.addStretch(1)

        # ═══ ORTA: Sayfa Navigasyonu (yalnızca çok sayfalı görsel belgelerde görünür) ═══
        self.page_nav_widget = QWidget()
        self.page_nav_widget.setStyleSheet("background: transparent;")
        nav_layout = QHBoxLayout(self.page_nav_widget)
        nav_layout.setContentsMargins(0, 0, 0, 0)
        nav_layout.setSpacing(2)

        self.btn_first_page = self._make_nav_btn("chevrons-left", "İlk Sayfa", self.first_page_requested.emit)
        self.btn_prev_page = self._make_nav_btn("chevron-left", "Önceki Sayfa", self.prev_page_requested.emit)
        nav_layout.addWidget(self.btn_first_page)
        nav_layout.addWidget(self.btn_prev_page)

        self.page_nav_label = QLabel("Sayfa 1 / 1")
        self.page_nav_label.setObjectName("pageNavLabel")
        self.page_nav_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.page_nav_label.setMinimumWidth(84)
        nav_layout.addWidget(self.page_nav_label)

        self.btn_next_page = self._make_nav_btn("chevron-right", "Sonraki Sayfa", self.next_page_requested.emit)
        self.btn_last_page = self._make_nav_btn("chevrons-right", "Son Sayfa", self.last_page_requested.emit)
        nav_layout.addWidget(self.btn_next_page)
        nav_layout.addWidget(self.btn_last_page)

        self.page_nav_widget.setVisible(False)
        layout.addWidget(self.page_nav_widget)

        layout.addStretch(1)

        # ═══ SAĞ: Zoom Kontrolleri + Ekrana Sığdır ═══
        self.btn_zoom_out = QToolButton()
        self.btn_zoom_out.setObjectName("zoomButton")
        self.btn_zoom_out.setFixedSize(24, 24)
        self.btn_zoom_out.setIconSize(QSize(15, 15))
        self.btn_zoom_out.setToolTip("Uzaklaştır")
        self.btn_zoom_out.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_zoom_out.clicked.connect(lambda: self._adjust_zoom(-10))
        layout.addWidget(self.btn_zoom_out)

        self.zoom_slider = QSlider(Qt.Orientation.Horizontal)
        self.zoom_slider.setObjectName("zoomSlider")
        self.zoom_slider.setRange(10, 500)
        self.zoom_slider.setValue(100)
        self.zoom_slider.setFixedWidth(104)
        self.zoom_slider.valueChanged.connect(self._on_zoom_changed)
        layout.addWidget(self.zoom_slider)

        self.btn_zoom_in = QToolButton()
        self.btn_zoom_in.setObjectName("zoomButton")
        self.btn_zoom_in.setFixedSize(24, 24)
        self.btn_zoom_in.setIconSize(QSize(15, 15))
        self.btn_zoom_in.setToolTip("Yakınlaştır")
        self.btn_zoom_in.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_zoom_in.clicked.connect(lambda: self._adjust_zoom(10))
        layout.addWidget(self.btn_zoom_in)

        self.zoom_label = QLabel("%100")
        self.zoom_label.setObjectName("zoomLabel")
        self.zoom_label.setFixedWidth(40)
        self.zoom_label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        layout.addWidget(self.zoom_label)

        self.btn_fit_screen = QToolButton()
        self.btn_fit_screen.setObjectName("zoomButton")
        self.btn_fit_screen.setFixedSize(24, 24)
        self.btn_fit_screen.setIconSize(QSize(15, 15))
        self.btn_fit_screen.setToolTip("Ekrana Sığdır / %100")
        self.btn_fit_screen.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_fit_screen.clicked.connect(self.fit_screen_requested.emit)
        layout.addWidget(self.btn_fit_screen)

        self.refresh_theme()

    def _make_nav_btn(self, icon_name: str, tooltip: str, slot) -> QToolButton:
        btn = QToolButton()
        btn.setObjectName("pageNavBtn")
        btn.setFixedSize(24, 24)
        btn.setIconSize(QSize(14, 14))
        btn.setToolTip(tooltip)
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        btn.clicked.connect(slot)
        btn.setProperty("iconName", icon_name)
        return btn

    def set_signature_status(self, text: str, is_valid: bool = None):
        """
        Sol durum bilgisini günceller.
        is_valid=True yalnızca gerçek doğrulama (SHA-512 bütünlük) başarılıysa verilmelidir.
        """
        self._temp_timer.stop()
        self._persistent_text = text or "Hazır"
        self._persistent_valid = is_valid
        self._render_status(self._persistent_text, self._persistent_valid)

    def show_temp_message(self, text: str, duration_ms: int = 3500):
        """Kalıcı paket bütünlük durumunu bozmadan geçici bilgi mesajı gösterir."""
        self._temp_timer.stop()
        self._render_status(text, None)
        if duration_ms > 0:
            self._temp_timer.start(duration_ms)

    def _restore_persistent_status(self):
        self._render_status(self._persistent_text, self._persistent_valid)

    def _render_status(self, text: str, is_valid: bool = None):
        c = ThemeManager.instance().colors
        self.status_text.setText(text or "Hazır")

        if is_valid is True:
            self._status_state = "verified"
            self.status_icon.setPixmap(get_pixmap("shield-check", c["SUCCESS"], 14))
            self.status_icon.setVisible(True)
            self.status_text.setStyleSheet(f"color: {c['SUCCESS']}; font-weight: 600;")
        elif is_valid is False:
            self._status_state = "error"
            self.status_icon.setPixmap(get_pixmap("shield-x", c["ERROR"], 14))
            self.status_icon.setVisible(True)
            self.status_text.setStyleSheet(f"color: {c['ERROR']}; font-weight: 600;")
        else:
            self._status_state = "neutral"
            self.status_icon.setVisible(False)
            self.status_text.setStyleSheet(f"color: {c['STATUS_TEXT']}; font-weight: 500;")

    def set_page_navigation(self, current_page: int, total_pages: int, visible: bool = True):
        """Orta bölümdeki sayfa navigasyonunu günceller."""
        self._current_page = current_page
        self._total_pages = total_pages
        show = bool(visible and total_pages > 1)
        self.page_nav_widget.setVisible(show)
        if not show:
            return

        self.page_nav_label.setText(f"Sayfa {current_page + 1} / {total_pages}")
        can_prev = current_page > 0
        can_next = current_page < (total_pages - 1)
        self.btn_first_page.setEnabled(can_prev)
        self.btn_prev_page.setEnabled(can_prev)
        self.btn_next_page.setEnabled(can_next)
        self.btn_last_page.setEnabled(can_next)
        self._refresh_nav_icons()

    def set_zoom_controls_enabled(self, enabled: bool):
        """Yakınlaştırma kontrollerini etkinleştirir/devre dışı bırakır."""
        self._zoom_enabled = enabled
        self.btn_zoom_out.setEnabled(enabled)
        self.zoom_slider.setEnabled(enabled)
        self.btn_zoom_in.setEnabled(enabled)
        self.btn_fit_screen.setEnabled(enabled)
        self._refresh_zoom_icons()

    def set_zoom_controls_visible(self, visible: bool):
        """Ana ekranda yakınlaştırma kontrollerini gizler, belge açıldığında gösterir."""
        for w in (self.btn_zoom_out, self.zoom_slider, self.btn_zoom_in, self.zoom_label, self.btn_fit_screen):
            w.setVisible(visible)

    def set_package_info(self, version: str = "EYP 2.0", size: str = ""):
        pass

    def set_zoom(self, percent: int):
        clamped = max(10, min(500, int(percent)))
        self.zoom_slider.blockSignals(True)
        self.zoom_slider.setValue(clamped)
        self.zoom_slider.blockSignals(False)
        self.zoom_label.setText(f"%{clamped}")

    def _adjust_zoom(self, delta: int):
        new_val = self.zoom_slider.value() + delta
        self.zoom_slider.setValue(max(10, min(500, new_val)))

    def _on_zoom_changed(self, value: int):
        self.zoom_label.setText(f"%{value}")
        self.zoom_changed.emit(value)

    def reset(self):
        self.set_signature_status("Hazır", None)
        self.set_page_navigation(0, 0, visible=False)
        self.set_zoom(100)

    def _refresh_nav_icons(self):
        c = ThemeManager.instance().colors
        for btn in (self.btn_first_page, self.btn_prev_page, self.btn_next_page, self.btn_last_page):
            icon_name = btn.property("iconName")
            col = c["TEXT_MAIN"] if btn.isEnabled() else c["TEXT_DIM"]
            btn.setIcon(get_icon(icon_name, col, 14))

    def _refresh_zoom_icons(self):
        c = ThemeManager.instance().colors
        active_col = c["TEXT_MAIN"] if self._zoom_enabled else c["TEXT_DIM"]
        fit_col = c["ACCENT"] if self._zoom_enabled else c["TEXT_DIM"]
        self.btn_zoom_out.setIcon(get_icon("zoom-out", active_col, 15))
        self.btn_zoom_in.setIcon(get_icon("zoom-in", active_col, 15))
        self.btn_fit_screen.setIcon(get_icon("expand", fit_col, 15))

    def refresh_theme(self):
        """Tema değiştiğinde durum çubuğu ikon ve renklerini günceller."""
        self._refresh_nav_icons()
        self._refresh_zoom_icons()
        # Durum metni / ikon rengini aktif temayla eşle (kalıcı durumu bozmadan)
        is_val = True if self._status_state == "verified" else (False if self._status_state == "error" else None)
        self._render_status(self.status_text.text(), is_val)
