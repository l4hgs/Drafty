# `{ Drafty }` — Questions & Answers (Q&A)

**App Version:** `v2.0.1` (`versionCode = 3`)  
**Repository:** [l4hgs/Drafty](https://github.com/l4hgs/Drafty) · **Companion App:** [l4hgs/Drafted](https://github.com/l4hgs/Drafted)  
**Live Backend:** `https://drafty-vh1d.onrender.com/`

---

## 1. General & Purpose

### What is Drafty?
Drafty is a native Android (Kotlin + Jetpack Compose) voice-first AI content assistant for creators. You press and hold (or slide to lock hands-free) to speak a rough content idea, and Drafty turns it into a structured, ready-to-schedule **Idea Container** with hooks, a caption/script, a shot list, hashtags, and a recommended posting slot.

### How does Drafty differ from a normal voice recorder?
A normal voice recorder only saves raw audio. Drafty transcribes your speech, checks content safety, structures your idea into platform-ready assets (`Script`, `Creatives`, `Schedule`), avoids double-booking your calendar, and syncs the final post directly into the **Drafted** calendar app.

### Does Drafty post directly to TikTok, Instagram, or YouTube?
No. Drafty prepares and schedules your content into **Drafted** (`public.posts`). Direct auto-publishing to external social media APIs is out of scope.

---

## 2. Voice Recording & AI Pipeline

### What happens if I tap the mic and don't say anything?
In `v2.0.1`, `DraftyViewModel` tracks peak microphone amplitude (`MIN_SPEECH_AMPLITUDE = 400`) during recording. If the recording is under 1 second, ≤ 1 KB, or purely silent, Drafty discards the file locally and shows `"We couldn't hear any speech. Hold Drafty and speak clearly into your mic."` before uploading—preventing Whisper/GPT hallucinations on empty mic taps.

### Which AI models does Drafty use?
- **Speech-to-Text (ASR):** `gpt-4o-mini-transcribe` by default, with automatic fallback to `whisper-1` ([config.py](../backend/config.py), [ai_service.py](../backend/services/ai_service.py)).
- **Safety Moderation:** `omni-moderation-latest` running in parallel with structuring.
- **Content Structuring & Hook Regeneration:** `gpt-4o-mini` with Pydantic v2 Structured Outputs.

### What audio formats and sizes are accepted?
- **Android client:** Records AAC-in-MP4 (`.m4a`) at 44.1 kHz, 128 kbps mono via `MediaRecorder` ([AudioRecorder.kt](../android/app/src/main/java/com/cs312/drafty/core/audio/AudioRecorder.kt)).
- **Backend API:** Accepts `.m4a` (`audio/m4a`, `audio/x-m4a`), `.mp4` (`audio/mp4`), and `.wav` (`audio/wav`, `audio/x-wav`, `audio/wave`) between **2 KB** (`MIN_AUDIO_BYTES = 2048`) and **25 MB** (`MAX_AUDIO_BYTES = 26214400`).

### How does conflict-free smart scheduling work?
1. The backend fetches `recommended_date` values from your 15 most recent `content_containers` in Supabase (`_get_recent_scheduled_dates`) and tells the AI to avoid them.
2. It guards against client clock drift > 24 hours (`86,400` seconds) by snapping `client_timestamp` to server UTC time while keeping your timezone offset.
3. `_normalize_schedule()` ensures `recommended_date` is 1–14 days in the future (picking the first unbooked day if needed) and deterministically computes `recommended_day` (`chosen.strftime("%A")`) so the weekday is always accurate.

### Why can live cloud drafting take 10–18 seconds on Render's free tier?
Live end-to-end processing runs two sequential AI calls (ASR + ~400–500 token `gpt-4o-mini` Structured Output) across PH → US network hops on Render's shared 0.1 CPU free tier (plus a ~22s cold start after 15 minutes of inactivity). Drafty mitigates this with a silent `/health` warm-up ping on app launch, parallel moderation + parsing, non-blocking audio archival, in-memory TTL caches (`300s` JWT, `60s` brand voice & booked dates), and a `6000ms` cold-start UI reassurance message.

---

## 3. Offline Mode & Mobile Networking

### What happens if I record while offline or lose signal mid-upload?
When an upload fails with `IOException`, `OfflineQueueManager` saves the `.m4a` file path and metadata in Room's `pending_voice_notes` table with status `QUEUED`. When `ConnectivityManager.NetworkCallback` detects an active internet connection (and you are signed in), it automatically flushes the queue in FIFO order, creates the Idea Container, and deletes the temporary `.m4a` file.

### Does Drafty use Mobile IP?
No. Connectivity handover (e.g., Wi-Fi ↔ 4G/5G) is handled at the application layer using Android's `ConnectivityManager.NetworkCallback` and the Room-backed `OfflineQueueManager`.

### Do offline queued memos upload while the app is completely closed?
Currently, `OfflineQueueManager` flushes on startup and while the app process is active. Background uploading via Android `WorkManager` is planned as future work.

---

## 4. Security, Privacy & Authentication

### How are login tokens stored on the device?
`SupabaseAuthManager` encrypts `access_token` and `refresh_token` using **AndroidKeyStore AES-256-GCM** (`AES/GCM/NoPadding`, key alias `drafty_auth_aes_key`) before storing them in `MODE_PRIVATE` `SharedPreferences` (`drafty_auth_session`). Each encryption generates a fresh random IV stored as `enc_v1:<base64_iv>:<base64_ciphertext>`.

### What happens when I tap Sign Out?
`DraftyViewModel.signOut()` runs a full local cleanup:
1. Clears `drafty_auth_session` preferences, resets `activeAccessToken = null`, and sends an async logout request to Supabase `/auth/v1/logout`.
2. Clears your email, brand name, and brand voice from local preferences.
3. Deletes all queued `.m4a` files in `filesDir/voice_queue` and wipes both `pending_voice_notes` and `idea_containers` in Room.
4. Redirects immediately to Onboarding and clears the navigation back stack.

### How does the backend protect user data and OpenAI quota?
- **JWT + IDOR Protection:** `backend/auth.py` verifies Supabase Bearer JWTs and scopes container reads, updates, deletes, hook regeneration, and Drafted sync to the authenticated `user_id`.
- **Row-Level Security (RLS):** Supabase policies (`003_harden_rls_auth_only.sql`) restrict all Drafty and Drafted tables strictly to `auth.uid()`.
- **Rate Limiting:** AI endpoints (`/api/v1/voice/transcribe-and-parse` and `/api/v1/containers/{id}/regenerate-hooks`) are limited to **15 requests per 5 minutes** per user (or IP), returning HTTP `429 RATE_LIMITED` with a `Retry-After` header.
- **Transport & Backup Hardening:** `android:allowBackup="false"` in `AndroidManifest.xml`, HTTPS-only `network_security_config.xml` (cleartext allowed only for `127.0.0.1` and `10.0.2.2` local dev), and HTTP security headers (`X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`, `Cache-Control: no-store` on `/auth/*`).

---

## 5. Companion App (`Drafted`) & Releases

### How do Drafty and Drafted stay in sync?
Both apps share the same Supabase project and authentication (`Email + Password` and `Google OAuth`). Tapping **Schedule to Drafted** calls `POST /api/v1/containers/{id}/schedule-to-drafted`, which upserts the container into Drafted's `public.posts` table with a deterministic 12-digit ID, selected primary hook (`hook_preview`), canonical platforms, format type, caption + CTA + hashtags, and scheduled timestamp. Tapping **View in Drafted →** launches `com.example.drafted` directly.

### Does updating the Android app require a new APK release?
Yes. Render only hosts the Python FastAPI backend (`backend/`). Changes in `android/` (UI, `DraftyViewModel`, recording checks) require rebuilding and publishing a new `.apk` on GitHub Releases (`Drafty-v2.0.1.apk`).
