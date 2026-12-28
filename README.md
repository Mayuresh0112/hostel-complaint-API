# Hostel Complaint Management — Student Portal FastAPI

Production-ready FastAPI backend for the **Hostel Complaint Management System** Android app (Student Portal). It connects directly to your existing hosted **TiDB Cloud** MySQL database (`hostel_management`) so complaints submitted from Android appear instantly in the existing Tkinter Rector Dashboard, and status updates made by the rector appear immediately in Android.

## Project Structure

```
complaint API/
├── app/
│   ├── main.py              # FastAPI app, lifespan, CORS, middleware, error handlers
│   ├── config.py            # Environment settings & cross-platform SSL CA resolution
│   ├── database.py          # Pooled PyMySQL connection to TiDB Cloud with TLS
│   ├── schemas.py           # Pydantic v2 request/response models & validation
│   └── routers/
│       ├── auth.py          # POST /api/v1/auth/login (student login)
│       └── complaints.py    # Submit & track student complaints
├── certs/
│   └── isrgrootx1.pem       # Public ISRG Root X1 CA certificate for TiDB Cloud TLS
├── tests/
│   └── test_api.py          # Automated endpoint tests (mocked DB)
├── .env.example             # Environment variable template
├── Dockerfile               # Container image for cloud hosting
├── Procfile                 # Start command for Render / Railway / Heroku
└── requirements.txt
```

## API Endpoints

Base path: `https://<your-hosted-domain>`  
Interactive docs: `/docs` (Swagger UI) and `/redoc`.

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/` | Service info and docs link |
| `GET` | `/health` | Health check (verifies TiDB connection) |
| `POST` | `/api/v1/auth/login` | Verify student login against `users` table (`role='student'`) |
| `POST` | `/api/v1/complaints` | Submit a new complaint (`status` defaults to `Pending`) |
| `GET` | `/api/v1/complaints?student_name=...&room_number=...` | Track all complaints for a student (case-insensitive, newest first) |
| `GET` | `/api/v1/complaints/{complaint_id}` | Track a single complaint by ID |

### Submit a Complaint

`POST /api/v1/complaints`

Request body:
```json
{
  "student_name": "Rahul Sharma",
  "room_number": "A-101",
  "category": "Electrical",
  "description": "Ceiling fan is not working."
}
```

Response (`201 Created`):
```json
{
  "id": 12,
  "student_name": "Rahul Sharma",
  "room_number": "A-101",
  "category": "Electrical",
  "description": "Ceiling fan is not working.",
  "status": "Pending",
  "submitted_at": "2026-12-28T12:30:00"
}
```

### Track Complaints

`GET /api/v1/complaints?student_name=Rahul%20Sharma&room_number=A-101`

Response (`200 OK`):
```json
{
  "count": 1,
  "complaints": [
    {
      "id": 12,
      "student_name": "Rahul Sharma",
      "room_number": "A-101",
      "category": "Electrical",
      "description": "Ceiling fan is not working.",
      "status": "Pending",
      "submitted_at": "2026-12-28T12:30:00"
    }
  ]
}
```

## Run Locally

1. Ensure `.env` exists (copy from `.env.example` if needed).
2. Install dependencies and start the server:

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\uvicorn.exe app.main:app --host 0.0.0.0 --port 8000 --reload
```

3. Open `http://127.0.0.1:8000/docs` to test every endpoint.

## Run Tests

```powershell
.\.venv\Scripts\pytest.exe -v
```

## Deploy Instantly (Render / Railway / Docker)

> **Never commit `.env` to Git.** It is already listed in `.gitignore`. Add these variables in your hosting platform's Environment Variables dashboard instead:

- `DB_HOST`
- `DB_PORT` (`4000`)
- `DB_USER`
- `DB_PASSWORD`
- `DB_NAME` (`hostel_management`)
- `ALLOWED_ORIGINS` (`*` or your allowed origins)
- `AUTO_DELETE_ENABLED` (`true` by default — deletes complaints older than `COMPLAINT_RETENTION_DAYS` on startup and periodically while running)
- `COMPLAINT_RETENTION_DAYS` (`2` by default)
- `CLEANUP_INTERVAL_MINUTES` (`60` by default)
- `AUTO_DELETE_ONLY_RESOLVED` (`false` by default — set to `true` to keep unresolved complaints)

You do **not** need to set `DB_SSL_CA` when deploying — the API automatically uses the bundled `certs/isrgrootx1.pem` (public Let's Encrypt root certificate) on Linux and Windows, with `certifi` as a fallback.

### Render / Railway (Python)
- Build Command: `pip install -r requirements.txt`
- Start Command: `uvicorn app.main:app --host 0.0.0.0 --port $PORT --proxy-headers --forwarded-allow-ips='*'`
- Health Check Path: `/health`

### Docker
```bash
docker build -t hostel-complaint-api .
docker run -p 8000:8000 --env-file .env hostel-complaint-api
```

## Android Studio Integration (Retrofit Example)

Set your Retrofit base URL to your deployed HTTPS URL (with trailing slash), e.g. `https://your-app.onrender.com/`.

```kotlin
data class ComplaintRequest(
    val student_name: String,
    val room_number: String,
    val category: String,
    val description: String
)

data class ComplaintResponse(
    val id: Int,
    val student_name: String,
    val room_number: String,
    val category: String,
    val description: String,
    val status: String,
    val submitted_at: String
)

data class ComplaintListResponse(
    val count: Int,
    val complaints: List<ComplaintResponse>
)

interface HostelApiService {
    @POST("api/v1/complaints")
    suspend fun submitComplaint(@Body body: ComplaintRequest): Response<ComplaintResponse>

    @GET("api/v1/complaints")
    suspend fun trackComplaints(
        @Query("student_name") studentName: String,
        @Query("room_number") roomNumber: String
    ): Response<ComplaintListResponse>

    @GET("api/v1/complaints/{id}")
    suspend fun getComplaint(@Path("id") id: Int): Response<ComplaintResponse>
}
```

## Security Notes

- The `users` table currently stores plaintext passwords to stay compatible with your existing Tkinter desktop app. `/api/v1/auth/login` uses constant-time comparison (`hmac.compare_digest`) and never returns passwords. When you are ready to upgrade both Tkinter and FastAPI together, switch to hashed passwords (e.g. `bcrypt` / `argon2`).
- If database credentials were ever shared in chat or committed anywhere, rotate the password in TiDB Cloud and update `.env` and your hosting environment variables.
