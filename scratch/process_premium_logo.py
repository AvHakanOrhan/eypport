from PIL import Image, ImageOps
import os

def process_ultra_premium_logo():
    source = r'C:\Users\Baskan\.gemini\antigravity\brain\dcb82290-9266-4bd8-a558-cf727a3a200f\eyp_port_ultra_premium_logo_source_1777378004910.png'
    target_png = r'c:\YAZILIM\EypPort\assets\app_icon.png'
    target_system_png = r'c:\YAZILIM\EypPort\assets\app_icon_system.png'
    target_ico = r'c:\YAZILIM\EypPort\assets\app_icon.ico'
    
    if not os.path.exists(source):
        return

    try:
        img = Image.open(source).convert("RGBA")
        
        # 1. Şeffaflaştırma işlemi (Beyaz arka planı atma)
        datas = img.getdata()
        newData = []
        for item in datas:
            # Beyaz veya beyaza çok yakın (245+) pikselleri şeffaf yap
            if item[0] > 245 and item[1] > 245 and item[2] > 245:
                newData.append((255, 255, 255, 0))
            else:
                newData.append(item)
        img.putdata(newData)
        
        # 2. Figürü bul ve otomatik kırp (Boşlukları at)
        # Sadece şeffaf olmayan kısımları (alpha > 0) bulalım
        alpha = img.getchannel('A')
        bbox = alpha.getbbox()
        if bbox:
            # Figürü tam olarak kırpalım
            cropped = img.crop(bbox)
            
            # Kare forma getirelim (Gerekliyse padding ekleyerek)
            w, h = cropped.size
            new_size = max(w, h)
            final_img = Image.new("RGBA", (new_size, new_size), (255, 255, 255, 0))
            final_img.paste(cropped, ((new_size - w) // 2, (new_size - h) // 2))
            
            # 3. Dosyaları kaydet
            # UI için biraz boşluklu hali
            ui_img = final_img.resize((1024, 1024), Image.Resampling.LANCZOS)
            ui_padding = 100
            ui_final = Image.new("RGBA", (1024 + 2*ui_padding, 1024 + 2*ui_padding), (255, 255, 255, 0))
            ui_final.paste(ui_img, (ui_padding, ui_padding))
            ui_final.save(target_png, "PNG")
            
            # Sistem (Taskbar) için tam dolu hali
            final_img.save(target_system_png, "PNG")
            
            # ICO kaydı
            icon_sizes = [(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)]
            final_img.save(target_ico, format='ICO', sizes=icon_sizes)
            
            print("Yeni ultra premium şeffaf logo başarıyla hazırlandı ve uygulandı.")
    except Exception as e:
        print(f"Hata: {e}")

if __name__ == "__main__":
    process_ultra_premium_logo()
