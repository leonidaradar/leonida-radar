# LEONIDA RADAR

## Günlük kullanım: yalnızca `content.csv`

Başlangıçtaki `content.csv` yalnızca başlık satırını içerir. Günlük oyun haberlerini bu dosyaya satır olarak ekle. Eski örnek haberler otomatik kuyruğa girmesin diye canlı dosyaya önceden doldurulmuş içerik koymadım. Dosyanın ilk satırındaki 9 sütun başlığını değiştirme:

`id,series,headline,d1,d2,d3,final,topic_tag,source`

- `id`: benzersiz rakam kimlik (`001`, `002`...)
- `series`: seri/oyun kategorisi
- `headline`: en fazla 60 karakter
- `d1`: zorunlu kısa bilgi
- `d2`, `d3`: isteğe bağlı ek bilgiler
- `final`: kapanış/yorum sorusu
- `topic_tag`: tek hashtag (`#gta6`)
- `source`: doğrulanabilir kaynak URL'si

`bg`, `start`, `publish_at` ve `platforms` artık gerekli değil. `platforms` belirtilmezse üç platform da hedeflenir. `publish_at` belirtilmezse Buffer'ın otomatik kuyruğu kullanılır. Saat sütunu eklemeyin.

## Yerel çalıştırma

Python 3.11+, FFmpeg ve Pillow gerekir:

```bash
pip install pillow
python validate_rows.py
python factory.py
python check.py
python publish.py --dry-run
```

Gerçek Buffer gönderimi için `BUFFER_API_KEY` ve `MEDIA_BASE_URL` tanımlanmalıdır. Ardından `python publish.py` çalıştırılır.

## Yayın formatı

Tek içerik satırından iki çıktı hazırlanır: Instagram için 5 kartlı carousel; TikTok ve YouTube Shorts için kısa MP4. Instagram'da Reel üretimi kapalıdır (`instagram_format: carousel`). Böylece Instagram'a video göndermek için ayrı bir içerik hazırlamak gerekmez. TikTok ve YouTube Shorts video gerektirdiği için MP4 üretimi bu iki platform için korunur.

## GitHub Actions

`.github/workflows/autopilot.yml`, `content.csv` değişikliğinde otomatik çalışır. İçerikleri üretir, kontrol eder ve Buffer kuyruğuna ekler. Buffer'ın kanal kuyruk saatleri kullanılır; içerik CSV'sine saat alanı eklenmez.

**Not:** GitHub'a `content.csv` yüklemek, workflow aktifse otomatik gönderim sürecini başlatır. Sadece dosyayı hazırlamak istiyorsan workflow'u devre dışı bırak.
