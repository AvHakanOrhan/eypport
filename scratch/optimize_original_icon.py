from PIL import Image
import os

def optimize_original_for_taskbar():
    # Orijinal (gölgeli) logo
    original_path = r'c:\YAZILIM\EypPort\assets\app_icon.png'
    target_system_png = r'c:\YAZILIM\EypPort\assets\app_icon_system.png'
    target_ico = r'c:\YAZILIM\EypPort\assets\app_icon.ico'
    
    if not os.path.exists(original_path):
        return

    try:
        img = Image.open(original_path).convert("RGBA")
        w, h = img.size
        
        # Gölgeleri kesmeden sadece %10 oranında çok hafif bir yakınlaştırma.
        # Bu, görev çubuğundaki 'küçük' algısını kıracak ama 'duruşu' bozmayacaktır.
        crop_val = 0.10
        
        left = int(w * crop_val)
        top = int(h * crop_val)
        right = int(w * (1 - crop_val))
        bottom = int(h * (1 - crop_val))
        
        cropped = img.crop((left, top, right, bottom))
        
        # Sistem dosyaları olarak kaydet
        cropped.save(target_system_png, "PNG")
        
        icon_sizes = [(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)]
        cropped.save(target_ico, format='ICO', sizes=icon_sizes)
        
        print("Orijinal logo korundu, görev çubuğu için %10 optimize edilmiş kopya oluşturuldu.")
    except Exception as e:
        print(f"Hata: {e}")

if __name__ == "__main__":
    optimize_original_for_taskbar()
