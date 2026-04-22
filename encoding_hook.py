import sys, os, builtins, io

# Força UTF-8 antes de tudo
os.environ['PYTHONUTF8'] = '1'
os.environ['PYTHONIOENCODING'] = 'utf-8:replace'

# Patch no locale do sistema para retornar UTF-8
try:
    import _bootlocale
    _bootlocale._getdefaultlocale = lambda *args: ('pt_BR', 'UTF-8')
except Exception:
    pass

try:
    import locale
    locale.getpreferredencoding = lambda do_setlocale=True: 'UTF-8'
except Exception:
    pass

# Força UTF-8 no stdout/stderr
for _attr in ('stdout', 'stderr'):
    _s = getattr(sys, _attr, None)
    if _s is None:
        setattr(sys, _attr, open(os.devnull, 'w', encoding='utf-8'))
        continue
    try:
        _s.reconfigure(encoding='utf-8', errors='replace')
    except Exception:
        try:
            if hasattr(_s, 'buffer'):
                setattr(sys, _attr,
                        io.TextIOWrapper(_s.buffer, encoding='utf-8', errors='replace'))
            else:
                setattr(sys, _attr, open(os.devnull, 'w', encoding='utf-8'))
        except Exception:
            pass

# Intercepta TODOS os open() e força UTF-8 quando não há encoding explícito
_orig_open = builtins.open

def _safe_open(file, mode='r', buffering=-1, encoding=None, errors=None,
               newline=None, closefd=True, opener=None):
    if 'b' not in str(mode) and encoding is None:
        encoding = 'utf-8'
        if errors is None:
            errors = 'replace'
    return _orig_open(file, mode, buffering, encoding, errors, newline, closefd, opener)

builtins.open = _safe_open
