# `{ Drafty }` — Features Guide

**App Version:** `v2.0.2` (`versionCode = 4`)  
**Platform:** Native Android 7.0+ (Kotlin + Jetpack Compose Material 3) + FastAPI + Supabase + OpenAI

---

## 1. Mandatory 5-Step Onboarding & Unified Authentication
Implemented in [OnboardingScreen.kt](../android/app/src/main/java/com/cs312/drafty/ui/screens/OnboardingScreen.kt) and [SupabaseAuthManager.kt](../android/app/src/main/java/com/cs312/drafty/core/auth/SupabaseAuthManager.kt):
- **5-Step `HorizontalPager` Flow:** Introduces `{ Drafty }` (`IDLE`), Hold & Hands-Free Lock (`LISTENING`), Structured Drafts (`THINKING`), Creator Profile setup (`Brand Name` + optional `Brand Voice Prompt`), and Unified Account Sign-In / Sign-Up.
- **Unified Supabase Auth:** Supports **Email + Password** (with password visibility toggle, HTTPS email confirmation landing page at `/auth/verified`, and a 60-second resend cooldown modal) and **Continue with Google** OAuth (`drafty://auth-callback`).
- **Proactive Microphone Permission:** Requests `RECORD_AUDIO` at the end of onboarding and checks it on Home, showing a `GlassToast` prompt if denied.

---

## 2. Voice-First Home Screen & Hold / Lock-to-Talk Capture
Implemented in [HomeScreen.kt](../android/app/src/main/java/com/cs312/drafty/ui/screens/HomeScreen.kt), [AudioRecorder.kt](../android/app/src/main/java/com/cs312/drafty/core/audio/AudioRecorder.kt), and [LiquidGlassRecordingOverlay.kt](../android/app/src/main/java/com/cs312/drafty/ui/components/LiquidGlassRecordingOverlay.kt):
- **Ambient Home Canvas:** Displays the `{ Drafty }` pixel wordmark, personalized `"hey, <name>"` greeting, latest-idea quick-resume pill, and tap-to-seed floating prompt bubbles ([PixelSpeechBubble.kt](../android/app/src/main/java/com/cs312/drafty/ui/components/PixelSpeechBubble.kt)).
- **Notched Liquid-Glass Dock:** Cradles the protruding Drafty capture button over a pink-to-orange radial ombré with quick-access buttons for **Offline Queue** and **Recent Ideas**.
- **Gestures & Tactile Feedback:**
  - **Press & Hold:** Starts `MediaRecorder` (`.m4a`, 44.1 kHz, 128 kbps) and opens the full-screen frosted recording overlay with a live `WaveformVisualizer` and rotating RGB edge wave.
  - **Slide Left/Right:** Engages **Hands-Free Lock** with a **Stop & Draft** button for longer memos.
  - **Slide Up:** Cancels and deletes the recording immediately.
  - **Silent-Mic Guard (`v2.0.1`):** Tracks peak microphone amplitude (`MIN_SPEECH_AMPLITUDE = 400`) and discards silent or < 1s taps locally so empty audio never triggers AI hallucinations.

---

## 3. Parallel AI Transcription, Safety Moderation & Structuring
Implemented in [main.py](../backend/main.py) and [ai_service.py](../backend/services/ai_service.py):
- **Speech-to-Text:** Transcribes `.m4a`/`.mp4`/`.wav` uploads (2 KB – 25 MB) via `gpt-4o-mini-transcribe` with automatic fallback to `whisper-1`.
- **Concurrent Context Lookups:** Fetches the creator's `brand_voice` and 15 most recent scheduled dates (`booked_dates`) while transcribing.
- **Parallel Safety & Parsing:** Runs OpenAI `omni-moderation-latest` concurrently with `gpt-4o-mini` Structured Outputs (validated by Pydantic v2). Flagged content cancels parsing and returns `422 CONTENT_BLOCKED`.
- **Non-Blocking Archival:** Uploads raw audio to the private `voice-drafts` Supabase Storage bucket and finalizes `voice_drafts` status in the background so the client gets the response faster.
- **Cold-Start Mitigation:** Android fires a silent `GET /health` warm-up ping on launch and shows a reassurance message if Render takes > 6 seconds to respond.

---

