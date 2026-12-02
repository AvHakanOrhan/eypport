"""
settings_dialog.py — EYP Port Ayarlar ve Yardım Penceresi

TIF PORT tasarım standardı:
- Düz yatay navigasyon sekmeleri (Hakkında, Ayarlar, Yardım, Lisans)
- Açık ve koyu tema uyumlu, DPI ölçeklendirmeye esnek pencere
- HKCU kayıt defterinden salt okuma ilk durum senkronizasyonu
- Tümünü kopyalanabilir Lisans görünümü (LICENSE.md / LICENSE.txt değiştirilmeden okunur)
"""

import os
import sys
from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QTabWidget,
    QLabel, QPushButton, QCheckBox, QTextBrowser,
    QWidget, QFrame, QApplication, QScrollArea
)
from PySide6.QtCore import Qt, QSize, QUrl, QRectF, QTimer
from PySide6.QtGui import (
    QFont, QPixmap, QDesktopServices, QPainter, QColor, QPen, QBrush
)

from ..utils.lucide_icons import get_icon
from ..utils.paths import assets_dir, bundle_root
from ..utils.msix import is_msix_packaged
from ..utils.theme_manager import ThemeManager
from .app_dialog import AppDialog, DialogAction
from .toast_notification import show_success_toast


class ToggleSwitch(QCheckBox):
    """Kompakt, yüksek kontrastlı pill toggle anahtarı (38x20 px)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(38, 20)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def sizeHint(self) -> QSize:
        return QSize(38, 20)

    def hitButton(self, pos) -> bool:
        return self.contentsRect().contains(pos)

    def paintEvent(self, event):
        c = ThemeManager.instance().colors
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        rect = QRectF(0.5, 0.5, self.width() - 1.0, self.height() - 1.0)
        radius = rect.height() / 2.0

        if not self.isEnabled():
            track_col = QColor(c["BORDER"])
            knob_col = QColor(c["BG_MAIN"])
        elif self.isChecked():
            track_col = QColor(c["ACCENT"])
            knob_col = QColor("#FFFFFF")
        else:
            track_col = QColor("#CBD5E1" if not ThemeManager.instance().is_dark else "#475569")
            knob_col = QColor("#FFFFFF")

        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(track_col))
        p.drawRoundedRect(rect, radius, radius)

        knob_d = self.height() - 4.0
        knob_x = (self.width() - knob_d - 2.0) if self.isChecked() else 2.0
        knob_rect = QRectF(knob_x, 2.0, knob_d, knob_d)

        p.setBrush(QBrush(knob_col))
        p.drawEllipse(knob_rect)
        p.end()


class SettingsDialog(QDialog):
    """EYP Port — Ayarlar ve Yardım diyaloğu."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("EYP Port — Ayarlar ve Yardım")
        self.setMinimumSize(580, 460)
        self.resize(640, 520)
        self._license_plain_text = ""
        self._setup_ui()
        self._load_registry_state()
        self._update_footer_buttons(self.tabs.currentIndex())

    def _setup_ui(self):
        c = ThemeManager.instance().colors
        is_dark = ThemeManager.instance().is_dark
        active_tab_color = "#E2E8F0" if is_dark else c["NAVY"]
        active_tab_line = "#60A5FA" if is_dark else c["NAVY"]

        self.setStyleSheet(f"""
            QDialog {{
                background-color: {c['BG_CARD']};
                color: {c['TEXT_MAIN']};
                font-family: 'Segoe UI', system-ui, sans-serif;
                font-size: 13px;
            }}
            QTabWidget#settingsTabs::pane {{
                border: none;
                border-top: 1px solid {c['BORDER']};
                background-color: {c['BG_CARD']};
            }}
            QTabWidget#settingsTabs::tab-bar {{
                left: 16px;
            }}
            QTabWidget#settingsTabs QTabBar {{
                background-color: {c['BG_TOOLBAR']};
            }}
            QTabWidget#settingsTabs QTabBar::tab {{
                background: transparent;
                border: none;
                border-bottom: 2px solid transparent;
                color: {c['TEXT_MUTED']};
                font-size: 13px;
                font-weight: 500;
                height: 35px;
                padding: 0px 14px;
                margin-right: 4px;
            }}
            QTabWidget#settingsTabs QTabBar::tab:hover:!selected {{
                color: {c['TEXT_MAIN']};
            }}
            QTabWidget#settingsTabs QTabBar::tab:selected {{
                color: {active_tab_color};
                font-weight: 600;
                border-bottom: 2px solid {active_tab_line};
            }}
            QLabel#sectionHeading {{
                font-size: 15px;
                font-weight: 700;
                color: {active_tab_color};
            }}
            QLabel#rowTitle {{
                font-size: 13px;
                font-weight: 600;
                color: {c['TEXT_MAIN']};
            }}
            QLabel#rowDesc {{
                font-size: 11px;
                color: {c['TEXT_MUTED']};
            }}
            QLabel#infoKey {{
                font-size: 12px;
                font-weight: 600;
                color: {c['TEXT_MUTED']};
            }}
            QLabel#infoVal {{
                font-size: 13px;
                color: {c['TEXT_MAIN']};
            }}
            QFrame#thinDivider {{
                background-color: {c['BORDER']};
                max-height: 1px;
                min-height: 1px;
            }}
            QFrame#dialogFooter {{
                background-color: {c['BG_TOOLBAR']};
                border-top: 1px solid {c['BORDER']};
            }}
            QPushButton#primaryBtn {{
                background-color: {c['ACCENT']};
                color: #FFFFFF;
                border: none;
                border-radius: 6px;
                padding: 0px 16px;
                min-height: 32px;
                max-height: 32px;
                font-size: 12px;
                font-weight: 600;
            }}
            QPushButton#primaryBtn:hover {{
                background-color: {c['ACCENT_HOVER']};
            }}
            QPushButton#secondaryBtn {{
                background-color: {c['BG_CARD']};
                color: {c['TEXT_MAIN']};
                border: 1px solid {c['BORDER']};
                border-radius: 6px;
                padding: 0px 14px;
                min-height: 32px;
                max-height: 32px;
                font-size: 12px;
                font-weight: 500;
            }}
            QPushButton#secondaryBtn:hover {{
                background-color: {c['BG_HOVER']};
                border-color: {c['BORDER_STRONG']};
            }}
            QPushButton#compactBtn {{
                background-color: {c['BG_TOOLBAR']};
                color: {c['TEXT_MAIN']};
                border: 1px solid {c['BORDER']};
                border-radius: 5px;
                padding: 0px 10px;
                min-height: 26px;
                max-height: 26px;
                font-size: 11px;
                font-weight: 600;
            }}
            QPushButton#compactBtn:hover {{
                background-color: {c['BG_HOVER']};
                border-color: {c['BORDER_STRONG']};
            }}
            QPushButton#linkBtn {{
                background: transparent;
                border: none;
                color: {c['ACCENT'] if not is_dark else '#60A5FA'};
                font-size: 13px;
                font-weight: 600;
                padding: 0px;
                text-align: left;
            }}
            QPushButton#linkBtn:hover {{
                text-decoration: underline;
            }}
            QPushButton#settingsLinkRow {{
                background-color: {c['BG_TOOLBAR']};
                color: {c['ACCENT'] if not is_dark else '#60A5FA'};
                border: 1px solid {c['BORDER']};
                border-radius: 6px;
                padding: 8px 12px;
                text-align: left;
                font-size: 12px;
                font-weight: 600;
            }}
            QPushButton#settingsLinkRow:hover {{
                background-color: {c['BG_HOVER']};
                border-color: {c['BORDER_STRONG']};
            }}
            QTextBrowser#contentBrowser {{
                background-color: {c['BG_CARD']};
                color: {c['TEXT_MAIN']};
                border: 1px solid {c['BORDER']};
                border-radius: 6px;
                padding: 12px;
                font-size: 13px;
            }}
            QScrollArea {{
                background: transparent;
                border: none;
            }}
            QScrollBar:vertical {{
                background: transparent;
                width: 8px;
                margin: 2px;
            }}
            QScrollBar::handle:vertical {{
                background: {c['SCROLL_HANDLE']};
                border-radius: 4px;
                min-height: 28px;
            }}
            QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
                height: 0px;
            }}
        """)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        # Üst sekme çubuğu (düz yatay navigasyon)
        self.tabs = QTabWidget()
        self.tabs.setObjectName("settingsTabs")
        self.tabs.setDocumentMode(True)
        self.tabs.tabBar().setExpanding(False)
        self.tabs.tabBar().setDrawBase(False)

        self.tabs.addTab(self._create_about_tab(), "Hakkında")
        self.tabs.addTab(self._create_settings_tab(), "Ayarlar")
        self.tabs.addTab(self._create_help_tab(), "Yardım")
        self.tabs.addTab(self._create_license_tab(), "Lisans")
        self.tabs.currentChanged.connect(self._update_footer_buttons)

        layout.addWidget(self.tabs, 1)

        # ── Alt Bilgi / Eylem Çubuğu ──
        footer = QFrame()
        footer.setObjectName("dialogFooter")
        f_layout = QHBoxLayout(footer)
        f_layout.setContentsMargins(16, 10, 16, 10)
        f_layout.setSpacing(8)
        f_layout.addStretch()

        self.apply_btn = QPushButton("Uygula ve Kaydet")
        self.apply_btn.setObjectName("primaryBtn")
        self.apply_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.apply_btn.clicked.connect(self._apply_registry_settings)
        f_layout.addWidget(self.apply_btn)

        close_btn = QPushButton("Kapat")
        close_btn.setObjectName("secondaryBtn")
        close_btn.setFixedWidth(88)
        close_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        close_btn.clicked.connect(self.accept)
        f_layout.addWidget(close_btn)

        layout.addWidget(footer)

    def _update_footer_buttons(self, tab_index: int):
        """'Uygula ve Kaydet' butonunu yalnızca Ayarlar sekmesinde ve Store dışı kurulumda gösterir."""
        is_settings_tab = (tab_index == 1)
        self.apply_btn.setVisible(is_settings_tab and not is_msix_packaged())

    def _make_divider(self) -> QFrame:
        line = QFrame()
        line.setObjectName("thinDivider")
        line.setFrameShape(QFrame.Shape.NoFrame)
        line.setFixedHeight(1)
        return line

    # ═══════════════════════════════════════════════════════════
    # 1. HAKKINDA SEKMESİ
    # ═══════════════════════════════════════════════════════════
    def _create_about_tab(self) -> QWidget:
        c = ThemeManager.instance().colors
        is_dark = ThemeManager.instance().is_dark

        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(10)

        # Üst kimlik bloğu: Logo (68x68) ile dikey ortalanmış ürün adı ve alt açıklama
        top_row = QHBoxLayout()
        top_row.setContentsMargins(0, 0, 0, 0)
        top_row.setSpacing(12)

        logo_lbl = QLabel()
        logo_lbl.setFixedSize(68, 68)
        logo_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        home_logo_path = assets_dir() / "home_logo.png"
        app_icon_path = assets_dir() / "app_icon.png"
        icon_path = str(app_icon_path if app_icon_path.exists() else home_logo_path)
        pix = QPixmap(icon_path)
        if not pix.isNull():
            dpr = max(2.0, self.devicePixelRatioF())
            phys = int(round(68 * dpr))
            scaled_pix = pix.scaled(
                phys, phys,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
            scaled_pix.setDevicePixelRatio(dpr)
            logo_lbl.setPixmap(scaled_pix)
        top_row.addWidget(logo_lbl, 0, Qt.AlignmentFlag.AlignVCenter)

        title_col = QVBoxLayout()
        title_col.setContentsMargins(0, 0, 0, 0)
        title_col.setSpacing(2)
        title_col.setAlignment(Qt.AlignmentFlag.AlignVCenter)

        name_lbl = QLabel("EYP Port")
        name_lbl.setStyleSheet(
            f"font-size: 20px; font-weight: 700; color: {'#F1F5F9' if is_dark else c['NAVY']};"
        )
        title_col.addWidget(name_lbl)

        subtitle_lbl = QLabel("Elektronik Yazışma ve Belge Görüntüleyici")
        subtitle_lbl.setStyleSheet(f"font-size: 13px; font-weight: 500; color: {c['TEXT_MUTED']};")
        title_col.addWidget(subtitle_lbl)

        top_row.addLayout(title_col, 1)
        layout.addLayout(top_row)

        # Açıklama metni
        desc_lbl = QLabel(
            "Elektronik yazışma paketlerini, e-posta iletilerini ve UYAP belgelerini "
            "görüntülemek, incelemek ve yönetmek için geliştirilmiş masaüstü uygulaması."
        )
        desc_lbl.setWordWrap(True)
        desc_lbl.setStyleSheet(f"font-size: 13px; color: {c['TEXT_MAIN']}; line-height: 1.45;")
        layout.addWidget(desc_lbl)

        layout.addWidget(self._make_divider())

        # İki sütunlu bilgi satırları (Sürüm, Yazılım, Web Sitesi, Desteklenen Biçimler)
        app_ver = (QApplication.applicationVersion() or "1.0.7").strip()
        info_rows = [
            ("Sürüm", app_ver, False),
            ("Yazılım", "Av. Hakan Orhan", False),
            ("Web Sitesi", "www.baroport.com", True),
            ("Desteklenen Biçimler", ".eyp, .eml, .udf, .imz, .zip", False),
        ]
        info_box = QVBoxLayout()
        info_box.setContentsMargins(0, 2, 0, 2)
        info_box.setSpacing(6)
        for key, val, is_link in info_rows:
            row = QHBoxLayout()
            row.setContentsMargins(0, 0, 0, 0)
            row.setSpacing(12)

            k_lbl = QLabel(key)
            k_lbl.setObjectName("infoKey")
            k_lbl.setFixedWidth(150)
            row.addWidget(k_lbl)

            if is_link:
                link = QPushButton(val)
                link.setObjectName("linkBtn")
                link.setCursor(Qt.CursorShape.PointingHandCursor)
                link.clicked.connect(lambda: QDesktopServices.openUrl(QUrl("https://www.baroport.com")))
                row.addWidget(link)
                row.addStretch()
            else:
                v_lbl = QLabel(val)
                v_lbl.setObjectName("infoVal")
                v_lbl.setWordWrap(True)
                v_lbl.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
                row.addWidget(v_lbl, 1)

            info_box.addLayout(row)
        layout.addLayout(info_box)

        layout.addStretch()

        layout.addWidget(self._make_divider())

        copyright_lbl = QLabel("© 2026 Av. Hakan Orhan. Tüm hakları saklıdır.")
        copyright_lbl.setStyleSheet(f"font-size: 12px; color: {c['TEXT_MUTED']};")
        layout.addWidget(copyright_lbl)

        return tab

    # ═══════════════════════════════════════════════════════════
    # 2. AYARLAR SEKMESİ
    # ═══════════════════════════════════════════════════════════
    def _create_settings_tab(self) -> QWidget:
        c = ThemeManager.instance().colors

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.viewport().setStyleSheet(f"background-color: {c['BG_CARD']};")

        tab = QWidget()
        tab.setStyleSheet(f"background-color: {c['BG_CARD']};")
        layout = QVBoxLayout(tab)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(12)

        heading = QLabel("Windows Entegrasyonu")
        heading.setObjectName("sectionHeading")
        layout.addWidget(heading)

        def _add_toggle_row(title: str, desc: str) -> ToggleSwitch:
            row_widget = QWidget()
            r_layout = QHBoxLayout(row_widget)
            r_layout.setContentsMargins(0, 6, 0, 6)
            r_layout.setSpacing(12)

            text_col = QVBoxLayout()
            text_col.setContentsMargins(0, 0, 0, 0)
            text_col.setSpacing(2)

            t_lbl = QLabel(title)
            t_lbl.setObjectName("rowTitle")
            text_col.addWidget(t_lbl)

            d_lbl = QLabel(desc)
            d_lbl.setObjectName("rowDesc")
            d_lbl.setWordWrap(True)
            text_col.addWidget(d_lbl)

            r_layout.addLayout(text_col, 1)

            sw = ToggleSwitch()
            r_layout.addWidget(sw, 0, Qt.AlignmentFlag.AlignVCenter)
            return row_widget, sw

        self._assoc_rows_container = QWidget()
        rows_layout = QVBoxLayout(self._assoc_rows_container)
        rows_layout.setContentsMargins(0, 0, 0, 0)
        rows_layout.setSpacing(0)

        w_eyp, self.cb_assoc_eyp = _add_toggle_row(
            "EYP Dosyaları", "Elektronik yazışma paketleri (.eyp)"
        )
        w_eml, self.cb_assoc_eml = _add_toggle_row(
            "EML Dosyaları", "E-posta ve KEP iletileri (.eml)"
        )
        w_imz, self.cb_assoc_imz = _add_toggle_row(
            "IMZ Dosyaları", "İmzalı dosyalar (.imz)"
        )
        w_ctx, self.cb_context_menu = _add_toggle_row(
            "Sağ Tık Menüsü", "EYP Port ile aç seçeneğini ekle."
        )

        rows_layout.addWidget(w_eyp)
        rows_layout.addWidget(self._make_divider())
        rows_layout.addWidget(w_eml)
        rows_layout.addWidget(self._make_divider())
        rows_layout.addWidget(w_imz)
        rows_layout.addWidget(self._make_divider())
        rows_layout.addWidget(w_ctx)

        layout.addWidget(self._assoc_rows_container)

        if is_msix_packaged():
            self._assoc_rows_container.setVisible(False)
            msix_info = QLabel(
                "Microsoft Store sürümünde uzantı ilişkilendirme ve sağ tık menüsü "
                "uygulama içinden değiştirilemez. Varsayılan uygulamayı Windows Ayarları "
                "üzerinden seçebilirsiniz."
            )
            msix_info.setWordWrap(True)
            msix_info.setStyleSheet(
                f"color: {c['TEXT_MUTED']}; font-size: 12px; padding: 8px 10px; "
                f"background-color: {c['BG_TOOLBAR']}; border: 1px solid {c['BORDER']}; border-radius: 6px;"
            )
            layout.addWidget(msix_info)

        layout.addWidget(self._make_divider())

        # Windows Varsayılan Uygulamalar bağlantısı (kompakt satır)
        defaults_title = QLabel("Sistem Varsayılan Uygulamaları")
        defaults_title.setObjectName("rowTitle")
        layout.addWidget(defaults_title)

        defaults_desc = QLabel(
            "Windows 10/11 dosya varsayılanlarını sistem düzeyinde yönetmek için Windows Ayarlarını açın."
        )
        defaults_desc.setObjectName("rowDesc")
        defaults_desc.setWordWrap(True)
        layout.addWidget(defaults_desc)

        self.windows_settings_btn = QPushButton("  Windows Varsayılan Uygulama Ayarlarını Aç")
        self.windows_settings_btn.setObjectName("settingsLinkRow")
        self.windows_settings_btn.setIcon(get_icon("external-link", c["ACCENT"], 15))
        self.windows_settings_btn.setIconSize(QSize(15, 15))
        self.windows_settings_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.windows_settings_btn.clicked.connect(self._open_windows_defaults)
        layout.addWidget(self.windows_settings_btn)

        if is_msix_packaged():
            howto_btn = QPushButton("Nasıl varsayılan yaparım?")
            howto_btn.setObjectName("linkBtn")
            howto_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            howto_btn.clicked.connect(self._show_default_apps_howto)
            layout.addWidget(howto_btn)

        layout.addStretch()
        scroll.setWidget(tab)
        return scroll

    def _load_registry_state(self):
        """HKCU\\Software\\Classes anahtarlarından mevcut ilişkilendirme durumunu salt okuma olarak yükler."""
        if sys.platform != "win32" or is_msix_packaged():
            return
        try:
            import winreg
        except Exception:
            return

        def _read_default(subkey: str) -> str:
            try:
                with winreg.OpenKey(winreg.HKEY_CURRENT_USER, subkey, 0, winreg.KEY_READ) as k:
                    val, _ = winreg.QueryValueEx(k, "")
                    return str(val or "")
            except OSError:
                return ""

        def _key_exists(subkey: str) -> bool:
            try:
                with winreg.OpenKey(winreg.HKEY_CURRENT_USER, subkey, 0, winreg.KEY_READ):
                    return True
            except OSError:
                return False

        self.cb_assoc_eyp.setChecked(_read_default(r"Software\Classes\.eyp").startswith("EypPort"))
        self.cb_assoc_eml.setChecked(_read_default(r"Software\Classes\.eml").startswith("EypPort"))
        self.cb_assoc_imz.setChecked(_read_default(r"Software\Classes\.imz").startswith("EypPort"))
        self.cb_context_menu.setChecked(_key_exists(r"Software\Classes\*\shell\EypPort"))

    def _open_windows_defaults(self):
        """Windows Varsayılan Uygulama ayarlarını açar."""
        try:
            os.startfile("ms-settings:defaultapps")
        except Exception as e:
            AppDialog.error(
                self,
                "Windows Ayarları",
                "Windows ayarları açılamadı.",
                "Varsayılan uygulama ayarları sayfası başlatılamadı.",
                details=str(e),
            )

    def _show_default_apps_howto(self):
        """Microsoft Store sürümü için varsayılan uygulama ayarlama rehberi."""
        description = (
            "Microsoft Store sürümünde dosya ilişkilendirmeleri uygulama içinden otomatik yapılamaz.\n\n"
            "1) Bir .eyp, .eml veya .imz dosyasına sağ tıklayın.\n"
            "2) Birlikte aç › Başka bir uygulama seç yolunu izleyin.\n"
            "3) EYP Port uygulamasını seçin ve 'Her zaman' seçeneğini işaretleyin.\n\n"
            "Alternatif: Ayarlar › Uygulamalar › Varsayılan uygulamalar › EYP Port"
        )
        choice = AppDialog.custom(
            self,
            title="Nasıl Varsayılan Yapılır?",
            message="Microsoft Store sürümünde dosya ilişkilendirmesi",
            description=description,
            kind="info",
            actions=[
                DialogAction(key="close", label="Kapat", primary=False, is_cancel=True),
                DialogAction(key="open_settings", label="Windows Ayarlarını Aç", primary=True, is_cancel=False),
            ],
            default_key="open_settings",
        )
        if choice == "open_settings":
            self._open_windows_defaults()

    # ═══════════════════════════════════════════════════════════
    # 3. YARDIM SEKMESİ
    # ═══════════════════════════════════════════════════════════
    def _create_help_tab(self) -> QWidget:
        c = ThemeManager.instance().colors
        is_dark = ThemeManager.instance().is_dark

        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(10)

        header = QLabel("Yardım")
        header.setObjectName("sectionHeading")
        layout.addWidget(header)

        browser = QTextBrowser()
        browser.setObjectName("contentBrowser")
        browser.setReadOnly(True)
        browser.setOpenExternalLinks(True)

        heading_col = "#E2E8F0" if is_dark else c["NAVY"]
        sub_col = c["TEXT_MAIN"]
        muted_col = c["TEXT_MUTED"]
        border_col = c["BORDER"]
        kbd_bg = c["BG_TOOLBAR"]
        kbd_bd = c["BORDER_STRONG"]
        row_alt = c["BG_TOOLBAR"]

        html = f"""<!DOCTYPE html>
<html lang="tr">
<head>
<meta charset="utf-8">
<style>
  body {{
    font-family: 'Segoe UI', system-ui, sans-serif;
    font-size: 13px;
    line-height: 1.55;
    color: {sub_col};
    margin: 0;
  }}
  h3 {{
    font-size: 15px;
    font-weight: 700;
    color: {heading_col};
    margin: 14px 0 6px 0;
    padding-bottom: 4px;
    border-bottom: 1px solid {border_col};
  }}
  h3:first-child {{ margin-top: 0; }}
  p {{ margin: 0 0 8px 0; }}
  ul {{ margin: 0 0 8px 0; padding-left: 18px; }}
  li {{ margin-bottom: 4px; }}
  .q {{ font-weight: 600; color: {heading_col}; margin-top: 8px; margin-bottom: 2px; }}
  .a {{ color: {muted_col}; margin-bottom: 8px; }}
  table.shortcuts {{
    width: 100%;
    border-collapse: collapse;
    margin: 6px 0 8px 0;
  }}
  table.shortcuts th {{
    text-align: left;
    font-size: 12px;
    font-weight: 600;
    color: {muted_col};
    padding: 6px 8px;
    border-bottom: 1px solid {border_col};
  }}
  table.shortcuts td {{
    padding: 6px 8px;
    border-bottom: 1px solid {border_col};
    font-size: 13px;
  }}
  table.shortcuts tr:nth-child(even) td {{
    background: {row_alt};
  }}
  .kbd {{
    display: inline-block;
    background: {kbd_bg};
    border: 1px solid {kbd_bd};
    border-radius: 4px;
    padding: 1px 6px;
    font-family: 'Cascadia Mono', 'Consolas', monospace;
    font-size: 11px;
    font-weight: 600;
    color: {heading_col};
  }}
</style>
</head>
<body>
  <h3>Temel Özellikler</h3>
  <p>EYP Port; UYAP, UETS ve KEP üzerinden iletilen <b>.eyp</b>, <b>.eml</b>, <b>.udf</b>, <b>.imz</b> ve uyumlu <b>.zip</b> belgelerini tamamen yerel ve çevrimdışı olarak tek pencerede açıp incelemenizi sağlar.</p>

  <h3>Ana Ekran, Dosya Açma ve Son Belgeler</h3>
  <ul>
    <li>Ana ekrandaki <b>EYP / EML / KEP Aç (Ctrl+O)</b> ve <b>UYAP UDF Belgesi Aç (Ctrl+U)</b> kartlarını, üst araç çubuğunu kullanabilir ya da tekli/çoklu dosyaları doğrudan pencereye sürükleyip bırakabilirsiniz.</li>
    <li>Açtığınız belgeler hızlı erişim için ana ekrandaki <b>Son Açılan Belgeler</b> kartında listelenir; satıra tıklayarak belgeyi yeniden açabilir, satır sonundaki <b>×</b> ile tekil olarak kaldırabilir veya <b>Temizle</b> bağlantısıyla listeyi sıfırlayabilirsiniz.</li>
    <li>Açık belge yokken veya Ana Ekran görünümündeyken sol <b>Yazışma Bilgileri</b> paneli ve alt yakınlaştırma kontrolleri otomatik olarak gizlenir; belge açıldığında otomatik geri gelir.</li>
    <li>Birden fazla paket ve ek aynı anda üst çalışma çubuğundaki sekmelerde açılabilir; sekmeler sürüklenerek sıralanabilir ve <b>Ctrl+W</b> ile kapatılabilir.</li>
    <li>Belge açıkken sol panel üst çubuktaki panel butonuyla daraltılabilir veya ayırıcı çizgiden yeniden boyutlandırılabilir.</li>
  </ul>

  <h3>Elektronik Yazışma Paketleri ve EML / KEP</h3>
  <p>EYP paketleri açıldığında üst yazı otomatik olarak görüntülenir; Gönderen, Alıcı, Konu, Tarih, Sayı ve İleti ID bilgileri sol panelde salt okunur ve seçilebilir biçimde listelenir. Birden fazla alıcı varsa dağıtım listesi bağlantısı üzerinden tüm alıcılar incelenebilir. EML ve KEP iletilerindeki HTML içerikler güvenlik amacıyla kayıt dışı profilde, uzak kaynaklar ve JavaScript kapalı olarak görüntülenir.</p>

  <h3>UDF Belgeleri</h3>
  <p>UYAP <b>.udf</b> belgeleri; orantılı tablo/kenarlık yapısı, <code>TabSet</code> cetvel hizalaması, sayfa numaralama, doğrulama QR kodu ve gömülü görsellerle gerçek sayfa düzenine uygun biçimde açılır. Merkezi dizini eksik veya bozuk UDF arşivleri otomatik olarak kurtarılır. Belge üzerinde düzenleme gerektiğinde sağ işlem çubuğundaki <b>UYAP Editör ile Aç</b> düğmesi ile dosya harici editörde açılabilir.</p>

  <h3>Belge ve Ek İşlemleri</h3>
  <ul>
    <li>Sol paneldeki <b>Belgeler ve Ekler</b> listesinden üst yazıya, eklere ve iç içe paketlere tek tıkla geçiş yapılır.</li>
    <li>Sağ işlem çubuğundan belgeyi yazdırabilir, paketi dışa aktarabilir, dosya yolunu kopyalayabilir, PDF belgelerini varsayılan PDF okuyucuda, UDF belgelerini UYAP Editör ile açabilir veya tüm sekmeleri kapatabilirsiniz.</li>
  </ul>

  <h3>İmza, Mühür ve Güvenlik</h3>
  <p>Sol listedeki <b>Paraf, İmza ve Mühür</b> öğesi paket içindeki imza, mühür, paraf, kurum ve SHA-512 dosya özeti bilgilerini özetler. EYP paketlerinde <code>paketozeti.xml</code> mevcutsa SHA-512 dosya bütünlüğü kontrol edilir; kriptografik imza geçerliliği ve sertifika güven zinciri doğrulaması uygulama tarafından yapılmaz. Geçici çalışma klasörleri uygulama kapanırken otomatik temizlenir.</p>

  <h3>Yazdırma ve Dışa Aktarma</h3>
  <ul>
    <li><b>Yazdır (Ctrl+P):</b> Aktif sekmedeki PDF, görsel, HTML, UDF veya imza raporunu yüksek çözünürlüklü (HiDPI) ölçeklemeyle doğrudan yazıcıya ya da PDF yazıcısına gönderir.</li>
    <li><b>Dışa Aktar (Ctrl+E):</b> Aktif paket içindeki tüm belge ve ekleri seçeceğiniz bir klasöre çıkarır.</li>
  </ul>

  <h3>Windows Entegrasyonu</h3>
  <p>Ayarlar sekmesinden <code>.eyp</code>, <code>.eml</code> ve <code>.imz</code> uzantılarını EYP Port ile ilişkilendirebilir, sağ tık menüsüne <b>EYP Port ile Aç</b> seçeneğini ekleyebilir veya Windows Varsayılan Uygulamalar penceresine hızlıca ulaşabilirsiniz.</p>

  <h3>Klavye Kısayolları</h3>
  <table class="shortcuts">
    <tr><th style="width: 140px;">Kısayol</th><th>İşlev</th></tr>
    <tr><td><span class="kbd">Ctrl</span> + <span class="kbd">O</span></td><td>Desteklenen dosya aç (EYP, EML, UDF, IMZ, ZIP)</td></tr>
    <tr><td><span class="kbd">Ctrl</span> + <span class="kbd">U</span></td><td>UYAP UDF belgesi aç</td></tr>
    <tr><td><span class="kbd">Ctrl</span> + <span class="kbd">W</span></td><td>Aktif sekmeyi kapat</td></tr>
    <tr><td><span class="kbd">Ctrl</span> + <span class="kbd">P</span></td><td>Aktif belgeyi yazdır</td></tr>
    <tr><td><span class="kbd">Ctrl</span> + <span class="kbd">E</span></td><td>Aktif paketi klasöre dışa aktar</td></tr>
    <tr><td><span class="kbd">F11</span></td><td>Tam ekran görünümünü aç / kapat</td></tr>
  </table>

  <h3>Sık Sorulan Sorular</h3>
  <div class="q">Açık belge yokken sol panel neden görünmüyor?</div>
  <div class="a">Yazışma bilgileri ve ekler ağacı yalnızca açık bir belge varken anlamlı olduğundan ana ekranda otomatik gizlenir. Herhangi bir dosya açtığınızda sol panel ve yakınlaştırma araçları otomatik olarak görünür.</div>

  <div class="q">Son açılan belgeler listesini nasıl temizlerim?</div>
  <div class="a">Ana ekrandaki <b>Son Açılan Belgeler</b> kartında tek bir kaydı kaldırmak için satır sonundaki <b>×</b> simgesine, tüm listeyi silmek için sağ üstteki <b>Temizle</b> bağlantısına tıklayabilirsiniz.</div>

  <div class="q">Birden fazla EYP paketini aynı anda açabilir miyim?</div>
  <div class="a">Evet. Her paketin üst yazısı üst sekme çubuğunda paket sayısı veya dosya adıyla ayırt edilerek açılır; sekmeler arası geçişte sol panel otomatik olarak ilgili pakete güncellenir.</div>

  <div class="q">Sayı ve İleti ID bilgilerini nasıl kopyalarım?</div>
  <div class="a">Sol yazışma bilgileri panelinde Sayı ve İleti ID satırlarının yanındaki kopyala ikonuna tıklayabilir veya herhangi bir alan metnini fare ile seçerek kopyalayabilirsiniz.</div>

  <div class="q">UDF belgesinde düzenleme yapabilir miyim?</div>
  <div class="a">EYP Port bir görüntüleyicidir. Düzenleme için sağ işlem çubuğundaki UYAP Editör ile Aç butonunu kullanabilirsiniz.</div>
</body>
</html>"""
        browser.setHtml(html)
        layout.addWidget(browser, 1)
        return tab

    # ═══════════════════════════════════════════════════════════
    # 4. LİSANS SEKMESİ
    # ═══════════════════════════════════════════════════════════
    def _create_license_tab(self) -> QWidget:
        c = ThemeManager.instance().colors
        is_dark = ThemeManager.instance().is_dark

        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(10)

        top_row = QHBoxLayout()
        top_row.setSpacing(8)

        title_lbl = QLabel("EYP Port – Son Kullanıcı Lisans Sözleşmesi")
        title_lbl.setObjectName("sectionHeading")
        top_row.addWidget(title_lbl, 1)

        self.btn_copy_license = QPushButton("Tümünü Kopyala")
        self.btn_copy_license.setObjectName("compactBtn")
        self.btn_copy_license.setIcon(get_icon("copy", c["TEXT_MAIN"], 13))
        self.btn_copy_license.setIconSize(QSize(13, 13))
        self.btn_copy_license.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_copy_license.clicked.connect(self._copy_license_text)
        top_row.addWidget(self.btn_copy_license)

        layout.addLayout(top_row)

        license_view = QTextBrowser()
        license_view.setObjectName("contentBrowser")
        license_view.setReadOnly(True)
        license_view.setOpenExternalLinks(True)
        license_view.setFont(QFont("Segoe UI", 10))

        heading_col = "#E2E8F0" if is_dark else c["NAVY"]
        body_col = c["TEXT_MAIN"]
        license_view.document().setDefaultStyleSheet(f"""
            body, p, li {{
                color: {body_col};
                font-family: 'Segoe UI', system-ui, sans-serif;
                font-size: 13px;
                line-height: 1.55;
            }}
            h1 {{
                color: {heading_col};
                font-size: 15px;
                font-weight: 700;
                margin-top: 12px;
                margin-bottom: 6px;
            }}
            h2, h3, h4 {{
                color: {heading_col};
                font-size: 14px;
                font-weight: 700;
                margin-top: 14px;
                margin-bottom: 6px;
            }}
            p {{
                margin-top: 0px;
                margin-bottom: 8px;
            }}
            ul, ol {{
                margin-top: 0px;
                margin-bottom: 8px;
            }}
        """)

        base_dir = bundle_root()
        md_path = str(base_dir / "LICENSE.md")
        txt_path = str(base_dir / "LICENSE.txt")

        content_loaded = False
        if os.path.exists(md_path):
            try:
                with open(md_path, "r", encoding="utf-8") as f:
                    content = f.read()
                    if content.strip():
                        license_view.setMarkdown(content)
                        self._license_plain_text = license_view.toPlainText()
                        content_loaded = True
            except Exception:
                pass

        if not content_loaded and os.path.exists(txt_path):
            try:
                with open(txt_path, "r", encoding="utf-8") as f:
                    content = f.read()
                    license_view.setPlainText(content)
                    self._license_plain_text = content
                    content_loaded = True
            except Exception:
                pass

        if not content_loaded:
            fallback = "Lisans sözleşmesi dosyası (LICENSE.md veya LICENSE.txt) bulunamadı."
            license_view.setPlainText(fallback)
            self._license_plain_text = fallback

        layout.addWidget(license_view, 1)
        return tab

    def _copy_license_text(self):
        """Lisans metninin tamamını panoya kopyalar."""
        if not self._license_plain_text:
            return
        clipboard = QApplication.clipboard()
        if clipboard:
            clipboard.setText(self._license_plain_text)
            self.btn_copy_license.setText("Kopyalandı")
            show_success_toast(self, "Lisans metni panoya kopyalandı.")
            QTimer.singleShot(1500, self, lambda: self.btn_copy_license.setText("Tümünü Kopyala"))

    # ═══════════════════════════════════════════════════════════
    # WINDOWS REGISTRY İŞLEMLERİ (Mevcut altyapı korunur)
    # ═══════════════════════════════════════════════════════════
    def _apply_registry_settings(self):
        """Windows Kayıt Defteri işlemlerini gerçekleştirir."""
        if sys.platform != "win32":
            AppDialog.warning(
                self,
                "Desteklenmeyen Platform",
                "Bu özellik yalnızca Windows işletim sisteminde çalışır.",
                "Dosya ilişkilendirme ve sağ tık menüsü ayarları Windows kayıt defteri gerektirir.",
            )
            return

        if is_msix_packaged():
            AppDialog.info(
                self,
                "Microsoft Store Sürümü",
                "Windows entegrasyonu uygulama içinden otomatik uygulanamıyor.",
                "Lütfen 'Windows Varsayılan Uygulama Ayarlarını Aç' bağlantısını kullanarak uzantılar için EYP Port'u seçin.",
            )
            return

        try:
            if self.cb_context_menu.isChecked():
                self._add_to_context_menu()
            else:
                self._remove_from_context_menu()

            exts_to_associate = []
            exts_to_remove = []
            for cb, ext in (
                (self.cb_assoc_eyp, ".eyp"),
                (self.cb_assoc_eml, ".eml"),
                (self.cb_assoc_imz, ".imz"),
            ):
                if cb.isChecked():
                    exts_to_associate.append(ext)
                else:
                    exts_to_remove.append(ext)

            if exts_to_associate:
                self._associate_files(exts_to_associate)
            if exts_to_remove:
                self._disassociate_own_files(exts_to_remove)

            try:
                import ctypes
                ctypes.windll.shell32.SHChangeNotify(0x08000000, 0, None, None)
            except Exception:
                pass

            show_success_toast(self, "Sistem ayarları kaydedildi.")
        except Exception as e:
            AppDialog.error(
                self,
                "Ayarlar Kaydedilemedi",
                "Sistem ayarları uygulanırken bir hata oluştu.",
                "Windows kayıt defteri güncellenemedi. İzinleri kontrol edip tekrar deneyin.",
                details=str(e),
            )

    @staticmethod
    def _resolve_launch_command() -> str:
        """os.chdir(%TEMP%) sonrasından etkilenmeyen gerçek uygulama başlatma komutunu döndürür."""
        if getattr(sys, "frozen", False):
            exe_path = os.path.abspath(sys.executable)
            return f'"{exe_path}" "%1"'

        script_path = os.environ.get("EYPPORT_LAUNCH_PATH") or str(bundle_root() / "main.py")
        if not os.path.isfile(script_path):
            script_path = str(bundle_root() / "main.py")
        python_exe = os.path.abspath(sys.executable)
        return f'"{python_exe}" "{os.path.abspath(script_path)}" "%1"'

    def _add_to_context_menu(self):
        """Windows Sağ Tık Menüsüne 'EYP Port ile Aç' ekler."""
        import winreg

        classes_root = r"Software\Classes"
        command = self._resolve_launch_command()

        self._set_reg_key(winreg.HKEY_CURRENT_USER, classes_root + r"\*\shell\EypPort\command", "", command)
        self._set_reg_key(winreg.HKEY_CURRENT_USER, classes_root + r"\*\shell\EypPort", "", "EYP Port ile Aç")

        icon_path = str(assets_dir() / "app_icon.ico")
        if not os.path.exists(icon_path):
            icon_path = str(assets_dir() / "app_icon.png")

        if os.path.exists(icon_path):
            self._set_reg_key(winreg.HKEY_CURRENT_USER, classes_root + r"\*\shell\EypPort", "Icon", icon_path)

    def _remove_from_context_menu(self):
        """Yalnızca EYP Port'un eklediği sağ tık menü anahtarını temizler."""
        import winreg
        for subkey in (
            r"Software\Classes\*\shell\EypPort\command",
            r"Software\Classes\*\shell\EypPort",
        ):
            try:
                winreg.DeleteKey(winreg.HKEY_CURRENT_USER, subkey)
            except OSError:
                pass

    def _associate_files(self, exts: list[str]):
        """Dosya uzantılarını EYP Port ile ilişkilendirir."""
        import winreg

        classes_root = r"Software\Classes"
        command = self._resolve_launch_command()

        for ext in exts:
            app_name = f"EypPort{ext.replace('.', '_')}"
            self._set_reg_key(winreg.HKEY_CURRENT_USER, classes_root + f"\\{ext}", "", app_name)
            self._set_reg_key(winreg.HKEY_CURRENT_USER, classes_root + f"\\{app_name}\\shell\\open\\command", "", command)
            self._set_reg_key(winreg.HKEY_CURRENT_USER, classes_root + f"\\{app_name}", "", f"EYP Port {ext.upper()[1:]} Belgesi")

            icon_path = str(assets_dir() / "app_icon.ico")
            if not os.path.exists(icon_path):
                icon_path = str(assets_dir() / "app_icon.png")

            if os.path.exists(icon_path):
                self._set_reg_key(winreg.HKEY_CURRENT_USER, classes_root + f"\\{app_name}\\DefaultIcon", "", icon_path)

    def _disassociate_own_files(self, exts: list[str]):
        """Yalnızca EYP Port'a bağlı olan uzantı ve ProgID anahtarlarını temizler."""
        import winreg
        for ext in exts:
            subkey = rf"Software\Classes\{ext}"
            app_name = f"EypPort{ext.replace('.', '_')}"
            try:
                with winreg.OpenKey(winreg.HKEY_CURRENT_USER, subkey, 0, winreg.KEY_READ | winreg.KEY_SET_VALUE) as k:
                    val, _ = winreg.QueryValueEx(k, "")
                    if str(val) == app_name:
                        winreg.DeleteValue(k, "")
            except OSError:
                pass

            # Artık kullanılmayan EypPort ProgID alt anahtarlarını da temizle
            for prog_sub in (
                rf"Software\Classes\{app_name}\shell\open\command",
                rf"Software\Classes\{app_name}\shell\open",
                rf"Software\Classes\{app_name}\shell",
                rf"Software\Classes\{app_name}\DefaultIcon",
                rf"Software\Classes\{app_name}",
            ):
                try:
                    winreg.DeleteKey(winreg.HKEY_CURRENT_USER, prog_sub)
                except OSError:
                    pass

    def _set_reg_key(self, root, path, name, value):
        import winreg
        try:
            key = winreg.CreateKeyEx(root, path, 0, access=winreg.KEY_SET_VALUE)
            winreg.SetValueEx(key, name, 0, winreg.REG_SZ, value)
            winreg.CloseKey(key)
        except PermissionError:
            raise Exception("Kayıt defterine yazmak için yönetici hakları gerekebilir.")
