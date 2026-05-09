"""
viewer_panel.py — Ana Görüntüleme Sahnesi

Sekmeli belge görüntüleyici:
- QTabWidget ile çoklu belge desteği
- QGraphicsView ile PDF render
- Kaynak bilgi satırı
- Desteklenmeyen formatlar için bilgilendirme
"""

import os
import tempfile
from typing import Optional

from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QTabWidget, QTabBar,
    QLabel, QGraphicsView, QGraphicsScene, QGraphicsPixmapItem,
    QHBoxLayout, QPushButton, QSizePolicy, QFrame, QPlainTextEdit, QTextBrowser,
    QDialog, QSlider, QFileDialog, QDoubleSpinBox
)
from PySide6.QtCore import Signal, Qt, QSize, QMarginsF, QTimer, QUrl
from PySide6.QtGui import (
    QFont, QPixmap, QWheelEvent, QKeyEvent, QPainter, 
    QPageLayout, QPageSize, QGuiApplication, QDesktopServices, QTransform
)
from PySide6.QtPrintSupport import QPrinter

from ..core.document_session import DocumentSession
from ..core.models import EYPAttachment, EYPPackage
from ..core.pdf_renderer import PDFRenderer
from ..utils.lucide_icons import get_icon, get_pixmap

try:
    from PySide6.QtWebEngineWidgets import QWebEngineView
    from PySide6.QtWebEngineCore import QWebEngineSettings, QWebEnginePage
    WEBENGINE_AVAILABLE = True
except ImportError:
    WEBENGINE_AVAILABLE = False


if WEBENGINE_AVAILABLE:
    class TurkishWebView(QWebEngineView):
        """Sağ tık menüsü Türkçeleştirilmiş WebEngineView."""
        def contextMenuEvent(self, event):
            menu = self.page().createStandardContextMenu()
            for action in menu.actions():
                txt = action.text().lower()
                if "copy" in txt: action.setText("Kopyala")
                elif "select" in txt and "all" in txt: action.setText("Tümünü Seç")
                elif "paste" in txt: action.setText("Yapıştır")
                elif "cut" in txt: action.setText("Kes")
                elif "print" in txt: action.setText("Yazdır...")
                elif "save" in txt and "as" in txt: action.setText("Farklı Kaydet...")
                elif "reload" in txt: action.setText("Yeniden Yükle")
                elif "back" in txt: action.setText("Geri")
                elif "forward" in txt: action.setText("İleri")
                elif "stop" in txt: action.setText("Durdur")
            menu.exec(event.globalPos())
else:
    class TurkishWebView(object):
        pass


class ExternalWebPage(QWebEnginePage):
    """Linklere tıklandığında sistem tarayıcısında açılmasını sağlayan özel sayfa."""
    def acceptNavigationRequest(self, url: QUrl, _type: QWebEnginePage.NavigationType, isMainFrame: bool) -> bool:
        if _type == QWebEnginePage.NavigationType.NavigationTypeLinkClicked:
            QDesktopServices.openUrl(url)
            return False
        return super().acceptNavigationRequest(url, _type, isMainFrame)

    def chooseCustomContextMenu(self, menu, data):
        """Web sayfasındaki sağ tık menüsünü Türkçeleştirir."""
        for action in menu.actions():
            if action.text() == "&Copy": action.setText("Kopyala")
            elif action.text() == "Select &All": action.setText("Tümünü Seç")
            elif action.text() == "Save &as...": action.setText("Farklı Kaydet...")
            elif action.text() == "&Print...": action.setText("Yazdır...")
            # Gereksiz/İngilizce kalan diğerlerini temizle veya Türkçeleştir
            elif action.isSeparator(): continue
            elif action.text() in ["Back", "Forward", "Reload", "Stop"]: 
                action.setVisible(False)


class PDFGraphicsView(QGraphicsView):
    """PDF sayfa görüntüleme — zoom ve pan destekli."""
    
    zoom_changed = Signal(int)  # yüzde
    
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("pdfView")
        self.setRenderHints(
            self.renderHints() |
            self.renderHints().__class__.Antialiasing |
            self.renderHints().__class__.SmoothPixmapTransform
        )
        self.setDragMode(QGraphicsView.DragMode.ScrollHandDrag)
        self.setTransformationAnchor(QGraphicsView.ViewportAnchor.AnchorUnderMouse)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.setAlignment(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop)
        
        self._zoom_factor = 1.0
        self._min_zoom_factor = 0.1
        self._initial_fit_done = False
        self._auto_fit_enabled = True
        self._scene = QGraphicsScene(self)
        self.setScene(self._scene)
        self._pixmap_item: Optional[QGraphicsPixmapItem] = None
    
    def set_pixmap(self, pixmap: QPixmap):
        """Sayfayı görüntüler."""
        self.resetTransform()
        self._zoom_factor = 1.0
        self._min_zoom_factor = 0.1
        self._initial_fit_done = False
        self._auto_fit_enabled = True
        self._scene.clear()
        self._pixmap_item = self._scene.addPixmap(pixmap)
        self._scene.setSceneRect(pixmap.rect().toRectF())
        self.fit_to_width()
        self._reset_page_position()
        QTimer.singleShot(0, self.fit_to_width)
    
    def fit_to_width(self):
        """Sayfayi gorunume sigdir."""
        if self._pixmap_item:
            scene_rect = self._scene.sceneRect()
            view_width = self.viewport().width()
            view_height = self.viewport().height()
            if scene_rect.width() > 0 and scene_rect.height() > 0:
                width_factor = view_width / scene_rect.width()
                height_factor = view_height / scene_rect.height()
                factor = min(width_factor, height_factor)
                self.resetTransform()
                self.scale(factor, factor)
                self._zoom_factor = factor
                
                # İlk açılıştaki boyutu minimum sınır olarak belirle
                if not self._initial_fit_done:
                    self._min_zoom_factor = factor
                    self._initial_fit_done = True
                
                self._emit_zoom()
                self._reset_page_position()

    def _reset_page_position(self):
        """Sayfa gecisinde ilk acilis konumuna doner."""
        self.horizontalScrollBar().setValue(self.horizontalScrollBar().minimum())
        self.verticalScrollBar().setValue(self.verticalScrollBar().minimum())
    
    def set_zoom(self, percent: int):
        """Zoom değerini yüzde olarak ayarlar."""
        self._auto_fit_enabled = False
        try:
            percent = int(percent)
        except (TypeError, ValueError):
            percent = 100
        percent = max(10, min(500, percent))
        factor = percent / 100.0
        # Minimum sınırı koru
        factor = max(self._min_zoom_factor, factor)
        
        self.resetTransform()
        self.scale(factor, factor)
        self._zoom_factor = factor
        self._emit_zoom()
    
    def wheelEvent(self, event: QWheelEvent):
        """Fare tekerleği ile doğrudan zoom."""
        self._auto_fit_enabled = False
        delta = event.angleDelta().y()
        
        # Zoom hızı (Tekerlek yönüne göre)
        zoom_step = 1.12 if delta > 0 else (1 / 1.12)
        
        new_zoom = self._zoom_factor * zoom_step
        
        # Sınırları uygula (İlk açılış boyutundan küçük olmasın, max 5x)
        new_zoom = max(self._min_zoom_factor, min(5.0, new_zoom))
        
        if new_zoom != self._zoom_factor:
            self._zoom_factor = new_zoom
            self.resetTransform()
            self.scale(self._zoom_factor, self._zoom_factor)
            self._emit_zoom()
            
        # Olayı tüket (Standart scroll'u engellemek için)
        event.accept()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self._auto_fit_enabled and self._pixmap_item:
            self.fit_to_width()
    
    def _emit_zoom(self):
        """Zoom sinyali gönderir."""
        percent = int(self._zoom_factor * 100)
        self.zoom_changed.emit(percent)
    
    def clear_view(self):
        """Görünümü temizler."""
        self._scene.clear()
        self._pixmap_item = None


