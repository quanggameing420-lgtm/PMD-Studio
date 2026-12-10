import os, sys
if not __package__:
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    __package__ = 'pmdstudio'
    __import__('pmdstudio')
if len(sys.argv) > 1 and sys.argv[1] == 'gui':
    from .gui import run; run(sys.argv[2:])
else:
    from .cli import main; main()
