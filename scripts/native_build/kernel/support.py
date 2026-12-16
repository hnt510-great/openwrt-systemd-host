"""Copy verified GRUB images separately from Linux payloads."""

from pathlib import Path
import shutil

from native_build.hashing import sha256_file


def check_grub_modules(build: Path):
    """GRUB's module generator can silently omit a module after a partial link."""
    cores = list(build.glob('grub-*/grub-core'))
    if len(cores) != 1:
        raise RuntimeError(f'Expected one GRUB build in {build}')
    core, = cores
    expected = {p.stem for p in core.glob('*.module')}
    actual = {p.stem for p in core.glob('*.mod') if p.stat().st_size}
    if not expected or expected != actual:
        raise RuntimeError(f'Incomplete GRUB module set in {core}: '
                           f'missing={sorted(expected - actual)} extra={sorted(actual - expected)}')


def copy_grub(grub_assets, output):
    grub = output / 'grub'
    grub.mkdir()
    for filename, digest in grub_assets['grub_image_sha256'].items():
        if Path(filename).name != filename:
            raise ValueError('Invalid GRUB filename')
        shutil.copyfile(Path(grub_assets['grub_image_dir']) / filename, grub / filename)
        if sha256_file(grub / filename) != digest:
            raise ValueError('GRUB media changed during assembly')
