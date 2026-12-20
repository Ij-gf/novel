"""构建信息（发行构建时由 scripts/build_release.py 重写，运行期只读）

DISTRIBUTION=True 的发行包里：
- 验签公钥只认 FROZEN_PUBLIC_KEY，完全忽略可写的 config.yaml；
- 不包含任何签名/发码能力（license/devtools.py 等已物理剔除）。
"""

DISTRIBUTION = False
FROZEN_PUBLIC_KEY = ""
BUILD_ID = "dev"
