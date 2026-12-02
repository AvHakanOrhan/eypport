"""
toolbar.py — Birleşik Üst Çalışma Çubuğu

TIF PORT tasarım standardı:
- Sol: Sol panel daraltma, Ana Ekran ikon butonu, EYP/EML Aç, UDF Aç
- Dikey ayırıcı
- Orta: Yatay Belge Sekmeleri (QTabBar)
- Sağ: Yalnızca ikonla Ayarlar butonu
"""

from PySide6.QtWidgets import (
    QWidget, QHBoxLayout, QToolButton, QFrame, QTabBar, QSizePolicy, QPushButton
)
from PySide6.QtCore import Signal, Qt, QSize
from PySide6.QtGui import QFont

from ..utils.lucide_icons import get_icon
from ..utils.theme_manager import ThemeManager


class Toolbar(QWidget):
    """Üst birleşik çalışma çubuğu — dosya açma + belge sekmeleri + ayarlar."""

    # Sinyaller
    open_file_clicked = Signal()
    open_udf_clicked = Signal()
    home_clicked = Signal()
    toggle_sidebar_clicked = Signal()
    export_clicked = Signal()
    print_clicked = Signal()
    settings_clicked = Signal()

    # Sekme sinyalleri
    tab_selected = Signal(int)
    tab_close_requested = Signal(int)
    tab_moved = Signal(int, int)

    # Tasarım sabitleri
    TOOLBAR_HEIGHT = 44
    CONTROL_HEIGHT = 32
    ICON_SIZE = 16

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(self.TOOLBAR_HEIGHT)
        self.setObjectName("mainToolbar")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self._setup_ui()

    def _setup_ui(self):
        layout = QHBoxLayout(self)
        layout.setContentsMargins(8, 6, 8, 6)
        layout.setSpacing(6)

        c = ThemeManager.instance().colors

        # ── Sol Panel Daralt / Göster ──
        self.btn_toggle_sidebar = QToolButton()
        self.btn_toggle_sidebar.setObjectName("toolbarIconBtn")
        self.btn_toggle_sidebar.setFixedSize(self.CONTROL_HEIGHT, self.CONTROL_HEIGHT)
        self.btn_toggle_sidebar.setIcon(get_icon("panel-left", c["TEXT_MAIN"], self.ICON_SIZE))
        self.btn_toggle_sidebar.setIconSize(QSize(self.ICON_SIZE, self.ICON_SIZE))
        self.btn_toggle_sidebar.setToolTip("Yazışma Bilgileri Panelini Göster / Gizle")
        self.btn_toggle_sidebar.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_toggle_sidebar.setCheckable(True)
        self.btn_toggle_sidebar.setChecked(True)
        self.btn_toggle_sidebar.clicked.connect(self.toggle_sidebar_clicked.emit)
        layout.addWidget(self.btn_toggle_sidebar)

        # ── Ana Ekrana Dön (Kompakt İkon Butonu) ──
        self.btn_home = QToolButton()
        self.btn_home.setObjectName("toolbarIconBtn")
        self.btn_home.setFixedSize(self.CONTROL_HEIGHT, self.CONTROL_HEIGHT)
        self.btn_home.setIcon(get_icon("home", c["TEXT_MAIN"], self.ICON_SIZE))
        self.btn_home.setIconSize(QSize(self.ICON_SIZE, self.ICON_SIZE))
        self.btn_home.setToolTip("Ana Ekrana Dön")
        self.btn_home.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_home.clicked.connect(self.home_clicked.emit)
        layout.addWidget(self.btn_home)

        # ── EYP / EML Aç (Birincil Buton) ──
        self.btn_open = QToolButton()
        self.btn_open.setObjectName("toolbarPrimaryBtn")
        self.btn_open.setFixedHeight(self.CONTROL_HEIGHT)
        self.btn_open.setIcon(get_icon("folder-open", "#FFFFFF", self.ICON_SIZE))
        self.btn_open.setIconSize(QSize(self.ICON_SIZE, self.ICON_SIZE))
        self.btn_open.setText("EYP / EML Aç")
        self.btn_open.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.btn_open.setToolTip("EYP veya EML Dosyası Aç (Ctrl+O)")
        self.btn_open.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_open.setFont(QFont("Segoe UI", 9, QFont.Weight.DemiBold))
        self.btn_open.clicked.connect(self.open_file_clicked.emit)
        layout.addWidget(self.btn_open)

        # ── UDF Aç (İkincil Buton) ──
        self.btn_open_udf = QToolButton()
        self.btn_open_udf.setObjectName("toolbarSecondaryBtn")
        self.btn_open_udf.setFixedHeight(self.CONTROL_HEIGHT)
        self.btn_open_udf.setIcon(get_icon("file-text", c["ACCENT"], self.ICON_SIZE))
        self.btn_open_udf.setIconSize(QSize(self.ICON_SIZE, self.ICON_SIZE))
        self.btn_open_udf.setText("UDF Aç")
        self.btn_open_udf.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.btn_open_udf.setToolTip("UYAP UDF Belgesi Aç (Ctrl+U)")
        self.btn_open_udf.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_open_udf.setFont(QFont("Segoe UI", 9, QFont.Weight.DemiBold))
        self.btn_open_udf.clicked.connect(self.open_udf_clicked.emit)
        layout.addWidget(self.btn_open_udf)

        # ── İnce Dikey Ayırıcı ──
        sep = QFrame()
        sep.setObjectName("toolbarSeparator")
        sep.setFixedWidth(1)
        sep.setFixedHeight(22)
        layout.addWidget(sep)

        # ── Belge Sekmeleri (Aynı Yatay Çalışma Çubuğunda) ──
        self.tab_bar = QTabBar()
        self.tab_bar.setObjectName("workspaceTabBar")
        self.tab_bar.setExpanding(False)
        self.tab_bar.setMovable(True)
        self.tab_bar.setDrawBase(False)
        self.tab_bar.setUsesScrollButtons(True)
        self.tab_bar.setElideMode(Qt.TextElideMode.ElideRight)
        self.tab_bar.setFixedHeight(self.CONTROL_HEIGHT)
        self.tab_bar.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.tab_bar.tabBarClicked.connect(self.tab_selected.emit)
        self.tab_bar.tabMoved.connect(self.tab_moved.emit)
        layout.addWidget(self.tab_bar, 1)

        # ── Sağ Üst Ayarlar İkon Butonu ──
        self.btn_settings = QToolButton()
        self.btn_settings.setObjectName("toolbarIconBtn")
        self.btn_settings.setFixedSize(self.CONTROL_HEIGHT, self.CONTROL_HEIGHT)
        self.btn_settings.setIcon(get_icon("settings", c["TEXT_MAIN"], 17))
        self.btn_settings.setIconSize(QSize(17, 17))
        self.btn_settings.setToolTip("Ayarlar ve Yardım")
        self.btn_settings.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_settings.clicked.connect(self.settings_clicked.emit)
        layout.addWidget(self.btn_settings)

    # ── Sekme Yönetim Yardımcıları ──
    def add_workspace_tab(self, title: str, tooltip: str, icon_name: str = "file-text") -> int:
        c = ThemeManager.instance().colors
        idx = self.tab_bar.addTab(get_icon(icon_name, c["TEXT_MUTED"], 14), title)
        self.tab_bar.setTabToolTip(idx, tooltip)
        self.tab_bar.setTabData(idx, icon_name)

        # Sağ dış kenardan ferah boşluklu, net tıklanabilir kapatma düğmesi (TIF PORT stili)
        wrap = QWidget()
        wrap.setObjectName("tabCloseWrap")
        wrap.setStyleSheet("background: transparent;")
        wrap_lay = QHBoxLayout(wrap)
        wrap_lay.setContentsMargins(4, 0, 6, 0)
        wrap_lay.setSpacing(0)

        close_btn = QPushButton()
        close_btn.setObjectName("tabCloseBtn")
        close_btn.setFixedSize(20, 20)
        close_btn.setIcon(get_icon("x", c["TEXT_MUTED"], 12))
        close_btn.setIconSize(QSize(12, 12))
        close_btn.setToolTip("Sekmeyi Kapat")
        close_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        close_btn.clicked.connect(lambda _=False, w=wrap: self._emit_close_for_button(w))
        wrap_lay.addWidget(close_btn, 0, Qt.AlignmentFlag.AlignCenter)
        wrap._close_btn = close_btn

        self.tab_bar.setTabButton(idx, QTabBar.ButtonPosition.RightSide, wrap)
        return idx

    def _emit_close_for_button(self, widget: QWidget):
        for i in range(self.tab_bar.count()):
            if self.tab_bar.tabButton(i, QTabBar.ButtonPosition.RightSide) is widget:
                self.tab_close_requested.emit(i)
                return

    def remove_workspace_tab(self, index: int):
        if 0 <= index < self.tab_bar.count():
            self.tab_bar.removeTab(index)

    def set_current_tab(self, index: int):
        if 0 <= index < self.tab_bar.count():
            self.tab_bar.blockSignals(True)
            self.tab_bar.setCurrentIndex(index)
            self.tab_bar.blockSignals(False)

    def set_sidebar_checked(self, visible: bool):
        self.btn_toggle_sidebar.blockSignals(True)
        self.btn_toggle_sidebar.setChecked(visible)
        self.btn_toggle_sidebar.blockSignals(False)

    def set_sidebar_button_visible(self, visible: bool):
        """Belge yokken veya ana ekrandayken sol panel aç/kapa düğmesini gizler."""
        self.btn_toggle_sidebar.setVisible(visible)

    def refresh_theme(self):
        """Tema değiştiğinde tüm toolbar ve sekme ikonlarını günceller."""
        c = ThemeManager.instance().colors
        self.btn_toggle_sidebar.setIcon(get_icon("panel-left", c["TEXT_MAIN"], self.ICON_SIZE))
        self.btn_home.setIcon(get_icon("home", c["TEXT_MAIN"], self.ICON_SIZE))
        self.btn_open.setIcon(get_icon("folder-open", "#FFFFFF", self.ICON_SIZE))
        self.btn_open_udf.setIcon(get_icon("file-text", c["ACCENT"], self.ICON_SIZE))
        self.btn_settings.setIcon(get_icon("settings", c["TEXT_MAIN"], 17))
        for i in range(self.tab_bar.count()):
            icon_name = self.tab_bar.tabData(i) or "file-text"
            self.tab_bar.setTabIcon(i, get_icon(icon_name, c["TEXT_MUTED"], 14))
            btn_wrap = self.tab_bar.tabButton(i, QTabBar.ButtonPosition.RightSide)
            close_btn = getattr(btn_wrap, "_close_btn", None)
            if close_btn is not None:
                close_btn.setIcon(get_icon("x", c["TEXT_MUTED"], 12))

    def set_export_enabled(self, enabled: bool):
        """Dışa aktarma butonu sağ işlem çubuğundadır."""
        pass

    def set_print_enabled(self, enabled: bool):
        """Yazdırma butonu sağ işlem çubuğundadır."""
        pass
