# SPDX-License-Identifier: GPL-2.0-only
#
# Copyright (C) 2023 Luca Barbato and Donald Hoskins

ifneq ($(__inc_rust_values),1)
__inc_rust_values:=1

# Single source of truth for the Rust version
RUST_VERSION:=1.100.1
RUST_SRC_TARBALL_HASH:=0478d9d8c0e462dfc51bc277c77dab80de8f93d83a39ad8f258bf92e6678a5ad

RUST_DIST_URL:=https://static.rust-lang.org/dist/2026-11-27/

ifeq ($(NATIVE_BUILD),1)

RUSTC:=/usr/bin/rustc
CARGO:=/usr/bin/cargo
RUSTC_TARGET_ARCH:=x86_64-unknown-linux-gnu
RUST_LIBCLANG_PATH:=/usr/lib
RUST_CLANG_PATH:=/usr/bin/clang
CARGO_HOME:=/work/build/.cargo-home
RUST_ABORT_SYSROOT:=/usr/lib/rustlib/immediate-abort

# Compiler bootstrap inputs from the release's src/stage0.
RUST_STAGE0_DATE:=2026-10-01
RUST_STAGE0_VERSION:=1.99.0
RUST_STAGE0_HASH_rustc:=77171ba2a0345fdf2abc4fedda55d6de078dae7a68527c28be8c77dcc9604bd5
RUST_STAGE0_HASH_rust-std:=3e58dff2d0b72196b5ea4e90536e174d400de88564a52694686b81e091169933
RUST_STAGE0_HASH_cargo:=d7674918d28093097614cd9728b6ca60db9ea3038f640f0bd1e9a4188c7568ce

# This Cargo is used by the host download helper only.
RUST_CARGO_URL:=$(RUST_DIST_URL)cargo-$(RUST_VERSION)-$(RUSTC_TARGET_ARCH).tar.xz
RUST_CARGO_HASH:=f0a81f7ea2e3238e85fadb3b9f5bc03111ed368697a04dd350567f6ed836d638

RUST_ARCH_DEPENDS:=@TARGET_x86_64 @USE_GLIBC
RUST_LIBSTD_DYNAMIC = $(or $(RUST_PREFER_DYNAMIC),$(if $(CONFIG_RUST_PREFER_DYNAMIC),1,0))
RUST_PKG_DEPENDS = $(RUST_ARCH_DEPENDS) $(if $(RUST_PREFER_DYNAMIC),	$(if $(filter 1,$(RUST_PREFER_DYNAMIC)),+libstd-rust),+RUST_PREFER_DYNAMIC:libstd-rust)
RUST_PKG_CONFIG_DEPENDS:=CONFIG_DEBUG CONFIG_RUST_PREFER_DYNAMIC CONFIG_RUST_PANIC_IMMEDIATE_ABORT \
	CONFIG_RUST_SCCACHE CONFIG_RUST_SCCACHE_DIR

RUST_NATIVE_ENV = --env CARGO_HOME=$(CARGO_HOME) --env CARGO_NET_OFFLINE=true 	--env LIBCLANG_PATH=$(RUST_LIBCLANG_PATH) --env CLANG_PATH=$(RUST_CLANG_PATH) 	--env RUSTC=$(RUSTC) --env CARGO=$(CARGO)

else

# Paths to host Rust toolchain binaries
RUSTC:=$(STAGING_DIR_HOST)/bin/rustc
CARGO:=$(STAGING_DIR_HOST)/bin/cargo
ifdef CONFIG_USE_RUST_TOOLCHAIN
  RUSTC_ID:=$(shell $(RUSTC) --version --verbose 2>/dev/null)
endif

# Directory holding libclang for bindgen, and the clang next to it: the host
# LLVM, the one built by tools/llvm-bpf or the prebuilt one unpacked into the
# source tree, as selected for the BPF toolchain.
ifdef CONFIG_USE_LLVM_HOST
  RUST_HOST_LLVM_PREFIX:=$(call qstrip,$(CONFIG_BPF_TOOLCHAIN_HOST_PATH))
  RUST_HOST_LLVM_LIBDIRS:= \
	$(if $(RUST_HOST_LLVM_PREFIX),$(RUST_HOST_LLVM_PREFIX)/lib $(RUST_HOST_LLVM_PREFIX)/lib64) \
	$(shell PATH='$(if $(RUST_HOST_LLVM_PREFIX),$(RUST_HOST_LLVM_PREFIX)/bin:)$(PATH)' \
		llvm-config --libdir 2>/dev/null) \
	/usr/lib /usr/lib64 /usr/local/lib
  RUST_LIBCLANG_PATH:=$(firstword $(foreach d,$(RUST_HOST_LLVM_LIBDIRS), \
	$(if $(wildcard $(d)/libclang.so* $(d)/libclang-*.so* $(d)/libclang.dylib),$(d))))
