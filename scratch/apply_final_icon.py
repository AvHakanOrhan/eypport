from PIL import Image
import os

def apply_final_icon():
    # Yeni çizilen görselin yolu
    new_icon_source = r'C:\Users\Baskan\.gemini\antigravity\brain\dcb82290-9266-4bd8-a558-cf727a3a200f\eyp_port_horizontal_books_icon_drawing_1777376614485.png'
    
    target_png = r'c:\YAZILIM\EypPort\assets\app_icon.png'
    target_system_png = r'c:\YAZILIM\EypPort\assets\app_icon_system.png'
    target_ico = r'c:\YAZILIM\EypPort\assets\app_icon.ico'
    
    if not os.path.exists(new_icon_source):
        print("Hata: Yeni ikon dosyası bulunamadı.")
        return

    try:
        img = Image.open(new_icon_source).convert("RGBA")
        
        # 1. Ana PNG olarak kaydet (UI için)
        img.save(target_png, "PNG")
        
        # 2. Sistem PNG'si olarak kaydet (Taskbar için)
        img.save(target_system_png, "PNG")
        
        # 3. ICO olarak kaydet (Sistem genelinde çoklu boyut desteği)
        icon_sizes = [(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)]
        img.save(target_ico, format='ICO', sizes=icon_sizes)
        
        print("Final ikon tüm platformlara (UI, Taskbar, ICO) başarıyla uygulandı.")
    except Exception as e:
        print(f"Hata oluştu: {e}")

if __name__ == "__main__":
    apply_final_icon()
