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
    QSplitter, QFileDialog, QMessageBox, QApplication, QStackedWidget
)
from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QFont, QDragEnterEvent, QDropEvent, QKeySequence, QShortcut, QIcon

from .widgets.toolbar import Toolbar
from .widgets.metadata_panel import MetadataPanel
from .widgets.viewer_panel import ViewerPanel
from .widgets.welcome_panel import WelcomePanel
from .widgets.status_bar import StatusBar
from .core.eyp_handler import EYPHandler
from .core.pdf_exporter import PDFExporter
from .core.printer import Printer
from .core.models import EYPPackage, EYPAttachment
from .utils.file_utils import get_mime_category, is_udf_like_zip
from .utils.settings import SettingsManager
from .utils.lucide_icons import get_icon
from .utils.paths import assets_dir
from PySide6.QtWidgets import QTabWidget, QTabBar


# ═══════════════════════════════════════════════════════════════
# TASARIM SİSTEMİ — Qt Stylesheet (QSS)
# ═══════════════════════════════════════════════════════════════

APP_STYLESHEET = """
/* ── Global ── */
QMainWindow {
    background-color: #F1F5F9; /* Slate 100 */
}

* {
    font-family: "Segoe UI", "Inter", sans-serif;
    font-size: 13px;
    color: #1E293B; /* Slate 800 */
}

/* ── Toolbar ── */
#mainToolbar {
    background-color: #FFFFFF;
    border-top: 1px solid #E2E8F0;
    border-bottom: 1px solid #E2E8F0;
    padding: 4px;
}

QToolButton {
    background: #FFFFFF;
    border: 1px solid #BFDBFE; /* Light Blue border */
    border-radius: 6px;
    padding: 8px 18px;
    color: #2563EB; /* Blue text */
    font-size: 11px;
    font-weight: 600;
    margin: 3px;
}

QToolButton:hover {
    background-color: #EFF6FF; /* Very Light Blue */
    border-color: #2563EB;
}

QToolButton:pressed {
    background-color: #DBEAFE;
    border-color: #1D4ED8;
}

QToolButton:disabled {
    color: #CBD5E1;
    border-color: #F1F5F9;
    background-color: #F8FAFC;
}

#toolbar_folder_open {
    background-color: #2563EB;
    border-color: #2563EB;
    color: #FFFFFF;
}

#toolbar_folder_open:hover {
    background-color: #1D4ED8;
    border-color: #1D4ED8;
}

#searchInput {
    border: 1px solid #E2E8F0;
    border-radius: 6px;
    padding: 5px 12px;
    font-size: 11px;
    color: #334155;
    background-color: #F8FAFC;
}

#searchInput:focus {
    border-color: #3B82F6; /* Blue 500 */
    background-color: #FFFFFF;
}

/* ── Metadata Panel (Sol) ── */
#metadataPanel {
    background-color: #F1F5F9; /* Slate 100 */
    border-right: 1px solid #E2E8F0;
}

#metadataScroll {
    background-color: transparent;
}

#metadataCard {
    background-color: #FFFFFF;
    border: 1px solid #E2E8F0;
    border-radius: 10px;
}

#cardTitle {
    color: #94A3B8; /* Slate 400 */
    font-size: 9px;
    font-weight: 800;
    letter-spacing: 0.8px;
    text-transform: uppercase;
    margin-bottom: 2px;
}

#sectionHeader, QLabel[is_section_header="true"], QLabel[objectName^="hdr_"] {
    color: #64748B; /* Slate 500 */
    padding-top: 4px;
    padding-bottom: 4px;
    letter-spacing: 0.5px;
    font-size: 10px;
    font-weight: 700;
    text-transform: uppercase;
}

#infoValueBox {
    color: #0F172A;
    padding: 6px 12px;
    background-color: #FFFFFF;
    border: 1px solid #E2E8F0;
    border-radius: 6px;
    font-size: 11px;
}

#infoLabel {
    color: #94A3B8;
    font-size: 10px;
}

#subjectLabel {
    color: #0F172A;
    padding: 8px 12px;
    background-color: #FFFFFF;
    border: 1px solid #E2E8F0;
    border-radius: 6px;
    line-height: 1.5;
    font-size: 11px;
}

/* ── File Tree ── */
#fileTreeHeader {
    color: #475569;
    letter-spacing: 0.5px;
    font-weight: 700;
    text-transform: uppercase;
}

#fileListWidget {
    background-color: transparent;
    border: none;
}

#fileListWidget::item {
    margin: 0px 2px;
}

#fileListWidget::item:hover {
    background-color: #F1F5F9;
}

#fileListWidget::item:selected {
    background-color: #E2E8F0;
}

#fileItem {
    background-color: transparent;
    border-bottom: 1px solid #F1F5F9;
}

#fileItemMain {
    background-color: #F1F5F9;
    border-bottom: 1px solid #E2E8F0;
}

/* ── Viewer Panel ── */
#viewerPanel {
    background-color: #F1F5F9;
}

#viewerTabs::pane {
    border: none;
    background-color: #F1F5F9;
}

QTabBar::tab {
    background: #E2E8F0;
    border: 1px solid #CBD5E1;
    border-bottom: none;
    padding: 0px 20px;
    padding-right: 15px; 
    height: 42px; /* Butonlarla aynı boyuta getirildi */
    margin-top: 4px;
    margin-right: 4px;
    border-top-left-radius: 8px;
    border-top-right-radius: 8px;
    color: #64748B;
    font-size: 12px;
    font-weight: 600;
    min-width: 150px;
}

QTabBar::tab:selected {
    background: #FFFFFF;
    color: #000000;
    border-top: 3px solid #2563EB;
    border-left: 1px solid #E2E8F0;
    border-right: 1px solid #E2E8F0;
    border-bottom: none;
    border-top-left-radius: 0px;  /* Mavi çizgi yuvarlaması kaldırıldı */
    border-top-right-radius: 0px;
    margin-top: 1px;
}

QTabBar::tab:hover:!selected {
    background: #F8FAFC;
    color: #1E293B;
}

/* ── Status Bar ── */
#statusBar {
    background-color: #0F172A; /* Slate 900 */
    color: #94A3B8;
}

#statusText {
    color: #94A3B8;
    font-size: 10px;
    font-weight: 500;
}

#zoomButton {
    background: transparent;
    border: none;
    padding: 2px;
}

#zoomLabel {
    color: #CBD5E1;
    font-size: 10px;
}

#zoomSlider::groove:horizontal {
    background: #334155;
    height: 4px;
    border-radius: 2px;
}

#zoomSlider::handle:horizontal {
    background: #F8FAFC;
    width: 12px;
    height: 12px;
    margin: -4px 0;
    border-radius: 6px;
}

/* ── Scrollbar ── */
QScrollBar:vertical {
    background: #F8FAFC;
    width: 8px;
}

QScrollBar::handle:vertical {
    background: #CBD5E1;
    border-radius: 4px;
}

QScrollBar::handle:vertical:hover {
    background: #94A3B8;
}
/* ── Splitter ── */
QSplitter::handle {
    background-color: #E2E8F0;
    width: 1px;
}

QSplitter::handle:hover {
    background-color: #3B82F6;
}

/* ── MessageBox / Dialog ── */
QMessageBox {
    background-color: #FFFFFF;
}

QMessageBox QLabel {
    color: #1E293B;
    font-size: 12px;
}

QMessageBox QPushButton {
    background-color: #0F172A;
    color: #FFFFFF;
    border: none;
    border-radius: 6px;
    padding: 6px 20px;
    font-weight: 600;
}

QMessageBox QPushButton:hover {
    background-color: #1E293B;
}
"""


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
    
    APP_TITLE = "EypPort v1.0"
    
    def __init__(self):
        super().__init__()
        
        # İş mantığı
        self._handler = EYPHandler()
        self._exporter = PDFExporter()
        self._printer = Printer()
        self._settings = SettingsManager.instance()
        
        # Aktif paket
        self._current_package: Optional[EYPPackage] = None
        
        # UI kurulumu
        self._setup_window()
        self._setup_ui()
        self._connect_signals()
        self._apply_stylesheet()
        self._setup_shortcuts()
        
        # Sürükle-bırak
        self.setAcceptDrops(True)
    
    def _setup_window(self):
        """Pencere özelliklerini ve boyutlarını ayarlar (Ekran sınırlarını korur)."""
        self.setWindowTitle(self.APP_TITLE)
        self.setMinimumSize(1000, 650)
        
        # Ayarları al
        s = self._settings.settings
        
        # Ekran bilgilerini al (Kullanılabilir alan: Taskbarsız)
        screen = QApplication.primaryScreen()
        screen_geo = screen.availableGeometry() if screen else None
        
        if s.window_maximized:
            self.showMaximized()
        else:
            # Önce varsayılan veya kaydedilmiş boyutu ayarla
            w, h = s.window_width, s.window_height
            
            # Ekran sınırlarına göre güvenli sığdırma (Safe Fit)
            if screen_geo:
                # Eğer pencere ekrandan büyükse küçült (%90 sınırına çek)
                max_w = int(screen_geo.width() * 0.95)
                max_h = int(screen_geo.height() * 0.95)
                
                w = min(w, max_w)
                h = min(h, max_h)
                
                # Minimum boyut kontrolü
                w = max(w, 1000)
                h = max(h, 650)
                
                self.resize(w, h)
                
                # Konumlandırma
                if s.window_x >= 0 and s.window_y >= 0:
                    # Kayıtlı konumu ekran sınırlarına çek
                    x = max(screen_geo.left(), min(s.window_x, screen_geo.right() - w))
                    y = max(screen_geo.top(), min(s.window_y, screen_geo.bottom() - h))
                    self.move(x, y)
                else:
                    # Ekranda ortala
                    x = screen_geo.left() + (screen_geo.width() - w) // 2
                    y = screen_geo.top() + (screen_geo.height() - h) // 2
                    self.move(x, y)
            else:
                self.resize(w, h)
        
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
        
        # ═══ ANA İÇERİK (Yatay Düzen) ═══
        content_widget = QWidget()
        content_layout = QHBoxLayout(content_widget)
        content_layout.setContentsMargins(0, 0, 0, 0)
        content_layout.setSpacing(0)
        
        # --- SOL TARAF: [Butonlar + Veri Paneli] ---
        left_side = QWidget()
        left_side.setObjectName("leftSideContainer")
        left_side.setFixedWidth(480)
        
        left_v_layout = QVBoxLayout(left_side)
        left_v_layout.setContentsMargins(0, 0, 0, 0)
        left_v_layout.setSpacing(0)
        
        # Üstte Butonlar
        self.toolbar = Toolbar()
        left_v_layout.addWidget(self.toolbar)
        
        # Altta Veri Paneli
        self.metadata_panel = MetadataPanel()
        left_v_layout.addWidget(self.metadata_panel)
        
        content_layout.addWidget(left_side)
        
        # --- SAĞ TARAF: [Tekli Belge Görüntüleyici] ---
        right_side = QWidget()
        right_layout = QVBoxLayout(right_side)
        right_layout.setContentsMargins(0, 0, 0, 0)
        right_layout.setSpacing(0)
        
        self.viewer_stack = QStackedWidget()
        self.viewer_panel = ViewerPanel()
        self.welcome_panel = WelcomePanel()
        
        self.viewer_stack.addWidget(self.welcome_panel)
        self.viewer_stack.addWidget(self.viewer_panel)
        self.viewer_stack.setCurrentWidget(self.welcome_panel)
        
        right_layout.addWidget(self.viewer_stack)
        
        content_layout.addWidget(right_side, 1)
        main_layout.addWidget(content_widget, 1)
        
        # ═══ STATUS BAR (ALT) ═══
        self.status_bar = StatusBar()
        main_layout.addWidget(self.status_bar)
        
        # Başlangıç durumu
        self.toolbar.set_export_enabled(False)
        self.toolbar.set_print_enabled(False)
        
    def _connect_signals(self):
        """Sinyal/slot bağlantıları."""
        # Toolbar
        self.toolbar.open_file_clicked.connect(self._open_file_dialog)
        self.toolbar.open_udf_clicked.connect(self._open_udf_dialog)
        self.toolbar.export_clicked.connect(self._export_all)
        self.toolbar.print_clicked.connect(self._print_current)
        self.toolbar.settings_clicked.connect(self._show_settings)
        
        # Welcome panel
        self.welcome_panel.file_dropped.connect(self._open_any_file)
        self.welcome_panel.file_browse_requested.connect(self._open_file_dialog)
        
        # Metadata panel → dosya seçimi
        self.metadata_panel.file_selected.connect(self._on_file_selected)
        
        # Status bar zoom
        self.status_bar.zoom_changed.connect(self._on_zoom_changed)
        
        # Viewer zoom ve paket değişimi geri bildirimi
        self.viewer_panel.zoom_changed.connect(self.status_bar.set_zoom)
        self.viewer_panel.package_focus_changed.connect(self._on_active_package_changed)

    def _update_window_and_status(self, package: EYPPackage):
        """Pencere başlığını ve durum çubuğunu pakete göre günceller."""
        version_suffix = f" [EYP {package.metadata.version}]" if package.metadata.version else ""
        self.setWindowTitle(f"{self.APP_TITLE} — {package.file_name}{version_suffix}")
        
        status_text = package.signature_status
        if "Doğrulandı" in status_text or "Verified" in status_text or package.is_valid:
            self.status_bar.set_signature_status(f"[OK] {status_text}", True)
        else:
            self.status_bar.set_signature_status(status_text, False)
    
    def _apply_stylesheet(self):
        """QSS stilini uygular."""
        self.setStyleSheet(APP_STYLESHEET)
    
    def _setup_shortcuts(self):
        """Klavye kısayollarını ayarlar."""
        # Ctrl+O: Dosya aç
        QShortcut(QKeySequence("Ctrl+O"), self, self._open_file_dialog)
        QShortcut(QKeySequence("Ctrl+U"), self, self._open_udf_dialog)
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
                msg = QMessageBox(self)
                msg.setWindowTitle("Desteklenmeyen Dosya")
                msg.setText(reason)
                msg.setIcon(QMessageBox.Icon.Warning)
                ok_btn = msg.addButton("Tamam", QMessageBox.ButtonRole.AcceptRole)
                msg.exec()

    def _open_any_file(self, file_path: str):
        """Desteklenen dosya tipini uygun açma akışına yönlendirir."""
        file_kind, reason = self._classify_input_file(file_path)
        if file_kind == "udf":
            self._open_udf_file(file_path)
        elif file_kind == "package":
            self._open_package(file_path)
        else:
            msg = QMessageBox(self)
            msg.setWindowTitle("Desteklenmeyen Dosya")
            msg.setText(reason)
            msg.setIcon(QMessageBox.Icon.Warning)
            ok_btn = msg.addButton("Tamam", QMessageBox.ButtonRole.AcceptRole)
            msg.exec()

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
                    msg = QMessageBox(self)
                    msg.setWindowTitle("Desteklenmeyen UDF")
                    msg.setText(reason)
                    msg.setIcon(QMessageBox.Icon.Warning)
                    ok_btn = msg.addButton("Tamam", QMessageBox.ButtonRole.AcceptRole)
                    msg.exec()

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
            self._update_ui_for_package(package)
        except FileNotFoundError as e:
            self._show_error("Dosya Bulunamadı", str(e))
        except Exception as e:
            self._show_error("UDF Açma Hatası", str(e))

    def _update_ui_for_package(self, package: EYPPackage):
        """Paket verisi ile tüm UI bileşenlerini günceller."""
        self._current_package = package
        
        version_suffix = f" [EYP {package.metadata.version}]" if package.metadata.version else ""
        self.setWindowTitle(f"{self.APP_TITLE} — {package.file_name}{version_suffix}")
        
        self.metadata_panel.update_data(package)
        self.viewer_stack.setCurrentWidget(self.viewer_panel)
        
        if package.main_document:
            self.viewer_panel.open_document(package.main_document, package)
            
        self.toolbar.set_export_enabled(True)
        self.toolbar.set_print_enabled(True)
        
        status_text = package.signature_status
        if "Doğrulandı" in status_text or "Verified" in status_text or package.is_valid:
            self.status_bar.set_signature_status(f"[OK] {status_text}", True)
        else:
            self.status_bar.set_signature_status(status_text, False)

    def _open_package(self, file_path: str):
        """EYP paketini açar ve UI'ı günceller."""
        try:
            file_kind, reason = self._classify_input_file(file_path)
            if file_kind != "package":
                QMessageBox.warning(self, "Desteklenmeyen Dosya", reason)
                return

            self.status_bar.set_signature_status("Paket açılıyor...", None)
            QApplication.processEvents()
            
            package = self._handler.open_package(file_path)
            self._settings.add_recent_file(file_path)
            self._update_ui_for_package(package)
            
        except FileNotFoundError as e:
            self._show_error("Dosya Bulunamadı", str(e))
        except ValueError as e:
            self._show_error("Geçersiz Dosya", str(e))
        except Exception as e:
            self._show_error("Paket Açma Hatası", str(e))
    
    def _on_file_selected(self, attachment: EYPAttachment):
        """Metadata panelinden dosya seçildiğinde."""
        self.viewer_stack.setCurrentWidget(self.viewer_panel)
        self.viewer_panel.open_document(attachment, self._current_package)
            
    def _on_zoom_changed(self, value: int):
        self.viewer_panel.set_zoom(value)

    def _on_active_package_changed(self, package: Optional[EYPPackage]):
        # Sekmeli yapıda viewer_panel focus değişimi direkt tetiklenmez, 
        # biz tab_changed üzerinden yönetiyoruz.
        pass
    # DIŞA AKTARMA VE YAZDIRMA
    # ═══════════════════════════════════════════════════════════
    
    def _export_all(self):
        """Tüm paketi dışa aktarır."""
        if not self._current_package:
            return
        
        output_dir = QFileDialog.getExistingDirectory(
            self, "Dışa Aktarma Dizini Seçin"
        )
        
        if output_dir:
            count = self._handler.export_package(self._current_package, output_dir)
            msg = QMessageBox(self)
            msg.setWindowTitle("Dışa Aktarma")
            msg.setText(f"{count} dosya başarıyla aktarıldı.\n\n{output_dir}")
            msg.setIcon(QMessageBox.Icon.Information)
            msg.addButton("Tamam", QMessageBox.ButtonRole.AcceptRole)
            msg.exec()
    
    def _print_current(self):
        """Aktif belgeyi yazdırır."""
        session = self.viewer_panel.get_current_session()
        if not session:
            msg = QMessageBox(self)
            msg.setWindowTitle("Yazdırma")
            msg.setText("Yazdırılacak aktif bir belge bulunamadı.")
            msg.setIcon(QMessageBox.Icon.Warning)
            msg.addButton("Tamam", QMessageBox.ButtonRole.AcceptRole)
            msg.exec()
            return
            
        if session.is_html or session.is_text or session.is_xml or session.is_udf or session.is_sig_card:
            doc_tab = self.viewer_panel.tab_widget.currentWidget()
            if doc_tab:
                from PySide6.QtPrintSupport import QPrinter, QPrintDialog
                from PySide6.QtCore import QTimer, QMarginsF
                from PySide6.QtGui import QPageLayout
                
                self._current_qprinter = QPrinter(QPrinter.PrinterMode.HighResolution)
                self._current_qprinter.setDocName(session.file_name)

                # Yazıcıya fiziksel marjinleri zorla (SADECE imza kartı ise)
                if session.is_sig_card:
                    self._current_qprinter.setPageLayout(
                        QPageLayout(
                            self._current_qprinter.pageLayout().pageSize(),
                            self._current_qprinter.pageLayout().orientation(),
                            QMarginsF(15, 15, 15, 15),
                            QPageLayout.Unit.Millimeter
                        )
                    )
                
                dialog = QPrintDialog(self._current_qprinter, self)
                dialog.setWindowTitle("Yazdır")
                
                if dialog.exec() == QPrintDialog.DialogCode.Accepted:
                    def _finish_web_print(ok: bool):
                        if ok:
                            self.status_bar.set_signature_status("Yazdırma tamamlandı.", True)
                            msg = QMessageBox(self)
                            msg.setWindowTitle("Yazdırma")
                            msg.setText("Belge başarıyla yazıcıya gönderildi.")
                            msg.setIcon(QMessageBox.Icon.Information)
                            msg.addButton("Tamam", QMessageBox.ButtonRole.AcceptRole)
                            msg.exec()
                        else:
                            msg.exec()
                        self._current_qprinter = None

                    def _start_web_print():
                        if not doc_tab.print_document(self._current_qprinter, _finish_web_print):
                            self._current_qprinter = None

                    QTimer.singleShot(100, _start_web_print)
                else:
                    self._current_qprinter = None
            return

        if not session.is_pdf and not session.is_visual:
            msg = QMessageBox(self)
            msg.setWindowTitle("Yazdırma")
            msg.setText("Bu format henüz yazdırmayı desteklemiyor.")
            msg.setIcon(QMessageBox.Icon.Warning)
            msg.addButton("Tamam", QMessageBox.ButtonRole.AcceptRole)
            msg.exec()
            return
        
        # Tüm sayfaların pixmap'lerini topla (PDF/Resim için)
        pixmaps = []
        for i in range(session.total_pages):
            pixmap = session.get_page_pixmap(i, dpi=200)
            if pixmap:
                pixmaps.append(pixmap)
        
        if pixmaps:
            if self._printer.print_pixmaps(pixmaps, self, session.file_name):
                msg = QMessageBox(self)
                msg.setWindowTitle("Yazdırma")
                msg.setText("Belge başarıyla yazıcıya gönderildi.")
                msg.setIcon(QMessageBox.Icon.Information)
                msg.addButton("Tamam", QMessageBox.ButtonRole.AcceptRole)
                msg.exec()
                self.status_bar.set_signature_status("Yazdırma tamamlandı.", True)
            else:
                self.status_bar.set_signature_status("Yazdırma iptal edildi veya hata oluştu.", False)
    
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
                self.viewer_stack.setCurrentWidget(self.welcome_panel)
    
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
        opened_udf = False
        for url in event.mimeData().urls():
            file_path = url.toLocalFile()
            if os.path.isfile(file_path):
                file_kind, reason = self._classify_input_file(file_path)
                if file_kind == "udf":
                    self._open_udf_file(file_path)
                    opened_udf = True
                    continue
                if file_kind == "package":
                    if opened_udf:
                        continue
                    self._open_package(file_path)
                    break
                msg = QMessageBox(self)
                msg.setWindowTitle("Desteklenmeyen Dosya")
                msg.setText(reason)
                msg.setIcon(QMessageBox.Icon.Warning)
                msg.addButton("Tamam", QMessageBox.ButtonRole.AcceptRole)
                msg.exec()
    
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
        
        # Sekmeleri kapat
        self.viewer_panel.close_all_tabs()
        
        # Geçici dosyaları temizle (TempManager.atexit ile de yapılır)
        event.accept()
    
    def _show_error(self, title: str, message: str):
        """Hata mesajı gösterir."""
        msg = QMessageBox(self)
        msg.setWindowTitle(title)
        msg.setText(message)
        msg.setIcon(QMessageBox.Icon.Critical)
        ok_btn = msg.addButton("Tamam", QMessageBox.ButtonRole.AcceptRole)
        msg.exec()
        self.status_bar.set_signature_status(f"Hata: {message[:50]}", False)
