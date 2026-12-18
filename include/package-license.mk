# SPDX-License-Identifier: GPL-2.0-only
# Optional payload-derived licenses. Ordinary APKs use the literal LICENSE.
# These commands are expanded inside BuildTarget/ipkg's eval.
define Package/GenerateLicense
$(LICENSE_CMD) $(1) > $(2)
endef

Package/ReadLicense = $$$$(sed -n 's/^License: //p' $(1))