else ifdef CONFIG_USE_LLVM_BUILD
  RUST_LIBCLANG_PATH:=$(STAGING_DIR_HOST)/llvm-bpf/lib
  RUST_CLANG_PATH:=$(STAGING_DIR_HOST)/llvm-bpf/bin/clang
else ifdef CONFIG_USE_LLVM_PREBUILT
  RUST_LIBCLANG_PATH:=$(TOPDIR)/llvm-bpf/lib
  RUST_CLANG_PATH:=$(TOPDIR)/llvm-bpf/bin/clang
endif

# The SDK runs clang through the bundled dynamic loader, and clang then looks
# for its builtin headers next to the loader.
RUST_CLANG_RESOURCE_DIR=$(if $(RUST_CLANG_PATH),$(firstword $(wildcard $(RUST_LIBCLANG_PATH)/clang/*)))

ifeq ($(CONFIG_USE_RUST_TOOLCHAIN)$(CONFIG_RUST_SCCACHE),yy)
  RUST_SCCACHE_DIR:=$(or $(call qstrip,$(CONFIG_RUST_SCCACHE_DIR)),$(TOPDIR)/.sccache)
  RUST_SCCACHE_VARS = \
	RUSTC_WRAPPER=$(STAGING_DIR_HOST)/bin/sccache \
	SCCACHE_DIR=$(RUST_SCCACHE_DIR) \
	SCCACHE_CONF=$(RUST_SCCACHE_DIR)/config \
	SCCACHE_CACHED_CONF=$(RUST_SCCACHE_DIR)/cached-config \
	SCCACHE_SERVER_UDS=$(TMP_DIR)/sccache.sock
endif

# Rust Environmental Vars
RUSTC_HOST_SUFFIX:=$(word 4, $(subst -, ,$(GNU_HOST_NAME)))
# Rust's name for the CPU that uname -m reports, where the two differ
RUSTC_HOST_CPU:=$(HOST_ARCH)
ifeq ($(HOST_ARCH),ppc)
  RUSTC_HOST_CPU:=powerpc
else ifeq ($(HOST_ARCH),ppc64)
  RUSTC_HOST_CPU:=powerpc64
else ifeq ($(HOST_ARCH),ppc64le)
  RUSTC_HOST_CPU:=powerpc64le
else ifeq ($(HOST_ARCH),riscv64)
  RUSTC_HOST_CPU:=riscv64gc
else ifneq ($(filter armv7% armv8l,$(HOST_ARCH)),)
  RUSTC_HOST_CPU:=armv7
else ifneq ($(filter armv6% armv5%,$(HOST_ARCH)),)
  RUSTC_HOST_CPU:=arm
endif
RUSTC_HOST_ARCH:=$(RUSTC_HOST_CPU)-unknown-linux-$(RUSTC_HOST_SUFFIX)
CARGO_HOME:=$(STAGING_DIR_HOSTPKG)/cargo

ifeq ($(CONFIG_USE_MUSL),y)
  # Force linking of the SSP library for musl
  ifdef CONFIG_PKG_CC_STACKPROTECTOR_REGULAR
    ifeq ($(strip $(PKG_SSP)),1)
      RUSTC_LDFLAGS+=-lssp_nonshared
    endif
  endif
  ifdef CONFIG_PKG_CC_STACKPROTECTOR_STRONG
    ifeq ($(strip $(PKG_SSP)),1)
      RUSTC_LDFLAGS+=-lssp_nonshared
    endif
  endif
endif

CARGO_RUSTFLAGS+=-Ctarget-feature=-crt-static $(RUSTC_LDFLAGS) \
	$(if $(CONFIG_DEBUG),,-Cpanic=abort -Cforce-unwind-tables=no)

ifeq ($(HOST_OS),Darwin)
  ifeq ($(HOST_ARCH),arm64)
    RUSTC_HOST_ARCH:=aarch64-apple-darwin
  else ifeq ($(HOST_ARCH),x86_64)
    RUSTC_HOST_ARCH:=x86_64-apple-darwin
  endif
endif

# Prebuilt Rust components of the release, pinned by hash. They are the
# compiler of the prebuilt choice, rust-src and llvm-tools of the prebuilt and
# host choices, and the cargo that generates vendor tarballs without one.
# scripts/update-rust.py updates them and the version, and lists the hosts.
RUST_SRC_HASH:=7fa2b6310c255785f6567c5745b38a7c75070703f777d0c8c53a867019b31128
# BEGIN generated by scripts/update-rust.py
ifeq ($(RUSTC_HOST_ARCH),x86_64-unknown-linux-gnu)
  RUST_RUSTC_HASH:=e8e8f0a79da23a7526aea34f2da59e96ea8f51e4ef5e5a3831f71f41e63a495e
  RUST_CARGO_HASH:=f0a81f7ea2e3238e85fadb3b9f5bc03111ed368697a04dd350567f6ed836d638
  RUST_STD_HASH:=27c6ff8ce7d6a968dc98c74e0c214a92a1e7b61d7c2b027189040bc649a4bdc1
  RUST_LLVM_TOOLS_HASH:=0b5daa0ac9606041741552495a5bd8824623afe723a05d7f5deb657264c696bd
else ifeq ($(RUSTC_HOST_ARCH),aarch64-unknown-linux-gnu)
  RUST_RUSTC_HASH:=1c195c642704e29d908f784e4df6b3fd90bc792f8ac8a1b222b1dfa36c8f9e40
  RUST_CARGO_HASH:=c1996df187de68a3b637a211424ad17988c78eed483199067333081f38989ee9
  RUST_STD_HASH:=0d3133492cb063e54073458f05dc59d7ec05a944f6942f47854b6aef74b6ec26
  RUST_LLVM_TOOLS_HASH:=9d5ffafd47bbdc409ec6e8ae7c8ed12f9b056da495d4af9d1d0ebd9f7e6ca9fa
else ifeq ($(RUSTC_HOST_ARCH),powerpc64le-unknown-linux-gnu)
  RUST_RUSTC_HASH:=67022609ba271a62b5dd2c459f557af54a4f8f78c07b6ce10fa2fb3912d512af
  RUST_CARGO_HASH:=bddc1bda5f1ce86f74320a6087cc2861ce684c4b7883a90f2d4a495de28a8439
  RUST_STD_HASH:=2f6b1e03bca8c5c4c5c59de37c626365fedbd904508f8ed74e0ff230bb5248ea
  RUST_LLVM_TOOLS_HASH:=41ed5c3a85ce1bb1f006eba0646de3a1666e7f9b8a0e663e4bfcd17848aea944
else ifeq ($(RUSTC_HOST_ARCH),x86_64-unknown-linux-musl)
  RUST_RUSTC_HASH:=9fd334daa13e6c7a12ca0dd7ebeb5a10a4001c0969ce82be01cbc46de8d834f1
  RUST_CARGO_HASH:=251a031c09809386cf277b11d496006e661c438c2345f8663e17739b5c95966f
  RUST_STD_HASH:=077a34ee391534782ff4b33e7d47f9517f694b92ae7c60e2a8526cce043da8ad
  RUST_LLVM_TOOLS_HASH:=9391d1e9d51ff0608d4d598cc560bb2b91ef1e3f3ed4d7d51a9729037ab6d4c3
else ifeq ($(RUSTC_HOST_ARCH),aarch64-unknown-linux-musl)
  RUST_RUSTC_HASH:=eeda24a5c2077d3e9377ee223ac93810d1fe27e5b8e6b6e3475a4158dfa709d4
  RUST_CARGO_HASH:=cbafeb3969e4a2de9ed81bcbca267f5a4a52b104410cf4fff074abcc2e471a44
  RUST_STD_HASH:=af15016b12ee0e63c54c6142c4dd141a6cdbd98cba2ccecbc1e1ab22eadc7353
  RUST_LLVM_TOOLS_HASH:=ca30ebcffdf8cf258e958182c321c3c9f29492eef653cbd94e4de74aad786c8b
else ifeq ($(RUSTC_HOST_ARCH),i686-unknown-linux-gnu)
  RUST_RUSTC_HASH:=8754f7253381f0077af902f4c2d5ae5ae9488746ded20905cbd75b059d3c1ff2
  RUST_CARGO_HASH:=b6d6c314dd1ac22f0fc717bc1eadb31958ee4887041200cfe7b714484e6860ae
  RUST_STD_HASH:=886ccdf09509dfed05f40ec33eba7864a1a4a7c97d4a33ae57e5212d64c13b31
  RUST_LLVM_TOOLS_HASH:=ba2bf733cbf425fa80835e06fac70b255eb30079c62171dce50401a3f6d6c42a
else ifeq ($(RUSTC_HOST_ARCH),armv7-unknown-linux-gnueabihf)
  RUST_RUSTC_HASH:=6a2f2b21b5c747eb4e76afdbc30a34473987877622f40205b588d0d882ebd7e9
  RUST_CARGO_HASH:=7a069a2615a48f0dfdf402ec805294a07be2aaef13b16443af2e613bea51fda2
  RUST_STD_HASH:=2b5b51b72e43eba1bcffd54e7dd1a2942309a9df41cdaa0966ed4ddafd45bdc9
  RUST_LLVM_TOOLS_HASH:=f57d4241bbd19f8544f29fa529d2fd64a905f5e1527fbce1ee57ac49d93a7e9f
else ifeq ($(RUSTC_HOST_ARCH),arm-unknown-linux-gnueabihf)
  RUST_RUSTC_HASH:=b979a676eeac33acabd960c229ba7145bf7dbfdb6079e60b4a54b17ce49feabe
  RUST_CARGO_HASH:=24802483aeeea417067366772cde06bd97441c16e032e44e332fe5c6aedd921e
  RUST_STD_HASH:=e7cbc8629261e5117d395c9c7421d4b988c01786a989d1e7ca9f076c3cf55292
  RUST_LLVM_TOOLS_HASH:=c4bd88830befc8086a96acec4f9620e51552b9c037a8a94993dc43078cb06d00
else ifeq ($(RUSTC_HOST_ARCH),powerpc-unknown-linux-gnu)
  RUST_RUSTC_HASH:=ca85ae7c4e4d330daca887d71617517582b45e953f2ab01fd21223eb6622faf3
  RUST_CARGO_HASH:=f52baf34afdb308ea10662a2e4be38600df35964ff69d2fa49d407372d8f1850
  RUST_STD_HASH:=b8cbdc439b3827605fd4ef544167cc72bb00cfd90df2be4033852800eca87801
  RUST_LLVM_TOOLS_HASH:=80c75bddd30e0c39357ad2c3dfe3019268ac46f7faf465ff2fc78d356d7491a2
else ifeq ($(RUSTC_HOST_ARCH),powerpc64-unknown-linux-gnu)
  RUST_RUSTC_HASH:=1cbd308c626aade67b462fa6fedae95ed65c5ed537d5e5bedf530f90c7cbe5c9
  RUST_CARGO_HASH:=6c481bf6058a04842b64836d76e341a6b628e210a28c6205b74652a6f99f47ff
  RUST_STD_HASH:=0d46d541aad5b9b56fcb3d5b2e250fdb282b680ec08ac083f123354cb55cc884
  RUST_LLVM_TOOLS_HASH:=ed2c075e2ad6de3e0d3c270a7a55ae4e3653870da4b77de49f8427370696018d
else ifeq ($(RUSTC_HOST_ARCH),powerpc64le-unknown-linux-musl)
  RUST_RUSTC_HASH:=e57766adfa3a8d6e751d4f35c2d619385aa20ca88eec08d51625b6c88c311d21
  RUST_CARGO_HASH:=87fc01fe3ba40e9b3a3fc2039619a926b463c9cd5219155b5b1531ffb106fc5b
  RUST_STD_HASH:=46296a7868c6d19d5d7c70d0d827a78022a71af55c7f4665c0f9a230f70f45cd
  RUST_LLVM_TOOLS_HASH:=69e63e0e9f0ead898f416b5f53814a4bd24da69bddc44ac2d92aaa05e5bafd10
else ifeq ($(RUSTC_HOST_ARCH),riscv64gc-unknown-linux-gnu)
  RUST_RUSTC_HASH:=1bbe1a371a50f06dd66d72706c35ec9178fd3305443d2ce787384a4fa1848131
  RUST_CARGO_HASH:=27d341a2c0be91b5ebe7bca6e8d614734e17b60c55cbb368d298c4eee8146e90
  RUST_STD_HASH:=e4f3c7fcada558ca31d80aed742affe7da8d03780007a1537f18f2c74decfa28
  RUST_LLVM_TOOLS_HASH:=71e307bd6033411b7db6a8360bf4bf3f9d46b514600a51c6ab5cd903c66ee527
else ifeq ($(RUSTC_HOST_ARCH),riscv64gc-unknown-linux-musl)
  RUST_RUSTC_HASH:=55438f33314126a6c163ddf5deba4f1da588618721d235cd956f5a03472d0183
  RUST_CARGO_HASH:=2e40cf8dcf1463a4343c6d2646fd084f2803ec642c73a3c70697735d4a2eaab0
  RUST_STD_HASH:=0748605822f887827b6f8ff1dd52af841d9ace2f196b5216fb234f10cdb28189
  RUST_LLVM_TOOLS_HASH:=d8122aa04a55721e4071ce2d405130ecde4b194d14ba58f3d855f8c596b91c2e
else ifeq ($(RUSTC_HOST_ARCH),s390x-unknown-linux-gnu)
  RUST_RUSTC_HASH:=74dd71e5ec00d321e037780355e9d672eb5b20528a1044b9e2a773cb25f16f44
  RUST_CARGO_HASH:=8551298058141d9d3b66f408ace8e5eaf398342f6ee5f02548e3b7a980e1480c
  RUST_STD_HASH:=07a795315cbd163f50a9bcf2af8f3370e85a736db281481207552b63a30f0c5e
  RUST_LLVM_TOOLS_HASH:=60e84832bbe7049445118ef02f4d5d417c9bd042fa9121f055da570be24e1993
else ifeq ($(RUSTC_HOST_ARCH),loongarch64-unknown-linux-gnu)
  RUST_RUSTC_HASH:=2205c131dbc1e05997d704d0ad322779a9a403286068d3611b92e84e117bd658
  RUST_CARGO_HASH:=6da69b25848f1727f352d3d510161e452ee29ffcff3640d8f1ec960b4f7553fe
  RUST_STD_HASH:=0c4317beddca40f824da1c560d05f1e18694ff221fa75742d09ea5c1c046c78e
  RUST_LLVM_TOOLS_HASH:=f4d47791efa78cb765db4ef4a666a6abec3d281a4ad02d7c2f61e6edb71d5da1
else ifeq ($(RUSTC_HOST_ARCH),loongarch64-unknown-linux-musl)
  RUST_RUSTC_HASH:=ab962f4cf41f685724dfc7e73b3368e25dd57c43a8151f14787bd92f627ae2cc
  RUST_CARGO_HASH:=b2c08574fedfaf5a0a7a65870d3ae00c8e4fe303d38dd3d4922cf9e8a57d595a
  RUST_STD_HASH:=f0211b9302b56c67658f1c30471c115276e70b9aa890d17bc9e8b97087367fc2
  RUST_LLVM_TOOLS_HASH:=d3e73a9e78c0a37d8982a1e15754d50c2e71bf7fa73f625d22febc150110c08e
else ifeq ($(RUSTC_HOST_ARCH),x86_64-apple-darwin)
  RUST_RUSTC_HASH:=443b5a764d1d9ab3ccd3b21d21a9fb24068efa5165eb6e202c6b53277b50db7b
  RUST_CARGO_HASH:=fdca44fb047b4a105cdf507c5698fa880990d7130edeb7ba21dcf017c4c560ba
  RUST_STD_HASH:=c3e882195d02fc6af0444a67e2929431f041d867ca1018a853acb61052108c4c
  RUST_LLVM_TOOLS_HASH:=a92c8f17729a5e2f56df2fe5b385325e9a7f3d355c6c233d904c2eeb02cffa2f
else ifeq ($(RUSTC_HOST_ARCH),aarch64-apple-darwin)
  RUST_RUSTC_HASH:=48a4996564c1abca4cc127fb6c4a074fa3f30a5a4e28541352410507dd994201
  RUST_CARGO_HASH:=cac3f5071773bce283547d7077c6503762d416f30eaf6cfdb0fca7664bd1887f
  RUST_STD_HASH:=8095a1b29a4ea8cc9233515a47aacc7708c2ff79a5b9b914242ce4dff1627b84
  RUST_LLVM_TOOLS_HASH:=82033b7ab7a1dfbf4a34e7520cc8d1c743561db5ddd26b0c555bf624dc30790f
endif
# END generated by scripts/update-rust.py
RUST_CARGO_URL:=$(RUST_DIST_URL)cargo-$(RUST_VERSION)-$(RUSTC_HOST_ARCH).tar.xz

# mips64 n64 ABI uses the muslabi64 and gnuabi64 suffixes; n32 has no Rust target;
# o32 is not standard on 64-bit
# muslabi64 is hard-float; mips64-openwrt-linux-musl is its soft-float variant.
ifeq ($(ARCH),mips64)
  RUSTC_TARGET_ARCH:=$(subst openwrt,unknown,$(REAL_GNU_TARGET_NAME))
  ifeq ($(call qstrip,$(CONFIG_MIPS64_ABI)),64)
    RUSTC_TARGET_ARCH:=$(subst musl,muslabi64,$(subst -gnu,-gnuabi64,$(RUSTC_TARGET_ARCH)))
    ifeq ($(CONFIG_USE_MUSL)$(CONFIG_SOFT_FLOAT),yy)
      RUSTC_TARGET_ARCH:=mips64-openwrt-linux-musl
    endif
  endif
else ifeq ($(ARCH),mips64el)
  RUSTC_TARGET_ARCH:=$(subst openwrt,unknown,$(REAL_GNU_TARGET_NAME))
  ifeq ($(call qstrip,$(CONFIG_MIPS64_ABI)),64)
    RUSTC_TARGET_ARCH:=$(subst musl,muslabi64,$(subst -gnu,-gnuabi64,$(RUSTC_TARGET_ARCH)))
  endif
else
  RUSTC_TARGET_ARCH:=$(subst openwrt,unknown,$(REAL_GNU_TARGET_NAME))
endif

RUSTC_TARGET_ARCH:=$(subst muslgnueabi,musleabi,$(RUSTC_TARGET_ARCH))

ifeq ($(ARCH),i386)
  RUSTC_TARGET_ARCH:=$(subst i486,i586,$(RUSTC_TARGET_ARCH))
else ifeq ($(ARCH),riscv64)
  RUSTC_TARGET_ARCH:=$(subst riscv64,riscv64gc,$(RUSTC_TARGET_ARCH))
endif

# ARM Logic
ifeq ($(ARCH),arm)
  ifeq ($(CONFIG_arm_v6)$(CONFIG_arm_v6k)$(CONFIG_arm_v7),)
    RUSTC_TARGET_ARCH:=$(subst arm,armv5te,$(RUSTC_TARGET_ARCH))
  else ifeq ($(CONFIG_arm_v7),y)
    RUSTC_TARGET_ARCH:=$(subst arm,armv7,$(RUSTC_TARGET_ARCH))
  endif

  ifeq ($(CONFIG_HAS_FPU),y)
    RUSTC_TARGET_ARCH:=$(subst musleabi,musleabihf,$(RUSTC_TARGET_ARCH))
    RUSTC_TARGET_ARCH:=$(subst gnueabi,gnueabihf,$(RUSTC_TARGET_ARCH))
  endif
endif

# Cargo also links build scripts with the target linker when the target triple
# is the host's, but keeps target rustflags off them. cc-rs then compiles
# target C code with the host compiler, see scripts/rust-cc-wrapper.sh.
ifeq ($(CONFIG_USE_RUST_TOOLCHAIN)$(RUSTC_TARGET_ARCH),y$(RUSTC_HOST_ARCH))
  RUSTC_TARGET_LINKER_FLAGS:=-Clinker=$(TARGET_CC_NOCACHE)
  RUSTC_TARGET_CC_VARS:= \
	CC_$(subst -,_,$(RUSTC_TARGET_ARCH))=$(STAGING_DIR_HOST)/bin/rust-cc-wrapper \
	CXX_$(subst -,_,$(RUSTC_TARGET_ARCH))=$(STAGING_DIR_HOST)/bin/rust-cxx-wrapper \
	TARGET_CXX=$(TARGET_CXX_NOCACHE) \
	HOST_CC=$(HOSTCC_NOCACHE) \
	HOST_CXX=$(HOSTCXX_NOCACHE)
else
  RUSTC_TARGET_LINKER_VARS:= \
	CARGO_TARGET_$(subst -,_,$(call toupper,$(RUSTC_TARGET_ARCH)))_LINKER=$(TARGET_CC_NOCACHE)
endif

ifeq ($(ARCH),aarch64)
    RUSTC_CFLAGS:=-mno-outline-atomics
endif

ifneq ($(filter mips mipsel mips64 mips64el,$(ARCH)),)
  RUSTC_TARGET_CPU:=$(patsubst -%,%,$(lastword \
	$(filter -mips32% -mips64%,$(TARGET_OPTIMIZATION))))
  RUSTC_TARGET_CPU:=$(or $(RUSTC_TARGET_CPU),\
	$(patsubst -march=%,%,$(filter -march=octeon%,$(TARGET_OPTIMIZATION))),\
	$(filter mips32 mips64 mips64r2,$(call qstrip,$(CONFIG_CPU_TYPE))))
  ifneq ($(RUSTC_TARGET_CPU),)
    RUSTC_TARGET_FLAGS+=-Ctarget-cpu=$(RUSTC_TARGET_CPU)
    ifneq ($(filter mips32 mips64,$(RUSTC_TARGET_CPU)),)
      RUSTC_TARGET_FLAGS+=-Ctarget-feature=-$(RUSTC_TARGET_CPU)r2
    endif
  endif
endif

# mpc85xx (e500v2) has no FPU, but shares the hard-float powerpc triple
ifeq ($(ARCH)$(CONFIG_SOFT_FLOAT),powerpcy)
  RUSTC_TARGET_FLAGS+=-Ctarget-feature=-hard-float
endif

# Support only architectures with a valid Rust target, and only with a Rust
# toolchain of the build system.
# powerpc/powerpc64 with SPE FPU append 'spe' to TARGET_SUFFIX, which is an invalid target.
# mips64/mips64el n32 ABI has no standard Rust target.
# The soft-float n64 Rust target is mips64-openwrt-linux-musl only.
RUST_ARCH_DEPENDS:=@(aarch64||arm||i386||loongarch64||mips||(!MIPS64_ABI_N32&&mips64&&(USE_MUSL||!SOFT_FLOAT))||(!MIPS64_ABI_N32&&mips64el&&!SOFT_FLOAT)||mipsel||(!HAS_SPE_FPU&&powerpc)||(!HAS_SPE_FPU&&powerpc64)||riscv64||x86_64) @USE_RUST_TOOLCHAIN

# LLVM codegen backends to compile into rustc, one per unique LLVM target name
# covering all architectures with a Rust target (semicolon-separated):
#   aarch64, arm           : AArch64, ARM
#   i386, x86_64           : X86
#   loongarch64            : LoongArch
#   mips, mipsel,
#     mips64, mips64el     : Mips
#   powerpc, powerpc64     : PowerPC
#   riscv64                : RISCV
RUST_LLVM_TARGETS:=AArch64;ARM;LoongArch;Mips;PowerPC;RISCV;X86

# Experimental LLVM backends (bootstrap key: llvm.experimental-targets).
# Defaults to AVR;M68k;CSKY;Xtensa, none of which are relevant to OpenWrt.
RUST_LLVM_EXPERIMENTAL_TARGETS:=

# Link against libstd-HASH.so (shipped by package/libs/libstd-rust) instead of
# bundling libstd.  Override per package with RUST_PREFER_DYNAMIC:=0 or 1.
RUST_LIBSTD_DYNAMIC = $(or $(RUST_PREFER_DYNAMIC),$(if $(CONFIG_RUST_PREFER_DYNAMIC),1,0))

RUST_IMMEDIATE_ABORT:=$(if $(CONFIG_DEBUG),,$(CONFIG_RUST_PANIC_IMMEDIATE_ABORT))

# Size options of unstable rustc, for libstd-rust and, through
# scripts/rust-target-wrapper.sh, for the crates of packages. A package keeps
# panic locations with RUST_PKG_LOCATION_DETAIL:=1, and selects the Debug
# output with RUST_PKG_FMT_DEBUG:=full or none. immediate-abort applies to all
# crates or none, std included.
RUST_UNSTABLE_FLAGS = $(if $(CONFIG_DEBUG),, \
	$(if $(filter 1,$(RUST_PKG_LOCATION_DETAIL)),,-Zlocation-detail=none) \
	-Zfmt-debug=$(or $(RUST_PKG_FMT_DEBUG),shallow) \
	$(if $(RUST_IMMEDIATE_ABORT),-Zunstable-options -Cpanic=immediate-abort))

RUST_LIBSTD_FEATURES:=$(if $(RUST_IMMEDIATE_ABORT),,panic-unwind) \
	$(if $(CONFIG_DEBUG),,optimize_for_size)
RUST_LIBSTD_FLAGS= \
	-Zforce-unstable-if-unmarked \
	-Ctarget-feature=-crt-static \
	-Ccodegen-units=1 \
	-Cembed-bitcode=yes \
	$(RUSTC_TARGET_FLAGS) \
	$(if $(CONFIG_DEBUG),,-Cpanic=abort -Cforce-unwind-tables=no -Copt-level=z -Cstrip=debuginfo \
		-Zlocation-detail=none -Zfmt-debug=shallow \
		$(if $(RUST_IMMEDIATE_ABORT),-Zunstable-options -Cpanic=immediate-abort))

RUST_LIBSTD_CONFIG:= \
	CONFIG_DEBUG CONFIG_CPU_TYPE CONFIG_TARGET_OPTIMIZATION \
	CONFIG_EXTRA_OPTIMIZATION CONFIG_GCC_VERSION CONFIG_BINUTILS_VERSION \
	CONFIG_SOFT_FLOAT CONFIG_USE_LTO CONFIG_USE_MOLD CONFIG_USE_MIPS16 \
	CONFIG_USE_GC_SECTIONS CONFIG_REPRODUCIBLE_DEBUG_INFO \
	CONFIG_RUST_PANIC_IMMEDIATE_ABORT \
	$(sort $(filter CONFIG_PKG_%,$(.VARIABLES)))

# Build paths in panic locations, file!() and debug information, mapped as
# iremap in rules.mk does for C. Local debugging keeps them, unless the debug
# information is to be reproducible.
RUST_PATH_REMAP = $(if $(and $(filter 1,$(call pkg_build_flag,iremap,1)), \
		$(if $(CONFIG_DEBUG),$(CONFIG_REPRODUCIBLE_DEBUG_INFO),y)), \
	--remap-path-prefix=$(PKG_BUILD_DIR)=$(notdir $(PKG_BUILD_DIR)) \
	--remap-path-prefix=$(STAGING_DIR)=staging_dir/$(notdir $(STAGING_DIR)))

# Identifier in the name of the shared libstd, libstd-ID.so, and ABI version
# of package/libs/libstd-rust. It changes with every input that changes the
# shared library.
LIBSTD_RUST_INPUTS = $(strip \
	$(RUST_VERSION) $(RUSTC_ID) $(RUST_SRC_TARBALL_HASH) $(RUSTC_TARGET_ARCH) \
	$(RUST_LIBSTD_FLAGS) $(RUST_LIBSTD_FEATURES) $(RUSTC_CFLAGS) \
	$(foreach v,$(RUST_LIBSTD_CONFIG),$(v)=$($(v))))
LIBSTD_RUST_ID = $(shell printf '%s' '$(subst ','\'',$(LIBSTD_RUST_INPUTS))' | $(MKHASH) sha256)
RUST_TARGET_SYSROOT = $(STAGING_DIR)/usr/lib/rust/$(LIBSTD_RUST_ID)
RUSTLIB_TARGET_PATH = /usr/lib/rust/$(LIBSTD_RUST_ID)/lib/rustlib/$(RUSTC_TARGET_ARCH)/lib
RUST_PKG_BUILD_DEPENDS:=libstd-rust

RUST_PKG_CONFIG_DEPENDS:= \
	$(RUST_LIBSTD_CONFIG) \
	CONFIG_USE_RUST_TOOLCHAIN \
	$(if $(CONFIG_USE_RUST_TOOLCHAIN),CONFIG_RUST_PREFER_DYNAMIC LIBSTD_RUST_ID)

CARGO_RUSTFLAGS+= \
	$(RUSTC_TARGET_FLAGS) \
	$(RUSTC_TARGET_LINKER_FLAGS) \
	$(if $(CONFIG_USE_RUST_TOOLCHAIN),--sysroot=$(RUST_TARGET_SYSROOT)) \
	$(if $(filter 1,$(RUST_LIBSTD_DYNAMIC)),-Cprefer-dynamic) \
	$(RUST_PATH_REMAP)

# RUST_PKG_DEPENDS: use in Package/foo DEPENDS for all cargo-built target packages.
# Includes arch constraint and the libstd-rust runtime dependency when the
# package links libstd dynamically. The default is a Kconfig condition, as
# .config is not read when metadata is collected.
ifdef CONFIG_USE_RUST_TOOLCHAIN
  # rustc runs LTO next to -Cprefer-dynamic only with -Zdylib-lto.
  RUST_TARGET_WRAPPER_VARS = \
	RUSTC_WRAPPER=$(SCRIPT_DIR)/rust-target-wrapper.sh \
	RUST_TARGET_WRAPPER_FLAGS="$(RUST_UNSTABLE_FLAGS)" \
	RUST_TARGET_WRAPPER_LTO_FLAGS="$(if $(filter 1,$(RUST_LIBSTD_DYNAMIC)),-Zdylib-lto)" \
	RUST_TARGET_WRAPPER_NEXT=$(if $(RUST_SCCACHE_VARS),$(STAGING_DIR_HOST)/bin/sccache)
endif

RUST_PKG_DEPENDS = $(RUST_ARCH_DEPENDS) \
	$(if $(RUST_PREFER_DYNAMIC), \
		$(if $(filter 1,$(RUST_PREFER_DYNAMIC)),+USE_RUST_TOOLCHAIN:libstd-rust), \
		+RUST_PREFER_DYNAMIC:libstd-rust)

CARGO_HOST_CONFIG_VARS= \
	$(RUST_SCCACHE_VARS) \
	RUSTC=$(RUSTC) \
	CARGO_HOME=$(CARGO_HOME)

CARGO_HOST_PROFILE:=release

# Packages build the release profile, as maturin, CMake and autotools projects
# do, or one inheriting from it. CONFIG_DEBUG gives it the settings of dev;
# these take precedence over the profile settings of the package.
CARGO_PKG_CONFIG_VARS= \
	$(RUST_SCCACHE_VARS) \
	RUSTC=$(RUSTC) \
	CARGO_BUILD_TARGET=$(RUSTC_TARGET_ARCH) \
	CARGO_HOME=$(CARGO_HOME) \
	$(if $(CONFIG_DEBUG),,CARGO_PROFILE_RELEASE_CODEGEN_UNITS=1) \
	CARGO_PROFILE_RELEASE_DEBUG=$(if $(CONFIG_DEBUG),true,false) \
	CARGO_PROFILE_RELEASE_DEBUG_ASSERTIONS=$(if $(CONFIG_DEBUG),true,false) \
	CARGO_PROFILE_RELEASE_LTO=$(if $(CONFIG_DEBUG),false,true) \
	$(RUST_TARGET_WRAPPER_VARS) \
	CARGO_PROFILE_RELEASE_OPT_LEVEL=$(if $(CONFIG_DEBUG),0,z) \
	CARGO_PROFILE_RELEASE_OVERFLOW_CHECKS=true \
	CARGO_PROFILE_RELEASE_PANIC=$(if $(CONFIG_DEBUG),unwind,abort) \
	CARGO_PROFILE_RELEASE_RPATH=false \
	$(RUSTC_TARGET_LINKER_VARS) \
	$(RUSTC_TARGET_CC_VARS) \
	RUSTFLAGS="$(CARGO_RUSTFLAGS)" \
	TARGET_CC=$(TARGET_CC_NOCACHE) \
	TARGET_CFLAGS="$(TARGET_CFLAGS) $(RUSTC_CFLAGS)" \
	TARGET_CXXFLAGS="$(TARGET_CXXFLAGS) $(RUSTC_CFLAGS)"

CARGO_PKG_PROFILE:=release

# rustc drives the linker itself, without TARGET_LDFLAGS: pass the linker, and
# the -z options hardening.mk and package.mk set for the package.
RUSTC_TARGET_LINK_ARGS = \
	-Clink-arg=-fuse-ld=$(TARGET_LINKER) \
	$(addprefix -Clink-arg=,$(filter -z%,$(TARGET_LDFLAGS)))

CARGO_RUSTFLAGS+=$(RUSTC_TARGET_LINK_ARGS)

endif # NATIVE_BUILD

endif # __inc_rust_values