class OverlayDebugDialog(QDialog):
    """Reference image + HTML snapshot overlay debug tool."""

    def __init__(self, html_snapshot: QPixmap, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Overlay Debug")
        self.resize(1200, 800)
        self._html_pixmap = html_snapshot
        self._ref_pixmap = QPixmap()
        self._setup_ui()
        self._apply_transforms()

    def _setup_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(8, 8, 8, 8)
        root.setSpacing(8)

        controls = QHBoxLayout()
        controls.setSpacing(8)
        root.addLayout(controls)

        self.btn_load_ref = QPushButton("Referans PNG Aç")
        self.btn_load_ref.clicked.connect(self._select_reference_image)
        controls.addWidget(self.btn_load_ref)

        controls.addWidget(QLabel("Opacity"))
        self.opacity_slider = QSlider(Qt.Orientation.Horizontal)
        self.opacity_slider.setRange(0, 100)
        self.opacity_slider.setValue(35)
        self.opacity_slider.valueChanged.connect(self._apply_transforms)
        self.opacity_slider.setFixedWidth(150)
        controls.addWidget(self.opacity_slider)

        controls.addWidget(QLabel("Scale"))
        self.scale_spin = QDoubleSpinBox()
        self.scale_spin.setRange(0.5, 2.0)
        self.scale_spin.setSingleStep(0.01)
        self.scale_spin.setDecimals(2)
        self.scale_spin.setValue(1.0)
        self.scale_spin.valueChanged.connect(self._apply_transforms)
        controls.addWidget(self.scale_spin)

        controls.addWidget(QLabel("Offset X"))
        self.offset_x = QSlider(Qt.Orientation.Horizontal)
        self.offset_x.setRange(-500, 500)
        self.offset_x.setValue(0)
        self.offset_x.valueChanged.connect(self._apply_transforms)
        self.offset_x.setFixedWidth(180)
        controls.addWidget(self.offset_x)

        controls.addWidget(QLabel("Offset Y"))
        self.offset_y = QSlider(Qt.Orientation.Horizontal)
        self.offset_y.setRange(-500, 500)
        self.offset_y.setValue(0)
        self.offset_y.valueChanged.connect(self._apply_transforms)
        self.offset_y.setFixedWidth(180)
        controls.addWidget(self.offset_y)
        controls.addStretch()

        self.view = QGraphicsView()
        self.view.setRenderHints(self.view.renderHints() | QPainter.RenderHint.SmoothPixmapTransform)
        self.view.setDragMode(QGraphicsView.DragMode.ScrollHandDrag)
        self.view.setTransformationAnchor(QGraphicsView.ViewportAnchor.AnchorUnderMouse)
        self.view.setResizeAnchor(QGraphicsView.ViewportAnchor.AnchorViewCenter)
        root.addWidget(self.view, 1)

        self.scene = QGraphicsScene(self)
        self.view.setScene(self.scene)

        self.ref_item = QGraphicsPixmapItem()
        self.html_item = QGraphicsPixmapItem(self._html_pixmap)
        self.scene.addItem(self.ref_item)
        self.scene.addItem(self.html_item)

    def _select_reference_image(self):
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Referans Görsel Seç",
            "",
            "Image Files (*.png *.jpg *.jpeg *.bmp *.webp)"
        )
        if not path:
            return
        ref = QPixmap(path)
        if ref.isNull():
            return
        self._ref_pixmap = ref
        self.ref_item.setPixmap(self._ref_pixmap)
        self.scene.setSceneRect(self.scene.itemsBoundingRect())
        self._apply_transforms()
        self.view.fitInView(self.scene.itemsBoundingRect(), Qt.AspectRatioMode.KeepAspectRatio)

    def _apply_transforms(self):
        alpha = max(0.0, min(1.0, self.opacity_slider.value() / 100.0))
        self.html_item.setOpacity(alpha)

        scale = self.scale_spin.value()
        tx = self.offset_x.value()
        ty = self.offset_y.value()
        t = QTransform()
        t.translate(tx, ty)
        t.scale(scale, scale)
        self.html_item.setTransform(t)
        self.scene.setSceneRect(self.scene.itemsBoundingRect())


