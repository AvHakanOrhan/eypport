"""
app.py — Ana Uygulama Penceresi (QMainWindow)

EypPort'un merkezi kontrol noktası.
4 bölgeli layout: Toolbar + MetadataPanel + ViewerPanel + StatusBar

Tüm widget'ları birleştirir ve sinyal/slot bağlantılarını kurar.
"""

import os
import zipfile
from typing import Optional

from PySide6.QtWidgets import (
    QMainWindow, QWidget, QHBoxLayout, QVBoxLayout,
    QSplitter, QFileDialog, QApplication, QStackedWidget
)
from PySide6.QtCore import Qt, QTimer, QPoint
from PySide6.QtGui import QFont, QDragEnterEvent, QDropEvent, QKeySequence, QShortcut, QIcon, QGuiApplication

from .widgets.toolbar import Toolbar
from .widgets.metadata_panel import MetadataPanel
from .widgets.viewer_panel import ViewerPanel, get_off_the_record_profile
from .widgets.welcome_panel import WelcomePanel
from .widgets.status_bar import StatusBar
from .widgets.app_dialog import AppDialog
from .widgets.toast_notification import ToastManager
from .core.eyp_handler import EYPHandler
from .core.pdf_exporter import PDFExporter
from .core.printer import Printer
from .core.models import EYPPackage, EYPAttachment
from .utils.file_utils import get_mime_category, is_udf_like_zip
from .utils.settings import SettingsManager
from .utils.lucide_icons import get_icon
from .utils.paths import assets_dir
from .utils.theme_manager import ThemeManager
from PySide6.QtWidgets import QTabWidget, QTabBar
import logging

_logger = logging.getLogger("EypPort")


