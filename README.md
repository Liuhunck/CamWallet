# CamWallet

RP2350 + OV5640 的 EVM 离线签名器，通过动态二维码交换交易请求和签名。

当前支持原生 ETH 和 ERC-20 `transfer(address,uint256)`。电脑端提供 ETH、USDC、USDT 测试入口；支持 Ethereum / Base 主网及各自 Sepolia 测试网，公共 RPC 和 USDC 合约按网络自动切换，Ethereum 主网预填 USDT。二维码传输已由开发者验证，普通码回显、动态码回显工具和 TEST ONLY 入口已移除。

账户在板端生成，种子保存到独立 Flash 扇区，重启加载同一账户，固定路径 `m/44'/60'/0'/0/0`。种子与私钥不输出到串口或电脑。当前为明文 Flash 测试账户，没有 PIN、加密存储、助记词备份或恢复功能，支持的网络在板端和电脑端分别校验。

## 开始使用

1. 按 [固件指南](firmware/README.md) 编译并烧录 `firmware/CamWallet/build/CamWallet.uf2`。
2. 首次点 CREATE，记录地址；以后开机直接显示保存的地址。
3. 向地址充值 Sepolia ETH 作为 gas，并准备对应测试代币。
4. 在 companion 目录使用虚拟环境运行 `python main.py`，选择网络、用电脑摄像头扫描板端地址，再准备交易、扫码签名、广播和查询。见 [电脑端指南](companion/README.md)。

板端独立解析收款人和金额。ERC-20 审核显示完整代币合约及原始整数数量，不信任电脑传入的名称/精度。6 位精度代币的 `1000000` 基础单位等于 1 个代币。拒绝 approve、transferFrom、附带 ETH 的代币调用、额外 calldata 和非空 access list。

## 开发

- `firmware/CamWallet/`：Pico SDK 工程、扫码、触摸审核、签名和账户存储。
- `companion/main.py`：统一 Python 图形入口；`networks.py`：网络、公共 RPC 与代币配置。
- `companion/evm_wallet.py`：签名窗口与开发者命令行接口。
- `companion/qr_camera.py`、`ur_window.py`：签名流程共用的相机与窗口组件。
- `firmware/CamWallet/tests/`、`companion/tests/`：交易解析、签名、审核、账户记录及 Flash 布局检查。

软件验证不能代替实物断电重启和链上交易结果。目前未完成本版固件的烧录、重启持久化实测和三种资产的真实上链；二维码本身不再单独验收。

项目使用 [Apache License 2.0](LICENSE)，第三方许可见 [声明](firmware/CamWallet/THIRD_PARTY_NOTICES.txt)。
