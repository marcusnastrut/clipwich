"""No swearing in anything the app writes for a post: titles, descriptions, captions for TikTok, hashtags and opening texts.
What people say in the clip isn't touched."""
import re

# never repaired: a text with one of these is thrown away
SLUR = re.compile(r"\b(nigg\w*|fag|fags|faggot\w*|retard\w*|tranny\w*|kike\w*|chink\w*|spic|spics|rape\w*|rapist\w*|kill (?:your|my|him|her)self|kys|suicid\w*|"
                  r"nazi\w*|hitler|pédé\w*|négro\w*|bougnoul\w*)\b", re.I)
# whole expressions first, so what is left still reads well
SAY = [(r"what the (?:actual )?(?:f+u*c*k+\w*|hell|heck|shit|f)\b", "what"), (r"\b(who|why|how|where|when) the (?:f+u*c*k+\w*|hell|f)\b", r"\1"),
       (r"\bholy (?:f+u*c*k+\w*|shit|crap|fucking shit)\b", "oh wow"), (r"\boh shit\b", "oh no"), (r"\b(?:no|zero) shit\b", "no kidding"),
       (r"\bfuck(?:ed|ing|s)? up\b", "messed up"), (r"\bfuck(?:s|ed|ing)? around\b", "mess around"), (r"\b(?:the )?fuck out of (?:here|there)\b", "out of here"),
       (r"\b(?:beats?|kick(?:s|ed)?|whoop(?:s|ed)?) (?:his|their) ass(?:es)?\b", "beat them"), (r"\b(?:beats?|kick(?:s|ed)?|whoop(?:s|ed)?) (my|your|her) ass\b", "beat them"),
       (r"\bbad[- ]?ass\b", "great"), (r"\bc'est de la merde\b", "c'est nul"), (r"\bde merde\b", "nul"), (r"\bputain de\b", "sacré"), (r"\bpiss(?:ed)? off\b", "angry"), (r"\bpissed\b", "angry"),
       (r"\b(smart|dumb|lazy|crazy|big)[- ]?ass\b", r"\1"), (r"\bmy ass\b", "me"), (r"\bhis ass\b", "him"), (r"\bfuck(?:ing)? (?:yes|yeah)\b", "yes"),
       (r"\bfuck no\b", "no way"), (r"\bhell no\b", "no way"), (r"\bhell yea?h?\b", "yes"), (r"\bfuck (you|this|that|it|him|her|them)\b", r"enough of \1"),
       (r"\bgives? a (?:fuck|shit|damn)\b", "care"), (r"\bbull ?shit\b", "nonsense"), (r"\b(?:shit|crap)ty\b", "bad"), (r"\bshits?\b", "stuff"), (r"\bcrap\b", "stuff"),
       (r"\bwtf\b", "what"), (r"\bstfu\b", "be quiet"), (r"\b(?:asshole|dickhead|motherfucker|bastard|prick|douchebag|son of a bitch)(s?)\b", r"guy\1")]
SAY = [(re.compile(a, re.I), b) for a, b in SAY]
RUDE = re.compile(r"\b(\w*f+u+c+k\w*|f+u+k+|f+c+k\w*|wtf|stfu|lmfao|(?:bull|horse|bat|dip)?shit(?:s|ty|ting|ted|head\w*|show|hole|post\w*)?|bitch\w*|biatch|cunt\w*|(?-i:dicks?)|dickhead\w*|cocks?|cocksuck\w*|puss(?:y|ies)|"
                  r"(?:dumb|bad|jack|smart|fat)?ass(?:es)?|assholes?|arseholes?|bastards?|whores?|slut\w*|twats?|wank\w*|prick|pricks|piss\w*|crap\w*|(?:god)?damn\w*|goddam\w*|"
                  r"tits|titties|cum|jizz|porn\w*|douche\w*|bollocks|putain\w*|pute|putes|merde\w*|connard\w*|connasse\w*|salope\w*|salaud\w*|encul\w*|bordel|couilles?|nique\w*|"
                  r"ntm|fdp|mierda\w*|puta|puto|joder|coño|cabr[oó]n\w*|pendej\w*|schei(?:ß|ss)\w*|arschloch|fotze)\b"
                  r"|\b[a-z]+[*]+[a-z*]*(?!\w)|\b(?:sh[!1i]+t|b[!1]tch|f[@#$%&!]+\w*|a[$]{2})(?!\w)|(?:what|who|why|how|where) the hell\b|\bhell (?:no|yeah?)\b", re.I)


def rude(text):
    return bool(RUDE.search(str(text)) or SLUR.search(str(text)))


def tame(text):
    """The same text without the swearing, or nothing if it can't be saved."""
    text = str(text).strip()
    if not rude(text):
        return text
    if SLUR.search(text):
        return ""
    for find, say in SAY:
        text = find.sub(lambda m, say=say: (lambda t: t[:1].upper() + t[1:] if m[0][:1].isupper() else t)(m.expand(say)), text)
    text = RUDE.sub("", text)
    text = re.sub(r"\(\s*\)|\[\s*\]|\"\s*\"|“\s*”", "", text)
    text = re.sub(r"[ \t]+", " ", re.sub(r"\s+([,.!?…:;])", r"\1", text))
    text = re.sub(r"([,:;])(?=[,.!?])", "", re.sub(r"^[\s,.!?:;…*-]+", "", text)).strip()
    return text[:1].upper() + text[1:] if len(re.findall(r"\w+", text)) > 1 else ""


def first(*texts):
    """The first of these that can be used."""
    return next((t for t in map(tame, texts) if t), "You have to see this")
