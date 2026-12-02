"""
theme_manager.py — Sistem Teması ve Dinamik QSS Yöneticisi

TIF PORT kurumsal tasarım standardına uyumlu açık/koyu tema paletleri
ve uygulama geneli QSS stil üretimi.
"""

from PySide6.QtCore import QSettings, QObject, Signal


class ThemeManager(QObject):
    """Singleton tema yöneticisi (Light / Dark)."""

    theme_changed = Signal(str)
    _instance = None

    PALETTES = {
        "light": {
            "NAVY": "#192A48",
            "ACCENT": "#234A83",
            "ACCENT_HOVER": "#192A48",
            "ACCENT_LIGHT": "#EDF3FF",
            "BG_WORKSPACE": "#E8EDF3",
            "BG_MAIN": "#F8FAFC",
            "BG_TOOLBAR": "#F8FAFC",
            "BG_CARD": "#FFFFFF",
            "BG_HOVER": "#F1F5F9",
            "BG_SELECTED": "#EDF3FF",
            "BORDER": "#E2E8F0",
            "BORDER_STRONG": "#CBD5E1",
            "TEXT_MAIN": "#1E293B",
            "TEXT_MUTED": "#64748B",
            "TEXT_DIM": "#94A3B8",
            "STATUS_BG": "#F8FAFC",
            "STATUS_TEXT": "#334155",
            "TAB_INACTIVE": "#F1F5F9",
            "TAB_ACTIVE": "#FFFFFF",
            "INPUT_BG": "#F8FAFC",
            "SCROLL_HANDLE": "#CBD5E1",
            "SUCCESS": "#059669",
            "ERROR": "#DC2626",
            "WARN": "#D97706",
            "INFO": "#234A83",
        },
        "dark": {
            "NAVY": "#93C5FD",
            "ACCENT": "#3B82F6",
            "ACCENT_HOVER": "#60A5FA",
            "ACCENT_LIGHT": "#1E293B",
            "BG_WORKSPACE": "#0B1120",
            "BG_MAIN": "#0F172A",
            "BG_TOOLBAR": "#111827",
            "BG_CARD": "#1E293B",
            "BG_HOVER": "#273449",
            "BG_SELECTED": "#1E3A5F",
            "BORDER": "#334155",
            "BORDER_STRONG": "#475569",
            "TEXT_MAIN": "#F1F5F9",
            "TEXT_MUTED": "#94A3B8",
            "TEXT_DIM": "#64748B",
            "STATUS_BG": "#111827",
            "STATUS_TEXT": "#CBD5E1",
            "TAB_INACTIVE": "#1E293B",
            "TAB_ACTIVE": "#0F172A",
            "INPUT_BG": "#0F172A",
            "SCROLL_HANDLE": "#475569",
            "SUCCESS": "#10B981",
            "ERROR": "#F87171",
            "WARN": "#FBBF24",
            "INFO": "#60A5FA",
        },
    }

    def __init__(self):
        super().__init__()
        self._current_theme = self.get_system_theme()

    @classmethod
    def instance(cls):
        if cls._instance is None:
            cls._instance = cls()
        return cls._instance

    def get_system_theme(self) -> str:
        """Windows sistem temasını (light / dark) okur."""
        try:
            settings = QSettings(
                r"HKEY_CURRENT_USER\Software\Microsoft\Windows\CurrentVersion\Themes\Personalize",
                QSettings.Format.NativeFormat,
            )
            is_light = settings.value("AppsUseLightTheme", 1)
            return "light" if int(is_light) == 1 else "dark"
        except Exception:
            return "light"

    @property
    def current_theme(self) -> str:
        return self._current_theme

    @property
    def is_dark(self) -> bool:
        return self._current_theme == "dark"

    @property
    def colors(self) -> dict:
        return self.PALETTES[self._current_theme]

    def check_for_changes(self) -> bool:
        """Sistem teması değiştiyse günceller ve sinyal yayar."""
        new_theme = self.get_system_theme()
        if new_theme != self._current_theme:
            self._current_theme = new_theme
            self.theme_changed.emit(new_theme)
            return True
        return False

    def get_stylesheet(self) -> str:
        """Aktif temaya göre TIF PORT standardında tam Qt Stylesheet (QSS) döndürür."""
        c = self.colors
        return f"""
        /* ── Global ── */
        QMainWindow {{
            background-color: {c['BG_WORKSPACE']};
        }}

        * {{
            font-family: "Segoe UI", "Inter", sans-serif;
            font-size: 12px;
            color: {c['TEXT_MAIN']};
        }}

        QToolTip {{
            background-color: {c['BG_CARD']};
            color: {c['TEXT_MAIN']};
            border: 1px solid {c['BORDER']};
            padding: 4px 8px;
            border-radius: 4px;
            font-size: 11px;
        }}

        /* ── Üst Birleşik Çalışma Çubuğu ── */
        #mainToolbar {{
            background-color: {c['BG_TOOLBAR']};
            border-bottom: 1px solid {c['BORDER']};
        }}

        #toolbarSeparator {{
            background-color: {c['BORDER']};
        }}

        QToolButton#toolbarPrimaryBtn {{
            background-color: {c['ACCENT']};
            border: 1px solid {c['ACCENT']};
            border-radius: 6px;
            padding: 0px 12px;
            color: #FFFFFF;
            font-size: 12px;
            font-weight: 600;
        }}

        QToolButton#toolbarPrimaryBtn:hover {{
            background-color: {c['ACCENT_HOVER']};
            border-color: {c['ACCENT_HOVER']};
        }}

        QToolButton#toolbarSecondaryBtn {{
            background-color: {c['BG_CARD']};
            border: 1px solid {c['BORDER']};
            border-radius: 6px;
            padding: 0px 12px;
            color: {c['TEXT_MAIN']};
            font-size: 12px;
            font-weight: 600;
        }}

        QToolButton#toolbarSecondaryBtn:hover {{
            background-color: {c['ACCENT_LIGHT']};
            border-color: {c['ACCENT']};
            color: {c['ACCENT']};
        }}

        QToolButton#toolbarIconBtn {{
            background-color: transparent;
            border: 1px solid transparent;
            border-radius: 6px;
            padding: 0px;
        }}

        QToolButton#toolbarIconBtn:hover {{
            background-color: {c['BG_HOVER']};
            border-color: {c['BORDER']};
        }}

        QToolButton#toolbarIconBtn:checked {{
            background-color: {c['ACCENT_LIGHT']};
            border-color: {c['BORDER']};
        }}

        /* ── Üst Çubuktaki Belge Sekmeleri (TIF PORT stili: üst köşe yuvarlak, alt çizgi düz) ── */
        QTabBar#workspaceTabBar {{
            background: transparent;
            border: none;
        }}

        QTabBar#workspaceTabBar::tab {{
            background-color: {c['TAB_INACTIVE']};
            color: {c['TEXT_MUTED']};
            border: 1px solid {c['BORDER']};
            border-bottom: 2px solid transparent;
            border-top-left-radius: 6px;
            border-top-right-radius: 6px;
            border-bottom-left-radius: 0px;
            border-bottom-right-radius: 0px;
            height: 30px;
            padding: 0px 4px 0px 10px;
            margin-right: 6px;
            font-size: 12px;
            font-weight: 500;
            min-width: 120px;
            max-width: 240px;
        }}

        QTabBar#workspaceTabBar::tab:selected {{
            background-color: {c['TAB_ACTIVE']};
            color: {c['TEXT_MAIN']};
            font-weight: 600;
            border: 1px solid {c['BORDER']};
            border-bottom: 2px solid {c['NAVY']};
            border-top-left-radius: 6px;
            border-top-right-radius: 6px;
            border-bottom-left-radius: 0px;
            border-bottom-right-radius: 0px;
        }}

        QTabBar#workspaceTabBar::tab:hover:!selected {{
            background-color: {c['BG_HOVER']};
            color: {c['TEXT_MAIN']};
        }}

        QPushButton#tabCloseBtn {{
            background: transparent;
            border: none;
            border-radius: 4px;
            padding: 0px;
            margin: 0px;
        }}

        QPushButton#tabCloseBtn:hover {{
            background-color: {c['BG_HOVER']};
        }}

        /* ── Sol Yazışma Bilgileri Paneli ── */
        #metadataPanel {{
            background-color: {c['BG_CARD']};
            border-right: 1px solid {c['BORDER']};
        }}

        #metadataScroll {{
            background-color: {c['BG_CARD']};
            border: none;
        }}

        #panelTopHeader {{
            background-color: {c['BG_TOOLBAR']};
            border-bottom: 1px solid {c['BORDER']};
        }}

        #panelHeaderTitle {{
            color: {c['NAVY']};
            font-size: 12px;
            font-weight: 700;
        }}

        #metaDivider {{
            background-color: {c['BORDER']};
        }}

        QFrame#metaInfoCard {{
            background-color: {c['INPUT_BG']};
            border: 1px solid {c['BORDER']};
            border-radius: 5px;
        }}

        #metaFieldLabel {{
            color: {c['TEXT_MUTED']};
            font-size: 11px;
            font-weight: 600;
            background: transparent;
        }}

        #metaFieldValue {{
            color: {c['TEXT_MAIN']};
            font-size: 13px;
            font-weight: 400;
            background: transparent;
        }}

        #metaSenderValue {{
            color: {c['TEXT_MAIN']};
            font-size: 13px;
            font-weight: 600;
            background: transparent;
        }}

        #metaRowValue {{
            color: {c['TEXT_MAIN']};
            font-size: 13px;
            font-weight: 500;
            background: transparent;
        }}

        QPushButton#copyButton {{
            background: transparent;
            border: none;
            border-radius: 4px;
            padding: 2px;
        }}

        QPushButton#copyButton:hover {{
            background-color: {c['BG_HOVER']};
        }}

        QPushButton#moreLinkButton {{
            color: {c['ACCENT']};
            border: none;
            background: transparent;
            font-size: 11px;
            font-weight: 600;
            padding: 0px 2px;
        }}

        QPushButton#moreLinkButton:hover {{
            text-decoration: underline;
        }}

        /* ── Belgeler ve Ekler ── */
        #fileTreeHeader {{
            color: {c['NAVY']};
            font-size: 12px;
            font-weight: 700;
        }}

        #fileCountBadge {{
            color: {c['TEXT_MUTED']};
            background-color: {c['BG_HOVER']};
            border-radius: 4px;
            padding: 1px 6px;
            font-size: 11px;
            font-weight: 600;
        }}

        #fileItemContainer {{
            background: transparent;
            border: none;
            border-radius: 6px;
            margin: 1px 4px;
        }}

        #fileItemContainer:hover {{
            background-color: {c['BG_HOVER']};
        }}

        #fileItemContainer[selected="true"] {{
            background-color: {c['BG_SELECTED']};
        }}

        #fileTreeDivider {{
            background-color: {c['BORDER']};
        }}

        /* ── Karşılama Ekranı (Mevcut yapı korunur) ── */
        #welcomePanel {{
            background-color: {c['BG_MAIN']};
        }}

        #welcomeTitle {{
            font-size: 58px;
            font-weight: 800;
            color: {c['TEXT_MAIN']};
        }}

        #welcomeSubtitle {{
            font-size: 14px;
            color: {c['TEXT_MUTED']};
            line-height: 1.5;
        }}

        #browseButton {{
            background-color: {c['ACCENT']};
            color: #FFFFFF;
            font-size: 14px;
            font-weight: bold;
            border-radius: 10px;
            border: none;
        }}

        #browseButton:hover {{
            background-color: {c['ACCENT_HOVER']};
        }}

        /* ── Belge Görüntüleme Alanı & Sağ İşlem Çubuğu ── */
        #viewerPanel {{
            background-color: {c['BG_WORKSPACE']};
        }}

        #viewerTabs::pane {{
            border: none;
            background-color: {c['BG_WORKSPACE']};
        }}

        #pdfView {{
            background-color: {c['BG_WORKSPACE']};
            border: none;
        }}

        #xmlViewer, #htmlViewer {{
            background-color: {c['BG_CARD']};
            color: {c['TEXT_MAIN']};
            border: none;
        }}

        #udfSidePanel {{
            background-color: {c['BG_TOOLBAR']};
            border-left: 1px solid {c['BORDER']};
        }}

        QPushButton#udfSideButton {{
            background-color: transparent;
            border: 1px solid transparent;
            border-radius: 6px;
            padding: 0px;
        }}

        QPushButton#udfSideButton:hover {{
            background-color: {c['ACCENT_LIGHT']};
            border-color: {c['BORDER']};
        }}

        QPushButton#udfSideButton:pressed {{
            background-color: {c['BG_SELECTED']};
        }}

        QPushButton#udfSideCloseBtn {{
            background-color: transparent;
            border: 1px solid transparent;
            border-radius: 6px;
            padding: 0px;
        }}

        QPushButton#udfSideCloseBtn:hover {{
            background-color: {c['BG_HOVER']};
            border-color: {c['BORDER']};
        }}

        #sidePanelDivider {{
            background-color: {c['BORDER']};
        }}

        /* ── Alt Durum ve Araç Çubuğu ── */
        #statusBar {{
            background-color: {c['STATUS_BG']};
            color: {c['STATUS_TEXT']};
            border-top: 1px solid {c['BORDER']};
        }}

        #statusText {{
            color: {c['STATUS_TEXT']};
            font-size: 11px;
            font-weight: 500;
        }}

        QToolButton#zoomButton, QToolButton#pageNavBtn {{
            padding: 0px;
            background: transparent;
            border: 1px solid transparent;
            border-radius: 4px;
        }}

        QToolButton#zoomButton:hover:enabled, QToolButton#pageNavBtn:hover:enabled {{
            background: {c['BG_HOVER']};
            border-color: {c['BORDER']};
        }}

        QToolButton#zoomButton:disabled, QToolButton#pageNavBtn:disabled {{
            background: transparent;
            border-color: transparent;
        }}

        #pageNavLabel {{
            color: {c['TEXT_MAIN']};
            font-size: 11px;
            font-weight: 600;
        }}

        #zoomLabel {{
            color: {c['TEXT_MAIN']};
            font-size: 11px;
            font-weight: 600;
        }}

        #zoomSlider::groove:horizontal {{
            background: {c['BORDER_STRONG']};
            height: 4px;
            border-radius: 2px;
        }}

        #zoomSlider::handle:horizontal {{
            background: {c['ACCENT']};
            width: 12px;
            height: 12px;
            margin: -4px 0;
            border-radius: 6px;
        }}

        #zoomSlider::handle:horizontal:hover {{
            background: {c['ACCENT_HOVER']};
        }}

        /* ── Scrollbar ── */
        QScrollBar:vertical {{
            background: transparent;
            width: 8px;
            margin: 0px;
        }}

        QScrollBar::handle:vertical {{
            background: {c['SCROLL_HANDLE']};
            border-radius: 4px;
            min-height: 24px;
        }}

        QScrollBar::handle:vertical:hover {{
            background: {c['TEXT_MUTED']};
        }}

        QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
            height: 0px;
        }}

        QScrollBar:horizontal {{
            background: transparent;
            height: 8px;
            margin: 0px;
        }}

        QScrollBar::handle:horizontal {{
            background: {c['SCROLL_HANDLE']};
            border-radius: 4px;
            min-width: 24px;
        }}

        QScrollBar::handle:horizontal:hover {{
            background: {c['TEXT_MUTED']};
        }}

        QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{
            width: 0px;
        }}

        /* ── Splitter ── */
        QSplitter::handle {{
            background-color: {c['BORDER']};
            width: 1px;
        }}

        QSplitter::handle:hover {{
            background-color: {c['ACCENT']};
        }}

        /* ── MessageBox / Dialog ── */
        QMessageBox {{
            background-color: {c['BG_CARD']};
        }}

        QMessageBox QLabel {{
            color: {c['TEXT_MAIN']};
            font-size: 12px;
        }}

        QMessageBox QPushButton {{
            background-color: {c['ACCENT']};
            color: #FFFFFF;
            border: none;
            border-radius: 6px;
            padding: 6px 18px;
            font-weight: 600;
            min-height: 20px;
        }}

        QMessageBox QPushButton:hover {{
            background-color: {c['ACCENT_HOVER']};
        }}
        """