class DocumentTab(QWidget):
    """Tek bir belge sekmesi — kaynak bilgisi + PDF görüntüleyici."""
    
    zoom_changed = Signal(int)
    close_all_requested = Signal()
    
    def __init__(self, session: DocumentSession, parent=None, package=None):
        super().__init__(parent)
        self.session = session
        self.package = package
        self._print_finished_callback = None
        self._pdf_print_finished_callback = None
        self._web_ready = False
        self._pending_web_print = None
        self._setup_ui()
        # EML Dosyaları (.eml veya Ekli İletiler) - İmza kartı değilse
        if not self.session.is_sig_card and (self.session.category == 'eml' or self.session.file_path.lower().endswith('.eml')):
            try:
                import email
                from email import policy
                with open(self.session.file_path, 'rb') as f:
                    msg = email.message_from_binary_file(f, policy=policy.default)
                # Header bilgilerini çek
                from_str = msg.get('from', 'Belirsiz')
                to_str = msg.get('to', 'Belirsiz')
                subj_str = msg.get('subject', 'Konu Yok')
                from ..utils.file_utils import format_eyp_date
                date_str = format_eyp_date(str(msg.get('date', '')))
                if date_str == "—" or not date_str: date_str = "Belirsiz"
                
                header_html = f"""
                <div style="font-family: 'Segoe UI', Tahoma, Geneva, Verdana, sans-serif; padding: 15px; background-color: #f8fafc; border-bottom: 1px solid #e2e8f0; margin-bottom: 20px;">
                    <div style="font-size: 18px; font-weight: bold; color: #1e293b; margin-bottom: 10px;">{subj_str}</div>
                    <table style="font-size: 13px; color: #64748b; border-collapse: collapse;">
                        <tr><td style="padding-right: 15px; font-weight: 600; color: #475569;">Kimden:</td><td>{from_str}</td></tr>
                        <tr><td style="padding-right: 15px; font-weight: 600; color: #475569;">Kime:</td><td>{to_str}</td></tr>
                        <tr><td style="padding-right: 15px; font-weight: 600; color: #475569;">Tarih:</td><td>{date_str}</td></tr>
                    </table>
                </div>
                """
                
                body = msg.get_body(preferencelist=('html', 'plain'))
                if body:
                    self.session.category = 'html' # Header eklediğimiz için artık her zaman HTML modunda gösterelim
                    content = body.get_content()
                    if body.get_content_type() == 'text/plain':
                        # Plain text'i HTML'e çevir
                        content = f"<pre style='font-family:inherit; white-space: pre-wrap;'>{content}</pre>"
                    
                    self.session._text_content = header_html + content
                else:
                    self.session._text_content = header_html + "<p style='padding:20px; color:#64748b;'>Bu iletide görüntülenebilir bir metin içeriği bulunamadı.</p>"
            except Exception as e:
                self.session._text_content = f"İleti okuma hatası: {str(e)}"
            
            # Kategori güncellemesi is_text, is_pdf vb. özelliklerini otomatik yansıtır
            self.session.category = 'html' if self.session.is_html else 'text'
            
        self._load_content()
    
    def _setup_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        
        # ── Ana İçerik Container (Yatay: Belge + Sağ Panel) ──
        content_container = QWidget()
        content_layout = QHBoxLayout(content_container)
        content_layout.setContentsMargins(0, 0, 0, 0)
        content_layout.setSpacing(0)
        layout.addWidget(content_container)
        
        # ── Sol: Belge Alanı ──
        self.doc_area = QWidget()
        self.doc_layout = QVBoxLayout(self.doc_area)
        self.doc_layout.setContentsMargins(0, 0, 0, 0)
        self.doc_layout.setSpacing(0)
        content_layout.addWidget(self.doc_area, 1) # Belge alanı esner

        if self.session.is_visual:
            # Görsel / PDF Görüntüleyici
            self.pdf_view = PDFGraphicsView()
            self.pdf_view.zoom_changed.connect(self.zoom_changed.emit)
            self.doc_layout.addWidget(self.pdf_view)
            
            # ── Alt: Sayfa navigasyonu (çok sayfalı PDF'ler için) ──
            if self.session.has_multiple_pages:
                nav_bar = self._create_page_nav()
                self.doc_layout.addWidget(nav_bar)
        elif self.session.is_xml or self.session.is_text or self.session.is_html or self.session.is_signature or self.session.is_udf or self.session.is_sig_card:
            self.web_view = None
            self.text_view = None
            self._html_fallback_mode = False
            self._html_fallback_reason = ""
            
            # Dava bilgileri XML'i veya HTML/UDF/Signature/SigCard → WebEngine kullan
            if self.session.is_html or self.session.is_udf or self.session.is_signature or self.session.is_sig_card or (self.session.is_xml and self.session.is_dava_xml):
                if WEBENGINE_AVAILABLE:
                    self.web_view = TurkishWebView()
                    self.web_view.setPage(ExternalWebPage(self.web_view))
                    self.web_view.loadStarted.connect(self._on_web_load_started)
                    self.web_view.loadFinished.connect(self._on_web_load_finished)
                    
                    # Yerel içerikten dış HTTPS resimlerine / kaynaklarına erişimi aç
                    settings = self.web_view.settings()
                    settings.setAttribute(QWebEngineSettings.WebAttribute.LocalContentCanAccessRemoteUrls, True)
                    settings.setAttribute(QWebEngineSettings.WebAttribute.LocalContentCanAccessFileUrls, True)
                    
                    # Sağ tık menüsü Türkçeleştirme için sinyal/event bağlantısı
                    self.web_view.setContextMenuPolicy(Qt.ContextMenuPolicy.DefaultContextMenu)
                    
                    self.doc_layout.addWidget(self.web_view)
                else:
                    # QtWebEngine yoksa QTextBrowser'a düş.
                    self._html_fallback_mode = True
                    self._html_fallback_reason = "QtWebEngine bulunamadı"
                    self.text_view = QTextBrowser()
                    self.text_view.setOpenExternalLinks(True)
                    self.text_view.setObjectName("htmlViewer")
            else:
                # XML / Text Görüntüleyici
                self.text_view = QPlainTextEdit()
                self.text_view.setReadOnly(True)
                self.text_view.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
                self.text_view.setObjectName("xmlViewer")
            
            if self.text_view:
                # XML/Text gÃ¶rÃ¼nÃ¼mÃ¼ monospace olmalÄ±
                if isinstance(self.text_view, QPlainTextEdit):
                    font = QFont("Consolas", 10)
                    if not font.exactMatch():
                        font = QFont("Courier New", 10)
                    self.text_view.setFont(font)
                elif isinstance(self.text_view, QTextBrowser) and getattr(self, "_html_fallback_mode", False):
                    self.text_view.document().setDefaultFont(QFont("Segoe UI", 10))
                
                # Standart sağ tık menüsünü Türkçeleştir
                self.text_view.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
                self.text_view.customContextMenuRequested.connect(self._show_custom_context_menu)
                
                self.doc_layout.addWidget(self.text_view)
        else:
            # Desteklenmeyen format
            self._show_unsupported(self.doc_layout)

        # ── Sağ: İşlem Paneli (Tüm sekmeler için) ──
        side_panel = self._create_action_panel()
        content_layout.addWidget(side_panel)

    def _create_action_panel(self) -> QWidget:
        """Belge işlemleri için dikey yan panel (Yazdır, Dışa Aktar, UDF Araçları)."""
        panel = QWidget()
        panel.setObjectName("udfSidePanel")
        panel.setFixedWidth(85)
        
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(5, 15, 5, 15)
        layout.setSpacing(22)
        layout.setAlignment(Qt.AlignmentFlag.AlignTop)

        label_style = "color: #475569; font-size: 11px; font-weight: bold;"

        # 0. Tümünü Kapat (Sadece birden fazla sekme varsa anlamlı ama her zaman gösterilebilir)
        close_all_container = QWidget()
        close_all_layout = QVBoxLayout(close_all_container)
        close_all_layout.setContentsMargins(0, 0, 0, 0)
        close_all_layout.setSpacing(4)

        close_all_btn = QPushButton()
        close_all_btn.setFixedSize(48, 48)
        close_all_btn.setIcon(get_icon("x-circle", "#DC2626", 24))
        close_all_btn.setIconSize(QSize(24, 24))
        close_all_btn.setObjectName("udfSideButton")
        close_all_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        close_all_btn.clicked.connect(self.close_all_requested.emit)
        close_all_layout.addWidget(close_all_btn, alignment=Qt.AlignmentFlag.AlignCenter)

        close_all_label = QLabel("Tümünü\nKapat")
        close_all_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        close_all_label.setStyleSheet(label_style)
        close_all_layout.addWidget(close_all_label)

        layout.addWidget(close_all_container)

        # 1. Yazdır
        print_container = QWidget()
        print_layout = QVBoxLayout(print_container)
        print_layout.setContentsMargins(0, 0, 0, 0)
        print_layout.setSpacing(4)
        
        print_btn = QPushButton()
        print_btn.setFixedSize(48, 48)
        print_btn.setIcon(get_icon("printer", "#475569", 24))
        print_btn.setIconSize(QSize(24, 24))
        print_btn.setObjectName("udfSideButton")
        print_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        
        from PySide6.QtWidgets import QApplication
        main_win = next((w for w in QApplication.topLevelWidgets() if hasattr(w, '_print_current')), None)
        if main_win:
            print_btn.clicked.connect(main_win._print_current)
            
        print_layout.addWidget(print_btn, alignment=Qt.AlignmentFlag.AlignCenter)
        
        print_label = QLabel("Yazdır")
        print_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        print_label.setStyleSheet(label_style)
        print_layout.addWidget(print_label)
        
        layout.addWidget(print_container)

        # 2. Dışa Aktar (Tüm tipler için)
        export_container = QWidget()
        export_layout = QVBoxLayout(export_container)
        export_layout.setContentsMargins(0, 0, 0, 0)
        export_layout.setSpacing(4)

        export_btn = QPushButton()
        export_btn.setFixedSize(48, 48)
        export_btn.setIcon(get_icon("download", "#475569", 24))
        export_btn.setIconSize(QSize(24, 24))
        export_btn.setObjectName("udfSideButton")
        export_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        if main_win:
            export_btn.clicked.connect(main_win._export_all)

        export_layout.addWidget(export_btn, alignment=Qt.AlignmentFlag.AlignCenter)

        export_label = QLabel("Dışa\nAktar")
        export_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        export_label.setStyleSheet(label_style)
        export_layout.addWidget(export_label)

        layout.addWidget(export_container)

        # 3. UDF'e Özel Araçlar
        if self.session.is_udf:
            # Yolu Kopyala
            copy_container = QWidget()
            copy_layout = QVBoxLayout(copy_container)
            copy_layout.setContentsMargins(0, 0, 0, 0)
            copy_layout.setSpacing(4)
            
            copy_btn = QPushButton()
            copy_btn.setFixedSize(48, 48)
            copy_btn.setIcon(get_icon("copy", "#475569", 24))
            copy_btn.setIconSize(QSize(24, 24))
            copy_btn.setObjectName("udfSideButton")
            copy_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            copy_btn.clicked.connect(self._copy_source_path)
            copy_layout.addWidget(copy_btn, alignment=Qt.AlignmentFlag.AlignCenter)
            
            copy_label = QLabel("Yolu\nKopyala")
            copy_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            copy_label.setStyleSheet(label_style)
            copy_layout.addWidget(copy_label)
            
            layout.addWidget(copy_container)

            # Uyap Editör ile Aç
            open_container = QWidget()
            open_layout = QVBoxLayout(open_container)
            open_layout.setContentsMargins(0, 0, 0, 0)
            open_layout.setSpacing(4)

            open_btn = QPushButton()
            open_btn.setFixedSize(48, 48)
            from PySide6.QtGui import QIcon, QPixmap
            from ..utils.paths import assets_dir
            pix = QPixmap(str(assets_dir() / "UDF_file_icon.png"))
            if not pix.isNull():
                open_btn.setIcon(QIcon(pix))
                open_btn.setIconSize(QSize(32, 32))
            else:
                open_btn.setIcon(get_icon("external-link", "#475569", 24))
                open_btn.setIconSize(QSize(24, 24))

            open_btn.setObjectName("udfSideButton")
            open_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            open_btn.clicked.connect(self._open_external)
            open_layout.addWidget(open_btn, alignment=Qt.AlignmentFlag.AlignCenter)

            open_label = QLabel("Uyap Editör\nile Aç")
            open_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            open_label.setStyleSheet(label_style)
            open_layout.addWidget(open_label)

            layout.addWidget(open_container)

            # 3b. HTML Kopyala (Geçici - İstek Üzerine)
            copy_html_container = QWidget()
            copy_html_layout = QVBoxLayout(copy_html_container)
            copy_html_layout.setContentsMargins(0, 0, 0, 0)
            copy_html_layout.setSpacing(4)

            copy_html_btn = QPushButton()
            copy_html_btn.setFixedSize(48, 48)
            copy_html_btn.setIcon(get_icon("code", "#2563EB", 24))
            copy_html_btn.setIconSize(QSize(24, 24))
            copy_html_btn.setObjectName("udfSideButton")
            copy_html_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            copy_html_btn.clicked.connect(self._copy_udf_html)
            copy_html_layout.addWidget(copy_html_btn, alignment=Qt.AlignmentFlag.AlignCenter)

            copy_html_label = QLabel("HTML\nKopyala")
            copy_html_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            copy_html_label.setStyleSheet(label_style)
            copy_html_layout.addWidget(copy_html_label)

            layout.addWidget(copy_html_container)

        # 4. PDF için Adobe Acrobat
        if self.session.is_pdf:
            adobe_container = QWidget()
            adobe_layout = QVBoxLayout(adobe_container)
            adobe_layout.setContentsMargins(0, 0, 0, 0)
            adobe_layout.setSpacing(4)

            adobe_btn = QPushButton()
            adobe_btn.setFixedSize(48, 48)
            from PySide6.QtGui import QIcon, QPixmap
            from ..utils.paths import assets_dir
            pix = QPixmap(str(assets_dir() / "PDF_file_icon.svg.png"))
            if not pix.isNull():
                adobe_btn.setIcon(QIcon(pix))
                adobe_btn.setIconSize(QSize(32, 32))
            else:
                adobe_btn.setIcon(get_icon("file-text", "#DC2626", 24))
                adobe_btn.setIconSize(QSize(24, 24))
            
            adobe_btn.setObjectName("udfSideButton")
            adobe_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            adobe_btn.clicked.connect(self._open_external)
            adobe_layout.addWidget(adobe_btn, alignment=Qt.AlignmentFlag.AlignCenter)

            adobe_label = QLabel("Adobe Acrobat\nile Aç")
            adobe_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            adobe_label.setStyleSheet(label_style)
            adobe_layout.addWidget(adobe_label)

            layout.addWidget(adobe_container)

        layout.addStretch()
        return panel
    
    def _copy_udf_html(self):
        """UDF'den oluşturulan HTML kodunu panoya kopyalar."""
        try:
            html = self.session.get_udf_html()
            from PySide6.QtWidgets import QApplication
            QApplication.clipboard().setText(html)
            
            # Status bar'a mesaj gönder
            main_win = next((w for w in QApplication.topLevelWidgets() if hasattr(w, 'status_bar')), None)
            if main_win and main_win.status_bar:
                main_win.status_bar.set_signature_status("HTML içeriği panoya kopyalandı.", True)
        except Exception as e:
            from PySide6.QtWidgets import QMessageBox
            QMessageBox.critical(self, "Hata", f"HTML kopyalanamadı: {str(e)}")
    
    def _show_custom_context_menu(self, pos):
        """Metin alanları için Türkçe sağ tık menüsü."""
        sender = self.sender()
        if not sender: return
        
        menu = sender.createStandardContextMenu()
        for action in menu.actions():
            txt = action.text().lower()
            if "copy" in txt: action.setText("Kopyala")
            elif "select" in txt and "all" in txt: action.setText("Tümünü Seç")
            elif "paste" in txt: action.setText("Yapıştır")
            elif "cut" in txt: action.setText("Kes")
            elif "clear" in txt: action.setText("Temizle")
            elif "undo" in txt: action.setText("Geri Al")
            elif "redo" in txt: action.setText("Yinele")
            
        menu.exec(sender.mapToGlobal(pos))

    def _inject_webengine_fallback_banner(self, html_text: str) -> str:
        """QtWebEngine yoksa (QTextBrowser fallback) UDF gÃ¶rÃ¼nÃ¼m farkÄ±nÄ± kÄ±saca belirt."""
        if not getattr(self, "_html_fallback_mode", False):
            return html_text

        banner = (
            '<div style="max-width:840px;margin:10px auto 0;padding:8px 12px;'
            'box-sizing:border-box;border-left:4px solid #0f172a;'
            'background:#f8fafc;color:#0f172a;font:12px Segoe UI, Arial, sans-serif;">'
            'Not: Bu bilgisayarda QtWebEngine bulunamadÄ±ÄŸÄ± iÃ§in UDF gÃ¶rÃ¼nÃ¼mÃ¼ basitleÅŸtirilmiÅŸ modda gÃ¶steriliyor.'
            '</div>'
        )

        try:
            import re
            if "<body" in html_text.lower():
                return re.sub(r'(<body[^>]*>)', r'\\1\\n' + banner, html_text, count=1, flags=re.IGNORECASE)
        except Exception:
            pass
        return banner + html_text

    def _load_content(self):
        """İçeriği yükler."""
        if self.session.is_visual:
            self._render_current_page()
        elif self.session.is_html:
            html_text = self.session.get_text_content()
            
            # Print (Yazdırma) işlemi için Metadata Başlığını HTML'ye enjekte et
            if self.package and self.package.metadata:
                meta = self.package.metadata
                sender_str = meta.sender or "Belirsiz"
                recv_str = meta.receiver or "Belirsiz"
                subj_str = meta.subject or "(Konu Yok)"
                from ..utils.file_utils import format_eyp_date
                date_str = format_eyp_date(meta.date) if meta.date else "Belirsiz"
                
                header_html = f"""
                <style>
                @media screen {{ .eyp-print-header {{ display: none !important; }} }}
                @media print {{
                    .eyp-print-header {{
                        display: block !important; 
                        font-family: Arial, sans-serif; 
                        margin-bottom: 20px; 
                        border-bottom: 1px solid #ccc; 
                        padding-bottom: 10px;
                        color: black;
                        font-size: 13px;
                    }}
                    .eyp-print-header table {{ width: 100%; border-collapse: collapse; }}
                    .eyp-print-header td {{ padding: 3px 0; vertical-align: top; }}
                    .eyp-print-header .label {{ width: 80px; font-weight: bold; color: #333; }}
                }}
                </style>
                <div class="eyp-print-header">
                    <h2 style="margin: 0 0 15px 0; font-size: 16px;">{subj_str}</h2>
                    <table>
                        <tr><td class="label">Kimden:</td><td>{sender_str}</td></tr>
                        <tr><td class="label">Tarih:</td><td>{date_str}</td></tr>
                        <tr><td class="label">Kime:</td><td>{recv_str}</td></tr>
                    </table>
                </div>
                """
                
                import re
                if "<body" in html_text.lower():
                    html_text = re.sub(r'(<body[^>]*>)', r'\1\n' + header_html, html_text, count=1, flags=re.IGNORECASE)
                else:
                    html_text = header_html + html_text
                    
            if hasattr(self, 'web_view') and self.web_view:
                from PySide6.QtCore import QUrl
                import os
                # E-posta içindeki HTML tasarımlarını gerçek motor ile yükle
                base_url = QUrl.fromLocalFile(os.path.dirname(self.session.file_path) + "/")
                self._web_ready = False
                self.web_view.setHtml(html_text, base_url)
            elif hasattr(self, 'text_view') and self.text_view:
                self.text_view.setHtml(html_text)
        elif self.session.is_xml:
            # <dava> köklü dosya bilgileri XML'ini güzel HTML olarak göster
            if self.session.is_dava_xml and hasattr(self, 'web_view') and self.web_view:
                self._web_ready = False
                self.web_view.setHtml(self.session.get_dava_bilgileri_html())
            elif hasattr(self, 'text_view') and self.text_view:
                self.text_view.setPlainText(self.session.get_xml_content())
        elif self.session.is_signature:
            if hasattr(self, 'web_view') and self.web_view:
                self._web_ready = False
                self.web_view.setHtml(self.session.get_signature_html())
            elif hasattr(self, 'text_view') and self.text_view:
                if isinstance(self.text_view, QTextBrowser):
                    self.text_view.setHtml(self.session.get_signature_html())
                else:
                    self.text_view.setPlainText(self.session.get_signature_content())
        elif self.session.is_udf:
            if hasattr(self, 'web_view') and self.web_view:
                self._web_ready = False
                self.web_view.setHtml(self.session.get_udf_html())
            elif hasattr(self, 'text_view') and self.text_view:
                html_text = self.session.get_udf_html()
                html_text = self._inject_webengine_fallback_banner(html_text)
                self.text_view.setHtml(html_text)
        elif self.session.is_sig_card:
            if hasattr(self, 'web_view') and self.web_view:
                self._web_ready = False
                self.web_view.setHtml(self.session.get_signature_card_html())
            elif hasattr(self, 'text_view') and self.text_view:
                self.text_view.setHtml(self.session.get_signature_card_html())
        elif self.session.is_text:
            self.text_view.setPlainText(self.session.get_text_content())

    def _on_web_load_started(self):
        """WebEngine içeriği yüklenirken yazdırma hazır bayrağını kapatır."""
        self._web_ready = False

    def _on_web_load_finished(self, ok: bool):
        """WebEngine hazır olduğunda bekleyen yazdırmayı çalıştırır."""
        self._web_ready = ok
        if ok and self._pending_web_print:
            printer, finished_callback = self._pending_web_print
            self._pending_web_print = None
            self.print_document(printer, finished_callback)
            
    def print_document(self, printer, finished_callback=None):
        """Aktif sekmeyi HTML/Metin bağlamında yazdırır."""
        if hasattr(self, 'web_view') and self.web_view:
            if not self._web_ready:
                self._pending_web_print = (printer, finished_callback)
                return True
            output_file = ""
            try:
                output_file = printer.outputFileName()
                output_format = printer.outputFormat()
            except (AttributeError, RuntimeError):
                output_format = None
            if output_file and (
                str(output_format).endswith("PdfFormat")
                or output_file.lower().endswith(".pdf")
            ):
                self._print_web_to_pdf(output_file, finished_callback)
                return True
            self._print_web_via_pdf(printer, finished_callback)
            return True
        elif hasattr(self, 'text_view') and self.text_view:
            self.text_view.print_(printer)
            return True
        return False

    def _print_web_to_pdf(self, output_file: str, finished_callback=None):
        """PDF dosyasına yazdırma seçildiyse WebEngine'in doğrudan PDF yolunu kullanır."""
        if self._pdf_print_finished_callback is not None:
            try:
                self.web_view.page().pdfPrintingFinished.disconnect(self._pdf_print_finished_callback)
            except (TypeError, RuntimeError):
                pass

        def _on_pdf_print_finished(path: str, ok: bool):
            try:
                self.web_view.page().pdfPrintingFinished.disconnect(_on_pdf_print_finished)
            except (TypeError, RuntimeError):
                pass
            self._pdf_print_finished_callback = None
            if finished_callback:
                finished_callback(ok)

        self._pdf_print_finished_callback = _on_pdf_print_finished
        self.web_view.page().pdfPrintingFinished.connect(_on_pdf_print_finished)
        self.web_view.page().printToPdf(output_file, self._web_pdf_page_layout())

    def _print_web_via_pdf(self, printer, finished_callback=None):
        """WebEngine içeriğini önce geçici PDF'ye, sonra seçili yazıcıya gönderir."""
        fd, temp_pdf = tempfile.mkstemp(prefix="eyp_bak_print_", suffix=".pdf")
        os.close(fd)

        if self._pdf_print_finished_callback is not None:
            try:
                self.web_view.page().pdfPrintingFinished.disconnect(self._pdf_print_finished_callback)
            except (TypeError, RuntimeError):
                pass

        def _on_pdf_print_finished(path: str, ok: bool):
            try:
                self.web_view.page().pdfPrintingFinished.disconnect(_on_pdf_print_finished)
            except (TypeError, RuntimeError):
                pass
            self._pdf_print_finished_callback = None

            print_ok = False
            try:
                if ok:
                    print_ok = self._print_pdf_file_to_printer(path or temp_pdf, printer)
            finally:
                try:
                    os.remove(temp_pdf)
                except OSError:
                    pass
                if finished_callback:
                    finished_callback(print_ok)

        self._pdf_print_finished_callback = _on_pdf_print_finished
        self.web_view.page().pdfPrintingFinished.connect(_on_pdf_print_finished)
        self.web_view.page().printToPdf(temp_pdf, self._web_pdf_page_layout())

    def _web_pdf_page_layout(self) -> QPageLayout:
        """A4 full-page layout for WebEngine HTML/UDF print output."""
        layout = QPageLayout(
            QPageSize(QPageSize.PageSizeId.A4),
            QPageLayout.Orientation.Portrait,
            QMarginsF(0, 0, 0, 0),
            QPageLayout.Unit.Millimeter,
        )
        layout.setMode(QPageLayout.Mode.FullPageMode)
        return layout

    def _print_pdf_file_to_printer(self, pdf_path: str, printer) -> bool:
        """PDF dosyasını pixmap sayfalara çevirip seçili QPrinter'a basar."""
        renderer = PDFRenderer()
        try:
            page_count = renderer.open(pdf_path)
            if page_count <= 0:
                return False

            painter = QPainter()
            if not painter.begin(printer):
                return False

            try:
                page_rect = printer.pageRect(QPrinter.Unit.DevicePixel)
                for page_index in range(page_count):
                    if page_index > 0:
                        printer.newPage()

                    pixmap = renderer.render_page(page_index, dpi=200)
                    if not pixmap:
                        continue

                    scaled = pixmap.scaled(
                        int(page_rect.width()),
                        int(page_rect.height()),
                        Qt.AspectRatioMode.KeepAspectRatio,
                        Qt.TransformationMode.SmoothTransformation,
                    )
                    x = (page_rect.width() - scaled.width()) / 2
                    y = (page_rect.height() - scaled.height()) / 2
                    painter.drawPixmap(int(x), int(y), scaled)
                return True
            finally:
                if painter.isActive():
                    painter.end()
        finally:
            renderer.close()
    
    def _render_current_page(self):
        """Mevcut PDF/Görsel sayfasını render eder."""
        if not self.session.is_visual:
            return
        
        pixmap = self.session.get_current_pixmap()
        if pixmap:
            self.pdf_view.set_pixmap(pixmap)
            
            # Sayfa bilgisini güncelle
            if hasattr(self, 'page_label'):
                self.page_label.setText(
                    f"Sayfa {self.session.current_page + 1} / {self.session.total_pages}"
                )
    
    def _create_page_nav(self) -> QWidget:
        """Sayfa navigasyon barı."""
        nav = QWidget()
        nav.setObjectName("pageNavBar")
        nav.setFixedHeight(32)
        
        layout = QHBoxLayout(nav)
        layout.setContentsMargins(8, 2, 8, 2)
        layout.setSpacing(4)
        
        layout.addStretch()
        
        # İlk sayfa
        btn_first = QPushButton("⟨⟨")
        btn_first.setFixedSize(28, 24)
        btn_first.clicked.connect(self._go_first)
        layout.addWidget(btn_first)
        
        # Önceki
        btn_prev = QPushButton("⟨")
        btn_prev.setFixedSize(28, 24)
        btn_prev.clicked.connect(self._go_prev)
        layout.addWidget(btn_prev)
        
        # Sayfa bilgisi
        self.page_label = QLabel(
            f"Sayfa {self.session.current_page + 1} / {self.session.total_pages}"
        )
        self.page_label.setFont(QFont("Segoe UI", 9))
        self.page_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.page_label.setFixedWidth(120)
        layout.addWidget(self.page_label)
        
        # Sonraki
        btn_next = QPushButton("⟩")
        btn_next.setFixedSize(28, 24)
        btn_next.clicked.connect(self._go_next)
        layout.addWidget(btn_next)
        
        # Son sayfa
        btn_last = QPushButton("⟩⟩")
        btn_last.setFixedSize(28, 24)
        btn_last.clicked.connect(self._go_last)
        layout.addWidget(btn_last)
        
        layout.addStretch()
        
        return nav
    
    def _go_first(self):
        if self.session.first_page():
            self._render_current_page()
    
    def _go_prev(self):
        if self.session.prev_page():
            self._render_current_page()
    
    def _go_next(self):
        if self.session.next_page():
            self._render_current_page()
    
    def _go_last(self):
        if self.session.last_page():
            self._render_current_page()
    
    def _show_unsupported(self, layout: QVBoxLayout):
        """Desteklenmeyen format bildirimi (Sadeleştirilmiş)."""
        container = QWidget()
        v_layout = QVBoxLayout(container)
        v_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        
        msg = QLabel(f"'{self.session.file_name}' dosyası için önizleme desteklenmiyor.")
        msg.setStyleSheet("color: #64748B; font-size: 14px;")
        msg.setAlignment(Qt.AlignmentFlag.AlignCenter)
        v_layout.addWidget(msg)
        
        layout.addWidget(container)
    
    def _open_external(self):
        """Dosyayı harici uygulamada açar."""
        import os
        try:
            os.startfile(self.session.file_path)
        except Exception as e:
            print(f"[ViewerPanel] Harici açma hatası: {e}")

    def _copy_source_path(self):
        """Aktif dosyanın tam yolunu panoya kopyalar."""
        clipboard = QGuiApplication.clipboard()
        if clipboard:
            clipboard.setText(self.session.file_path)

    def _open_overlay_debug(self):
        """Open overlay dialog to compare HTML render with reference image."""
        if not hasattr(self, 'web_view') or not self.web_view:
            return
        html_snapshot = self.web_view.grab()
        if html_snapshot.isNull():
            return
        dialog = OverlayDebugDialog(html_snapshot, self)
        dialog.exec()
    
    def set_zoom(self, percent: int):
        """Zoom seviyesini ayarlar."""
        try:
            percent = int(percent)
        except (TypeError, ValueError):
            percent = 100
        percent = max(10, min(500, percent))

        if hasattr(self, 'pdf_view'):
            self.pdf_view.set_zoom(percent)
        elif hasattr(self, 'web_view') and self.web_view:
            self.web_view.setZoomFactor(max(0.25, percent / 100.0))
        elif hasattr(self, 'text_view'):
            # Text zoom (font size bazlı)
            font = self.text_view.font()
            size = max(6, int(round(10 * (percent / 100.0))))
            if size > 0:
                font.setPointSize(size)
            self.text_view.setFont(font)
    
    def cleanup(self):
        """Kaynakları temizler."""
        if hasattr(self, 'pdf_view'):
            self.pdf_view.clear_view()
        self.session.close()


