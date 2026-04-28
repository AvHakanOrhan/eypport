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
