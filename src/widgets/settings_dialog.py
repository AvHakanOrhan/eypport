"""
settings_dialog.py — Uygulama Ayarları Diyaloğu

Hakkında, Ayarlar ve Lisans sekmelerinden oluşur.
Windows Kayıt Defteri (Registry) işlemlerini yönetir.
"""

import sys
import os
import subprocess
from pathlib import Path
from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QTabWidget, 
    QLabel, QPushButton, QCheckBox, QTextEdit, 
    QWidget, QFrame, QMessageBox, QSpacerItem, QSizePolicy
)
from PySide6.QtCore import Qt, QSize, QUrl
from PySide6.QtGui import QFont, QIcon, QPixmap, QDesktopServices

from ..utils.lucide_icons import get_icon, get_pixmap
from ..utils.paths import assets_dir

class SettingsDialog(QDialog):
    """Sekmeli Ayarlar ve Hakkında diyaloğu."""
    
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Ayarlar")
        self.setFixedSize(650, 620) 
        self._setup_ui()
        
    def _setup_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        
        # ── Sekme Yapısı ──
        self.tabs = QTabWidget()
        self.tabs.setObjectName("settingsTabs")
        self.tabs.setStyleSheet("""
            QTabWidget::pane {
                border-top: 1px solid #E5E7EB;
                background-color: #FFFFFF;
            }
            QTabBar::tab {
                background: #F9FAFB;
                border: 1px solid #E5E7EB;
                border-bottom: none;
                padding: 6px 16px;
                margin-right: 2px;
                border-top-left-radius: 6px;
                border-top-right-radius: 6px;
                color: #6B7280;
                font-size: 12px;
                font-weight: 600;
                min-width: 90px;
            }
            QTabBar::tab:selected {
                background: #FFFFFF;
                color: #3B82F6;
                border-bottom: 2px solid #FFFFFF;
                margin-bottom: -1px;
            }
            QTabBar::tab:hover:!selected {
                background: #F3F4F6;
                color: #374151;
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
        home_logo_path = assets_dir() / "home_logo.png"
        app_icon_path = assets_dir() / "app_icon.png"
        icon_path = str(home_logo_path if home_logo_path.exists() else app_icon_path)
        
        pix = QPixmap(icon_path)
        if not pix.isNull():
            logo.setPixmap(pix.scaled(160, 160, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))
        layout.addWidget(logo, alignment=Qt.AlignmentFlag.AlignCenter)
        
        # Başlık ve Versiyon
        title = QLabel("EypPort v1.0")
        title.setStyleSheet("font-size: 32px; font-weight: 800; color: #1F2937; margin-top: 10px;")
        layout.addWidget(title, alignment=Qt.AlignmentFlag.AlignCenter)
        
        desc = QLabel("E-Yazışma Paketi (.eyp), KEP (.eml) ve UYAP (.udf)\ndosyalarını görüntüleme ve doğrulama aracı.")
        desc.setAlignment(Qt.AlignmentFlag.AlignCenter)
        desc.setStyleSheet("color: #6B7280; font-size: 16px; line-height: 1.5; margin-top: 5px;")
        layout.addWidget(desc, alignment=Qt.AlignmentFlag.AlignCenter)
        
        # Link Butonu
        link_btn = QPushButton("www.baroport.com")
        link_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        link_btn.setFixedWidth(240)
        link_btn.setFixedHeight(44)
        link_btn.setStyleSheet("""
            QPushButton {
                background-color: #EFF6FF;
                color: #2563EB;
                border-radius: 22px;
                font-size: 15px;
                font-weight: 600;
                border: none;
            }
            QPushButton:hover {
                background-color: #DBEAFE;
            }
        """)
        link_btn.clicked.connect(lambda: QDesktopServices.openUrl(QUrl("https://www.baroport.com")))
        layout.addWidget(link_btn, alignment=Qt.AlignmentFlag.AlignCenter)
        
        layout.addStretch()
        
        footer = QLabel("© 2026 Copyright Av. Hakan Orhan")
        footer.setStyleSheet("color: #9CA3AF; font-size: 13px;")
        layout.addWidget(footer, alignment=Qt.AlignmentFlag.AlignCenter)
        
        return tab
        
    def _create_settings_tab(self) -> QWidget:
        tab = QWidget()
        tab.setStyleSheet("background-color: #FFFFFF;")
        layout = QVBoxLayout(tab)
        layout.setContentsMargins(30, 30, 30, 30)
        layout.setSpacing(15)
        
        # 1. Başlık: Windows Entegrasyonu
        title_label = QLabel("Windows Entegrasyonu")
        title_label.setStyleSheet("""
            font-size: 24px; 
            font-weight: 800; 
            color: #1F2937; 
            margin-bottom: 10px;
            font-family: 'Segoe UI', system-ui, sans-serif;
        """)
        layout.addWidget(title_label)
        
        # Stil tanımları
        checkbox_style = """
            QCheckBox {
                spacing: 12px;
                font-size: 15px;
                color: #374151;
                padding: 10px 15px;
                min-height: 48px;
                background: #F9FAFB;
                border-radius: 10px;
                border: 1px solid #F3F4F6;
            }
            QCheckBox::indicator {
                width: 22px;
                height: 22px;
                border-radius: 6px;
                border: 2px solid #D1D5DB;
                background: white;
            }
            QCheckBox::indicator:checked {
                background-color: #3B82F6;
                border-color: #3B82F6;
                image: url("data:image/svg+xml;base64,PHN2ZyB4bWxucz0iaHR0cDovL3d3dy53My5vcmcvMjAwMC9zdmciIHdpZHRoPSIyNCIgaGVpZ2h0PSIyNCIgdmlld0JveD0iMCAwIDI0IDI0IiBmaWxsPSJub25lIiBzdHJva2U9IndoaXRlIiBzdHJva2Utd2lkdGg9IjMiIHN0cm9rZS1saW5lY2FwPSJyb3VuZCIgc3Ryb2tlLWxpbmVqb2luPSJyb3VuZCI+PHBvbHlsaW5lIHBvaW50cz0iMjAgNiA5IDE3IDQgMTIiPjwvcG9seWxpbmU+PC9zdmc+");
            }
            QCheckBox::indicator:checked:after {
                /* Purely decorative since QSS indicator:checked works differently */
            }
            QCheckBox:hover {
                background: #F3F4F6;
                border-color: #E5E7EB;
            }
        """
        # (Alternatif: QCheckBox için daha iyi bir ikon seti veya çizim)
        
        # Checkboxlar
        self.cb_assoc_eyp = QCheckBox("EYP Dosyalarını İlişkilendir (.eyp)")
        self.cb_assoc_eyp.setStyleSheet(checkbox_style)
        self.cb_assoc_eyp.setCursor(Qt.CursorShape.PointingHandCursor)
        layout.addWidget(self.cb_assoc_eyp)

        self.cb_assoc_eml = QCheckBox("KEP Dosyalarını İlişkilendir (.eml)")
        self.cb_assoc_eml.setStyleSheet(checkbox_style)
        self.cb_assoc_eml.setCursor(Qt.CursorShape.PointingHandCursor)
        layout.addWidget(self.cb_assoc_eml)

        self.cb_assoc_imz = QCheckBox("IMZ Dosyalarını İlişkilendir (.imz)")
        self.cb_assoc_imz.setStyleSheet(checkbox_style)
        self.cb_assoc_imz.setCursor(Qt.CursorShape.PointingHandCursor)
        layout.addWidget(self.cb_assoc_imz)
        
        self.cb_context_menu = QCheckBox("Sağ tık menüsüne 'EypPort ile aç' seçeneğini ekle")
        self.cb_context_menu.setStyleSheet(checkbox_style)
        self.cb_context_menu.setCursor(Qt.CursorShape.PointingHandCursor)
        layout.addWidget(self.cb_context_menu)
        
        layout.addSpacing(15)
        
        layout.addSpacing(10)
        
        # 2. Ana Buton: Ayarları Uygula ve Kaydet
        self.apply_btn = QPushButton("Ayarları Uygula ve Kaydet")
        self.apply_btn.setFixedHeight(46)
        self.apply_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.apply_btn.setStyleSheet("""
            QPushButton {
                background-color: #3B82F6;
                color: white;
                font-size: 15px;
                font-weight: 600;
                border-radius: 10px;
                border: none;
            }
            QPushButton:hover {
                background-color: #2563EB;
            }
            QPushButton:pressed {
                background-color: #1D4ED8;
            }
        """)
        self.apply_btn.clicked.connect(self._apply_registry_settings)
        layout.addWidget(self.apply_btn)
        
        layout.addSpacing(10)
        
        # 4. İkincil Buton: Windows Varsayılan Uygulama Ayarları
        self.windows_settings_btn = QPushButton("Windows Varsayılan Uygulama Ayarlarını Aç...")
        self.windows_settings_btn.setFixedHeight(46)
        self.windows_settings_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.windows_settings_btn.setStyleSheet("""
            QPushButton {
                background-color: white;
                color: #374151;
                font-size: 14px;
                font-weight: 500;
                border-radius: 8px;
                border: 1px solid #D1D5DB;
            }
            QPushButton:hover {
                background-color: #F9FAFB;
                border-color: #9CA3AF;
            }
        """)
        self.windows_settings_btn.clicked.connect(self._open_windows_defaults)
        layout.addWidget(self.windows_settings_btn)
        
        layout.addSpacing(20) # En alta ekstra boşluk
        
        layout.addStretch()
        return tab

    def _open_windows_defaults(self):
        """Windows Varsayılan Uygulama ayarlarını açar."""
        try:
            os.startfile("ms-settings:defaultapps")
        except Exception as e:
            QMessageBox.warning(self, "Hata", f"Windows ayarları açılamadı: {e}")
        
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
        c_layout.setSpacing(15)
        
        sections = [
            ("1. Temel Özellikler ve Kullanım", [
                ("EypPort ne yapar?", 
                 "EypPort; UYAP ve UETS (Ulusal Elektronik Tebligat Sistemi) üzerinden iletilen .eyp ve .eml uzantılı elektronik yazışma paketlerini açmanıza, görüntülemenize, içeriklerini dışa aktarmanıza ve yazdırmanıza olanak tanıyan profesyonel bir görüntüleyici yazılımdır."),
                
                ("UYAP ve UETS dosyalarını nasıl açabilirim?", 
                 "Dosyalarınızı görüntülemek için iki pratik yöntem kullanabilirsiniz:\n\n• Sürükle-Bırak: Bilgisayarınızdaki .eyp veya .eml dosyasını doğrudan programın üzerine sürükleyebilirsiniz.\n• Aç Butonu: Araç çubuğunda bulunan 'Aç' butonlarını kullanarak dosya yolunu seçebilirsiniz.\n\nİpucu: UETS üzerinden gelen tebligatları bu yöntemle arşivleyebilir, internete ihtiyaç duymadan dilediğiniz zaman inceleyebilirsiniz."),
                
                ("Birden fazla belgeyi aynı anda inceleyebilir miyim?", 
                 "Evet. EypPort sekmeli bir yapıya sahiptir. Farklı paketleri veya tebligatları yeni sekmelerde açabilir, aralarında hızlıca geçiş yaparak belgeleri kıyaslayabilirsiniz.")
            ]),
            ("2. Belge Yönetimi ve Düzenleme", [
                ("UDF belgelerini düzenleyebilir miyim?", 
                 "EypPort temel olarak bir 'Görüntüleyici' yazılımdır. Ancak, bir UDF belgesi üzerinde değişiklik yapmanız gerekirse, sağ paneldeki 'Uyap Editör ile Aç' butonuna tıklayarak belgeyi doğrudan UYAP Editör'de düzenleme modunda açabilirsiniz."),
                
                ("'Dışa Aktar' butonu ne işe yarar?", 
                 "Bu özellik, kapalı bir paket (.eyp veya .eml) içerisindeki tüm dokümanları ve ekleri (ekli PDF’ler, resimler, üst yazılar vb.) topluca seçtiğiniz bir klasöre çıkartır. Böylece paket içeriğini bağımsız dosyalar olarak kaydedebilir veya paylaşabilirsiniz."),
                
                ("Belgeleri yazdırabilir miyim?", 
                 "Görüntülediğiniz her türlü belgeyi (UDF, PDF, Resim veya XML) araç çubuğundaki Yazdır butonuna tıklayarak veya Ctrl+P klavye kısayolunu kullanarak doğrudan yazıcınıza gönderebilirsiniz.")
            ]),
            ("3. İpuçları ve Gelişmiş Özellikler", [
                ("Windows sağ tık menüsüne EypPort'u nasıl eklerim?", 
                 "Dosyalarınızı daha hızlı açmak için Ayarlar sekmesinden 'Sağ Tık Menüsüne Ekle' seçeneğini aktif edebilirsiniz. Bu sayede Windows Gezgini'nde herhangi bir .eyp veya .eml dosyasına sağ tıklayıp 'EypPort ile Aç' diyerek anında görüntüleme yapabilirsiniz."),
                
                ("Belge ID ve sayı bilgilerini nasıl kopyalayabilirim?", 
                 "Sol panelde yer alan Belge ID veya Sayı numarasının hemen yanındaki küçük 'Kopyala' ikonuna tıklayarak bu bilgileri anında panoya alabilirsiniz. Bu işlem, bilgileri UYAP veya DYS gibi sistemlere manuel yazma zahmetinden sizi kurtarır."),
                
                ("Çoklu alıcı listesini nasıl görebilirim?", 
                 "Eğer bir paket birden fazla kuruma veya kişiye gönderilmişse, Alıcı kısmındaki '+X alıcı daha' bağlantısına tıklayarak tüm dağıtım listesini ayrı bir pencerede detaylı olarak inceleyebilirsiniz.")
            ])
        ]
        
        for section_title, items in sections:
            # Bölüm Başlığı
            s_label = QLabel(section_title)
            s_label.setStyleSheet("font-weight: bold; color: #2563EB; font-size: 15px; margin-top: 10px;")
            c_layout.addWidget(s_label)
            
            for question, answer in items:
                q_label = QLabel(question)
                q_label.setStyleSheet("font-weight: bold; color: #1E293B; font-size: 13px; margin-top: 5px;")
                q_label.setWordWrap(True)
                c_layout.addWidget(q_label)
                
                a_label = QLabel(answer)
                a_label.setStyleSheet("color: #475569; font-size: 12px; line-height: 1.5;")
                a_label.setWordWrap(True)
                c_layout.addWidget(a_label)
                
            # Bölüm sonu ayırıcı
            line = QFrame()
            line.setFrameShape(QFrame.Shape.HLine)
            line.setStyleSheet("color: #E2E8F0; margin-top: 10px;")
            c_layout.addWidget(line)
            
        c_layout.addStretch()
        scroll.setWidget(content)
        layout.addWidget(scroll)
        
        return tab

    def _create_license_tab(self) -> QWidget:
        from PySide6.QtWidgets import QTextBrowser
        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.setContentsMargins(10, 10, 10, 10)
        
        license_view = QTextBrowser()
        license_view.setReadOnly(True)
        license_view.setOpenExternalLinks(True)
        from PySide6.QtGui import QFont
        license_view.setFont(QFont("Segoe UI", 10))
        license_view.setStyleSheet("""
            QTextBrowser {
                background-color: #FFFFFF; 
                color: #000000;
                border: 1px solid #E2E8F0; 
                border-radius: 4px; 
                padding: 15px;
                font-size: 13px;
            }
        """)
        # Tüm alt metinlerin siyah olmasını garanti altına alalım
        license_view.document().setDefaultStyleSheet("h1, h2, h3, h4, h5, h6, p, li { color: #000000; }")
        
        # Dosya yollarını belirle
        current_dir = os.path.dirname(os.path.abspath(__file__))
        base_dir = os.path.abspath(os.path.join(current_dir, "..", ".."))
        md_path = os.path.join(base_dir, "LICENSE.md")
        txt_path = os.path.join(base_dir, "LICENSE.txt")
        
        content_loaded = False
        
        # 1. Markdown yüklemeyi dene
        if os.path.exists(md_path):
            try:
                with open(md_path, "r", encoding="utf-8") as f:
                    content = f.read()
                    if content.strip():
                        license_view.setMarkdown(content)
                        content_loaded = True
            except Exception:
                pass
                
        # 2. Markdown başarısızsa TXT dene
        if not content_loaded and os.path.exists(txt_path):
            try:
                with open(txt_path, "r", encoding="utf-8") as f:
                    license_view.setPlainText(f.read())
                    content_loaded = True
            except Exception:
                pass
        
        # 3. Hiçbiri yoksa uyarı ver
        if not content_loaded:
            license_view.setPlainText("Lisans sözleşmesi dosyası (LICENSE.md veya LICENSE.txt) bulunamadı.")
            
        layout.addWidget(license_view)
        return tab

    def _apply_registry_settings(self):
        """Windows Kayıt Defteri işlemlerini gerçekleştirir."""
        if sys.platform != "win32":
            msg = QMessageBox(self)
            msg.setWindowTitle("Uyarı")
            msg.setText("Bu özellik sadece Windows işletim sisteminde çalışır.")
            msg.setIcon(QMessageBox.Icon.Warning)
            msg.addButton("Tamam", QMessageBox.ButtonRole.AcceptRole)
            msg.exec()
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
                
            msg = QMessageBox(self)
            msg.setWindowTitle("Başarılı")
            msg.setText("Sistem ayarları başarıyla güncellendi.")
            msg.setIcon(QMessageBox.Icon.Information)
            msg.addButton("Tamam", QMessageBox.ButtonRole.AcceptRole)
            msg.exec()
        except Exception as e:
            msg = QMessageBox(self)
            msg.setWindowTitle("Hata")
            msg.setText(f"Ayarlar uygulanırken bir hata oluştu:\n{str(e)}")
            msg.setIcon(QMessageBox.Icon.Critical)
            msg.addButton("Tamam", QMessageBox.ButtonRole.AcceptRole)
            msg.exec()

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
        
        icon_path = str(assets_dir() / "app_icon.ico")
        if not os.path.exists(icon_path):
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
            
            icon_path = str(assets_dir() / "app_icon.ico")
            if not os.path.exists(icon_path):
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
