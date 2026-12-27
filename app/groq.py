"""Optional help from Groq, only when the person saved their own key: speech recognition for the short pieces that the
models on this computer couldn't hear, and a bigger AI for titles and descriptions if the person chose that."""
import io, json, math, os, re, time, urllib.error, urllib.request, uuid, wave
import core

URL = os.getenv("CLIPPER_GROQ", "https://api.groq.com/openai/v1")
KEYS_PAGE = "https://console.groq.com/keys"
MODEL = "whisper-large-v3"
KEY_FILE = core.DATA / "groq_key.txt"      # not in settings.json, so the key never travels with settings, jobs or logs
TROUBLE = []                               # filled when Groq failed, so the same video may ask again another day
PIECE = 600                                # seconds per upload; free accounts may send 25 MB, this is 19 MB


def key():
    try:
        return KEY_FILE.read_text(encoding="utf-8").strip()
    except OSError:
        return ""


def call(path, secret, body=None, kind=None):
    headers = {"Authorization": "Bearer " + secret, "User-Agent": "Clipwich/" + core.VERSION}
    if kind:
        headers["Content-Type"] = kind
    for again in (True, False):
        try:
            with urllib.request.urlopen(urllib.request.Request(URL + path, body, headers), timeout=120) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            wait = e.headers.get("retry-after", "")
            if e.code == 429 and again and re.fullmatch(r"\d+(\.\d+)?", wait) and float(wait) <= 30:
                time.sleep(float(wait) + 0.5)
                continue
            raise RuntimeError({401: "Groq didn't accept the key. Copy it again from the Groq website.",
                                403: "Groq refused the request. Check your account on the Groq website.",
                                413: "the piece was too long for Groq",
                                429: "the free Groq limit is used up for now"}.get(e.code, f"Groq answered with error {e.code}")) from None
        except OSError:
            raise RuntimeError("Groq couldn't be reached. Check your internet connection.") from None


def chat(model, messages, schema):
    """One written answer that follows a schema."""
    body = {"model": model, "messages": messages, "temperature": 0.8, "max_completion_tokens": 4000, "reasoning_effort": "low",
            "response_format": {"type": "json_schema", "json_schema": {"name": "texts", "strict": True, "schema": schema}}}
    secret = key()
    if not secret:
        raise RuntimeError("no Groq key saved")
    got = json.loads(call("/chat/completions", secret, json.dumps(body).encode(), "application/json")["choices"][0]["message"]["content"])
    if not isinstance(got, dict):
        raise ValueError("unusable answer")
    return got


def save_key(text):
    """Test a key and keep it; an empty one removes it."""
    secret = text.strip()
    if not secret:
        KEY_FILE.unlink(missing_ok=True)
        return False
    if not re.fullmatch(r"[\w-]{20,200}", secret):
        raise ValueError("That doesn't look like a Groq key. It is one long word that starts with gsk_.")
    try:
        call("/models", secret)
    except RuntimeError as e:
        raise ValueError(str(e)) from None
    KEY_FILE.write_text(secret, encoding="utf-8")
    if not core.WINDOWS:
        KEY_FILE.chmod(0o600)
    return True


def plain(word):
    return re.sub(r"[^\w']", "", word.lower())


def words_from(data, offset):
    """Groq's words come with times but maybe without punctuation, so take that from the full sentences."""
    segments = data.get("segments") or []
    written = " ".join(s.get("text", "") for s in segments).split() or data.get("text", "").split()
    out, k = [], 0
    for w in data.get("words") or []:
        text, begin, end = str(w["word"]).strip(), float(w["start"]), float(w["end"])
        if not plain(text):
            continue
        for j in range(k, min(k + 4, len(written))):
            if plain(written[j]) == plain(text):
                text, k = written[j], j + 1
                break
        seg = next((s for s in segments if s.get("start", 0) - 0.05 <= begin <= s.get("end", 0) + 0.05), None)
        sure = math.exp(min(0, seg.get("avg_logprob", 0))) if seg else 1.0
        out.append({"start": round(begin + offset, 3), "end": round(end + offset, 3), "word": text, "p": sure})
    return out


def listen(wav, language=""):
    try:
        return hear(wav, language)
    except RuntimeError as e:
        TROUBLE.append(str(e))
        raise


def hear(wav, language):
    secret, words = key(), []
    if not secret:
        raise RuntimeError("no Groq key saved")
    with wave.open(str(wav)) as w:
        rate, offset = w.getframerate(), 0
        while raw := w.readframes(rate * PIECE):
            sound = io.BytesIO()
            with wave.open(sound, "wb") as part:
                part.setnchannels(1); part.setsampwidth(2); part.setframerate(rate)
                part.writeframes(raw)
            fields = [("model", MODEL), ("response_format", "verbose_json"), ("temperature", "0"),
                      ("timestamp_granularities[]", "word"), ("timestamp_granularities[]", "segment")]
            if re.fullmatch(r"[a-z]{2,3}", language):
                fields.append(("language", language))
            edge = uuid.uuid4().hex
            body = b"".join(f'--{edge}\r\nContent-Disposition: form-data; name="{n}"\r\n\r\n{v}\r\n'.encode() for n, v in fields)
            body += (f'--{edge}\r\nContent-Disposition: form-data; name="file"; filename="piece.wav"\r\nContent-Type: audio/wav\r\n\r\n').encode()
            body += sound.getvalue() + f"\r\n--{edge}--\r\n".encode()
            words += words_from(call("/audio/transcriptions", secret, body, f"multipart/form-data; boundary={edge}"), offset)
            offset += len(raw) / 2 / rate
    return words