## 4. Conflict-Free Smart Scheduling
Implemented in [ai_service.py](../backend/services/ai_service.py) and [db_service.py](../backend/services/db_service.py):
- **Avoids Double-Booking:** Passes the creator's recently scheduled dates to the AI prompt so new ideas land on open days.
- **24-Hour Clock-Drift Guard:** Clamps `client_timestamp` to server UTC if the device clock is off by more than 24 hours, preserving the creator's timezone offset.
- **Deterministic Date & Weekday Normalization:** Forces `recommended_date` to fall 1–14 days ahead (falling back to the first unbooked day) and computes `recommended_day` directly via `strftime("%A")`.

---

## 5. Swipeable Idea Container (`Script` · `Creatives` · `Schedule`)
Implemented in [IdeaContainerScreen.kt](../android/app/src/main/java/com/cs312/drafty/ui/screens/IdeaContainerScreen.kt):
- **3-Tab `HorizontalPager` & Landscape Two-Pane Layout:** Smoothly swipe across **Script** (Slate Blue), **Creatives** (Dusty Rose), and **Schedule** (Forest Sage), or view side-by-side on wide/landscape screens.
- **Tap-to-Select Primary Hook:** Choose any of the 3 generated hooks as Primary; Drafty places it first when copying, sharing, or syncing to Drafted.
- **✦ One-Tap AI Hook Regeneration:** Calls `POST /api/v1/containers/{id}/regenerate-hooks` to generate 3 fresh, non-repeating hooks matching your brand voice.
- **Unified Inline Edit / Cancel:** Edit the title, caption/script, CTA, and shot-list items inline, or tap Cancel to revert.
- **Copy & Native Share:** One-tap copy (Script or Shot List) and Android Share Sheet export.

---

## 6. Library Management, Offline Queue & Creator Profile
Implemented in [HomeScreen.kt](../android/app/src/main/java/com/cs312/drafty/ui/screens/HomeScreen.kt), [OfflineQueueManager.kt](../android/app/src/main/java/com/cs312/drafty/core/network/OfflineQueueManager.kt), and [DraftyViewModel.kt](../android/app/src/main/java/com/cs312/drafty/ui/DraftyViewModel.kt):
- **Recent Ideas Sheet:** Displays `IDEAS · SYNCED · DRAFTS` counters, live search (by title, pillar, or platform), status/platform filter chips, `"Hook: ..."` preview cards, and `SwipeToDismissBox` deletion with a frosted `GlassToast` **Undo** action.
- **Offline Queue & Auto-Sync:** Failed or offline recordings persist in Room (`pending_voice_notes`) and automatically upload in FIFO order when `ConnectivityManager.NetworkCallback` detects connectivity (while signed in). Users can also inspect, retry, or discard queued memos in `OfflineQueueSheet`.
- **Creator Profile Sheet (`v2.0.1`):** Edit `Brand / Creator Name` and `Brand Voice Prompt` with inline error feedback, non-blocking background queue flush, and **Sign Out**.

---

## 7. Live Sync & 1-Tap Handoff to Companion `Drafted`
Implemented in [main.py](../backend/main.py), [db_service.py](../backend/services/db_service.py), and [IdeaContainerScreen.kt](../android/app/src/main/java/com/cs312/drafty/ui/screens/IdeaContainerScreen.kt):
- **Direct Calendar Upsert (`POST /api/v1/containers/{id}/schedule-to-drafted`):** Saves any pending edits, marks the container as synced, and upserts a formatted row directly into Drafted's `public.posts` table under the user's `auth.uid()`.
- **1-Tap App Handoff:** After scheduling, Drafty's celebration modal offers **View in Drafted →**, launching `com.example.drafted` directly (or copying a formatted schedule summary if Drafted isn't installed).

---

## 8. Security & Privacy Hardening
- **On-Device Encryption:** `access_token` and `refresh_token` are encrypted with **AndroidKeyStore AES-256-GCM** (`SupabaseAuthManager.kt`).
- **Full Wipe on Sign-Out:** Clears auth prefs, profile prefs, Room `idea_containers`, Room `pending_voice_notes`, and all `.m4a` files in `voice_queue/`, then resets navigation to Onboarding.
- **App & Transport Hardening:** `android:allowBackup="false"`, HTTPS-only `network_security_config.xml`, and `BuildConfig.DEBUG`-only HTTP logging.
- **API & Database Protection:** Verified Bearer JWTs, IDOR ownership checks on all container endpoints, strict `auth.uid()` RLS policies (`003_harden_rls_auth_only.sql`), sliding-window AI rate limiting (`15 req / 5 min`), and HTTP security headers.
