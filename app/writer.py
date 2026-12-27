"""The AI that writes titles and descriptions: the one on this computer, or a much bigger one at Groq when the person chose that."""
import json
import groq

GROQ_MODEL = "openai/gpt-oss-120b"

STYLE = """You write the texts for short vertical gaming clips on YouTube Shorts and TikTok. You are good at it: your texts sound like a real fan telling a friend, not like an advert.

A good title
- is about this one moment: name the thing, the person or the choice that makes it special
- makes somebody curious without giving away the ending, and never promises what the clip doesn't show
- is short, 30 to 60 characters, in simple everyday words, as one thought
- may put ONE word in capitals for stress, may have one emoji at the end, and mostly has neither

Never write
- swear words, insults, slurs or anything sexual, not in a quote and not with stars like f***. Say what happens instead
- empty phrases that fit any clip: "you won't believe", "insane moment", "epic", "hilarious", "must watch", "wait for it", "gone wrong"
- things that nobody said or that you can't know. Speech recognition mishears words, so leave out anything that makes no sense

These show the tone, for other clips. Don't reuse their words:
- "He trusted the wrong teammate"
- "Chat warned him about that door"
- "One drone ruined his whole round"
- "He did NOT expect that answer"
- "The quietest thank you of the year"
"""


def by_groq(s):
    return s.get("writer") == "groq" and bool(groq.key())


def write(messages, props, s, note=print):
    """The answer as a dictionary, and who wrote it. When Groq can't, the AI on this computer does."""
    schema = {"type": "object", "properties": props, "required": list(props), "additionalProperties": False}
    if by_groq(s):
        try:
            return groq.chat(GROQ_MODEL, messages, schema), "groq"
        except (RuntimeError, ValueError, KeyError, TypeError) as e:
            note(f"Groq couldn't write this ({str(e)[:120]}), using the AI on this computer")
    import engine
    model = s["model"]
    engine.ready_ollama(model)
    body = {"model": model, "stream": False, "think": "low" if model.startswith("gpt-oss") else False, "keep_alive": "10m", "format": schema,
            "options": {"num_ctx": 8192, "temperature": 0.7}, "messages": messages}
    with engine.ollama("/api/chat", body, 600) as r:
        return json.loads(json.load(r)["message"]["content"]), "local"
