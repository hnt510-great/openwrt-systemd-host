# Shared-library ABI upgrades

APK packages built by this tree now declare their actual ELF library contracts.
For example, Sunshine linked against Boost 1.92 needs
`so:libboost_log.so.1.92.0`; boost-log provides that exact capability. APK cannot
replace that library with an incompatible SONAME while retaining its consumer.
The original recipe dependencies remain responsible for selecting build inputs,
non-ELF resources and dynamically discovered plugins.

## Build and publication

`scripts/elf-abi.py` reads ELF program headers and dynamic strings directly. It
does not run binaries or depend on the target loader. It handles 32/64-bit ELF,
endianness, stripped binaries, the ELF interpreter, SONAME, NEEDED, RPATH,
RUNPATH, root-relative symlinks and `$ORIGIN`. Relocatable objects/kernel modules
and static binaries do not create shared-library dependencies.

Public libraries provide `so:<SONAME>=0`; their ABI version is part of the
SONAME, rather than the capability's numeric version. Private libraries satisfy
only objects with a matching loader search path, and never become global
providers. A cross-package private library requires the owner's exact package
version. Inherited RPATH is distinguished from direct-only RUNPATH. The explicit
Firefox bootstrap and Samba module loader directories are documented in
`configs/elf-abi-policy.json`. Relative/unknown loader paths never count as ABI
proof: the remaining search paths must resolve the dependency.

Each native payload includes `/usr/lib/apk/packages/<name>.elf.json`. Staged
inventories identify the owners of private libraries. Each provider's
`pkginfo/<name>.sonames` file changes only when its public library capabilities
change; the existing library dependency stamps then rebuild affected consumers.

Within one recipe, APK dependency rules also stage each selected sibling
dependency before checking either the consumer's APK payload or its `.pkgdir`
payload. Building the provider APK alone does not place its libraries in the
target root. This ordering applies regardless of package declaration order and
also holds during parallel builds.

Native packaging reads the M2 toolchain root as an ELF bootstrap context
and uses signed development dependencies in the build sandbox.
The default workspace stores package metadata under
`build_dir/native/staging_dir/pkginfo/`. The native release audit uses the
resulting signed packages.

The [M16 coordinator](lan-apk-feeds.md#native-publication) verifies both staged
indexes and requests each signed APK identity separately. It runs
`apk add --simulate` in an empty offline root, checks the requested version and
package count, and maps every selected name and version back to a unique signed
index digest. A missing or ambiguous selection stops publication. This covers
the default solution for each request, including requests for retained versions.
It does not enumerate every possible world or inspect installed files.

The publisher extracts each userspace identity once for the ELF and ucode
checks. Missing or stale inventories, incorrect library declarations and
unresolved libraries stop publication. The newest-by-name manifest remains
available for [device upgrade checks](apk-upgrade-preflight.md). The ELF check
uses the libraries in each actual solution. For example, a client pinned to an
older library must work with that version. A newer export cannot satisfy the
pin. An additional package can constrain a dependency, so the check covers
consumers pulled in by the request as well. Ucode retains its interpreter and
module ABI locks. Published identities remain immutable, even for metadata-only
changes.

[The native ELF check](../scripts/native_build/release/abi.py) uses the rebuild
analyzer's dynamic symbols and the packaging code's loader paths. Each non-weak
GNU version requirement must have a definition in the named library. Strong
imports may resolve through reachable dependencies. Function and GNU IFUNC
definitions are compatible. A known conflict between functions, objects and
TLS stops publication. Unknown types do not establish a conflict. A default
`foo@@V` satisfies both `foo` and `foo@V`. For an unversioned relocation glibc
also accepts a non-default definition at GNU version index 2, the first
non-base version. Other hidden versions require a matching versioned import.

Shared objects may import unversioned callbacks from a host. A previously
resolved import disappearing from the consumer's entire dependency chain
is an error, even if it had moved into a helper library. For a new combination
the consumer's own solution supplies the comparison. Unattributed callbacks,
runtime loading and C/C++ type layouts still need application testing.

For an older request already present in the active batch, the publisher
recomputes the active solution from its signed indexes. Only existing defects
for that exact request, consumer identity, ELF path and failed requirement may
remain. An additional missing symbol on the same path fails. Latest requests
and newly introduced older identities must pass in full. The publication result
reports the number of affected paths in `retained_abi_incompatibilities` when
nonzero. The receipt lists the requests, consumers and paths under
`stages.userspace.retained_incompatibilities`. No symbol database or list of
exempt packages is kept.

## Validation

Run the focused host tests from the repository root.

```sh
python3 scripts/tests/test-elf-abi.py
python3 scripts/tests/test-native-publish-plan.py
python3 scripts/tests/test-native-release.py
git diff --check
```

Record skipped tests and missing inputs. The separate ucode ABI test
requires [native-host apk](../scripts/tests/README.md#native-fixtures), cc and readelf.
Keep device transaction tests separate from the [M16 checks](native-build-m16-validation.md).
Symbol checks cannot establish C/C++ layout compatibility, arbitrary
symbol interposition or every `dlopen()` contract. See [release allocation](apk-rebuild-release.md)
for same-version changes and [the archived migration](archive/release/elf-migration.md)
for the one-time metadata deployment.
