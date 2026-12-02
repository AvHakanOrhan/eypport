"""
toast_notification.py — Odak Çalmayan Kompakt İşlem Bildirimleri (Toast)

Başarıyla tamamlanan işlemler (yazıcıya iletme, dışa aktarma, kopyalama,
kaydetme) için çalışma alanının sağ alt köşesinde beliren, 3–5 saniye içinde
otomatik kapanan ve manuel kapatılabilen engelleyici olmayan bildirim bileşeni.
"""

from typing import Optional

from PySide6.QtCore import Qt, QTimer, QObject, QEvent, QSize, Signal, QPoint
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QVBoxLayout,
    QLabel,
    QToolButton,
    QWidget,
    QGraphicsDropShadowEffect,
    QMainWindow,
)

from ..utils.lucide_icons import get_icon, get_pixmap
from ..utils.theme_manager import ThemeManager


class ToastNotification(QFrame):
    """Tek bir kompakt başarı toast bildirimi (klavye odağını asla çalmaz)."""

    closed = Signal(object)

    DEFAULT_DURATION_MS = 4000
    MIN_WIDTH = 260
    MAX_WIDTH = 360

    def __init__(
        self,
        parent: QWidget,
        message: str,
        detail: str = "",
        duration_ms: int = DEFAULT_DURATION_MS,
    ):
        super().__init__(parent)
        self._message = (message or "").strip()
        self._detail = (detail or "").strip()
        self._duration_ms = max(3000, min(5000, int(duration_ms)))
        self._closed = False

        self.setObjectName("toastCard")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setMinimumWidth(self.MIN_WIDTH)
        self.setMaximumWidth(self.MAX_WIDTH)

        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self.dismiss)

        self._setup_ui()
        self.refresh_theme()

        # Hafif kart gölgesi
        shadow = QGraphicsDropShadowEffect(self)
        shadow.setBlurRadius(18)
        shadow.setOffset(0, 4)
        shadow.setColor(QColor(15, 23, 42, 42))
        self.setGraphicsEffect(shadow)

    def _setup_ui(self):
        layout = QHBoxLayout(self)
        layout.setContentsMargins(12, 10, 10, 10)
        layout.setSpacing(10)

        # Küçük yeşil onay ikonu
        self._icon_badge = QLabel()
        self._icon_badge.setFixedSize(24, 24)
        self._icon_badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._icon_badge.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        layout.addWidget(self._icon_badge, 0, Qt.AlignmentFlag.AlignVCenter)

        # Metin alanı
        text_col = QVBoxLayout()
        text_col.setContentsMargins(0, 0, 0, 0)
        text_col.setSpacing(2)

        self._msg_label = QLabel(self._message)
        self._msg_label.setObjectName("toastMessage")
        self._msg_label.setWordWrap(True)
        self._msg_label.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        text_col.addWidget(self._msg_label)

        self._detail_label: Optional[QLabel] = None
        if self._detail:
            self._detail_label = QLabel(self._detail)
            self._detail_label.setObjectName("toastDetail")
            self._detail_label.setWordWrap(True)
            self._detail_label.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            text_col.addWidget(self._detail_label)

        layout.addLayout(text_col, 1)

        # Manuel kapatma düğmesi
        self._close_btn = QToolButton()
        self._close_btn.setObjectName("toastCloseBtn")
        self._close_btn.setFixedSize(22, 22)
        self._close_btn.setIconSize(QSize(13, 13))
        self._close_btn.setToolTip("Kapat")
        self._close_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._close_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._close_btn.clicked.connect(self.dismiss)
        layout.addWidget(self._close_btn, 0, Qt.AlignmentFlag.AlignTop)

    def refresh_theme(self):
        tm = ThemeManager.instance()
        c = tm.colors
        is_dark = tm.is_dark

        success_col = c["SUCCESS"]
        badge_bg = "rgba(16, 185, 129, 0.16)" if is_dark else "rgba(5, 150, 105, 0.12)"
        card_bg = c["BG_CARD"]
        border_col = c["BORDER"]
        text_main = c["TEXT_MAIN"]
        text_muted = c["TEXT_MUTED"]
        hover_bg = c["BG_HOVER"]

        self._icon_badge.setPixmap(get_pixmap("check-circle", success_col, 15))
        self._icon_badge.setStyleSheet(
            f"background-color: {badge_bg}; border-radius: 12px;"
        )
        self._close_btn.setIcon(get_icon("x", text_muted, 13))

        self.setStyleSheet(f"""
            QFrame#toastCard {{
                background-color: {card_bg};
                border: 1px solid {border_col};
                border-radius: 8px;
            }}
            QLabel#toastMessage {{
                color: {text_main};
                font-family: "Segoe UI", "Inter", sans-serif;
                font-size: 13px;
                font-weight: 600;
                background: transparent;
            }}
            QLabel#toastDetail {{
                color: {text_muted};
                font-family: "Segoe UI", "Inter", sans-serif;
                font-size: 12px;
                font-weight: 400;
                background: transparent;
            }}
            QToolButton#toastCloseBtn {{
                background: transparent;
                border: none;
                border-radius: 4px;
                padding: 0px;
            }}
            QToolButton#toastCloseBtn:hover {{
                background-color: {hover_bg};
            }}
        """)
        self.adjustSize()

    def start(self):
        """Bildirimi odak çalmadan gösterir ve otomatik kapanma sayacını başlatır."""
        self.adjustSize()
        self.show()
        self.raise_()
        self._timer.start(self._duration_ms)

    def dismiss(self):
        """Bildirimi güvenli biçimde kapatır."""
        if self._closed:
            return
        self._closed = True
        self._timer.stop()
        self.hide()
        self.closed.emit(self)
        self.deleteLater()

    def enterEvent(self, event):
        # Fare üzerindeyken okumayı kolaylaştırmak için otomatik kapanmayı duraklat
        self._timer.stop()
        super().enterEvent(event)

    def leaveEvent(self, event):
        if not self._closed:
            self._timer.start(2000)
        super().leaveEvent(event)


