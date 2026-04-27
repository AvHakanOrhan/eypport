"""
settings_dialog.py — Uygulama Ayarları Diyaloğu

Hakkında, Ayarlar ve Lisans sekmelerinden oluşur.
Windows Kayıt Defteri (Registry) işlemlerini yönetir.
"""

import sys
import os
from pathlib import Path
from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QTabWidget, 
    QLabel, QPushButton, QCheckBox, QTextEdit, 
    QWidget, QFrame, QMessageBox
)
from PySide6.QtCore import Qt, QSize
from PySide6.QtGui import QFont, QIcon, QPixmap

from ..utils.lucide_icons import get_icon, get_pixmap
from ..utils.paths import assets_dir

class SettingsDialog(QDialog):
    """Sekmeli Ayarlar ve Hakkında diyaloğu."""
    
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("EypPort Ayarları")
        self.setFixedSize(650, 500) # Pencere genişletildi
        self._setup_ui()
        
    def _setup_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        
        # ── Sekme Yapısı ──
        self.tabs = QTabWidget()
        self.tabs.setObjectName("settingsTabs")
        self.tabs.setStyleSheet("""
            #settingsTabs::pane {
                border-top: 1px solid #E2E8F0;
                background-color: #FFFFFF;
            }
            #settingsTabs QTabBar::tab {
                background: #F1F5F9;
                border: 1px solid #E2E8F0;
                border-bottom: none;
                padding: 6px 16px;
                margin-top: 4px;
                margin-right: 2px;
                border-top-left-radius: 6px;
                border-top-right-radius: 6px;
                color: #64748B;
                font-size: 11px;
                font-weight: 600;
                min-width: 90px;
            }
            #settingsTabs QTabBar::tab:selected {
                background: #FFFFFF;
                color: #2563EB;
                border-top: 2px solid #2563EB;
                border-bottom: none;
                padding-bottom: 7px;
                margin-top: 2px;
            }
            #settingsTabs QTabBar::tab:hover:!selected {
                background: #F8FAFC;
                color: #1E293B;
            }
        """)
        
        self.tabs.addTab(self._create_about_tab(), "Hakkında")
        self.tabs.addTab(self._create_settings_tab(), "Ayarlar")
        self.tabs.addTab(self._create_help_tab(), "Yardım & SSS")
        self.tabs.addTab(self._create_license_tab(), "Lisans")
        
        layout.addWidget(self.tabs)
        
        # ── Alt Butonlar ──
        btn_layout = QHBoxLayout()
        btn_layout.setContentsMargins(16, 12, 16, 12)
        btn_layout.addStretch()
        
        close_btn = QPushButton("Kapat")
        close_btn.setFixedWidth(100)
        close_btn.clicked.connect(self.accept)
        btn_layout.addWidget(close_btn)
        
        layout.addLayout(btn_layout)
        
    def _create_about_tab(self) -> QWidget:
        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.setSpacing(15)
        
        # Logo
        logo = QLabel()
        icon_path = str(assets_dir() / "app_icon.png")
        pix = QPixmap(icon_path)
        if not pix.isNull():
            logo.setPixmap(pix.scaled(120, 120, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))
        layout.addWidget(logo, alignment=Qt.AlignmentFlag.AlignCenter)
        
        # Başlık ve Versiyon
        title = QLabel("EypPort v1.0")
        title.setStyleSheet("font-size: 20px; font-weight: bold; color: #1E293B;")
        layout.addWidget(title, alignment=Qt.AlignmentFlag.AlignCenter)
        
        desc = QLabel("E-Yazışma Paketi (.eyp), KEP (.eml) ve UYAP (.udf)\ndosyalarını görüntüleme ve doğrulama aracı.")
        desc.setAlignment(Qt.AlignmentFlag.AlignCenter)
        desc.setStyleSheet("color: #64748B; font-size: 13px; line-height: 1.4;")
        layout.addWidget(desc, alignment=Qt.AlignmentFlag.AlignCenter)
        
        layout.addStretch()
        
        footer = QLabel("© 2026 Copyright Av. Hakan Orhan")
        footer.setStyleSheet("color: #94A3B8; font-size: 11px;")
        layout.addWidget(footer, alignment=Qt.AlignmentFlag.AlignCenter)
        
        return tab
        
    def _create_settings_tab(self) -> QWidget:
        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(20)
        
        # 1. Grup: Windows Entegrasyonu
        group1 = QFrame()
        group1.setStyleSheet("QFrame { background: #F8FAFC; border-radius: 8px; border: 1px solid #E2E8F0; }")
        g1_layout = QVBoxLayout(group1)
        
        label1 = QLabel("Windows Entegrasyonu")
        label1.setStyleSheet("font-weight: bold; color: #334155; border: none;")
        g1_layout.addWidget(label1)
        
        self.cb_context_menu = QCheckBox("Sağ Tık Menüsüne Ekle (EypPort ile Aç)")
        self.cb_context_menu.setStyleSheet("border: none; color: #475569;")
        g1_layout.addWidget(self.cb_context_menu)
        
        # Dosya İlişkilendirme (Ayrı ayrı)
        self.cb_assoc_eyp = QCheckBox("EYP Dosyalarını İlişkilendir (.eyp)")
        self.cb_assoc_eyp.setStyleSheet("border: none; color: #475569;")
        g1_layout.addWidget(self.cb_assoc_eyp)

        self.cb_assoc_eml = QCheckBox("KEP Dosyalarını İlişkilendir (.eml)")
        self.cb_assoc_eml.setStyleSheet("border: none; color: #475569;")
        g1_layout.addWidget(self.cb_assoc_eml)

        self.cb_assoc_imz = QCheckBox("IMZ Dosyalarını İlişkilendir (.imz)")
        self.cb_assoc_imz.setStyleSheet("border: none; color: #475569;")
        g1_layout.addWidget(self.cb_assoc_imz)
        
        layout.addWidget(group1)
        
        # Uygula Butonu
        apply_btn = QPushButton("Değişiklikleri Uygula")
        apply_btn.setFixedHeight(36)
        apply_btn.setStyleSheet("""
            QPushButton {
                background-color: #2563EB;
                color: white;
                font-weight: bold;
                border-radius: 4px;
            }
            QPushButton:hover {
                background-color: #1D4ED8;
            }
        """)
        apply_btn.clicked.connect(self._apply_registry_settings)
        layout.addWidget(apply_btn)
        
        layout.addStretch()
        return tab
        
    def _create_help_tab(self) -> QWidget:
        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(15)
        
        from PySide6.QtWidgets import QScrollArea
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        
        content = QWidget()
        c_layout = QVBoxLayout(content)
        c_layout.setSpacing(18)
        
        faq_items = [
            ("EypPort'un Temel Amacı Nedir?", 
             "EypPort; UYAP ve UETS (Ulusal Elektronik Tebligat Sistemi) üzerinden gelen .eyp ve .eml uzantılı elektronik yazışma paketlerini hızlı, güvenli ve kullanıcı dostu bir arayüzle görüntülemek amacıyla geliştirilmiştir."),
            
            ("UYAP ve UETS Dosyalarını Nasıl Açabilirim?", 
             "UYAP'tan indirilen .eyp/.udf dosyalarını veya UETS'den gelen .eml uzantılı tebligat paketlerini doğrudan programa sürükleyerek veya araç çubuğundaki 'Aç' butonlarını kullanarak anında görüntüleyebilirsiniz."),
            
            ("UDF Belgelerini Düzenleyebilir miyim?", 
             "EypPort bir 'Görüntüleyici' yazılımdır. UDF belgeleri üzerinde düzenleme yapmak isterseniz, sağ paneldeki 'Uyap Editör ile Aç' butonunu kullanarak belgeyi resmi UYAP editöründe açabilirsiniz."),
            
            ("Hash Doğrulaması (Yeşil İşaret) Ne Anlama Gelir?", 
             "Bu işaret, UYAP veya UETS sisteminden gelen belgenin yolda bozulmadığını ve orijinal paket içeriğiyle tam uyumlu olduğunu gösterir. Belgenin üzerinde değişiklik yapılmadığının kanıtıdır."),
            
            ("Dışa Aktar Butonu Ne İşe Yarar?", 
             "Bu buton, kapalı bir paket (.eyp veya .eml) içindeki tüm belgeleri ve ekleri seçtiğiniz bir klasöre topluca çıkartmanızı sağlar. Böylece paket içeriğini bağımsız dosyalar olarak kaydedebilir veya paylaşabilirsiniz."),
            
            ("Birden Fazla Belgeyi Aynı Anda İnceleyebilir miyim?", 
             "Evet, EypPort sekmeli bir yapıya sahiptir. Farklı paketleri veya tebligatları yeni sekmeler olarak açabilir, aralarında hızlıca geçiş yaparak kıyaslama yapabilirsiniz.")
        ]
        
        for question, answer in faq_items:
            q_label = QLabel(question)
            q_label.setStyleSheet("font-weight: bold; color: #1E293B; font-size: 13px;")
            q_label.setWordWrap(True)
            c_layout.addWidget(q_label)
            
            a_label = QLabel(answer)
            a_label.setStyleSheet("color: #475569; font-size: 12px; line-height: 1.4;")
            a_label.setWordWrap(True)
            c_layout.addWidget(a_label)
            
            # Ayırıcı çizgi
            line = QFrame()
            line.setFrameShape(QFrame.Shape.HLine)
            line.setStyleSheet("color: #F1F5F9;")
            c_layout.addWidget(line)
            
        c_layout.addStretch()
        scroll.setWidget(content)
        layout.addWidget(scroll)
        
        return tab

    def _create_license_tab(self) -> QWidget:
        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.setContentsMargins(15, 15, 15, 15)
        
        text = QTextEdit()
        text.setReadOnly(True)
        
        # LICENSE.txt dosyasını kök dizinden oku
        license_path = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(__file__))), "LICENSE.txt")
        
        if os.path.exists(license_path):
            try:
                with open(license_path, "r", encoding="utf-8") as f:
                    content = f.read()
                    text.setPlainText(content)
            except Exception as e:
                text.setPlainText(f"Lisans dosyası okunurken hata oluştu: {str(e)}")
        else:
            # Fallback (dosya yoksa)
            text.setPlainText("Lisans dosyası (LICENSE.txt) kök dizinde bulunamadı.")
            
        layout.addWidget(text)
        
        return tab

    def _apply_registry_settings(self):
        """Windows Kayıt Defteri işlemlerini gerçekleştirir."""
        if sys.platform != "win32":
            QMessageBox.warning(self, "Uyarı", "Bu özellik sadece Windows işletim sisteminde çalışır.")
            return
            
        success = True
        try:
            if self.cb_context_menu.isChecked():
                self._add_to_context_menu()
            
            exts_to_associate = []
            if self.cb_assoc_eyp.isChecked(): exts_to_associate.append(".eyp")
            if self.cb_assoc_eml.isChecked(): exts_to_associate.append(".eml")
            if self.cb_assoc_imz.isChecked(): exts_to_associate.append(".imz")
            
            if exts_to_associate:
                self._associate_files(exts_to_associate)
                
            QMessageBox.information(self, "Başarılı", "Sistem ayarları başarıyla güncellendi.")
        except Exception as e:
            QMessageBox.critical(self, "Hata", f"Ayarlar uygulanırken bir hata oluştu:\n{str(e)}")

    def _add_to_context_menu(self):
        """Windows Sağ Tık Menüsüne 'EypPort ile Aç' ekler."""
        import winreg
        
        # Python yolu ve script yolu
        python_exe = sys.executable
        script_path = os.path.abspath(sys.argv[0])
        
        if script_path.endswith('.py'):
             command = f'"{python_exe}" "{script_path}" "%1"'
        else:
             command = f'"{script_path}" "%1"'
             
        # Tüm dosyalar (*) için sağ tık menüsü (EYP/UDF/EML hepsini kapsar)
        # Ama kullanıcı sadece eyp için isteyebilir? 
        # Genelde bu tip araçlar shell extension olarak eklenir.
        self._set_reg_key(winreg.HKEY_CLASSES_ROOT, r"*\shell\EypPort\command", "", command)
        self._set_reg_key(winreg.HKEY_CLASSES_ROOT, r"*\shell\EypPort", "", "EypPort ile Aç")
        
        icon_path = str(assets_dir() / "app_icon.png")
        if os.path.exists(icon_path):
             self._set_reg_key(winreg.HKEY_CLASSES_ROOT, r"*\shell\EypPort", "Icon", icon_path)

    def _associate_files(self, exts: list[str]):
        """Dosya uzantılarını EypPort ile ilişkilendirir."""
        import winreg
        
        python_exe = sys.executable
        script_path = os.path.abspath(sys.argv[0])
        if script_path.endswith('.py'):
             command = f'"{python_exe}" "{script_path}" "%1"'
        else:
             command = f'"{script_path}" "%1"'
             
        for ext in exts:
            # 1. Uzantıyı uygulama kimliğine bağla
            app_name = f"EypPort{ext.replace('.', '_')}"
            self._set_reg_key(winreg.HKEY_CLASSES_ROOT, ext, "", app_name)
            
            # 2. Uygulama kimliğini komutla tanımla
            self._set_reg_key(winreg.HKEY_CLASSES_ROOT, f"{app_name}\\shell\\open\\command", "", command)
            self._set_reg_key(winreg.HKEY_CLASSES_ROOT, f"{app_name}", "", f"EypPort {ext.upper()[1:]} Belgesi")
            
            icon_path = str(assets_dir() / "app_icon.png")
            if os.path.exists(icon_path):
                self._set_reg_key(winreg.HKEY_CLASSES_ROOT, f"{app_name}\\DefaultIcon", "", icon_path)

    def _set_reg_key(self, root, path, name, value):
        import winreg
        try:
            key = winreg.CreateKey(root, path)
            winreg.SetValueEx(key, name, 0, winreg.REG_SZ, value)
            winreg.CloseKey(key)
        except PermissionError:
            raise Exception("Kayıt defterine yazmak için yönetici hakları gerekebilir.")