class ViewerPanel(QWidget):
    """Sekmeli belge görüntüleyici panel."""
    
    zoom_changed = Signal(int)
    tab_count_changed = Signal(int)
    package_focus_changed = Signal(object) # EYPPackage
    
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("viewerPanel")
        self._sessions: dict[int, DocumentSession] = {}
        self._setup_ui()
    
    def _setup_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        
        # Sekme widget'ı
        self.tab_widget = QTabWidget()
        self.tab_widget.setObjectName("viewerTabs")
        self.tab_widget.setTabsClosable(True)
        self.tab_widget.setMovable(True)
        self.tab_widget.setDocumentMode(True)
        self.tab_widget.tabCloseRequested.connect(self._close_tab)
        self.tab_widget.currentChanged.connect(self._on_tab_changed)
        
        layout.addWidget(self.tab_widget)
    
    def open_document(self, attachment: EYPAttachment, package: EYPPackage) -> int:
        """
        Belgeyi yeni sekmede açar.
        
        Returns:
            Sekme indeksi
        """
        # Zaten açık mı kontrol et (Aynı dosya yolu VE aynı paket olmalı)
        for tab_idx in range(self.tab_widget.count()):
            tab = self.tab_widget.widget(tab_idx)
            if isinstance(tab, DocumentTab):
                # Sanal dosyalar (__SIGNATURE_CARD__ gibi) benzersiz yol (path) içerdiği için
                # sadece yol kontrolü yapmak hem hızlı hem de sub-paketler için yeterlidir.
                if tab.session.file_path == attachment.path:
                    self.tab_widget.setCurrentIndex(tab_idx)
                    return tab_idx
        
        # Yeni oturum oluştur
        session = DocumentSession(attachment, package)
        
        # Yeni sekme oluştur
        doc_tab = DocumentTab(session, package=package)
        doc_tab.zoom_changed.connect(self.zoom_changed.emit)
        doc_tab.close_all_requested.connect(self.close_all_tabs)
        
        # Sekme başlığı ve ikon
        tab_title = session.tab_title
        icon = get_icon("file-text", "#475569", 16)
        tab_index = self.tab_widget.addTab(doc_tab, icon, tab_title)

        # ── GARANTİ KAPATMA BUTONU (Kod ile Manuel Ekleme) ──
        close_btn = QPushButton("✕") # Kalın çarpı işareti
        close_btn.setFixedSize(20, 20)
        close_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        close_btn.setStyleSheet("""
            QPushButton {
                border: none;
                background: transparent;
                color: #000000;
                font-size: 14px;
                font-weight: bold;
                margin-right: 8px;
                padding: 0px;
            }
            QPushButton:hover {
                background-color: #F1F5F9;
                border-radius: 4px;
                color: #EF4444; /* Hover'da kırmızımsı (opsiyonel ama şık) */
            }
        """)
        # Widget referansı üzerinden kapatma (Index kaymasına karşı güvenli)
        close_btn.clicked.connect(lambda: self._close_tab(self.tab_widget.indexOf(doc_tab)))
        
        # Butonu sekmeye yerleştir
        self.tab_widget.tabBar().setTabButton(tab_index, QTabBar.ButtonPosition.RightSide, close_btn)
        
        # Aktif sekme yap
        self.tab_widget.setCurrentIndex(tab_index)
        self.tab_count_changed.emit(self.tab_widget.count())
        
        return tab_index
    
    def _close_tab(self, index: int):
        """Sekmeyi kapatır."""
        tab = self.tab_widget.widget(index)
        if isinstance(tab, DocumentTab):
            tab.cleanup()
        
        self.tab_widget.removeTab(index)
        self.tab_count_changed.emit(self.tab_widget.count())
    
    def _on_tab_changed(self, index: int):
        """Aktif sekme değiştiğinde."""
        tab = self.tab_widget.widget(index)
        if isinstance(tab, DocumentTab):
            # Aktif sekmeye ait paketi sinyal ile bildir (Metadata panelini güncellemek için)
            if tab.package:
                self.package_focus_changed.emit(tab.package)
            
            # Zoom'u senkronize et (Eğer PDF ise)
            if hasattr(tab, 'pdf_view'):
                pass
        elif index == -1:
            # Tüm sekmeler kapandı
            self.package_focus_changed.emit(None)
    
    def close_all_tabs(self):
        """Tüm sekmeleri onay alarak kapatır."""
        if self.tab_widget.count() == 0:
            return
            
        from PySide6.QtWidgets import QMessageBox
        msg_box = QMessageBox(self)
        msg_box.setWindowTitle("Tümünü Kapat")
        msg_box.setText("Tüm açık sekmeleri kapatmak istediğinize emin misiniz?")
        msg_box.setIcon(QMessageBox.Icon.Question)
        
        # Butonları Türkçeleştirme
        yes_button = msg_box.addButton("Evet", QMessageBox.ButtonRole.YesRole)
        no_button = msg_box.addButton("Hayır", QMessageBox.ButtonRole.NoRole)
        msg_box.setDefaultButton(no_button)
        
        msg_box.exec()
        
        if msg_box.clickedButton() == yes_button:
            while self.tab_widget.count() > 0:
                self._close_tab(0)
    
    def get_current_session(self) -> Optional[DocumentSession]:
        """Aktif sekmenin oturumunu döndürür."""
        tab = self.tab_widget.currentWidget()
        if isinstance(tab, DocumentTab):
            return tab.session
        return None
    
    def set_zoom(self, percent: int):
        """Aktif sekmenin zoom'unu ayarlar."""
        tab = self.tab_widget.currentWidget()
        if isinstance(tab, DocumentTab):
            tab.set_zoom(percent)
    
    @property
    def has_tabs(self) -> bool:
        return self.tab_widget.count() > 0
