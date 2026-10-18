import sys
from egxlab.ops.ca_transcript import _interactive
_interactive(None)
print('gate passed', flush=True)
try:
    print('read', repr(input('phrase: ')))
except EOFError:
    print('EOF')
