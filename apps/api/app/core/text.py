import re
import unicodedata


def normalize(text: str) -> str:
    """Minúsculas, sem acento nem pontuação, com um espaço entre as palavras."""
    plain = unicodedata.normalize("NFD", text.lower())
    letters = "".join(char for char in plain if not unicodedata.combining(char))
    return " ".join(re.sub(r"[^a-z0-9\s]", " ", letters).split())
