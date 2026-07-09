# GitLab Otonom Test Ajanı

GitLab webhook'larını dinleyen, commit diff'lerini ve değişen dosyaların tam içeriğini okuyan, bir LLM'e bu bağlamı vererek test kodu ürettiren, üretilen kodu **E2B bulut sandbox**'ında izole şekilde çalıştıran ve sonucu commit'e otomatik yorum olarak yazan otonom bir CI yardımcı ajanı.

Başarısız denemelerde ajan hatayı okuyup kodu kendi kendine düzeltmeye çalışır (**self-healing loop**, maksimum 3 deneme).

## Neden bu proje

Mevcut açık kaynak GitLab AI araçları (PR-Agent, GitLab Duo, Qodo Merge vb.) çoğunlukla **sadece code review** yapıyor — yorum yazıyor ama test üretip çalıştırmıyor. Upsun'un kendi GitLab review agent'ı gibi şirket-içi örnekler de esas olarak review'a odaklanıyor. Bu proje, review'un bir adım ötesine geçip **gerçekten test yazan, çalıştıran ve kendi hatasını düzeltmeye çalışan** bir katman ekliyor — hâlâ paketlenmiş bir ürün olarak kimsenin sunmadığı bir alan.

## Mimari

```
GitLab push event
      │
      ▼
FastAPI /webhook  ──(X-Gitlab-Token doğrulaması)
      │
      ▼
python-gitlab: diff + değişen dosyaların tam içeriği çekilir
      │
      ▼
redact_secrets(): hassas bilgiler (API key/token/password) maskelenir
      │
      ▼
┌─────────────── Self-Healing Loop (max 3 deneme) ───────────────┐
│  LLM: diff + dosya içeriği + önceki hata → test kodu üretir     │
│              │                                                  │
│              ▼                                                  │
│  E2B Sandbox: kod izole bulut ortamında çalıştırılır            │
│              │                                                  │
│      başarılı mı? ──hayır──► hatayı bir sonraki denemeye taşı  │
└──────────────┼───────────────────────────────────────────────────┘
               │ evet / 3 deneme doldu
               ▼
GitLab commit'ine sonuç yorum olarak yazılır
```

## Kurulum

```bash
pip install -r requirements.txt
cp .env.example .env   # sonra gerçek değerlerini gir
python main.py
```

Local sunucuyu GitLab'a bağlamak için bir tünel gerekir (örn. `ngrok http 8000`), sonra GitLab → Settings → Webhooks üzerinden bu URL + `WEBHOOK_SECRET` ile aynı secret tanımlanmalı.

## Ortam değişkenleri (`.env`)

| Değişken | Açıklama |
|---|---|
| `GITLAB_TOKEN` | GitLab Personal/Project Access Token (API scope) |
| `E2B_API_KEY` | [e2b.dev](https://e2b.dev) sandbox API anahtarı |
| `WEBHOOK_SECRET` | GitLab webhook "Secret Token" ile aynı değer — istek doğrulaması için |
| `LLM_API_KEY` | *(yakında)* Test kodu üretimi için LLM sağlayıcı anahtarı |

`.env` asla commit edilmez (`.gitignore`'da).

## Testler

```bash
pip install -r requirements-dev.txt
pytest tests/ -v
```

`tests/test_redact.py`, `redact_secrets()` fonksiyonunu (secret maskeleme mantığı) kapsar. Push/PR'da `.github/workflows/ci.yml` bu testleri otomatik çalıştırır.

## Şu anki durum

- ✅ Webhook alma, secret doğrulama, diff + dosya bağlamı çekme
- ✅ Secret redaction (LLM'e gitmeden önce credential maskeleme)
- ✅ E2B sandbox entegrasyonu ve self-healing döngü mimarisi
- 🔜 Gerçek LLM entegrasyonu (şu an `mock_ai_generate_test` ile simüle ediliyor — imza ve context-aware davranış zaten prod'a hazır, sadece fonksiyon gövdesi LLM çağrısıyla değiştirilecek)
- 🔜 Pipeline/branch entegrasyonu (üretilen testlerin otomatik commit edilmesi)

## Güvenlik notları

- Sandbox izolasyonu olmadan LLM-üretimi kod asla çalıştırılmaz (E2B mikro-VM izolasyonu)
- Diff/dosya içeriği LLM'e gitmeden önce regex tabanlı redaction'dan geçer
- Webhook endpoint'i secret token ile korunur

## Lisans

MIT — detaylar için [LICENSE](./LICENSE) dosyasına bakın.
