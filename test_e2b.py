import os
from dotenv import load_dotenv
from e2b_code_interpreter import Sandbox

# API anahtarını .env dosyasından güvenli şekilde yüklüyoruz
load_dotenv()

if not os.getenv("E2B_API_KEY"):
    raise RuntimeError("E2B_API_KEY .env dosyasında bulunamadı!")

print("☁️ E2B Bulut Sandbox hazırlanıyor... (Saniyeler içinde açılacak)")

# Sanki yapay zeka yazmış gibi basit bir test kodu
yapay_zeka_kodu = """
def topla(a, b):
    return a + b

print(f"Test Sonucu: 5 + 3 = {topla(5, 3)}")
print("Bu kod benim bilgisayarımda degil, buluttaki E2B Sandbox'ında calisti!")
"""

try:
    # İŞTE DEĞİŞEN SATIR BURASI: Sandbox.create() kullanıyoruz
    with Sandbox.create() as sandbox:
        print("✅ Sandbox bulutta başarıyla oluşturuldu! Kod gönderiliyor...\n")
        
        # Kodu çalıştır
        execution = sandbox.run_code(yapay_zeka_kodu)
        
        print("--- SANDBOX ÇIKTISI ---")
        
        # Başarılı çıktılar
        if execution.logs.stdout:
            for log in execution.logs.stdout:
                print(log)
                
        # Hata çıktıları
        if execution.logs.stderr:
            for log in execution.logs.stderr:
                print(f"HATA: {log}")
                
        print("-----------------------")

except Exception as e:
    print(f"E2B ile iletişim kurulamadı. Hata: {e}")