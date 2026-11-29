"""Opt-in adaptive output targets and optional exact named-encoding counts."""
from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache

_ENCODINGS = ('o200k_base', 'cl100k_base')


@lru_cache(maxsize=2)
def _encoding(name):
    try:
        import tiktoken
    except ImportError:
        raise ValueError('Named token measurement needs the optional metrics extra (tiktoken)') from None
    try:
        return tiktoken.get_encoding(name)
    except (OSError, ValueError) as exc:
        raise ValueError(f'Cannot load requested token encoding {name}: {exc}') from exc


@dataclass(frozen=True)
class TokenBudget:
    target: int | None = None
    encoding: str | None = None
    adaptive: bool = False

    def __post_init__(self):
        if self.target is not None and (type(self.target) is not int or not 64 <= self.target <= 100000):
            raise ValueError('token_budget must be an integer from 64 to 100000')
        if self.encoding is not None and self.encoding not in _ENCODINGS:
            raise ValueError('encoding must be o200k_base or cl100k_base')
        if type(self.adaptive) is not bool:
            raise ValueError('adaptive must be boolean')
        if self.encoding:
            _encoding(self.encoding)

    @property
    def active(self):
        return self.target is not None or self.encoding is not None or self.adaptive

    @property
    def method(self):
        return f'exact {self.encoding} BPE' if self.encoding else 'estimate: ceil(UTF-8 bytes / 4)'

    def count(self, text):
        if self.encoding:
            return len(_encoding(self.encoding).encode_ordinary(text))
        return (len(text.encode('utf-8')) + 3) // 4

    def char_limit(self, ceiling, *, operation='run', strategy=None, exit_code=None, minimum=512):
        result = ceiling
        if self.adaptive:
            if strategy == 'test-success':
                result = min(result, 1200)
            elif strategy == 'generic' and exit_code == 0:
                result = min(result, 3000)
            elif operation in ('files', 'outline', 'search', 'inspect_symbol', 'index'):
                result = min(result, 4500)
            # Exact reads and mandatory failure inventories get the caller's
            # ceiling; they are not shortened merely because they are source.
        if self.target is not None:
            # Conservative starting point; actual text is measured afterwards.
            result = min(result, self.target * 3)
        return max(minimum, min(ceiling, result))

    def next_limit(self, current, text, minimum):
        if self.target is None:
            return current
        count = self.count(text)
        if count <= self.target or current <= minimum:
            return current
        return max(minimum, min(current-1, int(current * self.target / count * .9)))

    def finish(self, text):
        """Never silently trim mandatory evidence to satisfy a token target."""
        if not self.active:
            return text, None
        count = self.count(text)
        if self.target is not None and count > self.target:
            text += (f'\n[Token target {self.target} exceeded: {count} before this notice '
                     f'({self.method}); retained evidence/continuation takes priority.]\n')
        return text, {
            'method': self.method,
            'target': self.target,
            'tokens': self.count(text),
            'target_exceeded': self.target is not None and self.count(text) > self.target,
            'adaptive': self.adaptive,
        }
