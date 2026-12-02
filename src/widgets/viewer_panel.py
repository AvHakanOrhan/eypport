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
    QGraphicsRectItem, QGraphicsDropShadowEffect,
    QHBoxLayout, QPushButton, QSizePolicy, QFrame, QPlainTextEdit, QTextBrowser,
)
from PySide6.QtCore import Signal, Qt, QSize, QMarginsF, QTimer, QUrl, QRectF
from PySide6.QtGui import (
    QFont, QPixmap, QWheelEvent, QKeyEvent, QPainter, QBrush, QColor, QPen,
    QPageLayout, QPageSize, QGuiApplication, QDesktopServices
)
from PySide6.QtPrintSupport import QPrinter

from ..core.document_session import DocumentSession
from ..core.models import EYPAttachment, EYPPackage
from ..core.pdf_renderer import PDFRenderer
from ..core.printer import Printer
from ..utils.lucide_icons import get_icon, get_pixmap
from ..utils.theme_manager import ThemeManager

try:
    from PySide6.QtWebEngineWidgets import QWebEngineView
    from PySide6.QtWebEngineCore import QWebEngineSettings, QWebEnginePage, QWebEngineProfile
    WEBENGINE_AVAILABLE = True
except ImportError:
    WEBENGINE_AVAILABLE = False


_OTR_PROFILE = None


def get_off_the_record_profile():
    """Bellek-içi (off-the-record) paylaşımlı QWebEngineProfile döndürür (diske çerez/önbellek yazmaz)."""
    global _OTR_PROFILE
    if not WEBENGINE_AVAILABLE:
        return None
    if _OTR_PROFILE is None:
        from PySide6.QtWidgets import QApplication
        _OTR_PROFILE = QWebEngineProfile(QApplication.instance())
        _OTR_PROFILE.setHttpCacheType(QWebEngineProfile.HttpCacheType.MemoryHttpCache)
        _OTR_PROFILE.setPersistentCookiesPolicy(QWebEngineProfile.PersistentCookiesPolicy.NoPersistentCookies)
    return _OTR_PROFILE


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

    class ExternalWebPage(QWebEnginePage):
        """
        Güvenli WebEngine sayfası:
        - Sadece http:// ve https:// link tıklamalarını sistem tarayıcısında açar.
        - Redirect, form submit ve zararlı şemaları (file://, javascript:, ms-msdt: vb.) engeller.
        """
        def acceptNavigationRequest(self, url: QUrl, _type: QWebEnginePage.NavigationType, isMainFrame: bool) -> bool:
            scheme = (url.scheme() or "").lower()
            if _type == QWebEnginePage.NavigationType.NavigationTypeLinkClicked:
                if scheme in ("http", "https"):
                    QDesktopServices.openUrl(url)
                return False

            # Yalnızca setHtml() ilk yüklemesi (NavigationTypeTyped) için data/about/file şemasına izin ver
            if _type == QWebEnginePage.NavigationType.NavigationTypeTyped and isMainFrame:
                if scheme in ("data", "about", "file", ""):
                    return True
                return False

            # Yönlendirme (redirect), form gönderimi ve diğer tüm navigasyonları engelle
            return False
else:
    class TurkishWebView(object):
        pass

    class ExternalWebPage(object):
        pass


