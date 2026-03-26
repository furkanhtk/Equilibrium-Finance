# Equilibrium Finance — Flask Edition

A household finance tracker rebuilt in Python Flask, ready for Render deployment.

## Project Structure

```
equilibrium/
├── app.py                  # Flask app + all API routes
├── requirements.txt        # Python dependencies
├── render.yaml             # Render deployment config
├── templates/
│   └── index.html          # Single-page app shell
└── static/
    ├── css/style.css       # All styles
    └── js/app.js           # SPA controller (vanilla JS)
```

## Run Locally

```bash
pip install -r requirements.txt
python app.py
# → http://localhost:5000
```

## Deploy on Render

### Option A — render.yaml (recommended)
1. Push this folder to a GitHub repo
2. Go to [render.com](https://render.com) → New → Blueprint
3. Connect your repo — Render reads `render.yaml` automatically
4. Click **Deploy** — done ✓

### Option B — Manual
1. New → Web Service → connect your GitHub repo
2. Set these values:
   - **Runtime**: Python 3
   - **Build Command**: `pip install -r requirements.txt`
   - **Start Command**: `gunicorn app:app --bind 0.0.0.0:$PORT --workers 2`
3. Add environment variable: `SECRET_KEY` → generate a random value
4. Deploy

## Notes

- **Session storage**: Data is stored in Flask sessions (server-side cookies).
  This is great for a demo. For a production multi-user app, swap in PostgreSQL
  (Render offers a free managed Postgres add-on).
- **Secret key**: Never commit a real `SECRET_KEY` to git — Render's
  `generateValue: true` creates a secure one automatically.
- **Static files**: Served by Flask directly. For high traffic, put a CDN
  (Cloudflare) in front or serve via a storage bucket.
