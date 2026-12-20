"""离线授权工具包（发码人侧）

- 客户端运行期只使用 core/license.py（验签）与 core/build_info.py（冻结公钥）；
- 本包内的 keygen / issue / devtools 属发码工具，发行包会物理剔除；
- 开发环境用法：
    python -m license.keygen
    python -m license.issue --machine <ID> --plan standard --order <订单号> --out license.txt
"""
