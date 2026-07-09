import os
import re
import logging
from typing import Optional

from fastapi import FastAPI, Request, HTTPException, BackgroundTasks
from pydantic import BaseModel
import gitlab
from dotenv import load_dotenv
from e2b_code_interpreter import Sandbox

# 1. Ortam değişkenlerini (.env) güvenli bir şekilde yüklüyoruz
load_dotenv()

# --- LOGGING: print() yerine standart logging kütüphanesi ---
# Prod'da bu handler'a bir dosya veya harici bir servis (Sentry, CloudWatch,
# Datadog vb.) eklenmeli. Şimdilik konsola, zaman damgalı ve seviyeli basıyoruz.
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s",
)
logger = logging.getLogger("ai_test_agent")

app = FastAPI()

# Token ve API anahtarlarını .env dosyasından çekiyoruz
GITLAB_URL = "https://gitlab.com"
GITLAB_TOKEN = os.getenv("GITLAB_TOKEN")
E2B_API_KEY = os.getenv("E2B_API_KEY")
# Webhook Secret: GitLab tarafında "Secret Token" alanına aynısını gireceksin.
WEBHOOK_SECRET = os.getenv("WEBHOOK_SECRET")

if not GITLAB_TOKEN or not E2B_API_KEY:
    logger.error("GITLAB_TOKEN veya E2B_API_KEY .env dosyasında eksik!")
if not WEBHOOK_SECRET:
    logger.warning("WEBHOOK_SECRET tanımlı değil, webhook doğrulaması ATLANACAK (sadece geliştirme için kabul edilebilir).")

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


# --- PYDANTIC: GitLab push webhook payload'ının minimal şeması ---
# Ham dict + payload["project"]["id"] yerine FastAPI'nin otomatik doğrulamasını
# kullanıyoruz. Yapı beklenenden farklıysa (KeyError yerine) FastAPI otomatik
# olarak 422 Unprocessable Entity döner -- kod hiç çalışmadan, net bir hatayla.
class ProjectInfo(BaseModel):
    id: int

class GitLabPushPayload(BaseModel):
    object_kind: str
    checkout_sha: Optional[str] = None
    project: ProjectInfo


# --- AKILLI MOCK AI FONKSİYONU (DÖNGÜYÜ SİMÜLE EDER) ---
# NOT: Gerçek API bağlandığında bu fonksiyonun GÖVDESİNİ bir LLM çağrısıyla
# değiştireceksin, ama imzası (diff_text, dosya_icerigi, son_hata, deneme_sayisi)
# ve "son_hata'yı gerçekten okuma" davranışı AYNEN KALACAK.
def mock_ai_generate_test(diff_text, dosya_icerigi, son_hata="", deneme_sayisi=1):
    if deneme_sayisi == 1:
        logger.info("Mock AI (Deneme 1): Kasıtlı olarak HATALI bir kod üretiyorum (Self-Healing testi için)...")
        return "def test_hata():\n    print(olmayan_sihirli_degisken)\n\ntest_hata()"

    if "olmayan_sihirli_degisken" in son_hata:
        logger.info(f"Mock AI (Deneme {deneme_sayisi}): Önceki hatayı okudum -> '{son_hata.strip()[:80]}'. Düzeltiyorum...")
        return "def topla(a, b):\n    return a + b\n\nprint(f'Otonom Test Sonucu: 5 + 3 = {topla(5, 3)}')"

    logger.info(f"Mock AI (Deneme {deneme_sayisi}): Bilinmeyen bir hata tipiyle karşılaştım, genel bir güvenli sürüm üretiyorum...")
    return "def topla(a, b):\n    return a + b\n\nprint(f'Otonom Test Sonucu (genel): {topla(1, 1)}')"
# -----------------------------------------------------


