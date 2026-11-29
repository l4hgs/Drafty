# `{ Drafty }` — Glossary of Terms

| Term | Definition |
| :--- | :--- |
| **AAC (`.m4a`)** | Advanced Audio Coding packaged in an MPEG-4 container. Drafty's `AudioRecorder` captures mono voice memos at 44.1 kHz and 128 kbps (~16 KB/sec). |
| **AES-256-GCM** | Advanced Encryption Standard with a 256-bit key in Galois/Counter Mode, providing both confidentiality and authenticity (128-bit GCM tag). Used by `SupabaseAuthManager` to encrypt tokens at rest. |
| **AndroidKeyStore** | Android's hardware-backed cryptographic key container (`KeyStore.getInstance("AndroidKeyStore")`) that keeps encryption keys isolated from app files and backups. |
| **ASR (Automatic Speech Recognition)** | Converting spoken audio into text. Drafty uses OpenAI `gpt-4o-mini-transcribe` with automatic fallback to `whisper-1`. |
| **Bearer JWT** | A JSON Web Token sent in the HTTP `Authorization: Bearer <token>` header by `NetworkClient.authInterceptor` and verified by FastAPI (`backend/auth.py`). |
| **Brand Voice Prompt** | Optional creator style instruction (e.g., *"Energetic student tech creator, concise & witty"*) stored in `user_profiles` and injected into AI parsing and hook regeneration prompts. |
| **Clock-Drift Guard** | Backend check in `transcribe_and_parse` that detects when `client_timestamp` differs from server UTC by more than 24 hours (`86,400s`) and snaps it to server time while preserving the client's timezone offset. |
| **Cold Start** | Delay (~22s on Render's free tier) when an inactive web service spins back up. Drafty sends a silent `/health` warm-up ping on app launch to wake the server early. |
| **ConnectivityManager.NetworkCallback** | Android system callback used by `OfflineQueueManager` to detect `Wi-Fi`, `Cellular`, or `Offline` states and automatically flush queued voice memos when internet returns. |
| **Content Container (`IdeaContainer`)** | The structured JSON/Room object produced from a voice memo, containing `title`, `summary`, `metadata`, `assets` (hooks, caption, CTA, hashtags), `creative_direction` (shot list), and `schedule`. |
| **Drafted (`com.example.drafted`)** | Companion Flutter editorial calendar app ([l4hgs/Drafted](https://github.com/l4hgs/Drafted)) sharing Drafty's Supabase Auth and `public.posts` table. |
| **FastAPI** | Python 3.12 async web framework powering Drafty's REST API, validation, rate limiting, and OpenAI/Supabase orchestration. |
| **GlassToast** | Custom frosted-glass floating notification pill rendered inside Drafty screens (used for confirmations, Undo actions, and mic permission prompts). |
| **GoTrue** | Supabase's authentication service handling Email/Password sign-up, token refresh, logout, and Google OAuth. |
| **Hands-Free Lock** | Gesture on Drafty's hold-to-talk button: sliding left or right locks recording so the creator can speak longer memos without holding the button. |
| **HapticChoreographer** | Custom tactile feedback helper in `Common.kt` providing distinct vibration cues for press-down, lock, cancel, and success states. |
| **Hook (`hook_options` / `hook_preview`)** | The opening 1-sentence scroll-stopper for a short-form video or post. Drafty generates 3 options and lets the creator tap to set a **Primary Hook** synced to Drafted. |
| **HorizontalPager** | Jetpack Compose Foundation pager used for the 5-step Onboarding flow and the 3-tab Idea Container (`Script`, `Creatives`, `Schedule`). |
| **IDOR (Insecure Direct Object Reference)** | Vulnerability where one user accesses another user's records by ID. Prevented in Drafty by verifying the JWT `user_id` on every backend container endpoint and enforcing Supabase RLS. |
| **Moshi** | Kotlin JSON library (with KSP codegen) used by Retrofit to serialize/deserialize API payloads. |
| **Network Security Config** | `network_security_config.xml` restricting Android network traffic to HTTPS, allowing cleartext HTTP only for local `127.0.0.1` and `10.0.2.2` development. |
| **Offline Queue (`pending_voice_notes`)** | Local Room table storing `.m4a` file paths and retry metadata when a recording is made offline or interrupted mid-upload. |
| **omni-moderation-latest** | OpenAI's content moderation model run in parallel with `gpt-4o-mini` to block unsafe or harmful content (`422 CONTENT_BLOCKED`). |
| **Pydantic v2** | Python schema validation library (`extra="forbid"`) ensuring `gpt-4o-mini` Structured Outputs and API payloads strictly match Drafty's data contract. |
| **Room** | Android SQLite persistence library storing `idea_containers` and `pending_voice_notes` locally for offline-first browsing and caching. |
| **Row-Level Security (RLS)** | PostgreSQL access control in Supabase (`003_harden_rls_auth_only.sql`) ensuring authenticated users can only read/write rows matching `auth.uid()`. |
| **Sliding-Window Rate Limiter** | In-memory backend limiter (`_enforce_ai_rate_limit`) capping AI endpoints at 15 requests per 5 minutes per user/IP (`429 RATE_LIMITED`). |
| **Structured Outputs** | OpenAI feature forcing `gpt-4o-mini` to return JSON conforming strictly to the `ParsedContent` Pydantic schema. |
| **Supabase Storage (`voice-drafts`)** | Private cloud bucket where raw `.m4a`/`.mp4`/`.wav` recordings are archived non-blockingly under `<user_id>/<uuid>.<ext>`. |
