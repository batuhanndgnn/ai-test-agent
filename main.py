import os
import re
import traceback
from fastapi import FastAPI, Request, HTTPException
import gitlab
from dotenv import load_dotenv
from e2b_code_interpreter import Sandbox

# 1. Ortam değişkenlerini (.env) güvenli bir şekilde yüklüyoruz
load_dotenv()

app = FastAPI()

# Token ve API anahtarlarını .env dosyasından çekiyoruz
GITLAB_URL = "https://gitlab.com"
GITLAB_TOKEN = os.getenv("GITLAB_TOKEN")
E2B_API_KEY = os.getenv("E2B_API_KEY")
# Webhook Secret: GitLab tarafında "Secret Token" alanına aynısını gireceksin.
# .env'de tanımlı değilse (henüz GitLab tarafında ayarlamadıysan) doğrulama atlanır,
# ama prod'a çıkmadan önce mutlaka .env'e WEBHOOK_SECRET ekle.
WEBHOOK_SECRET = os.getenv("WEBHOOK_SECRET")

if not GITLAB_TOKEN or not E2B_API_KEY:
    print("🚨 HATA: .env dosyasında GITLAB_TOKEN veya E2B_API_KEY eksik!")
if not WEBHOOK_SECRET:
    print("⚠️ UYARI: WEBHOOK_SECRET tanımlı değil, webhook doğrulaması ATLANACAK (sadece geliştirme için kabul edilebilir).")

gl = gitlab.Gitlab(GITLAB_URL, private_token=GITLAB_TOKEN)


# --- REDACTION: Modele göndermeden önce hassas bilgileri maskele ---
_SECRET_PATTERNS = [
    re.compile(r"(?i)(api[_-]?key\s*=\s*)[\"']?[\w\-\.]{8,}[\"']?"),
    re.compile(r"(?i)(secret\s*=\s*)[\"']?[\w\-\.]{8,}[\"']?"),
    re.compile(r"(?i)(token\s*=\s*)[\"']?[\w\-\.]{8,}[\"']?"),
    re.compile(r"(?i)(password\s*=\s*)[\"']?[\S]{4,}[\"']?"),
    re.compile(r"glpat-[\w\-\.]{10,}"),
    re.compile(r"sk-[\w\-]{10,}"),
]

def redact_secrets(text: str) -> str:
    """Diff/dosya içeriğini AI'ya göndermeden önce olası kimlik bilgilerini maskeler.
    Basit regex tabanlı bir ilk savunma hattıdır; %100 garanti değildir ama
    en yaygın sızıntı türlerini (hardcoded key/token/password) yakalar."""
    if not text:
        return text
    redacted = text
    for pattern in _SECRET_PATTERNS:
        redacted = pattern.sub(lambda m: (m.group(1) if m.groups() else "") + "[REDACTED]", redacted)
    return redacted

# --- AKILLI MOCK AI FONKSİYONU (DÖNGÜYÜ SİMÜLE EDER) ---
# NOT: Gerçek API bağlandığında bu fonksiyonun GÖVDESİNİ bir LLM çağrısıyla
# değiştireceksin, ama imzası (diff_text, dosya_icerigi, son_hata, deneme_sayisi)
# ve "son_hata'yı gerçekten okuma" davranışı AYNEN KALACAK. Yani şu an burada
# kurduğumuz akış zaten prod-ready; sadece içini LLM çağrısıyla dolduracaksın.
def mock_ai_generate_test(diff_text, dosya_icerigi, son_hata="", deneme_sayisi=1):
    if deneme_sayisi == 1:
        print("🧠 Mock AI (Deneme 1): Kasıtlı olarak HATALI bir kod üretiyorum (Self-Healing testi için)...")
        return "def test_hata():\n    print(olmayan_sihirli_degisken)\n\ntest_hata()"

    # Context-aware düzeltme: son_hata'yı GERÇEKTEN okuyup ona göre karar veriyoruz.
    # Gerçek LLM'e geçince buradaki if/else bloğu, "son_hata'yı prompt'a ekle" satırına dönüşecek.
    if "olmayan_sihirli_degisken" in son_hata:
        print(f"🧠 Mock AI (Deneme {deneme_sayisi}): Önceki hatayı okudum -> '{son_hata.strip()[:80]}'. Tanımsız değişken sorununu düzeltip kararlı sürümü üretiyorum...")
        return "def topla(a, b):\n    return a + b\n\nprint(f'Otonom Test Sonucu: 5 + 3 = {topla(5, 3)}')"

    print(f"🧠 Mock AI (Deneme {deneme_sayisi}): Bilinmeyen bir hata tipiyle karşılaştım, genel bir güvenli sürüm üretiyorum...")
    return "def topla(a, b):\n    return a + b\n\nprint(f'Otonom Test Sonucu (genel): {topla(1, 1)}')"
# -----------------------------------------------------

