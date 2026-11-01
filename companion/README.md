# CamWallet companion

统一入口，在 companion 目录运行：

```powershell
.\.venv\Scripts\python.exe -X utf8 main.py
```

已配置好依赖的 Python 环境也可以直接 `python main.py`。在仓库根目录则运行 `companion/.venv/Scripts/python.exe -X utf8 companion/main.py`。不再提供 cmd 启动文件。

## 日常流程

1. **选择网络**：Ethereum Mainnet、Ethereum Sepolia、Base Mainnet、Base Sepolia。自动填入公共 RPC，不需要申请 API key。默认 Ethereum Sepolia。
2. **摄像头扫描板端地址**：板端开机显示 EVM ADDRESS；电脑点击「摄像头扫描板端地址」，将板端屏幕对准电脑摄像头，识别后点击「使用这个地址」。如果板端已进入扫码页，可 RESET 回地址页，持久账户不变。相机编号和后端可调整。
3. 填收款地址、资产和数量。USDC 自动使用所选网络的 Circle 合约；Ethereum 主网 USDT 自动预填。没有预置 USDT 的网络需指定实际测试/桥接合约，不能拿其他链的合约地址混用。当前 USDT/USDC 精度要求为6。
4. **准备交易 → 扫码签名 → 广播交易 → 查询结果**。签名窗口验证成功后关闭，回主窗口继续。

所有网络使用同一板端账户地址，余额、nonce、代币合约及交易记录按网络分别处理。准备后网络和转账字段锁定，修改需点「新交易」。每笔确认后再准备下一笔。

交易文件自动保存到 `companion/local/`。重启工具后可「打开已签名交易」核验并查询结果，网络自动跟随文件。广播出错/超时不会自动重发，已知哈希保留可查询。

## 网络与代币配置

网络集中配置在 `networks.py`，交易的 chain ID 从构造、板端审核、签名恢复一直校验到 RPC 广播；RPC 返回其他链号会停止。

- Ethereum 公共 RPC 来自 [PublicNode](https://ethereum.publicnode.com/)。
- Base RPC、链号和浏览器来自 [Base 官方文档](https://docs.base.org/get-started/connect-to-base)。发送交易使用官方 sequencer 端点；自定义 RPC 使用你填入的地址。
- USDC 合约来自 [Circle](https://developers.circle.com/stablecoins/usdc-contract-addresses)。
- Ethereum USDT 合约来自 [Tether](https://tether.to/en/supported-protocols/)。

公共端点可能限流或被本地代理拦截，界面可覆盖默认 RPC。本轮已成功只读查询四个默认端点的链号。请求使用 CamWallet 客户端标识；真实充值、签名与广播仍需实物完成。

Base 的执行费用上限不包含 L1 数据费/运营费，电脑和板端会明确提示另计；不要将显示值作为全部手续费的上限。真实链上交易仍需实物验证。板端账户目前使用明文 Flash 存储，没有 PIN 或加密保护。

## 固件与依赖

多链需要 `EVM SIGNER V3` 固件：重新烧录 `firmware/CamWallet/build/CamWallet.uf2`，保留原账户存储扇区，不用全片擦除。旧固件仍只能签 Sepolia。

首次安装环境：

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

`evm_wallet.py` 保留作为命令行接口，prepare / receipt 支持 `--chain-id`，默认11155111；未设置 CAMWALLET_RPC_URL 时用对应公共端点。broadcast 从签名文件读取网络。

## 开发验证

先在仓库根目录执行 `cmake --build firmware/CamWallet/build`，再在 companion 目录运行：

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
.\.venv\Scripts\python.exe tests/gui_smoke.py
```

GUI smoke 使用隐藏窗口和模拟相机事件，不会打开物理相机或广播交易。
