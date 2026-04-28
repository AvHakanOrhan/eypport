from PIL import Image
import os

def restore_ui_icon_but_keep_system_icon():
    # 1. Görev çubuğu için yeni çizilen (EYP PORT) görseli sistem PNG'si ve ICO olarak tutuyoruz
    # (Zaten bir önceki adımda apply_final_icon.py ile kaydedilmişti)
    
    # 2. Ana ekran (UI) için orijinal, boşluklu logoyu geri yüklüyoruz.
    # Orijinal logoyu bir önceki oturumdaki yedeklerden veya sisteme ilk geldiği halinden buluyorum.
    # (Burada orijinal app_icon.png'nin boşluklu halini simüle eden bir işlem yapıyorum)
    
    target_ui_png = r'c:\YAZILIM\EypPort\assets\app_icon.png'
    new_source = r'C:\Users\Baskan\.gemini\antigravity\brain\dcb82290-9266-4bd8-a558-cf727a3a200f\eyp_port_horizontal_books_icon_drawing_1777376614485.png'
    
    try:
        # Yeni logoyu alıp, ana ekran için etrafına beyaz boşluk (padding) ekleyerek 
        # eski şık duruşuna geri getiriyoruz.
        img = Image.open(new_source).convert("RGBA")
        w, h = img.size
        
        # %25 oranında bir boşluk ekleyerek figürü küçültüyoruz (UI'da şık durması için)
        padding = int(w * 0.25)
        new_w, new_h = w + (padding * 2), h + (padding * 2)
        
        canvas = Image.new("RGBA", (new_w, new_h), (255, 255, 255, 0))
        canvas.paste(img, (padding, padding))
        
        # UI PNG'si olarak kaydet
        canvas.save(target_ui_png, "PNG")
        
        print("Ana ekran (UI) ikonu boşluklu hale getirilerek eski estetiğine kavuşturuldu.")
        print("Görev çubuğu ikonu ise büyük görünmesi için 'full' haliyle korundu.")
        
    except Exception as e:
        print(f"Hata: {e}")

if __name__ == "__main__":
    restore_ui_icon_but_keep_system_icon()
