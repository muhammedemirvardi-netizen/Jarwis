# JARWIS OMEGA Standalone Notes

Bu proje artik disaridaki `Jarwis_PC` klasorune bagli degildir. Local-Link,
sistem islerini proje icindeki `jarwis_core.py` uzerinden calistirir.

## Guvenli FPS Modu

JARWIS her bilgisayarda calisabilsin diye donanim vendor'una bagli, riskli
overclock/fan voltaj islemleri otomatik yapilmaz. Guvenli oyun modu su islemleri
uygular:

- Oyun process'i algilanir.
- Oyun process priority `high` seviyesine cekilmeye calisilir.
- Secili arka plan process'leri `below normal` seviyesine dusurulur.
- Windows guc plani oyun sirasinda High Performance moduna alinmaya calisilir.
- FPS Turbo v2, desteklenirse Ultimate Performance, Windows Game Mode,
  GameDVR kapatma, MMCSS Games priority ve PowerThrottlingOff ayarlarini dener.
  HKLM altindaki ayarlar admin izni gerektirir; izinsizse raporlanip atlanir.
- DNS cache temizlenir.
- Windows'ta oyun sirasinda gereksiz olabilen sinirli servisler durdurulmaya
  calisilir. Admin izni yoksa sessizce atlanir.
- Kullanici otomasyon profilleri tetiklenir.

## Otomasyon Profilleri

Profil dosyasi runtime'da `data/automations.json` icinde olusur. Ornek:

```json
{
  "name": "Roblox YouTube",
  "process_names": ["RobloxPlayerBeta.exe"],
  "on_start": [
    {"type": "optimize_game_mode"},
    {"type": "open_url", "url": "https://www.youtube.com/results?search_query=Sebnem+Ferah+Sigara"}
  ],
  "on_stop": [
    {"type": "restore_balanced"}
  ]
}
```

Desteklenen aksiyonlar:

- `optimize_game_mode`
- `restore_balanced`
- `open_url`
- `launch_lossless_scaling`
- `notify`
- `run_program`
- `set_process_priority`
- `kill_process`
- `stop_service`
- `start_service`

Kosul tabanli otomasyon kurallari:

- `process_running`
- `process_not_running`
- `ram_above`
- `cpu_above`
- `game_active`

Sistem kontrol endpointleri:

- `/api/system/snapshot`
- `/api/system/processes`
- `/api/system/process/priority`
- `/api/system/process/kill`
- `/api/system/services`
- `/api/system/service`
- `/api/system/power`
- `/api/system/disk`
- `/api/system/autostart`
- `/api/network/ping`

`launch_lossless_scaling`, Steam uygulamasi `993090` icin `steam://run/993090`
cagrisi yapar. Lossless Scaling ucretli/harici bir uygulamadir; JARWIS bunu
pakete gommez ve otomasyonlarda varsayilan olarak calistirmaz. Sadece manuel
kullanici komutuyla baslatilir.

## API Saglayicilari

Arayuz Gemini ve Anthropic icin ozel akislari, OpenAI-compatible API'ler icin de
genis bir base URL sistemi kullanir. Listede olmayan servisler icin
`Custom OpenAI-Compatible` secilip base URL ve model ID yazilabilir.
