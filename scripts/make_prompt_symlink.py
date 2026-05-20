import os
from pathlib import Path

root = Path(__file__).resolve().parents[1]
src = root / 'prompts' / 'cloudcart' / 'v1.0.0.yaml'
link = root / 'prompts' / 'cloudcart' / 'current.yaml'

if link.exists() or link.is_symlink():
    link.unlink()
link.symlink_to(src.name)
print('Created symlink:', link, '->', src.name)
