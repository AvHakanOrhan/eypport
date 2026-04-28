from PIL import Image
import os

def fix_icon_aggressive():
    icon_path = r'c:\YAZILIM\EypPort\assets\app_icon.png'
    output_png = r'c:\YAZILIM\EypPort\assets\app_icon_system.png'
    output_ico = r'c:\YAZILIM\EypPort\assets\app_icon.ico'
    
    if not os.path.exists(icon_path):
        print("Logo bulunamadı!")
        return

    img = Image.open(icon_path).convert("RGBA")
    w, h = img.size
    
    # %22 oranında kenarları kırpıyoruz (Figürü iyice büyütmek için)
    # Bu oran figürün kenarlara değmesini sağlayacak kadar agresif
    crop_percent = 0.22
    left = int(w * crop_percent)
    top = int(h * (crop_percent - 0.02)) # Üstten biraz daha az kırpalım (kemerin tepesi için)
    right = int(w * (1 - crop_percent))
    bottom = int(h * (1 - (crop_percent - 0.05))) # Alttan biraz daha fazla kırpalım (gölgeleri atmak için)
    
    # Kırpılmış yeni görsel
    cropped_img = img.crop((left, top, right, bottom))
    
    # Sistem için PNG olarak kaydet
    cropped_img.save(output_png, "PNG")
    print(f"Agresif kırpılmış PNG kaydedildi: {output_png}")
    
    # ICO oluştur (Çoklu boyut)
    icon_sizes = [(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)]
    cropped_img.save(output_ico, format='ICO', sizes=icon_sizes)
    print(f"Büyük figürlü ICO oluşturuldu: {output_ico}")

if __name__ == "__main__":
    fix_icon_aggressive()
