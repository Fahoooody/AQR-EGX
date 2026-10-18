import sys
from egxlab.ops.ca_transcript import _console_stdin as c
print('stdin', sys.stdin.isatty() if sys.stdin else None, c())
