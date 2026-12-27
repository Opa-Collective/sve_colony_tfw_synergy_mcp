#!/usr/bin/env python3
"""Verify the distributed SHA256SUMS before changing local config or state."""
import hashlib
from pathlib import Path
root=Path(__file__).resolve().parent.parent
checked=set()
for line in (root/'SHA256SUMS').read_text().splitlines():
    sha,name=line.split('  ',1)
    p=Path(name)
    if p.is_absolute() or '..' in p.parts or name in checked:
        raise SystemExit('Unsafe or duplicate release manifest entry')
    file=root/p
    if file.is_symlink() or not file.is_file() or hashlib.sha256(file.read_bytes()).hexdigest()!=sha:
        raise SystemExit('Release checksum mismatch: '+name)
    checked.add(name)
print('Release checksums verified:',len(checked),'files')
