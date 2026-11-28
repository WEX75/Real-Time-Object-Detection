# ADR 003: Reorientarea Vigilo către securitate nocturnă și arhitectura pe server

**Data:** 28 Noiembrie 2026
**Status:** Acceptat

## Context
Prototipul inițial viza monitorizarea meselor din cafenele folosind webcam-ul din browser și detecție open-vocabulary (YOLO-World). Pentru produsul final Vigilo, echipa a reorientat aplicația către supravegherea nocturnă a magazinelor mici (detecție comportamentală: staționare prelungită, grupuri, intrări repetate, intruziune și cameră offline), cu validare umană înainte de apelul la 112.

## Decizie
1. **Preluare video pe server (`VideoSource`):** Magazinele utilizează camere IP / DVR-uri cu RTSP, pe care browserul nu le poate accesa direct. Backend-ul citește fluxul (RTSP, fișier video sau dispozitiv local) într-un thread separat și expune fluxul MJPEG 640x480 pe `/api/video_feed`.
2. **Detecție și tracking exclusiv pentru persoane (`yolo11n.pt` + ByteTrack):** Renunțăm la YOLO-World și CLIP în favoarea `yolo11n.pt` (clasa `person`) cu tracking ByteTrack. Nu efectuăm recunoaștere facială sau identificare biometrică (conform GDPR art. 9).
3. **Stocare SQLite cu `sqlite3` standard (Repository pattern):** Înlocuim SQLAlchemy din prototipul de pe `main` cu modulul standard `sqlite3`, eliminând o dependență externă și refolosind structura testată din `feature/vigilo`.
4. **Notificări pe Telegram și retenție minimă a imaginilor:** Nu se înregistrează flux video continuu. Se salvează o singură imagine JPEG per incident (ștearsă automat după perioada de retenție) și se trimite alertă pe Telegram prin `httpx` cu butoane interactive de confirmare.

## Alternative analizate
- **Păstrarea capturii video în browser:** Respinsă deoarece browserul nu poate deschide fluxuri RTSP de la DVR-uri.
- **Păstrarea SQLAlchemy:** Respinsă deoarece adaugă complexitate nenecesară pentru 4 tabele simple, iar repository-urile `sqlite3` sunt deja testate.

## Consecințe
- **Pozitive:** Compatibilitate directă cu camerele existente din magazine, inferență CPU mai rapidă fără CLIP, zero dependențe ORM suplimentare și conformitate GDPR prin lipsa datelor biometrice.
- **Negative / Limitări:** Pipeline-ul video rulează pe server într-un thread dedicat și necesită sincronizare atentă cu motorul de reguli și fluxul MJPEG.
