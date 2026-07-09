# GitLab Otonom Test Ajanı

![CI](https://github.com/batuhanndgnn/ai-test-agent/actions/workflows/ci.yml/badge.svg)
![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)

GitLab webhook'larını dinleyen, commit diff'lerini ve değişen dosyaların tam içeriğini okuyan, bir LLM'e bu bağlamı vererek test kodu ürettiren, üretilen kodu **E2B bulut sandbox**'ında izole şekilde çalıştıran, başarılı olursa yeni bir dala commit edip **GitLab CI/CD pipeline'ını otomatik tetikleyen** otonom bir yardımcı ajan.

Başarısız denemelerde ajan hatayı okuyup kodu kendi kendine düzeltmeye çalışır (**self-healing loop**, maksimum 3 deneme).

## Neden bu proje

Mevcut açık kaynak GitLab AI araçları (PR-Agent, GitLab Duo, Qodo Merge vb.) çoğunlukla **sadece code review** yapıyor — yorum yazıyor ama test üretip çalıştırmıyor. Upsun'un kendi GitLab review agent'ı gibi örnekler de esas olarak review'a odaklanıyor. Bu proje review'un bir adım ötesine geçip **gerçekten test yazan, izole ortamda çalıştıran, kendi hatasını düzelten ve sonucu repo'ya + CI pipeline'ına gerçekten entegre eden** bir katman ekliyor.

## Mimari

```
GitLab push event
      │
      ▼
FastAPI /webhook  ──(X-Gitlab-Token + Pydantic şema doğrulaması)──► 202 Accepted (hemen döner)
      │
      ▼  (BackgroundTasks: event loop bloklanmadan arka planda)
python-gitlab: diff + değişen dosyaların tam içeriği çekilir
      │
      ▼
redact_secrets(): hassas bilgiler (API key/token/password) maskelenir
      │
      ▼
┌─────────────────── Self-Healing Loop (max 3 deneme) ───────────────────┐
│  LLM: diff + dosya içeriği + önceki hata → test kodu üretir             │
│              │                                                          │
│              ▼                                                         │
│  E2B Sandbox (timeout korumalı): kod izole bulut ortamında çalıştırılır │
│              │                                                          │
│      başarılı mı? ──hayır──► hatayı bir sonraki denemeye taşı         │
└──────────────┼───────────────────────────────────────────────────────────┘
               │ evet
               ▼
Yeni branch açılır → test dosyası gerçek commit olarak eklenir
               │
               ▼
GitLab CI/CD pipeline'ı tetiklenir (AI_GENERATED_TESTS=true)
               │
               ▼
Sonuç, commit'e otomatik yorum olarak yazılır
```

Başarısız 3 denemenin ardından da, aşamayı ve son hatayı özetleyen bir yorum yazılır — sessiz kalınmaz.

## Kurulum

```bash
pip install -r requirements.txt
cp .env.example .env   # sonra gerçek değerlerini gir
python main.py
```

veya Docker ile:

```bash
docker build -t ai-test-agent .
docker run -p 8000:8000 --env-file .env ai-test-agent
```

Local sunucuyu GitLab'a bağlamak için bir tünel gerekir (örn. `ngrok http 8000`), sonra GitLab → Settings → Webhooks üzerinden bu URL + `WEBHOOK_SECRET` ile aynı secret tanımlanmalı, sadece **Push events** işaretlenmeli.

Hedef repo'da CI/CD tetiklemesinin gerçekten çalışması için `examples/gitlab-ci.example.yml` dosyasını o repo'nun `.gitlab-ci.yml`'ına örnek alabilirsin.

## Ortam değişkenleri (`.env`)

| Değişken | Açıklama |
|---|---|
| `GITLAB_TOKEN` | GitLab Personal/Project Access Token (`api` scope) |
| `E2B_API_KEY` | [e2b.dev](https://e2b.dev) sandbox API anahtarı |
| `WEBHOOK_SECRET` | GitLab webhook "Secret Token" ile aynı değer — istek doğrulaması için |
| `LLM_API_KEY` | *(yakında)* Test kodu üretimi için LLM sağlayıcı anahtarı |

`.env` asla commit edilmez (`.gitignore`'da).

## Uç noktalar

| Endpoint | Açıklama |
|---|---|
| `GET /health` | Servisin ayakta olduğunu doğrular (monitoring/load balancer için) |
| `POST /webhook` | GitLab push event'lerini karşılar, secret + şema doğrulaması yapar, işi arka planda başlatır |

## Testler

```bash
pip install -r requirements-dev.txt
pytest tests/ -v
```

| Dosya | Kapsam |
|---|---|
| `tests/test_redact.py` | `redact_secrets()` — secret maskeleme mantığı |
| `tests/test_classifier.py` | `mock_task_classifier()` — görev zorluk sınıflandırması |
| `tests/test_webhook.py` | `/webhook` ve `/health` endpoint'leri — secret doğrulama, event filtreleme, Pydantic şema doğrulaması |

Testler gerçek ağ çağrısı yapmaz (`process_push_event` monkeypatch ile izole edilir). Push/PR'da `.github/workflows/ci.yml` bunları otomatik çalıştırır.

## Şu anki durum

- ✅ Webhook alma, secret doğrulama, Pydantic şema doğrulaması
- ✅ Asenkron mimari: ağır işler `BackgroundTasks` ile arka planda, event loop bloklanmıyor
- ✅ Structured logging (`logging` modülü, `print()` yok)
- ✅ Secret redaction (LLM'e gitmeden önce credential maskeleme)
- ✅ E2B sandbox entegrasyonu, timeout korumalı, self-healing döngü mimarisi
- ✅ Başarılı testler yeni bir dala gerçek dosya olarak commit ediliyor
- ✅ GitLab CI/CD pipeline'ı otomatik tetikleniyor
- ✅ `/health` endpoint'i, Dockerfile, unit test + CI
- 🔜 Gerçek LLM entegrasyonu (şu an `mock_ai_generate_test` ile simüle ediliyor — imza ve context-aware davranış zaten prod'a hazır, sadece fonksiyon gövdesi LLM çağrısıyla değiştirilecek)
- 🔜 Maliyet sınıflandırıcısının (`mock_task_classifier`) gerçek model seçimine bağlanması (basit → ucuz model, karmaşık → güçlü model)
- 🔜 Tüm repo'yu gezebilme (`read_file`/`search_code` araç çantası) — şu an sadece değişen dosyanın tam içeriği okunuyor

## Güvenlik notları

- Sandbox izolasyonu olmadan LLM-üretimi kod asla çalıştırılmaz (E2B mikro-VM izolasyonu, timeout korumalı)
- Diff/dosya içeriği LLM'e gitmeden önce regex tabanlı redaction'dan geçer
- Webhook endpoint'i secret token ile korunur, payload şeması Pydantic ile doğrulanır

## Lisans

MIT — detaylar için [LICENSE](./LICENSE) dosyasına bakın.
