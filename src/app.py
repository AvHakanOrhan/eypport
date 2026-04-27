"""
app.py — Ana Uygulama Penceresi (QMainWindow)

EypPort'un merkezi kontrol noktası.
4 bölgeli layout: Toolbar + MetadataPanel + ViewerPanel + StatusBar

Tüm widget'ları birleştirir ve sinyal/slot bağlantılarını kurar.
"""

import os
from typing import Optional

from PySide6.QtWidgets import (
    QMainWindow, QWidget, QHBoxLayout, QVBoxLayout,
    QSplitter, QFileDialog, QMessageBox, QApplication
)
from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QFont, QDragEnterEvent, QDropEvent, QKeySequence, QShortcut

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


# ═══════════════════════════════════════════════════════════════
# TASARIM SİSTEMİ — Qt Stylesheet (QSS)
# ═══════════════════════════════════════════════════════════════

APP_STYLESHEET = """
/* ── Global ── */
QMainWindow {
    background-color: #F5F7FA;
}

* {
    font-family: "Segoe UI", sans-serif;
    font-size: 13px;
}

/* ── Toolbar ── */
#mainToolbar {
    background-color: #FFFFFF;
    border-bottom: 1px solid #E2E8F0;
}

QToolButton {
    background: transparent;
    border: 1px solid #E2E8F0;
    border-radius: 6px;
    padding: 6px 14px;
    color: #334155;
    font-size: 11px;
    font-weight: 600;
    margin: 2px;
}

QToolButton:hover {
    background-color: #EFF6FF;
    border-color: #BFDBFE;
    color: #1565C0;
}

QToolButton:pressed {
    background-color: #DBEAFE;
    border-color: #93C5FD;
}

QToolButton:disabled {
    color: #CBD5E1;
    border-color: #F1F5F9;
}

#searchInput {
    border: 1px solid #E2E8F0;
    border-radius: 6px;
    padding: 4px 10px;
    font-size: 11px;
    color: #334155;
    background-color: #F8FAFC;
}

#searchInput:focus {
    border-color: #93C5FD;
    background-color: #FFFFFF;
}

#searchButton {
    border: none;
    background: transparent;
    border-radius: 6px;
    padding: 4px;
}

#searchButton:hover {
    background-color: #EFF6FF;
}

/* ── Metadata Panel (Sol) ── */
#metadataPanel {
    background-color: #FFFFFF;
    border-right: 1px solid #E2E8F0;
}

#sectionHeader, QLabel[is_section_header="true"], QLabel[objectName^="hdr_"] {
    color: #475569;
    padding-top: 4px;
    padding-bottom: 2px;
    letter-spacing: 0.5px;
    font-size: 10px;
}

#infoValueBox {
    color: #1E293B;
    padding: 6px 10px;
    background-color: #F8FAFC;
    border: 1px solid #E2E8F0;
    border-radius: 6px;
    font-size: 11px;
}

#infoLabel {
    color: #64748B;
    font-size: 10px;
}

#copyButton {
    background: transparent;
    border: none;
    border-radius: 4px;
    padding: 2px;
}

#copyButton:hover {
    background-color: #EFF6FF;
}

#subjectLabel {
    color: #1E293B;
    padding: 8px 10px;
    background-color: #F8FAFC;
    border: 1px solid #E2E8F0;
    border-radius: 6px;
    line-height: 1.4;
    font-size: 11px;
}

#panelSeparator {
    color: #E2E8F0;
    margin: 4px 0px;
}

/* ── File Tree ── */
#fileTreeHeader {
    color: #64748B;
    letter-spacing: 0.5px;
}

#fileListWidget {
    background-color: transparent;
    border: none;
    outline: none;
}

#fileListWidget::item {
    border-radius: 6px;
    padding: 2px;
    margin: 1px 0px;
}

#fileListWidget::item:hover {
    background-color: #F1F5F9;
}

#fileListWidget::item:selected {
    background-color: #EFF6FF;
    border: 1px solid #BFDBFE;
}

#fileItemMain {
    background-color: #F0F9FF;
    border-radius: 6px;
}

#fileItem {
    background-color: transparent;
}

#fileItemName {
    color: #1E293B;
}

#fileItemSize {
    color: #94A3B8;
}

/* ── Viewer Panel ── */
#viewerPanel {
    background-color: #FFFFFF;
}

#sourceInfoBar {
    background-color: #F8FAFC;
    color: #64748B;
    border-bottom: 1px solid #E2E8F0;
}

#xmlViewer {
    background-color: #FFFFFF;
    border: none;
    color: #1E293B;
    padding: 10px;
}

#unsupportedPanel {
    background-color: #F8FAFC;
}

#viewerTabs::pane {
    border: none;
    background-color: #FFFFFF;
}

QTabBar::tab {
    background: #F1F5F9;
    border: 1px solid #E2E8F0;
    border-bottom: none;
    padding: 7px 18px;
    margin-right: 1px;
    border-top-left-radius: 6px;
    border-top-right-radius: 6px;
    color: #64748B;
    font-size: 11px;
    font-weight: 500;
    min-width: 80px;
}

QTabBar::tab:selected {
    background: #FFFFFF;
    color: #1565C0;
    font-weight: 700;
    border-bottom: 2px solid #1565C0;
}

QTabBar::tab:hover:!selected {
    background: #EFF6FF;
    color: #1E293B;
}

/* Varsayılan close-button simgesini gizlememek için QTabBar::close-button özel stili kaldırıldı */

#sourceInfoBar {
    background-color: #F8FAFC;
    color: #94A3B8;
    border-bottom: 1px solid #F1F5F9;
    padding-left: 12px;
}

#viewerSeparator {
    color: #E2E8F0;
}

#udfDebugBar {
    background-color: #F8FAFC;
    border-bottom: 1px solid #E2E8F0;
}

#udfDebugLabel {
    color: #475569;
    font-size: 11px;
    font-weight: 600;
}

#udfDebugButton {
    background-color: #FFFFFF;
    color: #334155;
    border: 1px solid #CBD5E1;
    border-radius: 6px;
    padding: 4px 12px;
    font-size: 11px;
    font-weight: 600;
}

#udfDebugButton:hover {
    background-color: #EFF6FF;
    border-color: #93C5FD;
    color: #1565C0;
}

#pdfView {
    background-color: #E2E8F0;
    border: none;
}

#pageNavBar {
    background-color: #F8FAFC;
    border-top: 1px solid #E2E8F0;
}

#pageNavBar QPushButton {
    background: #FFFFFF;
    border: 1px solid #E2E8F0;
    border-radius: 4px;
    color: #334155;
    font-weight: 600;
    font-size: 11px;
}

#pageNavBar QPushButton:hover {
    background: #EFF6FF;
    border-color: #93C5FD;
}

/* ── Welcome Panel ── */
#welcomePanel {
    background-color: #FFFFFF;
}

#welcomeTitle {
    color: #1E293B;
}

#welcomeSubtitle {
    color: #94A3B8;
}

#welcomeFormats {
    color: #CBD5E1;
}

#browseButton {
    background-color: #1565C0;
    color: #FFFFFF;
    border: none;
    border-radius: 8px;
    padding: 8px 20px;
}

#browseButton:hover {
    background-color: #1E88E5;
}

#browseButton:pressed {
    background-color: #0D47A1;
}

#welcomePanel[dragOver="true"] {
    border: 2px dashed #1565C0;
    background-color: #EFF6FF;
}

/* ── Unsupported Panel ── */
#unsupportedPanel {
    background-color: #FFFFFF;
}

#externalOpenButton {
    background-color: #1565C0;
    color: #FFFFFF;
    border: none;
    border-radius: 6px;
    padding: 6px 16px;
}

#externalOpenButton:hover {
    background-color: #1E88E5;
}

/* ── Status Bar ── */
#statusBar {
    background-color: #0F172A;
    border-top: 1px solid #1E293B;
}

#statusText {
    color: #94A3B8;
    font-size: 10px;
}

#statusText {
    color: #94A3B8;
    font-size: 10px;
}

#zoomButton {
    background: transparent;
    border: none;
    border-radius: 3px;
    padding: 2px;
}

#zoomButton:hover {
    background-color: #1E293B;
}

#zoomSlider {
    height: 16px;
}

#zoomSlider::groove:horizontal {
    border: none;
    height: 4px;
    background: #334155;
    border-radius: 2px;
}

#zoomSlider::handle:horizontal {
    background: #60A5FA;
    border: none;
    width: 12px;
    height: 12px;
    margin: -4px 0;
    border-radius: 6px;
}

#zoomSlider::handle:horizontal:hover {
    background: #93C5FD;
}

#zoomLabel {
    color: #94A3B8;
    font-size: 10px;
}

/* ── Scrollbar ── */
QScrollBar:vertical {
    background: #F1F5F9;
    width: 10px;
    border: none;
    border-radius: 5px;
}

QScrollBar::handle:vertical {
    background: #CBD5E1;
    border-radius: 5px;
    min-height: 30px;
}

QScrollBar::handle:vertical:hover {
    background: #94A3B8;
}

QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {
    height: 0px;
}

QScrollBar:horizontal {
    background: #F1F5F9;
    height: 10px;
    border: none;
    border-radius: 5px;
}

QScrollBar::handle:horizontal {
    background: #CBD5E1;
    border-radius: 5px;
    min-width: 30px;
}

QScrollBar::handle:horizontal:hover {
    background: #94A3B8;
}

QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {
    width: 0px;
}

/* ── Splitter ── */
QSplitter::handle {
    background-color: #E2E8F0;
    width: 1px;
}

QSplitter::handle:hover {
    background-color: #93C5FD;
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
    background-color: #1565C0;
    color: #FFFFFF;
    border: none;
    border-radius: 6px;
    padding: 6px 20px;
    font-weight: 600;
    min-width: 80px;
}

QMessageBox QPushButton:hover {
    background-color: #1E88E5;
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
        
        # Uygulama ikonu
        self.setWindowIcon(get_icon("file-text", "#1565C0", 32))
    
    def _setup_ui(self):
        """UI bileşenlerini oluşturur ve düzenler."""
        # Ana widget
        central = QWidget()
        self.setCentralWidget(central)
        
        main_layout = QVBoxLayout(central)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(0)
        
        # ═══ 1. TOOLBAR (ÜST) ═══
        self.toolbar = Toolbar()
        main_layout.addWidget(self.toolbar)
        
        # ═══ 2. İÇERİK ALANI (ORTA) ═══
        content_widget = QWidget()
        content_layout = QHBoxLayout(content_widget)
        content_layout.setContentsMargins(0, 0, 0, 0)
        content_layout.setSpacing(0)
        
        # Sol: Metadata Panel
        self.metadata_panel = MetadataPanel()
        content_layout.addWidget(self.metadata_panel)
        
        # Sağ: Viewer Panel + Welcome Panel (stacked)
        self.viewer_panel = ViewerPanel()
        self.welcome_panel = WelcomePanel()
        
        # Başlangıçta welcome göster, viewer gizle
        self.viewer_panel.setVisible(False)
        
        # Sağ taraf container
        right_container = QWidget()
        self.right_layout = QVBoxLayout(right_container)
        self.right_layout.setContentsMargins(0, 0, 0, 0)
        self.right_layout.setSpacing(0)
        self.right_layout.addWidget(self.welcome_panel)
        self.right_layout.addWidget(self.viewer_panel)
        
        content_layout.addWidget(right_container, 1)  # stretch=1
        
        main_layout.addWidget(content_widget, 1)
        
        # ═══ 3. STATUS BAR (ALT) ═══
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
        
        # Viewer zoom geri bildirimi
        self.viewer_panel.zoom_changed.connect(self.status_bar.set_zoom)
    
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
        # Ctrl+W: Aktif sekmeyi kapat
        QShortcut(QKeySequence("Ctrl+W"), self, self._close_current_tab)
        # F11: Tam ekran
        QShortcut(QKeySequence("F11"), self, self._toggle_fullscreen)
    
    # ═══════════════════════════════════════════════════════════
    # DOSYA İŞLEMLERİ
    # ═══════════════════════════════════════════════════════════
    
    def _open_file_dialog(self):
        """Dosya seçme diyaloğu."""
        last_dir = self._settings.settings.last_open_directory or ""
        
        file_path, _ = QFileDialog.getOpenFileName(
            self,
            "EYP / KEP Paketi Aç",
            last_dir,
            "Paketler (*.eyp *.zip *.eml *.imz);;UDF Belgeleri (*.udf *.zip);;XML / Rels (*.xml *.rels);;Tüm Dosyalar (*.*)"
        )
        
        if file_path:
            self._settings.settings.last_open_directory = os.path.dirname(file_path)
            self._settings.save()
            if is_udf_like_zip(file_path):
                self._open_udf_file(file_path)
            else:
                self._open_package(file_path)

    def _open_any_file(self, file_path: str):
        """Desteklenen dosya tipini uygun açma akışına yönlendirir."""
        if is_udf_like_zip(file_path):
            self._open_udf_file(file_path)
        else:
            self._open_package(file_path)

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
                self._open_udf_file(file_path)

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
                is_valid=True,
                signature_status="Tek UDF dosyası",
                total_size_bytes=attachment.size_bytes,
                attachment_count=1,
            )
            package.metadata.version = ""
            package.metadata.subject = "Tek UDF belgesi"

            self._current_package = package
            self._settings.add_recent_file(file_path)
            self._open_udf_package_as_tab(package)
        except FileNotFoundError as e:
            self._show_error("Dosya Bulunamadı", str(e))
        except Exception as e:
            self._show_error("UDF Açma Hatası", str(e))

    def _open_udf_package_as_tab(self, package: EYPPackage):
        """Tek UDF dosyasını mevcut sekmeleri kapatmadan yeni sekme olarak açar."""
        version_suffix = f" [EYP {package.metadata.version}]" if package.metadata.version else ""
        self.setWindowTitle(f"{self.APP_TITLE} — {package.file_name}{version_suffix}")

        self.metadata_panel.update_data(package)
        self.welcome_panel.setVisible(False)
        self.viewer_panel.setVisible(True)

        if package.main_document:
            self.viewer_panel.open_document(package.main_document, package)

        self.toolbar.set_export_enabled(True)
        self.toolbar.set_print_enabled(True)
        self.status_bar.set_signature_status(f"[OK] {package.signature_status}", True)
    
    def _open_package(self, file_path: str):
        """EYP paketini açar ve UI'ı günceller."""
        try:
            # Durum güncelle
            self.status_bar.set_signature_status("Paket açılıyor...", None)
            QApplication.processEvents()
            
            # Paketi aç
            package = self._handler.open_package(file_path)
            self._current_package = package
            
            # Son dosyalara ekle
            self._settings.add_recent_file(file_path)
            
            # UI güncelle
            self._update_ui_for_package(package)
            
        except FileNotFoundError as e:
            self._show_error("Dosya Bulunamadı", str(e))
        except ValueError as e:
            self._show_error("Geçersiz Dosya", str(e))
        except Exception as e:
            self._show_error("Paket Açma Hatası", str(e))
    
    def _update_ui_for_package(self, package: EYPPackage):
        """Paket verisi ile tüm UI bileşenlerini günceller."""
        # Pencere başlığı (Dosya Adı + EYP Versiyonu)
        version_suffix = f" [EYP {package.metadata.version}]" if package.metadata.version else ""
        self.setWindowTitle(f"{self.APP_TITLE} — {package.file_name}{version_suffix}")
        
        # Metadata paneli
        self.metadata_panel.update_data(package)
        
        # Welcome'ı gizle, viewer'ı göster
        self.welcome_panel.setVisible(False)
        self.viewer_panel.setVisible(True)
        
        # Mevcut sekmeleri kapat
        self.viewer_panel.close_all_tabs()
        
        # Ana belgeyi otomatik aç
        if package.main_document:
            self.viewer_panel.open_document(package.main_document, package)
        
        # Toolbar butonları aktif
        self.toolbar.set_export_enabled(True)
        self.toolbar.set_print_enabled(True)
        
        # Status bar güncelle
        status_text = package.signature_status
        is_valid = package.is_valid
        
        if "Doğrulandı" in status_text or "Verified" in status_text:
            display_text = f"[OK] {status_text}"
            self.status_bar.set_signature_status(display_text, True)
        elif package.is_valid:
            self.status_bar.set_signature_status(f"[OK] {status_text}", True)
        else:
            self.status_bar.set_signature_status(status_text, False)
    
    def _on_file_selected(self, attachment: EYPAttachment):
        """Metadata panelinden dosya seçildiğinde."""
        if self._current_package:
            # Welcome'ı gizle
            self.welcome_panel.setVisible(False)
            self.viewer_panel.setVisible(True)
            
            self.viewer_panel.open_document(attachment, self._current_package)
    
    # ═══════════════════════════════════════════════════════════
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
            count = self._exporter.export_all(self._current_package, output_dir)
            QMessageBox.information(
                self, "Dışa Aktarma",
                f"{count} dosya başarıyla aktarıldı.\n\n{output_dir}"
            )
    
    def _print_current(self):
        """Aktif belgeyi yazdırır."""
        session = self.viewer_panel.get_current_session()
        if not session:
            QMessageBox.warning(self, "Yazdırma", "Yazdırılabilir belge bulunamadı.")
            return
            
        if session.is_html or session.is_text or session.is_xml or session.is_udf:
            doc_tab = self.viewer_panel.tab_widget.currentWidget()
            if doc_tab:
                from PySide6.QtPrintSupport import QPrinter, QPrintDialog
                
                # Asenkron WebEngine yazdırma işleminde QPrinter'ın çöp toplayıcı tarafından
                # imha edilip programı çökertmesini önlemek için uygulamaya bağlıyoruz.
                self._current_qprinter = QPrinter(QPrinter.PrinterMode.HighResolution)
                self._current_qprinter.setDocName(session.file_name)
                
                dialog = QPrintDialog(self._current_qprinter, self)
                dialog.setWindowTitle("Yazdır")
                if dialog.exec() == QPrintDialog.DialogCode.Accepted:
                    def _finish_web_print(ok: bool):
                        if ok:
                            self.status_bar.set_signature_status("Yazdırma tamamlandı.", True)
                        else:
                            self.status_bar.set_signature_status("Yazdırma tamamlanamadı.", False)
                        self._current_qprinter = None

                    def _start_web_print():
                        if not doc_tab.print_document(self._current_qprinter, _finish_web_print):
                            self._current_qprinter = None

                    QTimer.singleShot(100, _start_web_print)
                else:
                    self._current_qprinter = None
            return

        if not session.is_pdf and not session.is_visual:
            QMessageBox.warning(self, "Yazdırma", "Bu format henüz yazdırmayı desteklemiyor.")
            return
        
        # Tüm sayfaların pixmap'lerini topla (PDF/Resim için)
        pixmaps = []
        for i in range(session.total_pages):
            pixmap = session.get_page_pixmap(i, dpi=200)
            if pixmap:
                pixmaps.append(pixmap)
        
        if pixmaps:
            self._printer.print_pixmaps(pixmaps, self, session.file_name)
    
    def _show_settings(self):
        """Ayarlar diyaloğunu gösterir."""
        # Basit tema değiştirme (genişletilebilir)
        QMessageBox.information(
            self, "Ayarlar",
            "EypPort v1.0\n\n"
            "E-Yazışma Paketi İzleyici\n"
            "PySide6 Qt 6 Widgets tabanlı\n\n"
            "Açık Kaynak Proje"
        )
    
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
                self.viewer_panel.setVisible(False)
                self.welcome_panel.setVisible(True)
    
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
                path = url.toLocalFile().lower()
                if path.endswith('.eyp') or path.endswith('.zip') or path.endswith('.eml') or path.endswith('.udf'):
                    event.acceptProposedAction()
                    return
        event.ignore()
    
    def dropEvent(self, event: QDropEvent):
        opened_udf = False
        for url in event.mimeData().urls():
            file_path = url.toLocalFile()
            if os.path.isfile(file_path):
                ext = file_path.lower()
                if is_udf_like_zip(file_path):
                    self._open_udf_file(file_path)
                    opened_udf = True
                    continue
                if ext.endswith('.eyp') or ext.endswith('.zip') or ext.endswith('.eml'):
                    if opened_udf:
                        continue
                    self._open_package(file_path)
                    break
    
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
        QMessageBox.critical(self, title, message)
        self.status_bar.set_signature_status(f"Hata: {message[:50]}", False)
