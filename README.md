# BHASHA AI 2.0, by team VOXNOVA

**Speak in Kanglish, Hinglish or Tenglish. It understands, asks for anything missing, confirms, and does it.**

A speech-to-intent prototype for noisy, code-mixed Indian speech (AICUXORA 2027, PS-02). It takes audio,
returns a structured action with a confidence score, and runs that action. Everything runs on our own models,
on a CPU, with no paid API. Two front ends share the same models: the **desktop assistant**, which carries the
request out in Chrome and Windows and stops before the final pay/book click, and the **web app** (hosted demo).

**Try it:** [hosted web app](https://150-230-136-206.sslip.io) (any phone or laptop, no install) ·
[**download the desktop app for Windows**](https://github.com/tarunyasagar-eng/bhasha-ai/releases/latest)
(BHASHA.exe + Chrome extension, set-up steps on the release page; no Python or models needed)

```
 mic ─► ffmpeg filter ─► speech model for the chosen language (Whisper, CTranslate2 int8, CPU)
        (band-pass,         kn: our LoRA fine-tune  ·  te / hi: language-adapted Whisper  ·  en: stock
         loudness)                           │  native script, e.g. "చార్మినార్ నుంచి కూకట్పల్లికి ఒక క్యాబ్ బుక్ చేయండి"
                                             ▼
                      romanize ─► "charminar nunchi kukatpalliki oka cab book cheyandi"
                                             ▼
             our intent + slot model (MuRIL, ONNX 4-bit, ~40 ms)  ─►  BOOK_RIDE {from: Charminar, to: Kukatpally,
                                             │                                   vehicle: cab}  confidence 0.97
                      value normalisation (places by sound, dates, numbers)
                                             ▼
      multi-turn dialog: ask for missing details · confirm anything that costs money · "no, X to Y" corrects
                                             ▼
      action executor: metro/bus ticket (fare + QR) · auto/cab/bike · food delivery (live status)
                       · reminder (browser notification) · directions (Google Maps) · status / cancel by voice
                                             ▼
                              spoken reply in the user's language  +  SQLite history
```

### Architecture diagram
![BHASHA AI 2.0 architecture: front ends, the 8-step speech-to-action server, and offline training and evaluation](docs/architecture.png)

Source: [docs/architecture.svg](docs/architecture.svg).

## What is ours, and what is simulated
| Part | Status |
|---|---|
| Speech recognition | **Kannada: our model.** `vasista22/whisper-kannada-small` LoRA fine-tuned on AI4Bharat IndicVoices with on-the-fly street noise (traffic, crowd babble, phone mic, MP3). On held-out IndicVoices speech, character errors fell from 62% to 30% on clean audio and from 81% to 40% on noisy audio. **Hindi: our model,** the same noise fine-tune of `vasista22/whisper-hindi-small` on Google FLEURS (held-out noisy character errors 22% → 18%). **Telugu:** the published `vasista22/whisper-telugu-small`; our FLEURS fine-tune made it worse (word errors 36% → 42%), so we kept the original. **English:** stock Whisper-small. The user picks the language in the app; "Auto" guesses it and falls back to the conversation's language |
| Noise handling | ffmpeg band-pass, FFT denoise and loudness normalisation before recognition; noise-augmented training; energy-based endpointing in the browser |
| Understanding | **Our model.** MuRIL (`google/muril-base-cased`) fine-tuned as a joint intent classifier and word-level slot tagger on 55k synthetic Kanglish/Hinglish/Tenglish/English utterances, with speech-recognition-style noise. On held-out sentence patterns, places and dishes: 91.9% intent accuracy, 86% of utterances with every slot right. Served as 4-bit ONNX, about 40 ms per turn |
| Native script | Recognisers write native script; the app converts it to everyday Roman spelling before understanding (84.5% vs 61.3% intent accuracy on native-script input in our test) |
| Confidence | Calibrated intent probability (temperature scaling) × slot confidence × speech-recogniser certainty. Calibration (ECE, reliability table) is reported by `eval/eval.py` |
| Safety | Money actions always need a yes; a clear "no" word always cancels; an unsure "yes" asks again; "no, Charminar to Kukatpally" is treated as a correction. A booking waiting for "yes" is kept in the database (survives a restart), expires after 15 minutes, and can only be confirmed once, even if someone taps Confirm and says "haan" at the same moment |
| Real apps | Every confirmed action offers **"continue in the real app", pre-filled**; the user taps the final Book / Pay / Save there, so nothing is paid without them seeing it. **Rides:** Uber opens on "Choose a ride" with pickup and drop set (Uber's documented universal link, using OpenStreetMap coordinates for 106 places). **Food:** Swiggy search for each dish. **Reminders:** a calendar file with an alert for the phone's own calendar, or Google Calendar. **Directions and tickets:** Google Maps navigation and metro/bus routes. Ola needs a partner token and is not used yet |
| Reminders, directions | **Real** device actions |
| Ticket / ride / delivery | Self-contained **demo services** that behave like real ones (IDs, fares, QR tickets, status over time, voice status checks and cancellation), shown next to the real-app buttons. Official partner APIs (ONDC, Namma Yatri, Uber, metro ticketing) are the production path |

## Desktop assistant: it does the task in the real app
Press **Ctrl+Alt+B** and speak. The assistant understands the request with the models below, then does it on
screen in your own Chrome and in Windows, step by step, and **stops at the final Pay / Book / Request button,
which you press**.

| Say | It does | Stops at |
|---|---|---|
| "2 masala dosa aur ek filter coffee order karo" | Swiggy: searches the dish, adds it (skipping optional extras), adds the other dishes from the same restaurant, opens the cart and sets the quantities | **Proceed to Pay** (highlighted, never pressed) |
| "charminar nunchi kukatpally ki auto" | Uber web: pickup and drop pre-filled, picks Auto / Moto / Go | **Request** |
| "kal subah 7 baje amma ko call karna yaad dilana" | A real Windows reminder (Task Scheduler + notification), or Google Calendar | the **Set reminder** button |
| "hitech city ki route chupinchu" / metro or bus ticket | Google Maps navigation / transit route (city tickets have no booking website) | (nothing to pay) |
| "naa order ekkada undi" / "cancel it" | Opens your Swiggy orders or Uber trips | you cancel, if you want |

How it works (`desktop/`):
- `bhasha_desktop.py`: the window, microphone (end-of-speech detection that copes with rising background noise), hotkey,
  replies in your language (spoken with a Windows voice when one is installed, otherwise in English).
- `planner.py`: turns intent + slots into a task (site, page, steps, which button is final). Unit-tested.
- `extension/`: a Chrome extension you install yourself (like a password manager). It works in the tabs you are
  already signed into, finds elements by the sites' own labels (Swiggy `data-testid`s, visible text and prices on
  Uber), refuses to press any button matching the final-step pattern, and highlights that button instead. It does
  not hide that it is automation or get around any site's protection; if a site refuses, it hands over to you.
- `winctl.py`: starts Chrome if it is closed and brings its window to the front.
- `bridge.py`: the local link between the two (WebSocket on 127.0.0.1; only `chrome-extension://` origins are accepted).
- `vision.py`: **Qwen3-VL 2B** (open model, Apache-2.0) running locally through llama.cpp looks at a screenshot
  when the extension hands over and independently checks that the final button is what is on screen.
- `reminders.py`: one-time Task Scheduler task that shows a Windows notification and then deletes itself.

**Quickest way to try it (no Python): the Windows app.**
1. Download **BHASHA.exe** from the [latest release](https://github.com/tarunyasagar-eng/bhasha-ai/releases/latest)
   and run it (Windows may warn about an unsigned app: **More info → Run anyway**).
2. The app needs its Chrome extension to click and type in websites; without it, it only opens the page. Click
   **Set up** in the window (it also opens by itself the first time a task needs the extension). It shows the steps
   with buttons: **Open Chrome extensions** → turn on **Developer mode** → **Load unpacked** → choose the folder it
   shows (the exe unpacks the extension to `%LOCALAPPDATA%\BhashaAI\extension`).
3. Wait for the **● Chrome** dot to turn green (within 30 s), then sign in to the sites you want (Uber, Swiggy …)
   in that Chrome.
4. Test with sites that need no sign-in first: "YouTube lo arijit songs play cheyi", "MG Road inda Whitefield ge
   route heli", "Bangalore inda Mysore ge bus ticket beku", "volume kammi maadi".

Setup from source (once):
```bat
backend\venv\Scripts\pip install -r desktop\requirements.txt
backend\venv\Scripts\python desktop\get_vision.py        :: optional: Qwen3-VL screen checks (about 1.6 GB)
```
In Chrome: `chrome://extensions` → turn on **Developer mode** → **Load unpacked** → choose the `desktop\extension`
folder. Sign in to Swiggy and Uber in Chrome as usual.

Run (with the backend running, see below):
```bat
backend\venv\Scripts\python desktop\bhasha_desktop.py
```
The window has a **Server (fast) / This laptop (private)** switch: our Oracle server answers in about 2 s; this
laptop keeps audio on the machine but takes 12-14 s per request on battery. If one is unreachable it switches to
the other. The language choice is remembered (Auto can mistake Telugu for Hindi on short clips). Tests: `backend\venv\Scripts\python -m pytest desktop\tests -q`.

**Any-website helper (optional, Google Gemini).** For websites without a script (Myntra, Nykaa, Spotify, Amazon,
any "abc.com" you name), or when a site script gets stuck (no match, a video that won't start), the extension reads
the page's buttons, links and boxes as text and asks the server for the next step; the server asks Gemini
(`backend/app/agent.py`, `desktop/extension/agent.js`). Our own code keeps the rules, not the model: anything that
looks like pay / place order / book / send / confirm is never clicked (it is highlighted for you), password, OTP
and card fields are never typed into, what you type in boxes is never sent, phone numbers and emails on the page
are blanked before sending, and a task stops after 15 steps. It is off unless the server has `GEMINI_API_KEY`
(set with `deploy\oracle_secrets.py`; create the key at https://aistudio.google.com/apikey). On Gemini's free
tier, Google may use what is sent to improve its products, so do not use the helper on pages with private
information.

Limits: site layouts change, so each site script can break; it then says so and leaves the page to you. Swiggy's
cart holds one restaurant, so extra dishes are added only if that restaurant has them. The final pay/book step is
always the user's.

## Run it locally (Windows)
Needs **Python 3.10+**, **Node.js 18+** and **ffmpeg** (recommended, for denoising).

1. **Models.** Put them in `backend/models/` (they are not in git: see *Deployment* for the model repository), or
   train them with the notebooks below. `python deploy/models.py download --repo <hf-user>/voxnova-models` fetches them.
2. **Backend**
   ```bat
   cd backend
   python -m venv venv
   venv\Scripts\activate
   pip install -r requirements.txt
   copy .env.example .env
   uvicorn app.main:app --reload
   ```
   Health and configuration: http://127.0.0.1:8000/api/health · API docs: http://127.0.0.1:8000/docs
3. **Frontend**
   ```bat
   cd frontend
   npm install
   npm run dev
   ```
   Open http://localhost:5173 in Chrome or Edge, allow the microphone, pick your language and speak.

Speech recognition runs on the CPU: about 3–4 s per sentence on a laptop that is plugged in. Battery-saver modes
can make it 3–4× slower.

## Using it
- **Assistant:** tap the mic and speak. Recording stops when you pause. The assistant replies out loud in your
  language, asks for anything missing, and waits for "haan / houdu / avunu / yes" (or a tap) before anything that
  costs money.
- **Bookings:** every executed ticket, ride, order and reminder, with live status.
- **Test Set:** record and label clips for the 1-hour evaluation set.

Try: `Majestic inda Whitefield ge naale belige 9 ge metro ticket book maadi, ibbaru jana` ·
`Charminar nunchi Kukatpally ki cab book cheyyandi` · `Bhaiya Banjara Hills se Hitech City ke liye auto book karo` ·
`rendu masala dosa oka coffee order cheyyi` · `Mera order kahan hai?` · `adu cancel maadi`

## Tests
```bat
cd backend
venv\Scripts\activate
pip install pytest
python -m pytest -q
```
127 tests: slot value normalisation (places by spelling and sound, numbers, dates and times in kn/hi/te/en),
language detection, the yes/no safety rules and corrections, the dialog flow, the action executor, the scenario cards and phone recorder, the real-app links, pending bookings across restarts, confidence
scoring, audio reading and the evaluation metrics. They never call a network service or download a model.

## Training (Kaggle GPU)
`training/kaggle_run.py` pushes a notebook to Kaggle, waits for it and installs the result into `backend/models`
(needs the Kaggle CLI signed in once: `kaggle auth login`).

| Model | Notebook | Data | GPU time |
|---|---|---|---|
| Understanding | [training/nlu/train_nlu_kaggle.ipynb](training/nlu/train_nlu_kaggle.ipynb) | generated by `training/nlu/generate_data.py` | ~25 min |
| Kannada speech | [training/finetune_whisper_lora_kaggle.ipynb](training/finetune_whisper_lora_kaggle.ipynb) | AI4Bharat IndicVoices (gated: needs a Kaggle secret `HF_TOKEN`, so start it from the Kaggle website) | ~60 min |
| Telugu / Hindi speech | `..._kaggle_te.ipynb`, `..._kaggle_hi.ipynb` | Google FLEURS (open) | ~60 min each |

```bat
backend\venv\Scripts\python training\kaggle_run.py run nlu
backend\venv\Scripts\python training\kaggle_run.py run whisper-te
```
The understanding notebook generates its data, fine-tunes MuRIL, calibrates confidence, checks that the ONNX
export matches PyTorch, picks the smallest compressed model that keeps accuracy, and reports accuracy on held-out
sentence patterns, places and dishes. The speech notebooks stream their data, add noise on the fly, LoRA-tune
Whisper with a hard time cap, report WER/CER before and after, and export CTranslate2 int8. Notebooks are
generated from `training/build_notebook.py` and `training/nlu/build_notebook.py`; there is also a Colab version.

## Evaluation (the required 1-hour local test set)
See [eval/README.md](eval/README.md). Short version:
1. Each team member opens **`/collect`** on their phone (the hosted app, with the team code). It shows one of 132
   scenario cards ("book a cab from Charminar to Kukatpally"), the speaker says it their own way, types what they said,
   and the clip is saved with its labels to a private Hugging Face dataset. Aim for ~350 clips (about 1 hour) from 6+
   speakers, mostly in real noise. Printable cards: `python eval/make_cards.py`.
2. `backend\venv\Scripts\python eval\fetch_testset.py` downloads the clips into `eval/data/collected/`.
3. `cd backend && venv\Scripts\activate && python ..\eval\eval.py --asr whisper-base,whisper --oracle`
4. Present `eval/results/<run>/comparison.md` (stock Whisper vs our models) and each `report.md`: WER/CER, intent
   accuracy and F1, slot F1, exact-frame accuracy, confidence calibration (ECE), latency, and splits by noise level
   and language. A commercial recogniser (Sarvam, `--asr sarvam` with `SARVAM_API_KEY`) can be added as a reference
   point; the app itself does not use it.

### Results so far (20 Dec 2026, live server, 28 recorded Kannada/Telugu clips)
`eval/live_voice_test.py` sends the recorded clips to the hosted server's `/api/voice`, clean and mixed with real
noise recordings from [DEMAND](https://zenodo.org/records/1227121) (bus, street, train station) at 5 dB.

| Condition | Right request | Right details | Wrong action run without asking |
|---|---|---|---|
| Quiet, language on **Auto** | 89% | 76% | 0 |
| Quiet, language chosen | 89% | 76% | 0 |
| Bus noise | 89% | 74% | 0 |
| Street traffic | 82% | 70% | 0 |
| Train station | 57% | 48% | 1 (a harmless status check) |

Everything else was either right or **asked first** ("Did you mean …?", or a confirmation before any booking or
payment). 84 hand-written everyday requests in four languages and native scripts (`eval/typed_checks.py`): 84/84.
Weak spot: crowd babble (cafés, stations). Caveat: these clips also guided some spelling fixes, so fresh speakers
will score lower; the full test set from `/collect` gives the final numbers.

## Deployment (Oracle Cloud server, HTTPS)
**Live demo:** https://150-230-136-206.sslip.io (phone recorder for the test set: `/collect`)

One Docker container (`Dockerfile`) builds the web app and serves it together with the API. Phones only allow the
microphone on HTTPS, so [Caddy](https://caddyserver.com) sits in front and gets a free Let's Encrypt certificate for
the `<ip>.sslip.io` name. Models are downloaded during the image build from the public Hugging Face model repo
[Tarunya7777/voxnova-models](https://huggingface.co/Tarunya7777/voxnova-models).

The server is an Oracle Cloud VM (Ubuntu 24.04, 2 OCPUs / 16 GB, India South) on the free trial credit; the same
scripts work on an Always Free Ampere VM. A voice request takes about 2 seconds end to end there.
```bat
:: first setup, and every later update (pulls main from GitHub, rebuilds, restarts)
ssh -i <key> ubuntu@<ip> "PUBLIC_IP=<ip> bash -s" < deploy\oracle_setup.sh
:: team code (typed) + HF token (read from the clipboard) for /collect, sent over SSH, never stored here
backend\venv\Scripts\python deploy\oracle_secrets.py --ip <ip> --key <key>
```
In Oracle's console the subnet's security list must allow TCP 80 and 443 from `0.0.0.0/0`; the script opens them in
the VM's own firewall. The app restarts automatically after a reboot, and its data lives in `/opt/bhasha/data`.

Also included: [.github/workflows/image.yml](.github/workflows/image.yml) publishes the same image to
`ghcr.io/tarunyasagar-eng/bhasha-ai` on every push, and `deploy/azure_deploy.py` runs it on Azure Container Apps
(for Azure for Students accounts).

## API
| Method | Path | Purpose |
|---|---|---|
| POST | `/api/voice` | multipart `file`, `session_id`, `language` (`auto`/`kn`/`te`/`hi`/`en`) → one dialog turn from audio |
| POST | `/api/text` | `{text, session_id}` → one dialog turn from text |
| POST | `/api/confirm` | `{session_id, accept}` → run or drop the pending action |
| POST | `/api/session/reset` | `{session_id}` |
| GET | `/api/bookings`, `/api/bookings/{id}` | executed actions with live status |
| GET | `/api/history` | every understood turn |
| POST | `/api/dataset` | save a labelled test clip to `eval/data` |
| GET | `/api/health` | which models are loaded |
| GET | `/api/reminder.ics?text=&at=` | calendar file with an alert, for "Add to phone calendar" |
| GET/POST | `/api/collect/status`, `/next`, `/clip` | phone test-set recorder (header `X-Collect-Code`) |

Every turn returns the transcript, recogniser and language, intent, dialog act, slots, a confidence score with its
breakdown, the status (`needs_info`, `awaiting_confirmation`, `executed`, ...), the reply and any action result.

## Credits and licences
OpenAI Whisper (MIT) · vasista22 Whisper Kannada/Telugu/Hindi models (Apache-2.0) · AI4Bharat IndicVoices (CC-BY-4.0) ·
Google FLEURS (CC-BY-4.0) · DEMAND noise recordings (CC BY-SA 3.0, test only) · MUSAN noise corpus (CC BY 4.0, training augmentation) · Google MuRIL (Apache-2.0) · faster-whisper / CTranslate2 (MIT) · ONNX Runtime (MIT) ·
Hugging Face transformers, peft, datasets, tokenizers (Apache-2.0) · audiomentations (MIT) · indic-transliteration (MIT) ·
Place coordinates © OpenStreetMap contributors (ODbL), via Nominatim · FFmpeg (LGPL/GPL) · FastAPI, React, Vite, segno, lucide (MIT/BSD/ISC) · Qwen3-VL-2B-Instruct (Apache-2.0) · llama.cpp (MIT) · websockets (BSD) · sounddevice (MIT) · keyboard (MIT) · Pillow (MIT-CMU). Optional reference baseline: Sarvam AI speech API.
Uber, Swiggy, Zomato, Blinkit, Zepto, Flipkart, Amazon, redBus, IRCTC, BookMyShow, YouTube, WhatsApp, Google Maps and Google Calendar are trademarks of their owners; BHASHA AI only opens their public pages (and, with the user's own extension and sign-in, fills them in up to the final step) and is not affiliated with them.
