"""Identify a complete, unmodified U1 firmware tree without executing its files."""
import hashlib
import json
from pathlib import Path
import stat

PROFILES = json.loads(Path(__file__).with_name('profiles.json').read_text())
SERVICES = {'etc/init.d/S60klipper', 'etc/init.d/S90lmd'}


def installed_path(name):
    return 'overlay/' + name if name in SERVICES else name


def identify(root, *, installed=False):
    root = Path(root).resolve(strict=True)
    if root == Path('/') or (root/'proc').exists():
        raise ValueError('Offline fixture required')
    paths = next(iter(PROFILES.values())).keys()
    observed = {}
    for name in paths:
        path = root
        for part in Path(installed_path(name) if installed else name).parts:
            path = path / part
            if path.is_symlink():
                raise ValueError('Linked firmware path: ' + name)
        info = path.stat()
        if not stat.S_ISREG(info.st_mode) or info.st_size > 32*1024*1024:
            raise ValueError('Invalid firmware file: ' + name)
        observed[name] = hashlib.sha256(path.read_bytes()).hexdigest()
    matches = [version for version, pins in PROFILES.items() if observed == pins]
    if len(matches) != 1:
        raise ValueError('Unknown or mixed U1 firmware')
    return matches[0]