def process_push_event(project_id: int, commit_sha: str) -> None:
    """
    Ağır işlerin (GitLab API çağrıları, self-healing döngüsü, E2B sandbox) TAMAMI
    burada. Bu fonksiyon KASITLI olarak senkron (blocking) yazıldı: FastAPI'nin
    BackgroundTasks'ı, senkron fonksiyonları otomatik olarak bir thread pool'da
    çalıştırır (bkz. Starlette run_in_threadpool) -- yani event loop asla
    bloklanmaz, ayrıca asyncio.to_thread() ile elle sarmalamaya gerek kalmaz.
    """
    logger.info(f"Otonom ajan devrede | Proje ID: {project_id} | Commit: {commit_sha}")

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
                logger.warning(f"Dosya okunamadı ({dosya_yolu}): {file_e}")

        # REDACTION: Modele gitmeden önce olası secret/credential'ları maskele
        diff_text = redact_secrets(diff_text)
        dosya_icerikleri = redact_secrets(dosya_icerikleri)

        # OTONOM SELF-HEALING (KENDİ KENDİNİ İYİLEŞTİRME) DÖNGÜSÜ
        max_deneme = 3
        deneme = 0
        basarili_mi = False
        son_hata = ""
        ai_test_kodu = ""

        while deneme < max_deneme and not basarili_mi:
            deneme += 1
            logger.info(f"[Self-Healing] Döngü {deneme}/{max_deneme} başlatılıyor...")

            ai_test_kodu = mock_ai_generate_test(diff_text, dosya_icerikleri, son_hata, deneme)

            try:
                with Sandbox.create() as sandbox:
                    logger.info("Kod E2B Bulut Sandbox'ına gönderildi, koşturuluyor...")
                    execution = sandbox.run_code(ai_test_kodu)

                    if execution.error:
                        son_hata = f"{execution.error.name}: {execution.error.value}"
                        logger.warning(f"Sandbox'ta kod çöktü: {son_hata}")

                    elif execution.logs.stderr:
                        son_hata = "\n".join(str(log) for log in execution.logs.stderr)
                        logger.warning(f"Sandbox hata logu üretti: {son_hata}")

                    else:
                        logger.info("Sandbox çıktısı pürüzsüz! Test başarıyla tamamlandı.")
                        if execution.logs.stdout:
                            for log in execution.logs.stdout:
                                logger.info(f"[sandbox stdout] {log}")
                        basarili_mi = True

            except Exception as e:
                son_hata = str(e)
                logger.error(f"E2B altyapı bağlantı hatası: {son_hata}")

        # Sonuçları GitLab Commit Yorumlarına Otonom Raporlama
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
        logger.info("GitLab'a otonom analiz raporu başarıyla gönderildi.")

    except Exception:
        # ÖNEMLİ: Bu fonksiyon arka planda (BackgroundTasks) çalışıyor, yani HTTP
        # yanıtı GitLab'a çoktan gönderilmiş durumda. Burada 500 döndürmek MÜMKÜN
        # DEĞİL -- tek gözlemlenebilirlik kaynağımız bu log kaydı. Prod'da bu
        # logger.exception çağrısı mutlaka bir alerting sistemine (Sentry vb.)
        # bağlanmalı, yoksa hata sessizce kaybolur.
        logger.exception("SİSTEMDE KRİTİK BİR HATA OLUŞTU (process_push_event)")


@app.post("/webhook", status_code=202)
async def gitlab_webhook(
    payload: GitLabPushPayload,
    request: Request,
    background_tasks: BackgroundTasks,
):
    # 0. Webhook Secret Doğrulaması. Bu SENKRON kısımda kalıyor çünkü henüz
    # arka plana atacak bir iş yok -- ve burada gerçek bir hata varsa (401),
    # HTTP yanıtı henüz gönderilmediği için doğru status code dönebiliyoruz.
    if WEBHOOK_SECRET:
        incoming_token = request.headers.get("X-Gitlab-Token")
        if incoming_token != WEBHOOK_SECRET:
            logger.warning("Reddedildi: geçersiz veya eksik X-Gitlab-Token header'ı.")
            raise HTTPException(status_code=401, detail="Invalid webhook token")

    if payload.object_kind != "push":
        return {"status": "ignored", "reason": "not a push event"}

    if not payload.checkout_sha:
        logger.warning("checkout_sha bulunamadı (branch silinmiş olabilir). İşlem sonlandırıldı.")
        return {"status": "ignored", "reason": "no checkout_sha"}

    # 1. Ağır işi (GitLab API + self-healing + E2B sandbox) arka plana atıyoruz.
    # FastAPI, sync fonksiyonları BackgroundTasks üzerinden otomatik bir thread
    # pool'da çalıştırır -- event loop bloklanmaz, GitLab'a hemen 202 döneriz.
    background_tasks.add_task(process_push_event, payload.project.id, payload.checkout_sha)

    return {"status": "accepted"}


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)
