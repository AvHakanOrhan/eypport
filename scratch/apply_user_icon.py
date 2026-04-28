from PIL import Image
import os

def fix_icon_perfect_balance():
    icon_path = r'c:\YAZILIM\EypPort\assets\app_icon.png'
    output_ico = r'c:\YAZILIM\EypPort\assets\app_icon.ico'
    output_system_png = r'c:\YAZILIM\EypPort\assets\app_icon_system.png'
    
    if not os.path.exists(icon_path):
        return

    img = Image.open(icon_path).convert("RGBA")
    w, h = img.size
    
    # %18 oranında kırpma (Kesilmeyi önlemek için daha güvenli bir sınır)
    # Figürün büyük kalmasını sağlarken kenarlara değmesini engeller.
    crop_val = 0.18
    
    left = int(w * crop_val)
    top = int(h * (crop_val - 0.04)) # Kemerin tepesi kesilmesin diye üstten daha az kırpıyoruz
    right = int(w * (1 - crop_val))
    bottom = int(h * (1 - crop_val + 0.05)) # Alttan gölgeleri dengelemek için hafif pay
    
    cropped = img.crop((left, top, right, bottom))
    
    # Kare formata getir (padding ile merkeze al)
    final_size = max(cropped.size)
    new_img = Image.new("RGBA", (final_size, final_size), (255, 255, 255, 0))
    new_img.paste(cropped, ((final_size - cropped.size[0]) // 2, (final_size - cropped.size[1]) // 2))

    # ICO ve PNG olarak kaydet
    icon_sizes = [(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)]
    new_img.save(output_ico, format='ICO', sizes=icon_sizes)
    new_img.save(output_system_png, "PNG")
    
    print("Dengeli ve kesilmeyen yeni ikon oluşturuldu (%18 crop).")

if __name__ == "__main__":
    fix_icon_perfect_balance()