class PDFGraphicsView(QGraphicsView):
    """PDF sayfa görüntüleme — HiDPI net render, kağıt çerçevesi, zoom ve pan destekli."""
    
    zoom_changed = Signal(int)  # yüzde
    _SCENE_PAD_X = 36.0
    _SCENE_PAD_Y = 24.0
    
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("pdfView")
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setRenderHints(
            self.renderHints()
            | QPainter.RenderHint.Antialiasing
            | QPainter.RenderHint.TextAntialiasing
            | QPainter.RenderHint.SmoothPixmapTransform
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
        self.setBackgroundBrush(QBrush(QColor(ThemeManager.instance().colors["BG_WORKSPACE"])))
        self._pixmap_item: Optional[QGraphicsPixmapItem] = None
        self._paper_frame_item: Optional[QGraphicsRectItem] = None
        self._paper_shadow: Optional[QGraphicsDropShadowEffect] = None
        self._page_rect = QRectF()
    
    def _paper_palette(self):
        tm = ThemeManager.instance()
        is_dark = tm.is_dark
        border_col = QColor("#334155") if is_dark else QColor("#CBD5E1")
        shadow_col = QColor(0, 0, 0, 105) if is_dark else QColor(15, 23, 42, 38)
        return border_col, shadow_col

    def update_theme(self):
        c = ThemeManager.instance().colors
        self.setBackgroundBrush(QBrush(QColor(c["BG_WORKSPACE"])))
        border_col, shadow_col = self._paper_palette()
        if self._paper_frame_item is not None:
            pen = QPen(border_col, 1.0)
            pen.setCosmetic(True)
            self._paper_frame_item.setPen(pen)
        if self._paper_shadow is not None:
            self._paper_shadow.setColor(shadow_col)

    def set_pixmap(self, pixmap: QPixmap):
        """Sayfayı kağıt gölgesi, ince çerçeve ve keskin SmoothTransformation ile görüntüler."""
        self.resetTransform()
        self._zoom_factor = 1.0
        self._min_zoom_factor = 0.1
        self._initial_fit_done = False
        self._auto_fit_enabled = True
        self._scene.clear()
        self._paper_frame_item = None
        self._paper_shadow = None

        dpr = max(1.0, float(pixmap.devicePixelRatio()))
        logical_w = pixmap.width() / dpr
        logical_h = pixmap.height() / dpr
        self._page_rect = QRectF(0.0, 0.0, logical_w, logical_h)

        border_col, shadow_col = self._paper_palette()
        paper_bg = QGraphicsRectItem(self._page_rect)
        paper_bg.setBrush(QBrush(QColor("#FFFFFF")))
        paper_bg.setPen(Qt.PenStyle.NoPen)
        shadow = QGraphicsDropShadowEffect()
        shadow.setBlurRadius(24)
        shadow.setOffset(0, 4)
        shadow.setColor(shadow_col)
        paper_bg.setGraphicsEffect(shadow)
        paper_bg.setZValue(0)
        self._scene.addItem(paper_bg)
        self._paper_shadow = shadow

        self._pixmap_item = self._scene.addPixmap(pixmap)
        self._pixmap_item.setTransformationMode(Qt.TransformationMode.SmoothTransformation)
        self._pixmap_item.setZValue(1)

        border_item = QGraphicsRectItem(self._page_rect)
        border_item.setBrush(Qt.BrushStyle.NoBrush)
        pen = QPen(border_col, 1.0)
        pen.setCosmetic(True)
        border_item.setPen(pen)
        border_item.setZValue(2)
        self._scene.addItem(border_item)
        self._paper_frame_item = border_item

        self._scene.setSceneRect(
            self._page_rect.adjusted(
                -self._SCENE_PAD_X,
                -self._SCENE_PAD_Y,
                self._SCENE_PAD_X,
                self._SCENE_PAD_Y,
            )
        )
        self.fit_to_width()
        self._reset_page_position()
        QTimer.singleShot(0, self.fit_to_width)
    
    def fit_to_width(self):
        """Sayfayı üst/alt nefes boşluğu koruyarak görünüme sığdırır."""
        if self._pixmap_item and not self._page_rect.isEmpty():
            view_width = max(1, self.viewport().width() - 48)
            view_height = max(1, self.viewport().height() - 36)
            width_factor = view_width / self._page_rect.width()
            height_factor = view_height / self._page_rect.height()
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
        self._paper_frame_item = None
        self._paper_shadow = None
        self._page_rect = QRectF()


class DocumentTab(QWidget):
    """Tek bir belge sekmesi — belge görünümü + kompakt sağ işlem çubuğu."""
    
    zoom_changed = Signal(int)
    page_changed = Signal(int, int, bool)  # current_page, total_pages, has_multi_visual
    close_all_requested = Signal()
    
    def __init__(self, session: DocumentSession, parent=None, package=None):
        super().__init__(parent)
        self.session = session
        self.package = package
        self._print_finished_callback = None
        self._pdf_print_finished_callback = None
        self._web_ready = False
        self._pending_web_print = None
        self._active_temp_pdf: Optional[str] = None
        self._print_in_progress = False
        # EML Dosyaları (.eml veya Ekli İletiler) - _setup_ui() ÖNCESİNDE kategoriyi belirle
        if not self.session.is_sig_card and (self.session.category == 'eml' or self.session.file_path.lower().endswith('.eml')):
            from html import escape as html_escape
            from ..core.kep_parser import _sanitize_eml_html
            try:
                import email
                from email import policy
                with open(self.session.file_path, 'rb') as f:
                    msg = email.message_from_binary_file(f, policy=policy.default)
                from_str = html_escape(str(msg.get('from', 'Belirsiz')))
                to_str = html_escape(str(msg.get('to', 'Belirsiz')))
                subj_str = html_escape(str(msg.get('subject', 'Konu Yok')))
                from ..utils.file_utils import format_eyp_date
                date_str = format_eyp_date(str(msg.get('date', '')))
                if date_str == "—" or not date_str:
                    date_str = "Belirsiz"
                date_str = html_escape(date_str)
                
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
                    self.session.category = 'html'
                    content = body.get_content()
                    if body.get_content_type() == 'text/plain':
                        content = f"<pre style='font-family:inherit; white-space: pre-wrap;'>{html_escape(content)}</pre>"
                    else:
                        content = _sanitize_eml_html(content)
                    self.session._text_content = header_html + content
                else:
                    self.session.category = 'html'
                    self.session._text_content = header_html + "<p style='padding:20px; color:#64748b;'>Bu iletide görüntülenebilir bir metin içeriği bulunamadı.</p>"
            except Exception as e:
                self.session.category = 'text'
                self.session._text_content = f"İleti okuma hatası: {str(e)}"
        self._setup_ui()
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
            # Görsel / PDF Görüntüleyici (sayfa navigasyonu artık alt durum çubuğunda)
            self.pdf_view = PDFGraphicsView()
            self.pdf_view.zoom_changed.connect(self.zoom_changed.emit)
            self.doc_layout.addWidget(self.pdf_view)
        elif self.session.is_xml or self.session.is_text or self.session.is_html or self.session.is_signature or self.session.is_udf or self.session.is_sig_card:
            self.web_view = None
            self.text_view = None
            self._html_fallback_mode = False
            self._html_fallback_reason = ""
            
            # Dava bilgileri XML'i veya HTML/UDF/Signature/SigCard → WebEngine kullan
            if self.session.is_html or self.session.is_udf or self.session.is_signature or self.session.is_sig_card or (self.session.is_xml and self.session.is_dava_xml):
                if WEBENGINE_AVAILABLE:
                    self.web_view = TurkishWebView()
                    otr_profile = get_off_the_record_profile()
                    self._web_page = ExternalWebPage(otr_profile, self.web_view) if otr_profile else ExternalWebPage(self.web_view)
                    self.web_view.setPage(self._web_page)
                    self.web_view.loadStarted.connect(self._on_web_load_started)
                    self.web_view.loadFinished.connect(self._on_web_load_finished)

                    # Güvenlik sıkılaştırması:
                    # - Dış kaynak/izleme pikseli (RemoteUrls) ve Plugins daima KAPALI
                    # - Güvenilmeyen HTML/EML belgelerinde JavaScript KAPALI; yalnızca dahili güvenilir
                    #   UDF sayfalama ve İmza Kartı kopyalama için JS etkin (yerel dosya erişimi kapalı)
                    is_trusted_internal = bool(self.session.is_udf or self.session.is_sig_card)
                    settings = self.web_view.settings()
                    settings.setAttribute(QWebEngineSettings.WebAttribute.LocalContentCanAccessRemoteUrls, False)
                    settings.setAttribute(QWebEngineSettings.WebAttribute.LocalContentCanAccessFileUrls, not is_trusted_internal and self.session.is_html)
                    settings.setAttribute(QWebEngineSettings.WebAttribute.AutoLoadImages, True)
                    settings.setAttribute(QWebEngineSettings.WebAttribute.JavascriptEnabled, is_trusted_internal)
                    settings.setAttribute(QWebEngineSettings.WebAttribute.PluginsEnabled, False)
                    settings.setAttribute(QWebEngineSettings.WebAttribute.ScrollAnimatorEnabled, True)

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
        """TIF PORT standardında 46 px kompakt sağ işlem çubuğu (yalnızca ikon + tooltip)."""
        from PySide6.QtWidgets import QApplication
        from PySide6.QtGui import QIcon, QPixmap
        from ..utils.paths import assets_dir

        panel = QWidget()
        panel.setObjectName("udfSidePanel")
        panel.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        panel.setFixedWidth(46)

        layout = QVBoxLayout(panel)
        layout.setContentsMargins(6, 8, 6, 8)
        layout.setSpacing(6)
        layout.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignHCenter)

        c = ThemeManager.instance().colors
        main_win = next((w for w in QApplication.topLevelWidgets() if hasattr(w, '_print_current')), None)

        def _make_action_btn(icon_name: str, tooltip: str, color_key: str = "TEXT_MAIN", object_name: str = "udfSideButton") -> QPushButton:
            btn = QPushButton()
            btn.setObjectName(object_name)
            btn.setFixedSize(34, 34)
            btn.setIcon(get_icon(icon_name, c[color_key], 18))
            btn.setIconSize(QSize(18, 18))
            btn.setToolTip(tooltip)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            return btn

        # 1. Yazdır (yazdırılabilir belge türlerinde — bağımsız imza dosyası dahil)
        if self.session.is_visual or self.session.is_html or self.session.is_text or self.session.is_xml or self.session.is_udf or self.session.is_sig_card or self.session.is_signature:
            self._print_btn = _make_action_btn("printer", "Yazdır (Ctrl+P)", "ACCENT")
            if main_win:
                self._print_btn.clicked.connect(main_win._print_current)
            layout.addWidget(self._print_btn, alignment=Qt.AlignmentFlag.AlignCenter)

        # 2. Dışa Aktar (paket varsa)
        if self.package is not None:
            self._export_btn = _make_action_btn("download", "Paketi Dışa Aktar (Ctrl+E)", "ACCENT")
            if main_win:
                self._export_btn.clicked.connect(main_win._export_all)
            layout.addWidget(self._export_btn, alignment=Qt.AlignmentFlag.AlignCenter)

        # 3. Dosya Yolunu Kopyala (gerçek dosyalarda; sanal imza kartında gizli)
        if not self.session.is_sig_card and self.session.file_path:
            self._copy_path_btn = _make_action_btn("copy", "Dosya Yolunu Kopyala", "TEXT_MAIN")
            self._copy_path_btn.clicked.connect(self._copy_source_path)
            layout.addWidget(self._copy_path_btn, alignment=Qt.AlignmentFlag.AlignCenter)

        # 4. UDF'e Özel Araçlar
        if self.session.is_udf:
            self._open_btn = QPushButton()
            self._open_btn.setObjectName("udfSideButton")
            self._open_btn.setFixedSize(34, 34)
            self._open_btn.setToolTip("UYAP Editör ile Aç")
            self._open_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            pix = QPixmap(str(assets_dir() / "UDF_file_icon.png"))
            if not pix.isNull():
                self._open_btn.setIcon(QIcon(pix.scaled(20, 20, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)))
                self._open_btn.setIconSize(QSize(20, 20))
                self._open_btn._is_pixmap_icon = True
            else:
                self._open_btn.setIcon(get_icon("external-link", c["TEXT_MAIN"], 18))
                self._open_btn.setIconSize(QSize(18, 18))
            self._open_btn.clicked.connect(self._open_external)
            layout.addWidget(self._open_btn, alignment=Qt.AlignmentFlag.AlignCenter)

            self._copy_html_btn = _make_action_btn("code", "HTML Kodunu Kopyala", "ACCENT")
            self._copy_html_btn.clicked.connect(self._copy_udf_html)
            layout.addWidget(self._copy_html_btn, alignment=Qt.AlignmentFlag.AlignCenter)

        # 5. PDF için Adobe Acrobat / Harici Uygulama ile Aç
        if self.session.is_pdf:
            self._adobe_btn = QPushButton()
            self._adobe_btn.setObjectName("udfSideButton")
            self._adobe_btn.setFixedSize(34, 34)
            self._adobe_btn.setToolTip("Adobe Acrobat ile Aç")
            self._adobe_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            pix = QPixmap(str(assets_dir() / "PDF_file_icon.svg.png"))
            if not pix.isNull():
                self._adobe_btn.setIcon(QIcon(pix.scaled(20, 20, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)))
                self._adobe_btn.setIconSize(QSize(20, 20))
                self._adobe_btn._is_pixmap_icon = True
            else:
                self._adobe_btn.setIcon(get_icon("external-link", c["ERROR"], 18))
                self._adobe_btn.setIconSize(QSize(18, 18))
            self._adobe_btn.clicked.connect(self._open_external)
            layout.addWidget(self._adobe_btn, alignment=Qt.AlignmentFlag.AlignCenter)

        # Alt bölümde ayrılmış Tümünü Kapat
        layout.addStretch()

        sep = QFrame()
        sep.setObjectName("sidePanelDivider")
        sep.setFixedSize(24, 1)
        layout.addWidget(sep, alignment=Qt.AlignmentFlag.AlignCenter)

        self._close_all_btn = _make_action_btn("x", "Tüm Sekmeleri Kapat", "ERROR", "udfSideCloseBtn")
        self._close_all_btn.clicked.connect(self.close_all_requested.emit)
        layout.addWidget(self._close_all_btn, alignment=Qt.AlignmentFlag.AlignCenter)

        return panel
    
    def _copy_udf_html(self):
        """UDF'den oluşturulan HTML kodunu panoya kopyalar."""
        try:
            html = self.session.get_udf_html()
            from PySide6.QtWidgets import QApplication
            clipboard = QApplication.clipboard()
            if not clipboard:
                raise RuntimeError("Sistem panosuna erişilemedi.")
            clipboard.setText(html)

            from .toast_notification import show_success_toast
            show_success_toast(self, "HTML içeriği panoya kopyalandı.")

            # Status bar'a kalıcı doğrulama durumunu bozmadan geçici bilgi göster
            main_win = next((w for w in QApplication.topLevelWidgets() if hasattr(w, 'status_bar')), None)
            if main_win and main_win.status_bar:
                main_win.status_bar.show_temp_message("HTML içeriği panoya kopyalandı.")
        except Exception as e:
            from .app_dialog import AppDialog
            AppDialog.error(
                self,
                "Kopyalama Hatası",
                "HTML içeriği panoya kopyalanamadı.",
                "Pano erişimi sırasında bir hata oluştu.",
                details=str(e),
            )
    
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
        """QtWebEngine yoksa (QTextBrowser fallback) UDF görünüm farkını kısaca belirt."""
        if not getattr(self, "_html_fallback_mode", False):
            return html_text

        banner = (
            '<div style="max-width:840px;margin:10px auto 0;padding:8px 12px;'
            'box-sizing:border-box;border-left:4px solid #0f172a;'
            'background:#f8fafc;color:#0f172a;font:12px Segoe UI, Arial, sans-serif;">'
            'Not: Bu bilgisayarda QtWebEngine bulunamadığı için UDF görünümü basitleştirilmiş modda gösteriliyor.'
            '</div>'
        )

        try:
            import re
            if "<body" in html_text.lower():
                return re.sub(r'(<body[^>]*>)', lambda m: m.group(1) + '\n' + banner, html_text, count=1, flags=re.IGNORECASE)
        except Exception:
            pass
        return banner + html_text

    def _load_content(self):
        """İçeriği yükler."""
        if self.session.is_visual:
            self._render_current_page()
        elif self.session.is_html:
            from ..core.kep_parser import _sanitize_eml_html
            html_text = _sanitize_eml_html(self.session.get_text_content())
            
            # Print (Yazdırma) işlemi için Metadata Başlığını HTML'ye enjekte et
            if self.package and self.package.metadata:
                from html import escape as html_escape
                meta = self.package.metadata
                sender_str = html_escape(meta.sender or "Belirsiz")
                recv_str = html_escape(meta.receiver or "Belirsiz")
                subj_str = html_escape(meta.subject or "(Konu Yok)")
                from ..utils.file_utils import format_eyp_date
                date_str = html_escape(format_eyp_date(meta.date) if meta.date else "Belirsiz")
                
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
                    html_text = re.sub(
                        r'(<body[^>]*>)',
                        lambda m: m.group(1) + '\n' + header_html,
                        html_text,
                        count=1,
                        flags=re.IGNORECASE,
                    )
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
        """WebEngine hazır olduğunda bekleyen yazdırmayı çalıştırır; başarısızsa bildirir."""
        self._web_ready = ok
        if self._pending_web_print:
            printer, finished_callback = self._pending_web_print
            self._pending_web_print = None
            if ok:
                self.print_document(printer, finished_callback)
            elif finished_callback:
                finished_callback(False)

    def print_document(self, printer, finished_callback=None):
        """Aktif sekmeyi HTML/Metin bağlamında yazdırır."""
        if self._print_in_progress:
            return False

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
            page_layout = self._web_pdf_page_layout(printer)
            if output_file and (
                str(output_format).endswith("PdfFormat")
                or output_file.lower().endswith(".pdf")
            ):
                self._print_web_to_pdf(output_file, page_layout, finished_callback)
                return True
            self._print_web_via_pdf(printer, page_layout, finished_callback)
            return True
        elif hasattr(self, 'text_view') and self.text_view:
            ok = False
            try:
                self.text_view.print_(printer)
                ok = True
            except Exception as e:
                print(f"[ViewerPanel] Metin yazdırma hatası: {e}")
            if finished_callback:
                finished_callback(ok)
            return True
        return False

    def _print_web_to_pdf(self, output_file: str, page_layout: QPageLayout, finished_callback=None):
        """PDF dosyasına yazdırma seçildiyse WebEngine'in doğrudan PDF yolunu kullanır."""
        self._print_in_progress = True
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
            self._print_in_progress = False
            if finished_callback:
                finished_callback(ok)

        self._pdf_print_finished_callback = _on_pdf_print_finished
        self.web_view.page().pdfPrintingFinished.connect(_on_pdf_print_finished)
        self.web_view.page().printToPdf(output_file, page_layout)

    def _print_web_via_pdf(self, printer, page_layout: QPageLayout, finished_callback=None):
        """WebEngine içeriğini önce geçici PDF'ye, sonra seçili yazıcıya gönderir."""
        self._print_in_progress = True
        fd, temp_pdf = tempfile.mkstemp(prefix="eyp_bak_print_", suffix=".pdf")
        os.close(fd)
        self._active_temp_pdf = temp_pdf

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
            self._print_in_progress = False

            print_ok = False
            try:
                if ok:
                    print_ok = self._print_pdf_file_to_printer(path or temp_pdf, printer)
            finally:
                self._active_temp_pdf = None
                try:
                    os.remove(temp_pdf)
                except OSError:
                    pass
                if finished_callback:
                    finished_callback(print_ok)

        self._pdf_print_finished_callback = _on_pdf_print_finished
        self.web_view.page().pdfPrintingFinished.connect(_on_pdf_print_finished)
        self.web_view.page().printToPdf(temp_pdf, page_layout)

    def _web_pdf_page_layout(self, printer=None) -> QPageLayout:
        """Yazdırma diyaloğundaki kağıt boyutu/yönlendirme/kenar boşluğunu korur (UDF'de tam sayfa)."""
        if printer is not None:
            try:
                base_layout = QPageLayout(printer.pageLayout())
                if self.session.is_udf:
                    base_layout.setMargins(QMarginsF(0, 0, 0, 0), QPageLayout.Unit.Millimeter)
                    base_layout.setMode(QPageLayout.Mode.FullPageMode)
                return base_layout
            except Exception:
                pass

        layout = QPageLayout(
            QPageSize(QPageSize.PageSizeId.A4),
            QPageLayout.Orientation.Portrait,
            QMarginsF(0, 0, 0, 0),
            QPageLayout.Unit.Millimeter,
        )
        layout.setMode(QPageLayout.Mode.FullPageMode)
        return layout

    def _print_pdf_file_to_printer(self, pdf_path: str, printer) -> bool:
        """PDF dosyasını sayfa aralığı ve HiDPI desteğiyle seçili QPrinter'a basar."""
        renderer = PDFRenderer()
        try:
            page_count = renderer.open(pdf_path)
            if page_count <= 0:
                return False

            indices = Printer._selected_page_indices(printer, page_count)
            if not indices:
                return False

            painter = QPainter()
            if not painter.begin(printer):
                return False

            try:
                page_rect = printer.pageRect(QPrinter.Unit.DevicePixel)
                printed_any = False
                for page_index in indices:
                    pixmap = renderer.render_page(page_index, dpi=200, for_print=True)
                    if not pixmap or pixmap.isNull():
                        continue
                    if printed_any:
                        printer.newPage()
                    if Printer._draw_pixmap_fit(painter, pixmap, page_rect):
                        printed_any = True
                return printed_any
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
            self.page_changed.emit(
                self.session.current_page,
                self.session.total_pages,
                self.session.is_visual and self.session.has_multiple_pages,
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
            from .app_dialog import AppDialog
            AppDialog.error(
                self,
                "Harici Uygulama Hatası",
                "Dosya harici uygulamada açılamadı.",
                "İlgili dosya türü için varsayılan uygulama başlatılamadı.",
                details=str(e),
            )

    def _copy_source_path(self):
        """Aktif dosyanın tam yolunu panoya kopyalar."""
        clipboard = QGuiApplication.clipboard()
        if clipboard and self.session.file_path:
            clipboard.setText(self.session.file_path)
            from .toast_notification import show_success_toast
            show_success_toast(self, "Dosya yolu panoya kopyalandı.")

    def set_zoom(self, percent: int):
        """Zoom seviyesini ayarlar."""
        try:
            percent = int(percent)
        except (TypeError, ValueError):
            percent = 100
        percent = max(10, min(500, percent))

        if hasattr(self, 'pdf_view') and self.pdf_view:
            self.pdf_view.set_zoom(percent)
        elif hasattr(self, 'web_view') and self.web_view:
            self.web_view.setZoomFactor(max(0.25, percent / 100.0))
        elif hasattr(self, 'text_view') and self.text_view:
            font = self.text_view.font()
            size = max(6, int(round(10 * (percent / 100.0))))
            if size > 0:
                font.setPointSize(size)
            self.text_view.setFont(font)

    def fit_to_screen(self):
        """Aktif belgeyi ekrana / %100 görünümüne sığdırır."""
        if hasattr(self, "pdf_view") and self.pdf_view:
            self.pdf_view.fit_to_width()
        elif hasattr(self, "web_view") and self.web_view:
            self.web_view.setZoomFactor(1.0)
            self.zoom_changed.emit(100)
        elif hasattr(self, "text_view") and self.text_view:
            font = self.text_view.font()
            font.setPointSize(10)
            self.text_view.setFont(font)
            self.zoom_changed.emit(100)

    def refresh_theme(self, c: dict):
        """Tema değiştiğinde yan panel ikonlarını ve açık imza kartını günceller."""
        if hasattr(self, "_close_all_btn"):
            self._close_all_btn.setIcon(get_icon("x", c["ERROR"], 18))
        if hasattr(self, "_print_btn"):
            self._print_btn.setIcon(get_icon("printer", c["ACCENT"], 18))
        if hasattr(self, "_export_btn"):
            self._export_btn.setIcon(get_icon("download", c["ACCENT"], 18))
        if hasattr(self, "_copy_path_btn"):
            self._copy_path_btn.setIcon(get_icon("copy", c["TEXT_MAIN"], 18))
        if hasattr(self, "_copy_html_btn"):
            self._copy_html_btn.setIcon(get_icon("code", c["ACCENT"], 18))
        if hasattr(self, "_open_btn") and not getattr(self._open_btn, "_is_pixmap_icon", False):
            self._open_btn.setIcon(get_icon("external-link", c["TEXT_MAIN"], 18))
        if hasattr(self, "_adobe_btn") and not getattr(self._adobe_btn, "_is_pixmap_icon", False):
            self._adobe_btn.setIcon(get_icon("external-link", c["ERROR"], 18))
        if hasattr(self, "pdf_view") and self.pdf_view:
            self.pdf_view.update_theme()
        if self.session.is_sig_card:
            if hasattr(self, "web_view") and self.web_view:
                self._web_ready = False
                self.web_view.setHtml(self.session.get_signature_card_html())
            elif hasattr(self, "text_view") and self.text_view:
                self.text_view.setHtml(self.session.get_signature_card_html())

    def get_zoom_percent(self) -> int:
        """Sekmenin aktif yakınlaştırma yüzdesini döndürür."""
        if hasattr(self, 'pdf_view') and self.pdf_view:
            return max(10, min(500, int(round(self.pdf_view._zoom_factor * 100))))
        if hasattr(self, 'web_view') and self.web_view:
            return max(25, min(500, int(round(self.web_view.zoomFactor() * 100))))
        if hasattr(self, 'text_view') and self.text_view:
            pt = self.text_view.font().pointSize()
            if pt > 0:
                return max(10, min(500, int(round((pt / 10.0) * 100))))
        return 100

    def cleanup(self):
        """Kaynakları ve Chromium WebEngine sürecini eksiksiz temizler."""
        self._pending_web_print = None
        self._print_in_progress = False
        if self._active_temp_pdf:
            try:
                os.remove(self._active_temp_pdf)
            except OSError:
                pass
            self._active_temp_pdf = None

        if hasattr(self, 'pdf_view') and self.pdf_view:
            self.pdf_view.clear_view()

        if hasattr(self, 'web_view') and self.web_view:
            wv = self.web_view
            self.web_view = None
            try:
                wv.loadStarted.disconnect(self._on_web_load_started)
            except (TypeError, RuntimeError):
                pass
            try:
                wv.loadFinished.disconnect(self._on_web_load_finished)
            except (TypeError, RuntimeError):
                pass
            page = getattr(self, "_web_page", None) or wv.page()
            if page is not None and self._pdf_print_finished_callback is not None:
                try:
                    page.pdfPrintingFinished.disconnect(self._pdf_print_finished_callback)
                except (TypeError, RuntimeError):
                    pass
                self._pdf_print_finished_callback = None
            try:
                wv.stop()
                wv.setHtml("")
            except Exception:
                pass
            if page is not None:
                try:
                    page.deleteLater()
                except Exception:
                    pass
                self._web_page = None
            try:
                wv.deleteLater()
            except Exception:
                pass

        self.session.close()


class ViewerPanel(QWidget):
    """Sekmeli belge görüntüleyici panel (sekme şeridi üst çalışma çubuğunda birleştirilmiştir)."""
    
    zoom_changed = Signal(int)
    tab_count_changed = Signal(int)
    package_focus_changed = Signal(object)   # EYPPackage
    active_attachment_changed = Signal(object)  # EYPAttachment | None
    tab_added = Signal(str, str, str)        # title, tooltip, icon_name
    tab_removed = Signal(int)                # index
    current_tab_changed = Signal(int)        # index
    page_info_changed = Signal(int, int, bool)  # current_page, total_pages, visible
    
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("viewerPanel")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self._sessions: dict[int, DocumentSession] = {}
        self._setup_ui()
    
    def _setup_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        
        # İç sekme yığını — görsel sekme çubuğu üst Toolbar'a taşındı
        self.tab_widget = QTabWidget()
        self.tab_widget.setObjectName("viewerTabs")
        self.tab_widget.setDocumentMode(True)
        self.tab_widget.tabBar().hide()
        self.tab_widget.currentChanged.connect(self._on_tab_changed)
        
        layout.addWidget(self.tab_widget)

    def _build_tab_title_and_tooltip(self, session: DocumentSession, package: EYPPackage) -> tuple[str, str, str]:
        """Açıklayıcı, çoklu paketlerde ayırt edilebilir sekme başlığı, tam tooltip ve ikon üretir."""
        from pathlib import Path

        pkg_stem = Path(package.file_name).stem if (package and package.file_name) else ""
        doc_no = (package.metadata.document_no or "").strip() if (package and package.metadata) else ""
        pkg_tag = doc_no if doc_no else pkg_stem
        if len(pkg_tag) > 22:
            pkg_tag = pkg_tag[:20] + "…"

        if session.is_sig_card:
            title = f"İmza • {pkg_tag}" if pkg_tag else "İmza ve Mühür"
            tooltip = f"Paraf, İmza ve Mühür Bilgileri\nPaket: {package.file_name}" if package else "Paraf, İmza ve Mühür"
            return title, tooltip, "shield"

        is_main = bool(package and package.main_document and session.file_path == package.main_document.path)
        if is_main:
            if package.package_type == "eyp":
                title = f"Üst Yazı • {pkg_tag}" if pkg_tag else "Üst Yazı"
                tooltip = f"Üst Yazı ({session.file_name})\nPaket: {package.file_name}"
                return title, tooltip, "file-text"
            if package.package_type in ("kep", "eml"):
                title = f"İleti • {pkg_tag}" if pkg_tag else "İleti Metni"
                tooltip = f"İleti Metni ({session.file_name})\nPaket: {package.file_name}"
                return title, tooltip, "mail"

        # Normal ek veya tekil UDF
        base_name = session.file_name or session.tab_title
        # Aynı isimde başka paketten açık sekme varsa paket etiketi ekle
        duplicate_name = False
        for i in range(self.tab_widget.count()):
            existing = self.tab_widget.widget(i)
            if isinstance(existing, DocumentTab) and existing.session.file_name == base_name and existing.package is not package:
                duplicate_name = True
                break
        title = f"{base_name} ({pkg_tag})" if (duplicate_name and pkg_tag) else base_name
        tooltip = f"{base_name}\nPaket: {package.file_name}" if (package and package.file_name and package.file_name != base_name) else base_name
        icon_name = "lock" if session.is_udf else ("image" if session.is_image else "file-text")
        return title, tooltip, icon_name
    
    def open_document(self, attachment: EYPAttachment, package: EYPPackage) -> int:
        """
        Belgeyi yeni sekmede açar veya aynı pakette zaten açıksa öne getirir.
        """
        for tab_idx in range(self.tab_widget.count()):
            tab = self.tab_widget.widget(tab_idx)
            if isinstance(tab, DocumentTab) and tab.session.file_path == attachment.path and tab.package is package:
                self.tab_widget.setCurrentIndex(tab_idx)
                self.current_tab_changed.emit(tab_idx)
                self.refresh_current_tab_state()
                return tab_idx
        
        session = DocumentSession(attachment, package)
        doc_tab = DocumentTab(session, package=package)
        doc_tab.zoom_changed.connect(self._on_doc_zoom_changed)
        doc_tab.page_changed.connect(self._on_doc_page_changed)
        doc_tab.close_all_requested.connect(self.close_all_tabs)
        
        tab_title, tab_tooltip, icon_name = self._build_tab_title_and_tooltip(session, package)
        tab_index = self.tab_widget.addTab(doc_tab, tab_title)
        self.tab_added.emit(tab_title, tab_tooltip, icon_name)

        self.tab_widget.setCurrentIndex(tab_index)
        self.tab_count_changed.emit(self.tab_widget.count())
        self.refresh_current_tab_state()
        return tab_index

    def _on_doc_zoom_changed(self, percent: int):
        """Yalnızca aktif sekmenin zoom sinyallerini durum çubuğuna iletir."""
        if self.sender() is self.tab_widget.currentWidget():
            self.zoom_changed.emit(percent)

    def _on_doc_page_changed(self, current_page: int, total_pages: int, visible: bool):
        if self.sender() is self.tab_widget.currentWidget():
            self.page_info_changed.emit(current_page, total_pages, visible)

    def _emit_page_info_for_tab(self, tab):
        if isinstance(tab, DocumentTab) and tab.session.is_visual and tab.session.has_multiple_pages:
            self.page_info_changed.emit(tab.session.current_page, tab.session.total_pages, True)
        else:
            self.page_info_changed.emit(0, 0, False)

    def refresh_current_tab_state(self):
        """Aktif sekmenin sayfa, zoom ve dosya ağacı seçim durumlarını yeniden yayınlar."""
        tab = self.tab_widget.currentWidget()
        if isinstance(tab, DocumentTab):
            self._emit_page_info_for_tab(tab)
            self.zoom_changed.emit(tab.get_zoom_percent())
            self.active_attachment_changed.emit(tab.session.attachment)
        else:
            self.page_info_changed.emit(0, 0, False)
            self.active_attachment_changed.emit(None)

    def select_tab(self, index: int):
        if 0 <= index < self.tab_widget.count():
            self.tab_widget.setCurrentIndex(index)
            self.refresh_current_tab_state()

    def move_tab(self, from_index: int, to_index: int):
        """Üst sekme çubuğunda sürükleme sonrası iç sekme sırasını eşler."""
        if from_index == to_index:
            return
        if 0 <= from_index < self.tab_widget.count() and 0 <= to_index < self.tab_widget.count():
            self.tab_widget.tabBar().moveTab(from_index, to_index)
    
    def _close_tab(self, index: int):
        """Sekmeyi kapatır ve widget belleğini serbest bırakır."""
        if not (0 <= index < self.tab_widget.count()):
            return
        tab = self.tab_widget.widget(index)
        self.tab_widget.removeTab(index)
        if isinstance(tab, DocumentTab):
            tab.cleanup()
        if tab is not None:
            tab.deleteLater()
        self.tab_removed.emit(index)
        self.tab_count_changed.emit(self.tab_widget.count())
    
    def _on_tab_changed(self, index: int):
        """Aktif sekme değiştiğinde."""
        self.current_tab_changed.emit(index)
        tab = self.tab_widget.widget(index)
        if isinstance(tab, DocumentTab):
            if tab.package:
                self.package_focus_changed.emit(tab.package)
            self._emit_page_info_for_tab(tab)
            self.zoom_changed.emit(tab.get_zoom_percent())
            self.active_attachment_changed.emit(tab.session.attachment)
        else:
            self.package_focus_changed.emit(None)
            self.page_info_changed.emit(0, 0, False)
            self.active_attachment_changed.emit(None)

    def go_first_page(self):
        tab = self.tab_widget.currentWidget()
        if isinstance(tab, DocumentTab):
            tab._go_first()

    def go_prev_page(self):
        tab = self.tab_widget.currentWidget()
        if isinstance(tab, DocumentTab):
            tab._go_prev()

    def go_next_page(self):
        tab = self.tab_widget.currentWidget()
        if isinstance(tab, DocumentTab):
            tab._go_next()

    def go_last_page(self):
        tab = self.tab_widget.currentWidget()
        if isinstance(tab, DocumentTab):
            tab._go_last()
    
    def close_all_tabs(self, confirm: bool = True):
        """Tüm sekmeleri kapatır (isteğe bağlı onay diyaloğu ile)."""
        if self.tab_widget.count() == 0:
            return

        if confirm:
            from .app_dialog import AppDialog
            confirmed = AppDialog.confirm(
                self,
                title="Tümünü Kapat",
                message="Tüm sekmeler kapatılsın mı?",
                description="Açık olan tüm belge sekmeleri kapatılacaktır.",
                confirm_label="Tümünü Kapat",
                cancel_label="Vazgeç",
                default_to_cancel=True,
                kind="confirm",
            )
            if not confirmed:
                return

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

    def fit_to_screen(self):
        """Aktif sekmeyi ekrana sığdırır."""
        tab = self.tab_widget.currentWidget()
        if isinstance(tab, DocumentTab):
            tab.fit_to_screen()

    def refresh_theme(self):
        """Tema değiştiğinde tüm açık sekmelerin ikonlarını günceller."""
        c = ThemeManager.instance().colors
        for i in range(self.tab_widget.count()):
            tab = self.tab_widget.widget(i)
            if isinstance(tab, DocumentTab):
                tab.refresh_theme(c)
    
    @property
    def has_tabs(self) -> bool:
        return self.tab_widget.count() > 0
