# TikTok Downloader Bot

Bot Telegram privato che riceve link di video TikTok, li scarica con `yt-dlp` e invia i file in chat. L'accesso è limitato agli ID Telegram configurati.

## Requisiti

- Python 3.10 o successivo
- Un bot Telegram e il relativo token
- L'ID Telegram dell'utente autorizzato

## Installazione

Clona o copia la repository, entra nella cartella e installa le dipendenze:

```bash
python -m venv .venv
source .venv/bin/activate  # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

## Configurazione

Crea un file `.env` nella cartella del progetto:

```dotenv
TOKEN=token_del_bot_telegram
ID_TELEGRAM=123456789
COOKIES=
```

`ID_TELEGRAM` può contenere più ID separati da virgola, ad esempio `123456789,987654321`. `COOKIES` è facoltativo e, se necessario, deve indicare un file cookie compatibile con `yt-dlp`.

## Avvio

```bash
python bot.py
```

Il bot resta in ascolto dei comandi Telegram.

## Comandi

| Comando | Uso | Descrizione |
| --- | --- | --- |
| `/start` | `/start` | Mostra le istruzioni del bot. |
| `/tiktok` | `/tiktok URL` | Scarica e invia un video dal link indicato. |
| `/tikmult` | `/tikmult URL1 URL2` | Scarica e invia più video; separa i link con spazi. |

I file vengono salvati temporaneamente nella cartella `temp` e rimossi dopo l'invio o il fallimento del download. Il bot applica un limite di invio di 50 MB per video.

## File principali

- `bot.py`: comandi Telegram, controllo dell'ID autorizzato e invio dei video.
- `downloader.py`: download dei contenuti tramite `yt-dlp`.
- `config.py`: lettura delle variabili d'ambiente e creazione della cartella temporanea.
- `requirements.txt`: dipendenze Python.

## Note

Non condividere il token del bot, i cookie o il file `.env`. Rispetta i termini delle piattaforme e scarica solo contenuti che sei autorizzato a utilizzare.
