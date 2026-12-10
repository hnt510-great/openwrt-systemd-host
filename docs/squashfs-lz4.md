# LZ4 squashfs images

The native x86/64 image builder uses plain LZ4 for both the combined
image's root squashfs and the installer live squashfs. The compressor is
selected in [native-image.py](../scripts/native-image.py). Both payloads
use the effective Kconfig block size (256 KiB by default), reader counts,
and filesystem metadata options. The outer combined `.img.gz` uses the
`native-host` build of pigz. The installer ISO carries one live squashfs
payload, which the installer copies to the installed ROM partition.

## Build and inspect

Prepare the selected profile with the top-level build, or reuse matching
signed APKs and Track 1 assets with `make images NATIVE_CONFIG=<config-file>`.
The image builder uses `build_dir/native-host/staging_dir/host/bin/mksquashfs4`.

```sh
make -j16 V=s NATIVE_CONFIG=configs/x86-64-native-desktop.config
build_dir/native-host/staging_dir/host/bin/mksquashfs4 -help-comp lz4
```

The image manifest beside the combined EFI image records
`partition_layout.squashfs_compression`, the image SHA-256 and the installer
ISO SHA-256. The following checks the ISO and its embedded payload. Choose
a fresh work directory outside the repository.

```sh
python3 scripts/tests/test-installer-components-vm.py --static-only \
  --iso bin/systemd/targets/x86/64-glibc/openwrt-x86-64-generic-installer.iso \
  --work /path/to/isolated/installer-check
```

For direct inspection, use `unsquashfs -s` on the extracted ISO payload.
For the combined image, decompress the disk image to a scratch file, read
GPT partition 2's offset and pass that byte offset to
`unsquashfs -s -offset OFFSET`. Use a scratch disk with space for the
uncompressed image. Test the exact image whose digest appears in the
validation record. [Installer inspection](installer-iso.md)

## Compatibility and recovery

Track 1's x86/64 Linux configuration supports LZ4 and XZ decompression.
The installed kernel, failsafe entry and rescue medium must support the
compression of the installed ROM. Use LZ4-capable rescue media with these
images. Reinstall a matching image via installation media or offline disk
imaging when changing ROM contents or its compression.

The previous XZ comparison, pigz throughput measurements and old image
inspection paths are recorded in [the historical validation](squashfs-lz4-validation.md).
