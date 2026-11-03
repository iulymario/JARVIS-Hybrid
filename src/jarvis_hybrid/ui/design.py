"""UI-only design tokens; model and execution configuration are unaffected."""
from pathlib import Path
from PySide6.QtGui import QColor

BACKGROUND = '#02070E'
PANEL = '#06131F'
CYAN = '#00D9F4'
GOLD = '#F3BD38'
TEXT = '#E0EEF8'
MUTED = '#6E889C'
GAP = 10
SIDEBAR = 196


def tint(color, alpha):
    value = QColor(color)
    value.setAlpha(alpha)
    return value


def stylesheet(compact=False):
    source = Path(__file__).with_name('theme.qss').read_text(encoding='utf-8-sig')
    for key, value in {'BACKGROUND': BACKGROUND, 'PANEL': PANEL,
                       'CYAN': CYAN, 'GOLD': GOLD, 'TEXT': TEXT, 'MUTED': MUTED}.items():
        source = source.replace('@' + key, value)
    if compact:
        source += '''
QLabel#coreState { padding: 3px 6px; font-size: 9px; }
QLabel#heading { font-size: 18px; }
QLabel#clock { font-size: 22px; }
'''
    return source
