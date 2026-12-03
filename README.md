# VideoDock2

Video editor web minimale in italiano progettato per chi non ha esperienza di montaggio video: l'unica funzione presente è **aggiungere testi personalizzati sopra una singola clip video**.

- **Elaborazione interamente lato server** (FFmpeg + Pillow dentro Docker).
- **Client web ultraleggero** in HTML/CSS/JS puro, senza librerie esterne, progettato per funzionare fluidamente su PC **Windows 8.1** con poche risorse (Chrome 109 / Edge 109 / Firefox 115 ESR) grazie a un video proxy leggero H.264 480p.
- **Salvataggio automatico delle bozze** sul server con pulizia automatica configurabile (default: 7 giorni).
- **Protezione opzionale con password** tramite variabile d'ambiente `APP_PASSWORD`.
- **Accelerazione hardware opzionale** (Intel QuickSync/VAAPI o NVIDIA NVENC) con ripiego automatico sulla CPU.

---

## Avvio rapido con Docker

1. (Opzionale) Copia il file di configurazione di esempio e personalizzalo:
   ```bash
   cp .env.example .env
   ```
2. Avvia il container (modalità CPU standard, funziona su qualsiasi PC/server):
   ```bash
   docker compose up -d --build
   ```
3. Apri dal PC Windows 8.1 (nella stessa rete locale) l'indirizzo del server host:
   ```text
   http://<IP-DEL-SERVER>:8080
   ```

---

## Aggiungere un logo pre-impostato (`logo.png`)

1. Copia il tuo file trasparente **`logo.png`** nella cartella principale del progetto (accanto a `Dockerfile` e `docker-compose.yml`).
2. Ricostruisci e avvia il container:
   ```bash
   docker compose up -d --build
   ```
3. *(Alternativa rapida senza rebuild)*: puoi anche copiare o sostituire il file direttamente in `./data/logo.png` — l'editor lo riconosce automaticamente.

Nell'editor troverai la scheda **Logo sul video** per attivarlo, spostarlo liberamente (o negli angoli rapidi), ridimensionarlo e applicare un alone morbido bianco o nero dietro alla silhouette del logo con controlli separati di **Ampiezza** e **Morbidezza**.

---

## Abilitare una password d'accesso (opzionale)

Imposta `APP_PASSWORD` nel file `.env` (o direttamente in `docker-compose.yml`):

```env
APP_PASSWORD=la_tua_password_sicura
```

Poi riavvia con `docker compose up -d`. All'apertura della pagina verrà mostrata una semplice schermata di accesso.

---

## Abilitare accelerazione hardware GPU (opzionale)

### Intel QuickSync / AMD VAAPI (host Linux)
```bash
docker compose -f docker-compose.yml -f docker-compose.vaapi.yml up -d --build
```

### NVIDIA NVENC (host con NVIDIA Container Toolkit)
```bash
docker compose -f docker-compose.yml -f docker-compose.nvidia.yml up -d --build
```

In entrambi i casi, con `FFMPEG_HWACCEL_FALLBACK=true` (attivo di default), se la GPU non è disponibile o non supporta il formato, l'esportazione ripiega automaticamente sulla CPU (`libx264`) senza bloccarsi.

---

## Variabili d'ambiente principali

| Variabile | Default | Descrizione |
| --- | --- | --- |
| `PORT` | `8080` | Porta HTTP esposta sull'host |
| `APP_PASSWORD` | *(vuota)* | Password condivisa opzionale per proteggere l'accesso |
| `RETENTION_DAYS` | `7` | Giorni dopo cui i vecchi progetti vengono rimossi automaticamente (`0` = disattivata) |
| `MAX_UPLOAD_MB` | `2048` | Dimensione massima di un singolo video caricato (in MB) |
| `FFMPEG_HWACCEL` | `none` | Modalità codifica export: `none` (CPU), `vaapi`, `nvenc` |
| `FFMPEG_HWACCEL_FALLBACK` | `true` | Ripiega su `libx264` se la codifica hardware fallisce |
| `FFMPEG_CRF` | `20` | Qualità export H.264 (più basso = qualità maggiore) |
| `FFMPEG_PRESET` | `medium` | Velocità codifica CPU `libx264` (`veryfast`, `fast`, `medium`, `slow`) |
| `PROXY_MAX_HEIGHT` | `480` | Altezza massima del video proxy leggero per l'anteprima sul client |

---

## Esecuzione test automatici in Docker

```bash
docker build -t videodock2:latest .
docker run --rm -v "$(pwd)/tests:/app/tests:ro" -v "$(pwd)/requirements-dev.txt:/app/requirements-dev.txt:ro" videodock2:latest \
  sh -c "pip install --no-cache-dir -q -r /app/requirements-dev.txt && python3 -m pytest -v"
```
