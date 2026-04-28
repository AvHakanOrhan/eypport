from PIL import Image
import os

def apply_gavel_icon():
    source = r'C:\Users\Baskan\.gemini\antigravity\brain\dcb82290-9266-4bd8-a558-cf727a3a200f\alt_5_gavel_tech_1777378812251.png'
    target_png = r'c:\YAZILIM\EypPort\assets\app_icon.png'
    target_system_png = r'c:\YAZILIM\EypPort\assets\app_icon_system.png'
    target_ico = r'c:\YAZILIM\EypPort\assets\app_icon.ico'
    
    if not os.path.exists(source):
        return

    try:
        img = Image.open(source).convert("RGBA")
        
        # 1. Şeffaflaştırma (Beyaz arka planı temizleme)
        datas = img.getdata()
        newData = []
        for item in datas:
            # Beyaza çok yakın pikselleri şeffaf yap
            if item[0] > 240 and item[1] > 240 and item[2] > 240:
                newData.append((255, 255, 255, 0))
            else:
                newData.append(item)
        img.putdata(newData)
        
        # 2. Figürü bul ve otomatik kırp (Boşlukları at)
        alpha = img.getchannel('A')
        bbox = alpha.getbbox()
        if bbox:
            cropped = img.crop(bbox)
            w, h = cropped.size
            new_size = max(w, h)
            final_img = Image.new("RGBA", (new_size, new_size), (255, 255, 255, 0))
            final_img.paste(cropped, ((new_size - w) // 2, (new_size - h) // 2))
            
            # 3. Dosyaları kaydet
            # UI PNG (Geniş boşluklu, zarif duruş için)
            ui_padding = int(new_size * 0.15)
            ui_final = Image.new("RGBA", (new_size + 2*ui_padding, new_size + 2*ui_padding), (255, 255, 255, 0))
            ui_final.paste(final_img, (ui_padding, ui_padding))
            ui_final.save(target_png, "PNG")
            
            # Taskbar PNG (Tam dolu, büyük görünme için)
            final_img.save(target_system_png, "PNG")
            
            # ICO
            icon_sizes = [(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)]
            final_img.save(target_ico, format='ICO', sizes=icon_sizes)
            
            print("Hukuk temalı yeni ikon başarıyla hazırlandı ve sisteme entegre edildi.")
    except Exception as e:
        print(f"Hata: {e}")

if __name__ == "__main__":
    apply_gavel_icon()
