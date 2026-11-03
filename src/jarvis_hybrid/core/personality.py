"""Small, validated local preferences; never changes tool permissions."""
from dataclasses import dataclass
from pathlib import Path
import re
import tomllib
import unicodedata


def normalized(text):
    return ''.join(c for c in unicodedata.normalize('NFD', text.casefold())
                   if unicodedata.category(c) != 'Mn')


@dataclass(frozen=True)
class Personality:
    language: str = 'Auto'
    style: str = 'Natural'
    sarcasm: str = 'Off'
    length: str = 'Balanced'

    def __post_init__(self):
        for key, values in {'language': {'Auto', 'Română', 'English'},
                            'style': {'Professional', 'Natural', 'JARVIS'},
                            'sarcasm': {'Off', 'Low', 'Medium'},
                            'length': {'Short', 'Balanced', 'Detailed'}}.items():
            if getattr(self, key) not in values:
                raise ValueError(f'Preferință invalidă: {key}')

    @classmethod
    def load(cls, path: Path):
        if not path.exists():
            return cls()
        data = tomllib.loads(path.read_text(encoding='utf-8-sig'))
        if set(data) != {'personality'}:
            raise ValueError('Se permite numai secțiunea [personality].')
        return cls(**data['personality'])

    def language_for(self, prompt):
        text = normalized(prompt)
        explicit = re.findall(r'(?:raspunde|scrie|explica|answer|respond|reply|write)\b[^.!?\n]{0,35}?\bin\s+(?:limba\s+)?(romana|romanian|engleza|english)', text)
        if explicit:
            return 'Română' if explicit[-1] in {'romana', 'romanian'} else 'English'
        if self.language != 'Auto':
            return self.language
        words = set(re.findall(r'\w+', text))
        ro = len(words & {'ce', 'este', 'sunt', 'cum', 'despre', 'salut', 'explica', 'calculeaza', 'rezolva', 'scrie', 'care', 'si', 'un', 'o', 'amfibienii'})
        en = len(words & {'what', 'is', 'are', 'how', 'hello', 'explain', 'calculate', 'write', 'the', 'and', 'about'})
        return 'Română' if ro > en else 'English' if en > ro else 'Auto'

    def instruction(self, prompt):
        language = self.language_for(prompt)
        length = {'Short': '1–2 propoziții', 'Balanced': '2–5 propoziții concise',
                  'Detailed': 'cel mult 200 de cuvinte'}[self.length]
        return (
            f'Limba: {language} (Auto = limba întrebării curente); cererea explicită de limbă are prioritate. '
            'În română folosește diacritice, gramatică și vocabular natural; nu inventa cuvinte. '
            'Evită englezismele inutile, păstrează numele tehnice necesare. '
            'Răspunde numai întrebării curente; istoricul servește doar continuărilor relevante. '
            'Folosește terminologie corectă; recunoaște incertitudinea, nu inventa fapte sau surse. '
            'Oferă răspunsul util, fără procesul intern de raționament. '
            f'Stil: {self.style}; calm, precis, politicos. Lungime: {self.length}, {length}, dacă utilizatorul nu cere altfel. '
            f'Sarcasm: {self.sarcasm}; niciodată în contexte medicale, urgente sau sensibile. '
            'Exactitatea are prioritate față de personalitate. '
        )