class ToastManager(QObject):
    """
    Bir ana pencere veya diyalog içinde sağ alt köşede istiflenen
    toast bildirimlerini yönetir.
    """

    MAX_VISIBLE = 3
    MARGIN_RIGHT = 16
    MARGIN_BOTTOM = 14
    STACK_GAP = 8

    def __init__(self, host: QWidget):
        super().__init__(host)
        self._host = host
        self._toasts: list[ToastNotification] = []
        host.installEventFilter(self)

    def show_success(
        self,
        message: str,
        detail: str = "",
        duration_ms: int = ToastNotification.DEFAULT_DURATION_MS,
    ) -> Optional[ToastNotification]:
        if not self._host or not (message or "").strip():
            return None

        # En fazla MAX_VISIBLE eşzamanlı bildirim
        while len(self._toasts) >= self.MAX_VISIBLE:
            oldest = self._toasts[0]
            oldest.dismiss()

        toast = ToastNotification(
            self._host,
            message=message,
            detail=detail,
            duration_ms=duration_ms,
        )
        toast.closed.connect(self._on_toast_closed)
        self._toasts.append(toast)
        self._reposition_toasts()
        toast.start()
        return toast

    def refresh_theme(self):
        for toast in list(self._toasts):
            toast.refresh_theme()
        self._reposition_toasts()

    def clear_all(self):
        for toast in list(self._toasts):
            toast.dismiss()

    def _bottom_clearance(self) -> int:
        # EypPortApp alt durum çubuğunun hemen üstünde konumlandır
        status_bar = getattr(self._host, "status_bar", None)
        if status_bar is not None and status_bar.isVisible():
            return status_bar.height() + self.MARGIN_BOTTOM
        return self.MARGIN_BOTTOM

    def _reposition_toasts(self):
        if not self._host or not self._toasts:
            return
        host_w = self._host.width()
        host_h = self._host.height()
        y_bottom = host_h - self._bottom_clearance()

        # En yeni bildirim en altta, eskiler yukarı doğru istiflenir
        for toast in reversed(self._toasts):
            toast.adjustSize()
            tw = min(toast.MAX_WIDTH, max(toast.MIN_WIDTH, toast.sizeHint().width()))
            th = toast.sizeHint().height()
            toast.resize(tw, th)
            x = max(12, host_w - tw - self.MARGIN_RIGHT)
            y = max(12, y_bottom - th)
            toast.move(QPoint(x, y))
            toast.raise_()
            y_bottom = y - self.STACK_GAP

    def _on_toast_closed(self, toast: ToastNotification):
        if toast in self._toasts:
            self._toasts.remove(toast)
        self._reposition_toasts()

    def eventFilter(self, watched, event):
        if watched is self._host and event.type() in (QEvent.Type.Resize, QEvent.Type.Show):
            self._reposition_toasts()
        return super().eventFilter(watched, event)


def show_success_toast(
    widget: Optional[QWidget],
    message: str,
    detail: str = "",
    duration_ms: int = ToastNotification.DEFAULT_DURATION_MS,
) -> Optional[ToastNotification]:
    """
    Herhangi bir alt bileşenden bağlı olduğu pencerenin sağ alt köşesinde
    odak çalmayan başarı bildirimi gösterir.
    """
    if widget is None:
        return None
    host = widget.window() if hasattr(widget, "window") else widget
    if host is None:
        return None

    manager = getattr(host, "toast_manager", None)
    if manager is None:
        manager = ToastManager(host)
        setattr(host, "toast_manager", manager)
    return manager.show_success(message, detail=detail, duration_ms=duration_ms)