class EypPortApp(QMainWindow):
    """
    EypPort Ana Uygulama Penceresi.
    
    Layout:
    ┌──────────────────────────────────────────┐
    │          Toolbar (üst)                    │
    ├──────────────┬───────────────────────────┤
    │  Metadata    │     Viewer Panel          │
    │  Panel       │     (Tab Widget)          │
    │  (300px)     │     (esnek)               │
    ├──────────────┴───────────────────────────┤
    │          Status Bar (30px)                │
    └──────────────────────────────────────────┘
    """
    
    APP_TITLE = "EYP Port"
    
    def __init__(self):
        super().__init__()
        
        # İş mantığı
        self._handler = EYPHandler()
        self._exporter = PDFExporter()
        self._printer = Printer()
        self._settings = SettingsManager.instance()
        
        # Aktif paket ve sol panel genişliği
        self._current_package: Optional[EYPPackage] = None
        self._last_sidebar_width: int = MetadataPanel.DEFAULT_WIDTH
        self._user_collapsed_sidebar: bool = False
        self._print_in_progress: bool = False
        self._current_qprinter = None
        
        # UI kurulumu
        self._setup_window()
        self._setup_ui()
        self._connect_signals()
        self._apply_stylesheet()
        self._setup_theme_detection()
        self._setup_shortcuts()
        
        # Sürükle-bırak
        self.setAcceptDrops(True)
    
    def _setup_window(self):
        """Pencere özelliklerini ve boyutlarını ayarlar (Ekran sınırlarını korur)."""
        self.setWindowTitle(self.APP_TITLE)
        self.setMinimumSize(1000, 650)
        
        # Ayarları al
        s = self._settings.settings
        
        # Ekran bilgilerini al (Çoklu monitörde negatif koordinatlar dahil)
        screens = QGuiApplication.screens()
        primary_screen = QApplication.primaryScreen() or (screens[0] if screens else None)
        primary_geo = primary_screen.availableGeometry() if primary_screen else None

        if s.window_maximized:
            self.showMaximized()
        else:
            w, h = s.window_width, s.window_height

            # Kaydedilmiş koordinat (-1, -1 değilse) hangi monitörün içinde kalıyorsa onu kullan
            target_geo = primary_geo
            has_saved_pos = not (s.window_x == -1 and s.window_y == -1)
            if has_saved_pos and screens:
                saved_pt = QPoint(s.window_x, s.window_y)
                matched = next((sc.availableGeometry() for sc in screens if sc.availableGeometry().contains(saved_pt)), None)
                if matched is not None:
                    target_geo = matched
                else:
                    has_saved_pos = False

            if target_geo:
                max_w = max(1000, int(target_geo.width() * 0.95))
                max_h = max(650, int(target_geo.height() * 0.95))
                w = max(1000, min(w, max_w))
                h = max(650, min(h, max_h))
                self.resize(w, h)

                if has_saved_pos:
                    x = max(target_geo.left(), min(s.window_x, target_geo.right() - w + 1))
                    y = max(target_geo.top(), min(s.window_y, target_geo.bottom() - h + 1))
                    self.move(x, y)
                else:
                    x = target_geo.left() + (target_geo.width() - w) // 2
                    y = target_geo.top() + (target_geo.height() - h) // 2
                    self.move(x, y)
            else:
                self.resize(max(1000, w), max(650, h))
        
        # Uygulama İkonu (Görev çubuğu için .ico dosyasını kullanıyoruz)
        icon_path = str(assets_dir() / "app_icon.ico")
        if not os.path.exists(icon_path):
             icon_path = str(assets_dir() / "app_icon.png") # Fallback
        self.setWindowIcon(QIcon(icon_path))
    
    def _setup_ui(self):
        """UI bileşenlerini oluşturur ve düzenler."""
        # Ana widget
        central = QWidget()
        self.setCentralWidget(central)

        main_layout = QVBoxLayout(central)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(0)

        # ═══ ÜST BİRLEŞİK ÇALIŞMA ÇUBUĞU (TAM GENİŞLİK) ═══
        self.toolbar = Toolbar()
        main_layout.addWidget(self.toolbar)

        # ═══ ANA İÇERİK (Daraltılabilir ve Yeniden Boyutlandırılabilir QSplitter) ═══
        self.main_splitter = QSplitter(Qt.Orientation.Horizontal)
        self.main_splitter.setObjectName("mainSplitter")
        self.main_splitter.setHandleWidth(1)
        self.main_splitter.setChildrenCollapsible(True)

        # Sol Panel: Kompakt Yazışma Bilgileri + Belgeler ve Ekler (varsayılan 290 px)
        self.metadata_panel = MetadataPanel()
        self.main_splitter.addWidget(self.metadata_panel)

        # Sağ Alan: Karşılama Ekranı / Belge Görüntüleyici
        self.viewer_stack = QStackedWidget()
        self.viewer_panel = ViewerPanel()
        self.welcome_panel = WelcomePanel()

        self.viewer_stack.addWidget(self.welcome_panel)
        self.viewer_stack.addWidget(self.viewer_panel)
        self.viewer_stack.setCurrentWidget(self.welcome_panel)
        self.main_splitter.addWidget(self.viewer_stack)

        self.main_splitter.setStretchFactor(0, 0)
        self.main_splitter.setStretchFactor(1, 1)
        self.main_splitter.setCollapsible(0, True)
        self.main_splitter.setCollapsible(1, False)
        self.main_splitter.setSizes([
            self._last_sidebar_width,
            max(700, self.width() - self._last_sidebar_width),
        ])
        self.main_splitter.splitterMoved.connect(self._on_splitter_moved)

        main_layout.addWidget(self.main_splitter, 1)

        # ═══ ALT ARAÇ VE DURUM ÇUBUĞU (32 px) ═══
        self.status_bar = StatusBar()
        main_layout.addWidget(self.status_bar)

        # Odak çalmayan kompakt başarı bildirim yöneticisi (sağ alt köşe)
        self.toast_manager = ToastManager(self)

        # WebEngine yüzeyini pencere ilk kez gösterilmeden önce sabitle:
        # İlk kez QWebEngineView (örn. Paraf-İmza-Mühür / UDF / HTML) eklendiğinde
        # Qt 6'nın Win32 HWND'yi yıkıp yeniden oluşturmasını (yeniden açılma hissini) önler.
        self._webengine_anchor = None
        try:
            from PySide6.QtWebEngineWidgets import QWebEngineView
            from PySide6.QtWebEngineCore import QWebEnginePage
            anchor = QWebEngineView(central)
            otr = get_off_the_record_profile()
            if otr is not None:
                anchor.setPage(QWebEnginePage(otr, anchor))
            anchor.setGeometry(0, 0, 1, 1)
            anchor.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            anchor.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
            anchor.setHtml("<html></html>")
            anchor.lower()
            self._webengine_anchor = anchor
        except Exception:
            pass

        # Başlangıç durumu: Ana ekran tam genişlikte, belge yokken sol panel ve zoom gizli
        self.toolbar.set_export_enabled(False)
        self.toolbar.set_print_enabled(False)
        self._refresh_recent_files_ui()
        self._sync_workspace_chrome(showing_home=True)

    def _connect_signals(self):
        """Sinyal/slot bağlantıları."""
        # Birleşik Üst Çubuk
        self.toolbar.open_file_clicked.connect(self._open_file_dialog)
        self.toolbar.open_udf_clicked.connect(self._open_udf_dialog)
        self.toolbar.home_clicked.connect(self._go_home)
        self.toolbar.toggle_sidebar_clicked.connect(self._toggle_sidebar)
        self.toolbar.export_clicked.connect(self._export_all)
        self.toolbar.print_clicked.connect(self._print_current)
        self.toolbar.settings_clicked.connect(self._show_settings)
        self.toolbar.tab_selected.connect(self._on_toolbar_tab_selected)
        self.toolbar.tab_close_requested.connect(self.viewer_panel._close_tab)
        self.toolbar.tab_moved.connect(self.viewer_panel.move_tab)

        # Welcome panel
        self.welcome_panel.file_dropped.connect(self._open_any_file)
        self.welcome_panel.file_browse_requested.connect(self._open_file_dialog)
        self.welcome_panel.udf_browse_requested.connect(self._open_udf_dialog)
        self.welcome_panel.recent_file_clicked.connect(self._open_recent_file)
        self.welcome_panel.recent_file_removed.connect(self._remove_recent_file)
        self.welcome_panel.clear_recent_requested.connect(self._clear_recent_files)

        # Metadata panel → dosya seçimi ve panel daraltma
        self.metadata_panel.file_selected.connect(self._on_file_selected)
        self.metadata_panel.collapse_requested.connect(self._collapse_sidebar)

        # Status bar → zoom, sığdır ve sayfa navigasyonu
        self.status_bar.zoom_changed.connect(self._on_zoom_changed)
        self.status_bar.fit_screen_requested.connect(self.viewer_panel.fit_to_screen)
        self.status_bar.first_page_requested.connect(self.viewer_panel.go_first_page)
        self.status_bar.prev_page_requested.connect(self.viewer_panel.go_prev_page)
        self.status_bar.next_page_requested.connect(self.viewer_panel.go_next_page)
        self.status_bar.last_page_requested.connect(self.viewer_panel.go_last_page)

        # Viewer → zoom, sekmeler, sayfa navigasyonu ve paket odağı
        self.viewer_panel.zoom_changed.connect(self.status_bar.set_zoom)
        self.viewer_panel.tab_count_changed.connect(self._on_tab_count_changed)
        self.viewer_panel.package_focus_changed.connect(self._on_active_package_changed)
        self.viewer_panel.active_attachment_changed.connect(self.metadata_panel.file_tree.select_attachment)
        self.viewer_panel.tab_added.connect(self.toolbar.add_workspace_tab)
        self.viewer_panel.tab_removed.connect(self.toolbar.remove_workspace_tab)
        self.viewer_panel.current_tab_changed.connect(self.toolbar.set_current_tab)
        self.viewer_panel.page_info_changed.connect(self.status_bar.set_page_navigation)

    def _sync_workspace_chrome(self, showing_home: bool):
        """Ana ekranda boş sol paneli ve zoom kontrollerini gizler; belge açıldığında geri getirir."""
        total = max(sum(self.main_splitter.sizes()), self.width(), 900)
        if showing_home:
            self.metadata_panel.setVisible(False)
            self.main_splitter.setSizes([0, total])
            self.toolbar.set_sidebar_button_visible(False)
            self.toolbar.set_sidebar_checked(False)
            self.status_bar.set_page_navigation(0, 0, visible=False)
            self.status_bar.set_zoom_controls_enabled(False)
            self.status_bar.set_zoom_controls_visible(False)
        else:
            self.toolbar.set_sidebar_button_visible(True)
            self.metadata_panel.setVisible(True)
            if self._user_collapsed_sidebar:
                self.main_splitter.setSizes([0, total])
                self.toolbar.set_sidebar_checked(False)
            else:
                target_w = max(230, min(460, self._last_sidebar_width))
                self.main_splitter.setSizes([target_w, max(400, total - target_w)])
                self.toolbar.set_sidebar_checked(True)
            self.status_bar.set_zoom_controls_visible(True)
            self.status_bar.set_zoom_controls_enabled(self.viewer_panel.has_tabs)

    def _refresh_recent_files_ui(self):
        """Ana ekrandaki Son Açılan Belgeler listesini ayarlardan günceller."""
        self.welcome_panel.set_recent_files(self._settings.get_recent_files(existing_only=True))

    def _open_recent_file(self, file_path: str):
        """Son açılan belgeler listesinden seçilen dosyayı açar."""
        if not os.path.isfile(file_path):
            self._settings.remove_recent_file(file_path)
            self._refresh_recent_files_ui()
            AppDialog.warning(
                self,
                "Dosya Bulunamadı",
                "Seçilen dosya bulunamadı.",
                f"\"{os.path.basename(file_path)}\" taşınmış veya silinmiş olabilir. Son açılanlar listesinden kaldırıldı.",
                details=file_path,
            )
            return
        self._open_any_file(file_path)

    def _remove_recent_file(self, file_path: str):
        """Tek bir dosyayı son açılanlar listesinden kaldırır."""
        self._settings.remove_recent_file(file_path)
        self._refresh_recent_files_ui()

    def _clear_recent_files(self):
        """Tüm son açılan belgeler geçmişini temizler."""
        self._settings.clear_recent_files()
        self._refresh_recent_files_ui()

    def _go_home(self):
        """Ana karşılama ekranına döner."""
        self._refresh_recent_files_ui()
        self.viewer_stack.setCurrentWidget(self.welcome_panel)
        self._sync_workspace_chrome(showing_home=True)

    def _on_toolbar_tab_selected(self, index: int):
        """Üst çubuktaki sekmeye tıklandığında ilgili belgeyi gösterir ve durumunu eşitler."""
        self.viewer_panel.select_tab(index)
        self.viewer_stack.setCurrentWidget(self.viewer_panel)
        self._sync_workspace_chrome(showing_home=False)
        self.viewer_panel.refresh_current_tab_state()

    def _toggle_sidebar(self):
        """Sol yazışma bilgileri panelini daraltır veya geri açar."""
        if self.viewer_stack.currentWidget() is self.welcome_panel:
            return
        sizes = self.main_splitter.sizes()
        if not sizes:
            return
        total = max(sum(sizes), self.width())
        if sizes[0] > 0:
            self._last_sidebar_width = max(230, min(460, sizes[0]))
            self._user_collapsed_sidebar = True
            self.main_splitter.setSizes([0, total])
            self.toolbar.set_sidebar_checked(False)
        else:
            self._user_collapsed_sidebar = False
            self.metadata_panel.setVisible(True)
            target_w = max(230, min(460, self._last_sidebar_width))
            self.main_splitter.setSizes([target_w, max(400, total - target_w)])
            self.toolbar.set_sidebar_checked(True)

    def _collapse_sidebar(self):
        """Sol paneli daraltır."""
        sizes = self.main_splitter.sizes()
        if sizes and sizes[0] > 0:
            self._last_sidebar_width = max(230, min(460, sizes[0]))
            self._user_collapsed_sidebar = True
            self.main_splitter.setSizes([0, max(sum(sizes), self.width())])
            self.toolbar.set_sidebar_checked(False)

    def _on_splitter_moved(self, _pos: int, _index: int):
        """Kullanıcı ayırıcıyı sürüklediğinde panel durumunu eşitler."""
        if self.viewer_stack.currentWidget() is self.welcome_panel:
            return
        sizes = self.main_splitter.sizes()
        if sizes:
            is_open = sizes[0] > 0
            self._user_collapsed_sidebar = not is_open
            if is_open:
                self._last_sidebar_width = max(230, min(460, sizes[0]))
            self.toolbar.set_sidebar_checked(is_open)

    def _format_honest_status(self, package: EYPPackage) -> tuple[str, Optional[bool]]:
        """
        Alt durum çubuğu için paket türü, belge sayısı ve yalnızca gerçek
        doğrulama sonucuna dayalı durum bilgisi üretir.
        """
        real_count = len([f for f in (package.all_files or []) if f.category != "sig_card"])
        status_lower = (package.signature_status or "").replace("İ", "i").replace("I", "ı").lower()

        if package.package_type == "udf":
            return f"UDF Belgesi • {package.file_name}", None

        if package.package_type == "imz":
            signer = (package.metadata.signer_name or "").strip() if package.metadata else ""
            note = f"İmzacı: {signer}" if signer else "CAdES İmza Dosyası"
            return f"İmza Dosyası • {package.file_name} • {note}", None

        if package.package_type in ("kep", "eml"):
            label = "KEP İletisi" if package.package_type == "kep" else "EML İletisi"
            if package.is_valid is False:
                return f"{label} • {real_count} belge • İç paket bütünlük uyuşmazlığı", False
            if package.is_valid is True:
                return f"{label} • {real_count} belge • İç paket bütünlüğü doğrulandı", True
            meta = package.metadata
            has_sig = bool(
                meta and (meta.signer_certs or meta.sealer_certs or meta.signer_name)
            )
            sig_note = "İmza bilgisi mevcut" if has_sig else "İmza kaydı yok"
            return f"{label} • {real_count} belge • {sig_note}", None

        ver = f"EYP {package.metadata.version}" if (package.metadata and package.metadata.version) else "EYP Paketi"
        if package.is_valid is False or "uyuşmazlığ" in status_lower or "uyuşmazlık" in status_lower or "hata" in status_lower:
            return f"{ver} • {real_count} belge • Bütünlük uyuşmazlığı", False
        if package.is_valid is True and ("doğrulandı" in status_lower or "verified" in status_lower):
            return f"{ver} • {real_count} belge • Dosya bütünlüğü doğrulandı", True
        return f"{ver} • {real_count} belge • Bütünlük kontrol edilmedi", None

    def _update_window_and_status(self, package: EYPPackage):
        """Pencere başlığını ve durum çubuğunu pakete göre günceller."""
        version_suffix = (
            f" [EYP {package.metadata.version}]"
            if (package.package_type == "eyp" and package.metadata and package.metadata.version)
            else ""
        )
        self.setWindowTitle(f"{self.APP_TITLE} — {package.file_name}{version_suffix}")

        status_text, is_valid = self._format_honest_status(package)
        self.status_bar.set_signature_status(status_text, is_valid)

    def _apply_stylesheet(self):
        """Aktif temaya göre QSS stilini uygular."""
        self.setStyleSheet(ThemeManager.instance().get_stylesheet())

    def _setup_theme_detection(self):
        """Windows sistem teması değişikliğini periyodik olarak izler."""
        self._theme_timer = QTimer(self)
        self._theme_timer.timeout.connect(self._check_theme_change)
        self._theme_timer.start(5000)

    def _check_theme_change(self):
        """Sistem teması değiştiğinde tüm arayüzü günceller (iç paketleri yeniden açmadan)."""
        if ThemeManager.instance().check_for_changes():
            self._apply_stylesheet()
            self.toolbar.refresh_theme()
            self.metadata_panel.refresh_theme()
            self.welcome_panel.refresh_theme()
            self.status_bar.refresh_theme()
            self.viewer_panel.refresh_theme()
            self.toast_manager.refresh_theme()
            if self._current_package:
                self._update_window_and_status(self._current_package)
    
    def _setup_shortcuts(self):
        """Klavye kısayollarını ayarlar."""
        # Ctrl+O: Dosya aç
        QShortcut(QKeySequence("Ctrl+O"), self, self._open_file_dialog)
        QShortcut(QKeySequence("Ctrl+U"), self, self._open_udf_dialog)
        # Ctrl+W: Aktif sekmeyi kapat
        QShortcut(QKeySequence("Ctrl+W"), self, self._close_current_tab)
        # Ctrl+P: Yazdır
        QShortcut(QKeySequence("Ctrl+P"), self, self._print_current)
        # Ctrl+E: Dışa aktar
        QShortcut(QKeySequence("Ctrl+E"), self, self._export_all)
        # F11: Tam ekran
        QShortcut(QKeySequence("F11"), self, self._toggle_fullscreen)
    
    # ═══════════════════════════════════════════════════════════
    # DOSYA İŞLEMLERİ
    # ═══════════════════════════════════════════════════════════

    def _classify_input_file(self, file_path: str) -> tuple[str, str]:
        """
        Açılmak istenen dosyayı hızlıca sınıflandırır.
        Dönen tipler: 'udf', 'package', 'unsupported'
        """
        if not os.path.isfile(file_path):
            return "unsupported", "Dosya bulunamadı."

        lower = file_path.lower()
        if lower.endswith(".udf"):
            return "udf", ""
        if lower.endswith((".eyp", ".eml", ".imz")):
            return "package", ""

        if lower.endswith(".zip"):
            if is_udf_like_zip(file_path):
                return "udf", ""
            if self._is_probable_eyp_zip(file_path):
                return "package", ""
            return "unsupported", "Bu ZIP dosyası EYP/UDF paket yapısına benzemiyor."

        return "unsupported", "Sadece EYP/EML/IMZ/UDF (ve uyumlu ZIP) dosyaları açılabilir."

    def _is_probable_eyp_zip(self, file_path: str) -> bool:
        """ZIP içeriğinde EYP/KEP paket işaretleri var mı hızlıca kontrol eder."""
        if not zipfile.is_zipfile(file_path):
            return False
        try:
            with zipfile.ZipFile(file_path, "r") as zf:
                basenames = {
                    os.path.basename(name.lower().replace("\\", "/"))
                    for name in zf.namelist()
                    if not name.endswith("/")
                }
        except Exception:
            return False

        markers = {
            "paketozeti.xml",
            "ustveri.xml",
            "nihai_ustveri.xml",
            "ana_evrak.html",
            "ana_evrak.pdf",
        }
        return bool(basenames.intersection(markers))
    
    def _open_file_dialog(self):
        """Dosya seçme diyaloğu."""
        last_dir = self._settings.settings.last_open_directory or ""
        
        file_path, _ = QFileDialog.getOpenFileName(
            self,
            "Dosya Aç",
            last_dir,
            "Tüm Desteklenenler (*.eyp *.udf *.eml *.zip *.imz);;"
            "EYP Paketleri (*.eyp *.zip);;"
            "UDF Belgeleri (*.udf *.zip);;"
            "e-Posta / KEP (*.eml);;"
            "Tüm Dosyalar (*.*)"
        )
        
        if file_path:
            self._settings.settings.last_open_directory = os.path.dirname(file_path)
            self._settings.save()
            file_kind, reason = self._classify_input_file(file_path)
            if file_kind == "udf":
                self._open_udf_file(file_path)
            elif file_kind == "package":
                self._open_package(file_path)
            else:
                AppDialog.warning(
                    self,
                    "Desteklenmeyen Dosya",
                    "Bu dosya türü açılamıyor.",
                    reason,
                )

    def _open_any_file(self, file_path: str):
        """Desteklenen dosya tipini uygun açma akışına yönlendirir."""
        file_kind, reason = self._classify_input_file(file_path)
        if file_kind == "udf":
            self._open_udf_file(file_path)
        elif file_kind == "package":
            self._open_package(file_path)
        else:
            AppDialog.warning(
                self,
                "Desteklenmeyen Dosya",
                "Bu dosya türü açılamıyor.",
                reason,
            )

    def _open_udf_dialog(self):
        """Tek UDF dosyası seçme diyaloğu."""
        last_dir = self._settings.settings.last_open_directory or ""

        file_paths, _ = QFileDialog.getOpenFileNames(
            self,
            "UDF Belgesi Aç",
            last_dir,
            "UDF Belgeleri (*.udf *.udf.zip);;Tüm Dosyalar (*.*)"
        )

        if file_paths:
            self._settings.settings.last_open_directory = os.path.dirname(file_paths[0])
            self._settings.save()
            for file_path in file_paths:
                file_kind, reason = self._classify_input_file(file_path)
                if file_kind == "udf":
                    self._open_udf_file(file_path)
                else:
                    AppDialog.warning(
                        self,
                        "Desteklenmeyen UDF",
                        "Seçilen dosya geçerli bir UDF belgesi değil.",
                        reason,
                    )

    def _open_udf_file(self, file_path: str):
        """Tek başına duran UDF dosyasını görüntüleyiciye açar."""
        try:
            if not os.path.isfile(file_path):
                raise FileNotFoundError(file_path)

            attachment = EYPAttachment(
                name=os.path.basename(file_path),
                path=file_path,
                relative_path=os.path.basename(file_path),
                size_bytes=os.path.getsize(file_path),
                category=get_mime_category(file_path),
            )
            if attachment.category != "udf":
                attachment.category = "udf"

            package = EYPPackage(
                file_path=file_path,
                file_name=os.path.basename(file_path),
                package_type="udf",
                main_document=attachment,
                all_files=[attachment],
            )
            
            self._settings.add_recent_file(file_path)
            self._refresh_recent_files_ui()
            self._update_ui_for_package(package)
        except FileNotFoundError as e:
            self._show_error(
                "Dosya Bulunamadı",
                "Seçilen UDF dosyası bulunamadı.",
                details=str(e),
            )
        except Exception as e:
            self._show_error(
                "UDF Açma Hatası",
                "UDF belgesi açılırken bir hata oluştu.",
                details=str(e),
            )

    def _update_ui_for_package(self, package: EYPPackage):
        """Paket verisi ile tüm UI bileşenlerini günceller."""
        self._current_package = package
        self._update_window_and_status(package)

        self.metadata_panel.update_data(package)
        self.viewer_stack.setCurrentWidget(self.viewer_panel)

        if package.main_document:
            self.viewer_panel.open_document(package.main_document, package)

        self._sync_workspace_chrome(showing_home=False)
        self.toolbar.set_export_enabled(True)
        self.toolbar.set_print_enabled(True)

    def _open_package(self, file_path: str):
        """EYP paketini açar ve UI'ı günceller."""
        try:
            file_kind, reason = self._classify_input_file(file_path)
            if file_kind != "package":
                AppDialog.warning(
                    self,
                    "Desteklenmeyen Dosya",
                    "Bu dosya türü açılamıyor.",
                    reason,
                )
                return

            self.status_bar.set_signature_status("Paket açılıyor...", None)
            QApplication.processEvents()
            
            package = self._handler.open_package(file_path)
            self._settings.add_recent_file(file_path)
            self._refresh_recent_files_ui()
            self._update_ui_for_package(package)
            
        except FileNotFoundError as e:
            self._show_error(
                "Dosya Bulunamadı",
                "Seçilen paket dosyası bulunamadı.",
                details=str(e),
            )
        except ValueError as e:
            self._show_error(
                "Geçersiz Dosya",
                "Dosya geçerli bir paket yapısına sahip değil.",
                details=str(e),
            )
        except Exception as e:
            _logger.error(f"Paket açma hatası: {e}")
            self._show_error(
                "Paket Açma Hatası",
                "Paket açılırken bir hata oluştu.",
                details=str(e),
            )
    
    def _on_file_selected(self, attachment: EYPAttachment):
        """Metadata panelinden dosya seçildiğinde."""
        self.viewer_stack.setCurrentWidget(self.viewer_panel)
        self.viewer_panel.open_document(attachment, self._current_package)
        self._sync_workspace_chrome(showing_home=False)
            
    def _on_tab_count_changed(self, count: int):
        """Tüm sekmeler kapatıldığında karşılama ekranına döner."""
        if count == 0:
            self._refresh_recent_files_ui()
            self.viewer_stack.setCurrentWidget(self.welcome_panel)
            self.status_bar.reset()
            self.setWindowTitle(self.APP_TITLE)
            self._current_package = None
            self.metadata_panel.clear_data()
            self._user_collapsed_sidebar = False
            self._sync_workspace_chrome(showing_home=True)

    def _on_active_package_changed(self, package: Optional[EYPPackage]):
        """Aktif sekme başka bir pakete geçtiğinde sol panel ve durum çubuğunu günceller."""
        if package is None:
            if not self.viewer_panel.has_tabs:
                self._current_package = None
                self.setWindowTitle(self.APP_TITLE)
                self.status_bar.reset()
                self.metadata_panel.clear_data()
            return

        if package is not self._current_package:
            self._current_package = package
            self.metadata_panel.update_data(package)
        self._update_window_and_status(package)
    # DIŞA AKTARMA VE YAZDIRMA
    # ═══════════════════════════════════════════════════════════
    
    def _export_all(self):
        """Tüm paketi dışa aktarır."""
        if not self._current_package or self.viewer_stack.currentWidget() is self.welcome_panel:
            return
        
        output_dir = QFileDialog.getExistingDirectory(
            self, "Dışa Aktarma Dizini Seçin"
        )
        
        if output_dir:
            try:
                count = self._exporter.export_all(self._current_package, output_dir)
            except Exception as e:
                AppDialog.error(
                    self,
                    "Dışa Aktarma Hatası",
                    "Dosyalar dışa aktarılamadı.",
                    "Hedef dizine yazılırken bir hata oluştu.",
                    details=str(e),
                )
                return

            if count > 0:
                folder_name = os.path.basename(os.path.normpath(output_dir)) or output_dir
                self.status_bar.show_temp_message(f"{count} dosya dışa aktarıldı.")
                self.toast_manager.show_success(
                    f"{count} dosya dışa aktarıldı.",
                    detail=folder_name,
                )
            else:
                AppDialog.warning(
                    self,
                    "Dışa Aktarma",
                    "Dışa aktarılacak dosya bulunamadı.",
                    "Paket içinde dışa aktarılabilir dosya yok veya hedef dizine yazılamadı.",
                )
    
    def _print_current(self):
        """Aktif belgeyi yazdırır (çakışma korumalı, tembel PDF render ve sayfa aralığı destekli)."""
        if self.viewer_stack.currentWidget() is self.welcome_panel:
            return
        if self._print_in_progress:
            self.status_bar.show_temp_message("Önceki yazdırma işlemi sürüyor, lütfen bekleyin.")
            return

        session = self.viewer_panel.get_current_session()
        if not session:
            AppDialog.warning(
                self,
                "Yazdırma",
                "Yazdırılacak aktif bir belge bulunamadı.",
                "Yazdırma işlemini başlatmak için önce bir belge açın.",
            )
            return

        if (
            session.is_html
            or session.is_eml
            or session.is_text
            or session.is_xml
            or session.is_udf
            or session.is_sig_card
            or session.is_signature
        ):
            doc_tab = self.viewer_panel.tab_widget.currentWidget()
            if doc_tab:
                from PySide6.QtPrintSupport import QPrinter, QPrintDialog
                from PySide6.QtCore import QMarginsF
                from PySide6.QtGui import QPageLayout

                printer = QPrinter(QPrinter.PrinterMode.HighResolution)
                printer.setDocName(session.file_name)

                # Yazıcıya fiziksel marjinleri zorla (SADECE imza kartı ise)
                if session.is_sig_card:
                    printer.setPageLayout(
                        QPageLayout(
                            printer.pageLayout().pageSize(),
                            printer.pageLayout().orientation(),
                            QMarginsF(15, 15, 15, 15),
                            QPageLayout.Unit.Millimeter
                        )
                    )

                dialog = QPrintDialog(printer, self)
                dialog.setWindowTitle("Yazdır")

                if dialog.exec() == QPrintDialog.DialogCode.Accepted:
                    self._print_in_progress = True
                    self._current_qprinter = printer

                    def _finish_web_print(ok: bool):
                        self._print_in_progress = False
                        self._current_qprinter = None
                        if ok:
                            self.status_bar.show_temp_message("Belge yazıcıya iletildi.")
                            self.toast_manager.show_success(
                                "Belge yazıcıya iletildi.",
                                detail=session.file_name,
                            )
                        else:
                            self.status_bar.show_temp_message("Yazdırma işlemi başarısız oldu.")
                            AppDialog.error(
                                self,
                                "Yazdırma Hatası",
                                "Belge yazıcıya gönderilemedi.",
                                "Yazdırma işlemi sırasında bir hata oluştu. Yazıcı durumunu kontrol edip tekrar deneyin.",
                            )

                    def _start_web_print():
                        if not doc_tab.print_document(printer, _finish_web_print):
                            self._print_in_progress = False
                            self._current_qprinter = None
                            AppDialog.error(
                                self,
                                "Yazdırma Hatası",
                                "Yazdırma işlemi başlatılamadı.",
                                "Aktif belge görünümü yazdırma isteğini işleyemedi.",
                            )

                    QTimer.singleShot(50, self, _start_web_print)
            return

        if not session.is_pdf and not session.is_visual:
            AppDialog.warning(
                self,
                "Yazdırma",
                "Bu dosya türü yazdırmayı desteklemiyor.",
                "Yalnızca desteklenen belge ve görsel formatları yazdırılabilir.",
            )
            return

        # PDF/Resim yazdırma: Yalnızca diyalog onaylandıktan sonra seçilen sayfaları render et
        self._print_in_progress = True
        try:
            ok = self._printer.print_lazy_pages(
                total_pages=session.total_pages,
                render_page_fn=lambda i: session.get_page_pixmap(i, dpi=200, for_print=True),
                parent=self,
                document_name=session.file_name,
            )
        finally:
            self._print_in_progress = False

        if ok:
            self.status_bar.show_temp_message("Belge yazıcıya iletildi.")
            self.toast_manager.show_success(
                "Belge yazıcıya iletildi.",
                detail=session.file_name,
            )
        elif self._printer.last_cancelled:
            self.status_bar.show_temp_message("Yazdırma iptal edildi.")
        else:
            self.status_bar.show_temp_message("Yazdırma işlemi başarısız oldu.")
            AppDialog.error(
                self,
                "Yazdırma Hatası",
                "Belge yazıcıya gönderilemedi.",
                "Yazdırma işlemi sırasında bir hata oluştu.",
                details=self._printer.last_error or "",
            )
    
    def _show_settings(self):
        """Ayarlar diyaloğunu gösterir."""
        from .widgets.settings_dialog import SettingsDialog
        dialog = SettingsDialog(self)
        dialog.exec()
    
    # ═══════════════════════════════════════════════════════════
    # ZOOM VE NAVİGASYON
    # ═══════════════════════════════════════════════════════════
    
    def _on_zoom_changed(self, percent: int):
        """Status bar'dan zoom değiştiğinde."""
        self.viewer_panel.set_zoom(percent)
    
    def _close_current_tab(self):
        """Aktif sekmeyi kapatır."""
        if self.viewer_panel.has_tabs:
            idx = self.viewer_panel.tab_widget.currentIndex()
            self.viewer_panel._close_tab(idx)
            
            if not self.viewer_panel.has_tabs:
                self._go_home()
    
    def _toggle_fullscreen(self):
        """Tam ekran geçişi."""
        if self.isFullScreen():
            self.showNormal()
        else:
            self.showFullScreen()
    
    # ═══════════════════════════════════════════════════════════
    # SÜRÜKLE-BIRAK (Ana pencere seviyesi)
    # ═══════════════════════════════════════════════════════════
    
    def dragEnterEvent(self, event: QDragEnterEvent):
        if event.mimeData().hasUrls():
            for url in event.mimeData().urls():
                path = url.toLocalFile()
                file_kind, _ = self._classify_input_file(path)
                if file_kind in ("udf", "package"):
                    event.acceptProposedAction()
                    return
        event.ignore()
    
    def dropEvent(self, event: QDropEvent):
        accepted = False
        for url in event.mimeData().urls():
            file_path = url.toLocalFile()
            if os.path.isfile(file_path):
                file_kind, reason = self._classify_input_file(file_path)
                if file_kind == "udf":
                    accepted = True
                    self._open_udf_file(file_path)
                    continue
                if file_kind == "package":
                    accepted = True
                    self._open_package(file_path)
                    continue
                AppDialog.warning(
                    self,
                    "Desteklenmeyen Dosya",
                    "Bırakılan dosya açılamıyor.",
                    reason,
                )
        if accepted:
            event.acceptProposedAction()
        else:
            event.ignore()
    
    # ═══════════════════════════════════════════════════════════
    # PENCERE YAŞAM DÖNGÜSÜ
    # ═══════════════════════════════════════════════════════════
    
    def closeEvent(self, event):
        """Pencere kapatılırken çağrılır."""
        # Pencere boyutunu kaydet
        s = self._settings.settings
        s.window_maximized = self.isMaximized()
        if not self.isMaximized():
            s.window_width = self.width()
            s.window_height = self.height()
            pos = self.pos()
            s.window_x = pos.x()
            s.window_y = pos.y()
        self._settings.save()
        
        # Sekmeleri onay istemeden temizle
        self.viewer_panel.close_all_tabs(confirm=False)
        
        # Geçici dosyaları temizle (TempManager.atexit ile de yapılır)
        event.accept()
    
    def _show_error(self, title: str, message: str, description: str = "", details: str = ""):
        """Hata mesajı gösterir (teknik ayrıntılar varsa açılabilir Ayrıntılar bölümünde sunar)."""
        AppDialog.error(
            self,
            title=title,
            message=message,
            description=description,
            details=details,
        )
        self.status_bar.set_signature_status(f"Hata: {message[:50]}", False)
