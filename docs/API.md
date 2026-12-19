
# API endpoints

- `GET /` — service welcome message
- `GET /api/health` — health check
- `GET /api/history` — latest analysis history
- `POST /api/analyse` — multipart audio upload (`file`)
- `POST /api/analyse-text` — JSON body: `{"text":"..."}`

Interactive API documentation: `http://127.0.0.1:8000/docs`
