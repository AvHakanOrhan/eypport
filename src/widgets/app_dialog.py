"""
app_dialog.py — EYP Port Ortak Diyalog Bileşeni

Standart Windows QMessageBox yerine uygulamanın kendi kurumsal tasarım
standardıyla (açık/koyu tema uyumlu, çizgisel Lucide ikonlu, kompakt,
açılabilir teknik ayrıntılar destekli) yeniden kullanılabilir modal diyalog.
"""

from dataclasses import dataclass
from typing import Optional

from PySide6.QtCore import Qt, QSize
from PySide6.QtGui import QKeyEvent, QFont
from PySide6.QtWidgets import (
    QDialog,
    QVBoxLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QFrame,
    QWidget,
    QPlainTextEdit,
    QSizePolicy,
)

from ..utils.lucide_icons import get_icon, get_pixmap
from ..utils.theme_manager import ThemeManager


@dataclass(frozen=True)
class DialogAction:
    """Diyalog alt çubuğundaki tek bir işlem butonu tanımı."""

    key: str
    label: str
    primary: bool = False
    is_cancel: bool = False


class AppDialog(QDialog):
    """
    EYP Port kurumsal diyalog bileşeni.

    Türler (kind):
        - "info"    : Bilgilendirme (#234A83 / info ikonu)
        - "success" : Başarı (#059669 / check-circle ikonu)
        - "warning" : Uyarı (#D97706 / alert-triangle ikonu)
        - "error"   : Hata (#DC2626 / x-circle ikonu)
        - "confirm" : Kullanıcı onayı (#D97706 veya #234A83 / çizgisel ikon)
    """

    MIN_WIDTH = 380
    MAX_WIDTH = 460
    DEFAULT_WIDTH = 420

    def __init__(
        self,
        parent: Optional[QWidget],
        *,
        title: str,
        message: str,
        description: str = "",
        kind: str = "info",
        actions: Optional[list[DialogAction]] = None,
        default_key: Optional[str] = None,
        details: str = "",
        icon_name: Optional[str] = None,
    ):
        super().__init__(parent)

        self._kind = kind if kind in ("info", "success", "warning", "error", "confirm") else "info"
        self._title = title
        self._message = message
        self._description = (description or "").strip()
        self._details = (details or "").strip()
        self._icon_name = icon_name
        self._actions = list(actions) if actions else [
            DialogAction(key="ok", label="Tamam", primary=True, is_cancel=True)
        ]

        # Aynı pencerede birden fazla birincil (lacivert dolgulu) buton yasağı
        primary_count = sum(1 for a in self._actions if a.primary)
        if primary_count > 1:
            raise ValueError("Aynı diyalogda birden fazla birincil dolgulu buton kullanılamaz.")

        self._default_key = default_key
        if self._default_key is None:
            # Açıkça belirtilmediyse tek birincil buton veya son buton varsayılan olur
            prim = next((a.key for a in self._actions if a.primary), None)
            self._default_key = prim or self._actions[-1].key

        self._cancel_key = next((a.key for a in self._actions if a.is_cancel), None)
        self._result_key: Optional[str] = self._cancel_key
        self._buttons: dict[str, QPushButton] = {}
        self._details_expanded: bool = False
        self._details_toggle_btn: Optional[QPushButton] = None
        self._details_view: Optional[QPlainTextEdit] = None

        self._setup_window()
        self._setup_ui()
        self._apply_theme()
        self._sync_size()

    @property
    def result_key(self) -> Optional[str]:
        """Kullanıcının seçtiği buton anahtarı (Esc veya kapatma için cancel_key/None)."""
        return self._result_key

    def _setup_window(self):
        self.setObjectName("appDialog")
        self.setWindowTitle(self._title)
        self.setModal(True)
        # Klasik Windows "?" yardım butonunu kaldır; standart kapatma düğmesini koru
        flags = (
            Qt.WindowType.Dialog
            | Qt.WindowType.WindowTitleHint
            | Qt.WindowType.WindowSystemMenuHint
            | Qt.WindowType.WindowCloseButtonHint
        )
        self.setWindowFlags(flags)
        self.setMinimumWidth(self.MIN_WIDTH)
        self.setMaximumWidth(self.MAX_WIDTH)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)

    def _resolve_icon_spec(self) -> tuple[str, str, str]:
        """Diyalog türüne göre (lucide_icon, stroke_color, badge_bg) döndürür."""
        tm = ThemeManager.instance()
        c = tm.colors
        is_dark = tm.is_dark

        if self._kind == "success":
            return (
                self._icon_name or "check-circle",
                c["SUCCESS"],
                "rgba(16, 185, 129, 0.16)" if is_dark else "rgba(5, 150, 105, 0.10)",
            )
        if self._kind == "warning":
            return (
                self._icon_name or "alert-triangle",
                c["WARN"],
                "rgba(251, 191, 36, 0.16)" if is_dark else "rgba(217, 119, 6, 0.11)",
            )
        if self._kind == "error":
            return (
                self._icon_name or "x-circle",
                c["ERROR"],
                "rgba(248, 113, 113, 0.16)" if is_dark else "rgba(220, 38, 38, 0.10)",
            )
        if self._kind == "confirm":
            return (
                self._icon_name or "alert-triangle",
                c["WARN"],
                "rgba(251, 191, 36, 0.16)" if is_dark else "rgba(217, 119, 6, 0.11)",
            )
        # info (varsayılan)
        return (
            self._icon_name or "info",
            c["INFO"],
            "rgba(96, 165, 250, 0.16)" if is_dark else "rgba(35, 74, 131, 0.10)",
        )

    def _setup_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # ── Gövde Alanı (18 px iç boşluk, 10–12 px aralık) ──
        self._body = QWidget(self)
        self._body.setObjectName("appDialogBody")
        self._body.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        body_outer = QVBoxLayout(self._body)
        body_outer.setContentsMargins(18, 18, 18, 16)
        body_outer.setSpacing(10)

        top_row = QHBoxLayout()
        top_row.setContentsMargins(0, 0, 0, 0)
        top_row.setSpacing(12)
        top_row.setAlignment(Qt.AlignmentFlag.AlignTop)

        # Çizgisel durum ikonu rozeti (36x36)
        self._icon_badge = QLabel()
        self._icon_badge.setObjectName("appDialogIconBadge")
        self._icon_badge.setFixedSize(36, 36)
        self._icon_badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        top_row.addWidget(self._icon_badge, 0, Qt.AlignmentFlag.AlignTop)

        # Metin sütunu
        text_col = QVBoxLayout()
        text_col.setContentsMargins(0, 1, 0, 0)
        text_col.setSpacing(6)

        self._msg_label = QLabel(self._message)
        self._msg_label.setObjectName("appDialogMessage")
        self._msg_label.setWordWrap(True)
        self._msg_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self._msg_label.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        text_col.addWidget(self._msg_label)

        self._desc_label: Optional[QLabel] = None
        if self._description:
            self._desc_label = QLabel(self._description)
            self._desc_label.setObjectName("appDialogDesc")
            self._desc_label.setWordWrap(True)
            self._desc_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            self._desc_label.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
            text_col.addWidget(self._desc_label)

        top_row.addLayout(text_col, 1)
        body_outer.addLayout(top_row)

        # Açılabilir teknik ayrıntılar bölümü (varsa)
        if self._details:
            details_bar = QHBoxLayout()
            details_bar.setContentsMargins(48, 2, 0, 0)
            details_bar.setSpacing(0)

            self._details_toggle_btn = QPushButton("Ayrıntılar")
            self._details_toggle_btn.setObjectName("appDialogDetailsToggle")
            self._details_toggle_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            self._details_toggle_btn.setAutoDefault(False)
            self._details_toggle_btn.setDefault(False)
            self._details_toggle_btn.setIconSize(QSize(14, 14))
            self._details_toggle_btn.clicked.connect(self._toggle_details)
            details_bar.addWidget(self._details_toggle_btn, 0, Qt.AlignmentFlag.AlignLeft)
            details_bar.addStretch(1)
            body_outer.addLayout(details_bar)

            self._details_view = QPlainTextEdit()
            self._details_view.setObjectName("appDialogDetailsBox")
            self._details_view.setReadOnly(True)
            self._details_view.setPlainText(self._details)
            self._details_view.setFixedHeight(112)
            self._details_view.setFont(QFont("Consolas", 9))
            self._details_view.setVisible(False)
            body_outer.addWidget(self._details_view)

        root.addWidget(self._body)

        # ── Yatay Ayırıcı Çizgi (1 px) ──
        self._divider = QFrame(self)
        self._divider.setObjectName("appDialogDivider")
        self._divider.setFixedHeight(1)
        root.addWidget(self._divider)

        # ── Alt İşlem Çubuğu (Sağ Alt Hizalı Butonlar) ──
        self._footer = QWidget(self)
        self._footer.setObjectName("appDialogFooter")
        self._footer.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self._footer.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        footer_layout = QHBoxLayout(self._footer)
        footer_layout.setContentsMargins(18, 12, 18, 12)
        footer_layout.setSpacing(8)
        footer_layout.addStretch(1)

        for action in self._actions:
            btn = QPushButton(action.label)
            btn.setObjectName("appDialogPrimaryBtn" if action.primary else "appDialogSecondaryBtn")
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setMinimumWidth(80)
            btn.setFixedHeight(32)
            btn.setAutoDefault(False)
            btn.setDefault(action.key == self._default_key)
            btn.clicked.connect(lambda _checked=False, k=action.key, c=action.is_cancel: self._on_action(k, c))
            footer_layout.addWidget(btn)
            self._buttons[action.key] = btn

        root.addWidget(self._footer)

    def _apply_theme(self):
        tm = ThemeManager.instance()
        c = tm.colors
        is_dark = tm.is_dark

        icon_name, icon_color, badge_bg = self._resolve_icon_spec()
        self._icon_badge.setPixmap(get_pixmap(icon_name, icon_color, 19))
        self._icon_badge.setStyleSheet(
            f"background-color: {badge_bg}; border-radius: 18px;"
        )

        # Standart kurumsal renkler (açık ve koyu tema uyumlu)
        win_bg = c["BG_CARD"]
        footer_bg = c["BG_TOOLBAR"] if is_dark else "#F8FAFC"
        border_col = c["BORDER"]
        sec_border = c["BORDER_STRONG"]
        text_main = c["TEXT_MAIN"]
        text_muted = c["TEXT_MUTED"]
        primary_bg = "#3B82F6" if is_dark else "#234A83"
        primary_hover = "#2563EB" if is_dark else "#192A48"
        primary_pressed = "#1D4ED8" if is_dark else "#13223A"
        focus_ring = "#93C5FD" if is_dark else "#234A83"
        sec_bg = c["BG_CARD"]
        sec_hover = c["BG_HOVER"]
        details_bg = c["INPUT_BG"]

        self.setStyleSheet(f"""
            QDialog#appDialog {{
                background-color: {win_bg};
            }}
            QWidget#appDialogBody {{
                background-color: {win_bg};
            }}
            QLabel#appDialogMessage {{
                color: {text_main};
                font-family: "Segoe UI", "Inter", sans-serif;
                font-size: 14px;
                font-weight: 600;
                background: transparent;
            }}
            QLabel#appDialogDesc {{
                color: {text_muted};
                font-family: "Segoe UI", "Inter", sans-serif;
                font-size: 13px;
                font-weight: 400;
                background: transparent;
            }}
            QPushButton#appDialogDetailsToggle {{
                background: transparent;
                border: none;
                border-radius: 4px;
                color: {text_muted};
                font-family: "Segoe UI", "Inter", sans-serif;
                font-size: 12px;
                font-weight: 600;
                padding: 2px 6px 2px 2px;
            }}
            QPushButton#appDialogDetailsToggle:hover {{
                color: {text_main};
                background-color: {sec_hover};
            }}
            QPlainTextEdit#appDialogDetailsBox {{
                background-color: {details_bg};
                color: {text_main};
                border: 1px solid {border_col};
                border-radius: 6px;
                padding: 8px;
                font-family: "Consolas", "Courier New", monospace;
                font-size: 11.5px;
            }}
            QFrame#appDialogDivider {{
                background-color: {border_col};
                border: none;
            }}
            QWidget#appDialogFooter {{
                background-color: {footer_bg};
            }}
            QPushButton#appDialogPrimaryBtn {{
                background-color: {primary_bg};
                color: #FFFFFF;
                border: 1px solid {primary_bg};
                border-radius: 6px;
                padding: 0px 14px;
                font-family: "Segoe UI", "Inter", sans-serif;
                font-size: 12.5px;
                font-weight: 600;
            }}
            QPushButton#appDialogPrimaryBtn:hover {{
                background-color: {primary_hover};
                border-color: {primary_hover};
            }}
            QPushButton#appDialogPrimaryBtn:pressed {{
                background-color: {primary_pressed};
                border-color: {primary_pressed};
            }}
            QPushButton#appDialogPrimaryBtn:focus {{
                outline: none;
                border: 2px solid {focus_ring};
            }}
            QPushButton#appDialogSecondaryBtn {{
                background-color: {sec_bg};
                color: {text_main};
                border: 1px solid {sec_border};
                border-radius: 6px;
                padding: 0px 14px;
                font-family: "Segoe UI", "Inter", sans-serif;
                font-size: 12.5px;
                font-weight: 600;
            }}
            QPushButton#appDialogSecondaryBtn:hover {{
                background-color: {sec_hover};
                border-color: {text_muted};
            }}
            QPushButton#appDialogSecondaryBtn:focus {{
                outline: none;
                border: 1.5px solid {focus_ring};
            }}
        """)

        self._update_details_toggle_icon()

    def _update_details_toggle_icon(self):
        if not self._details_toggle_btn:
            return
        c = ThemeManager.instance().colors
        chevron = "chevron-down" if self._details_expanded else "chevron-right"
        self._details_toggle_btn.setIcon(get_icon(chevron, c["TEXT_MUTED"], 14))

    def _toggle_details(self):
        if not self._details_view:
            return
        self._details_expanded = not self._details_expanded
        self._details_view.setVisible(self._details_expanded)
        self._update_details_toggle_icon()
        self._sync_size()

    def _sync_size(self):
        target_w = self.MAX_WIDTH if (self._details_expanded or len(self._description) > 160) else self.DEFAULT_WIDTH
        target_w = max(self.MIN_WIDTH, min(self.MAX_WIDTH, target_w))
        self.setFixedWidth(target_w)
        # Sabit genişlikte satır kırmalı etiketlerin gerçek yüksekliğini hesapla
        if self.layout():
            self.layout().activate()
        hint_h = self.layout().heightForWidth(target_w) if self.layout() and self.layout().hasHeightForWidth() else self.sizeHint().height()
        if hint_h <= 0:
            hint_h = self.sizeHint().height()
        self.setFixedHeight(hint_h)

    def _on_action(self, key: str, is_cancel: bool):
        self._result_key = key
        if is_cancel:
            self.reject()
        else:
            self.accept()

    def showEvent(self, event):
        super().showEvent(event)
        target_btn = self._buttons.get(self._default_key)
        if target_btn is not None:
            target_btn.setFocus(Qt.FocusReason.PopupFocusReason)

    def keyPressEvent(self, event: QKeyEvent):
        if event.key() == Qt.Key.Key_Escape:
            self._result_key = self._cancel_key
            self.reject()
            return
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            focused = self.focusWidget()
            if isinstance(focused, QPushButton) and focused in self._buttons.values():
                focused.click()
                return
            default_btn = self._buttons.get(self._default_key)
            if default_btn is not None:
                default_btn.click()
                return
        super().keyPressEvent(event)

    # ═══════════════════════════════════════════════════════════
    # YARDIMCI STATİK ÇAĞRILAR
    # ═══════════════════════════════════════════════════════════

    @classmethod
    def info(
        cls,
        parent: Optional[QWidget],
        title: str,
        message: str,
        description: str = "",
        *,
        ok_label: str = "Tamam",
        details: str = "",
    ) -> None:
        dlg = cls(
            parent,
            title=title,
            message=message,
            description=description,
            kind="info",
            actions=[DialogAction(key="ok", label=ok_label, primary=True, is_cancel=True)],
            default_key="ok",
            details=details,
        )
        dlg.exec()

    @classmethod
    def warning(
        cls,
        parent: Optional[QWidget],
        title: str,
        message: str,
        description: str = "",
        *,
        ok_label: str = "Tamam",
        details: str = "",
    ) -> None:
        dlg = cls(
            parent,
            title=title,
            message=message,
            description=description,
            kind="warning",
            actions=[DialogAction(key="ok", label=ok_label, primary=True, is_cancel=True)],
            default_key="ok",
            details=details,
        )
        dlg.exec()

    @classmethod
    def error(
        cls,
        parent: Optional[QWidget],
        title: str,
        message: str,
        description: str = "",
        *,
        ok_label: str = "Tamam",
        details: str = "",
    ) -> None:
        dlg = cls(
            parent,
            title=title,
            message=message,
            description=description,
            kind="error",
            actions=[DialogAction(key="ok", label=ok_label, primary=True, is_cancel=True)],
            default_key="ok",
            details=details,
        )
        dlg.exec()

    @classmethod
    def confirm(
        cls,
        parent: Optional[QWidget],
        title: str,
        message: str,
        description: str = "",
        *,
        confirm_label: str,
        cancel_label: str = "Vazgeç",
        default_to_cancel: bool = True,
        kind: str = "confirm",
        icon_name: Optional[str] = None,
    ) -> bool:
        """
        İşlem odaklı kullanıcı onayı diyaloğu.
        Varsayılan klavye odağı güvenli tarafta (Vazgeç) kalır; Esc vazgeçer.
        """
        dlg = cls(
            parent,
            title=title,
            message=message,
            description=description,
            kind=kind,
            actions=[
                DialogAction(key="cancel", label=cancel_label, primary=False, is_cancel=True),
                DialogAction(key="confirm", label=confirm_label, primary=True, is_cancel=False),
            ],
            default_key="cancel" if default_to_cancel else "confirm",
            icon_name=icon_name,
        )
        dlg.exec()
        return dlg.result_key == "confirm"

    @classmethod
    def custom(
        cls,
        parent: Optional[QWidget],
        *,
        title: str,
        message: str,
        description: str = "",
        kind: str = "info",
        actions: list[DialogAction],
        default_key: Optional[str] = None,
        details: str = "",
        icon_name: Optional[str] = None,
    ) -> Optional[str]:
        dlg = cls(
            parent,
            title=title,
            message=message,
            description=description,
            kind=kind,
            actions=actions,
            default_key=default_key,
            details=details,
            icon_name=icon_name,
        )
        dlg.exec()
        return dlg.result_key