@app.post("/webhook")
async def gitlab_webhook(request: Request):
    # 0. Webhook Secret Doğrulaması: GitLab'ın gönderdiği X-Gitlab-Token header'ını
    # kendi WEBHOOK_SECRET'imizle karşılaştırıyoruz. Bu olmadan herkes bu endpoint'e
    # sahte push payload'ı atabilir.
    if WEBHOOK_SECRET:
        incoming_token = request.headers.get("X-Gitlab-Token")
        if incoming_token != WEBHOOK_SECRET:
            print("🚫 Reddedildi: Geçersiz veya eksik X-Gitlab-Token header'ı.")
            raise HTTPException(status_code=401, detail="Invalid webhook token")

    payload = await request.json()
    
    if payload.get("object_kind") == "push":
        project_id = payload["project"]["id"]
        commit_sha = payload.get("checkout_sha") 
        
        # 2. Guard Clause: Boş branch tetiklenmelerinde sistemin çökmesini engelliyoruz
        if not commit_sha:
            print("⚠️ Uyarı: checkout_sha bulunamadı (Branch silinmiş olabilir). İşlem sonlandırıldı.")
            return {"status": "ignored"}
            
        print("\n=== 🚀 OTONOM AJAN DEVREDE ===")
        print(f"Proje ID: {project_id} | Commit: {commit_sha}")
        
        try:
            project = gl.projects.get(project_id)
            commit = project.commits.get(commit_sha)
            diffs = commit.diff()
            
            diff_text = ""
            dosya_icerikleri = ""
            
            for diff in diffs:
                dosya_yolu = diff['new_path']
                diff_text += f"Dosya: {dosya_yolu}\n{diff['diff']}\n"
                
                try:
                    dosya = project.files.get(file_path=dosya_yolu, ref=commit_sha)
                    icerik = dosya.decode().decode('utf-8')
                    dosya_icerikleri += f"\n--- {dosya_yolu} TAM İÇERİĞİ ---\n{icerik}\n"
                except Exception as file_e:
                    print(f"Dosya okunamadı ({dosya_yolu}): {file_e}")
            
            # 2.5 REDACTION: Modele gitmeden önce olası secret/credential'ları maskele
            diff_text = redact_secrets(diff_text)
            dosya_icerikleri = redact_secrets(dosya_icerikleri)

            # 3. OTONOM SELF-HEALING (KENDİ KENDİNİ İYİLEŞTİRME) DÖNGÜSÜ
            max_deneme = 3
            deneme = 0
            basarili_mi = False
            son_hata = ""
            ai_test_kodu = ""
            
            while deneme < max_deneme and not basarili_mi:
                deneme += 1
                print(f"\n🔄 [Self-Healing] Döngü {deneme}/{max_deneme} başlatılıyor...")
                
                # Sahte AI'ye durumu, kodları ve varsa son hatayı paslıyoruz
                ai_test_kodu = mock_ai_generate_test(diff_text, dosya_icerikleri, son_hata, deneme)
                
                try:
                    # Bulut Sandbox'ı (E2B) ayağa kaldırıyoruz
                    with Sandbox.create() as sandbox:
                        print("☁️ Kod E2B Bulut Sandbox'ına gönderildi, koşturuluyor...")
                        execution = sandbox.run_code(ai_test_kodu)
                        
                        # 1. KONTROL: Kod çöktü mü? (SyntaxError, NameError vb.)
                        if execution.error:
                            son_hata = f"{execution.error.name}: {execution.error.value}"
                            print(f"❌ Sandbox'ta Kod Çöktü:\n{son_hata}")
                            print("🤖 Ajan hatayı belleğe kaydetti, 2. döngüye geçiyor...")
                            
                        # 2. KONTROL: Kod çökmedi ama hata logu mu bastı? (stderr)
                        elif execution.logs.stderr:
                            son_hata = "\n".join([str(log) for log in execution.logs.stderr])
                            print(f"❌ Sandbox'ta Hata Logu Üretildi:\n{son_hata}")
                            print("🤖 Ajan hatayı belleğe kaydetti, 2. döngüye geçiyor...")
                            
                        # 3. KONTROL: Her şey pürüzsüz mü?
                        else:
                            print("✅ Sandbox Çıktısı Pürüzsüz! Test Başarıyla Tamamlandı.")
                            if execution.logs.stdout:
                                print("--- SANDBOX STDOUT ---")
                                for log in execution.logs.stdout:
                                    print(log)
                            basarili_mi = True
                            
                except Exception as e:
                    son_hata = str(e)
                    print(f"🚨 E2B Altyapı Bağlantı Hatası: {son_hata}")
            
            # 4. Sonuçları GitLab Commit Yorumlarına Otonom Raporlama
            if basarili_mi:
                yorum_metni = (
                    f"🤖 **AI Test Ajanı (Otonom Başarı Raporu):**\n"
                    f"Projeyi inceledim. Karşılaşılan hataları **{deneme}. denemede** "
                    f"kendi kendime iyileştirerek (Self-Healing), E2B bulut sandbox ortamında "
                    f"başarıyla koşan kararlı test kodunu ürettim:\n\n"
                    f"```python\n{ai_test_kodu}\n```"
                )
            else:
                yorum_metni = (
                    f"🚨 **AI Test Ajanı (Kritik Başarısızlık Raporu):**\n"
                    f"İlgili kod değişikliklerine test yazmaya çalıştım ancak {max_deneme} denemede de "
                    f"sandbox hatalarını aşamadım. Manuel müdahale gerekiyor.\n\n"
                    f"Son Alınan Hata Çıktısı:\n```text\n{son_hata}\n```"
                )
                
            commit.comments.create({'note': yorum_metni})
            print("✅ GitLab'a otonom analiz raporu başarıyla gönderildi!")
            
        except Exception as e:
            print("🚨 SİSTEMDE KRİTİK BİR HATA OLUŞTU:")
            traceback.print_exc() # Detaylı hata gösterimi
        
    return {"status": "ok"}

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)