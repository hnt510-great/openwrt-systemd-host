"""Copy verified GRUB images separately from Linux payloads."""

from pathlib import Path
import shutil

from native_build.hashing import sha256_file


def copy_grub(grub_assets, output):
    grub = output / 'grub'
    grub.mkdir()
    for filename, digest in grub_assets['grub_image_sha256'].items():
        if Path(filename).name != filename:
            raise ValueError('Invalid GRUB filename')
        shutil.copyfile(Path(grub_assets['grub_image_dir']) / filename, grub / filename)
        if sha256_file(grub / filename) != digest:
            raise ValueError('GRUB media changed during assembly')
