# 板端固件操作指南

硬件：Waveshare RP2350-Touch-LCD-2-C，配套 OV5640 镜头与软排线，摄像头直接连接主板。

开发方式：C/C++、Raspberry Pi Pico SDK、VS Code 官方 Raspberry Pi Pico 扩展。

当前为 EVM SIGNER V3：板端持久账户、ETH 和 ERC-20 转账签名。二维码传输已经验证，已移除回显测试入口。

## 1. 工程位置

实际需要用 VS Code 打开的目录是 `firmware/CamWallet/`，其中包含 `CMakeLists.txt`。

当前电脑的完整路径：

```text
C:\Users\liuhu\Desktop\github\CamWallet\firmware\CamWallet
```

主要文件：

- `CamWallet/CamWallet.c`：程序入口，摄像头预览、扫码、回传码显示和 30 秒自动恢复扫码。
- `CamWallet/CMakeLists.txt`：编译目标、源文件、依赖库和 USB 日志配置。
- `CamWallet/drivers/board_pins.h`：本款 Waveshare 板的 LCD 和 OV5640 引脚。
- `CamWallet/drivers/lcd.c`、`lcd.h`：屏幕初始化、矩形和文字绘制。
- `CamWallet/ui/scan_preview.c`、`scan_preview.h`：在已完成的摄像头帧中合成上下状态条，然后一次刷屏，避免预览与文字反复覆盖导致闪动。
- `CamWallet/drivers/camera.c`、`camera.h`：OV5640 配置、异步启动/等待采集和 VSYNC 帧周期测量。
- `CamWallet/drivers/camera_capture.pio`：由 Pico SDK 的 pioasm 生成头文件的 DVP 采集程序。
- `CamWallet/qr/qr.c`、`qr.h`：RGB565 转灰度、quirc 识别、电脑到板端单码最多512字符、板端输出单帧最多128字符，以及 qrcodegen 编码和二维码绘制。
- `CamWallet/transport/`：cUR 收发会话、30 秒收集超时、分片/消息上限，以及独立 16 KiB 内存区。
- `CamWallet/evm/`：ERC-4527 请求 CBOR 和 EIP-1559 原生币转账的只读解析与校验。
- `CamWallet/third_party/cur/`：固定版本的 cUR 传输层源码，不含 BTC 类型编解码器。
- `CamWallet/third_party/quirc/`、`qrcodegen/`：已随仓库提供的第三方源码，编译时无需另外下载；固定版本见 `third_party/README.md`。
- `CamWallet/third_party/waveshare/`：官方示例提供的位图字体和摄像头初始寄存器表。
- `CamWallet/THIRD_PARTY_NOTICES.txt`：第三方来源及许可，分发固件时一并保留。
- `CamWallet/build/CamWallet.uf2`：编译成功后生成的 USB 烧录文件。
- `CamWallet/tests/`：在电脑上运行的 C 集成测试源码，由主工程统一构建，产物放在 `CamWallet/build/tests/`。

## 2. 第一次配置开发环境

1. 安装 VS Code。
2. 在扩展面板搜索并安装 **Raspberry Pi Pico**，发布者为 **Raspberry Pi**。
3. 选择“文件 → 打开文件夹”，打开上面的 `firmware/CamWallet/`。
4. 如果插件提示导入现有 Pico 工程，选择 **Import Project**，使用这个目录。仓库已经有工程，不需要重新创建一份。
5. 使用插件管理 SDK 和编译工具，等待所需组件下载完成。

现有工程记录的工具版本：

- Pico SDK：`2.3.1`。
- Arm 工具链：`15_2_Rel1`。
- picotool：`2.3.1`。
- Board type：`Pico 2` / `pico2`。
- 架构：Arm Cortex-M33，**Use RISC-V 不勾选**。
- **Console over USB 勾选**，**Console over UART 不勾选**。

这些版本由插件生成的 `CMakeLists.txt` 记录，日常开发不必修改其中标有 `DO NOT EDIT` 的部分。

当前 `pico2` 配置用于 RP2350 启动与基础编译；屏幕使用 `drivers/board_pins.h` 中的专用引脚。独立板型及完整 16 MB Flash 配置仍待完善，不能将 Pico 2 的默认外设引脚直接套用到这块板。

## 3. 编译固件

1. 在 VS Code 中保存修改过的文件。
2. 点击左侧 **Raspberry Pi Pico** 图标。
3. 本次新增了 `transport/`、`evm/` 和 cUR，首次更新后先执行 **Configure CMake**，再点击 **Compile Project**。后续按插件提示重新配置即可。
4. 等待终端中的编译任务成功结束。
5. 在工程 `build/` 下找到 `CamWallet.uf2`。

当前电脑的烧录文件路径：

```text
C:\Users\liuhu\Desktop\github\CamWallet\firmware\CamWallet\build\CamWallet.uf2
```

**确认本次编译成功后再烧录。** 编译失败时，`build/` 中可能仍留着上次成功生成的旧 UF2。

编译、烧录由开发者在 VS Code 和文件资源管理器中手动执行。

## 4. 通过 USB 烧录

板子已经连接电脑时：

1. 如果串口监视器正在运行，先停止监视。
2. 按住板上的 **BOOT** 按键不放。
3. 按一下 **RESET / RST**，然后松开 RESET，BOOT 继续按住。
4. 松开 BOOT。
5. 按 `Win + E` 打开文件资源管理器，在“此电脑”中找到 **RP2350** 盘符。
6. 将本次编译生成的 `CamWallet.uf2` **复制到 RP2350 盘的根目录**。
7. 复制结束后，盘符通常会自动消失，板子重启并运行新程序。

另一种进入方式：断开 USB，按住 BOOT，重新插入支持数据传输的 USB 线，再松开 BOOT。

BOOTSEL 模式用于接收 UF2；运行固件时不要求 RP2350 盘符继续存在。烧录会替换板上原来的演示程序。

## 5. 创建和加载账户

首次开机显示 CAMWALLET ACCOUNT，点 CREATE 后在板端生成随机种子、派生账户并写入 Flash，读回校验成功才显示 EVM ADDRESS。以后开机自动读取保存的账户，不重新生成密钥。

EVM ADDRESS 页首先显示普通 `0x` 地址二维码，供 companion 摄像头读取。点左侧 DONE 进入交易扫码；点右侧 KEYSTONE 显示 Keystone 兼容的账户导入动态码。该动态码为 `ur:crypto-hdkey`，只导出 `m/44'/60'/0'` 的扩展公钥、主指纹及 `/0/*` 派生范围，不包含种子或私钥。在插件钱包中选择 Connect Hardware Wallet → Keystone 扫描，选第一个地址，即板端固定签名地址 `m/44'/60'/0'/0/0`；导入完成后轻点板端底部进入交易扫码。

Keystone 兼容钱包对较短的原生代币转账可能生成一个静态 `ur:eth-sign-request`，不会显示动画。该单码的文本长度大于 companion 使用的128字符动态分片；固件接收端因此单独放宽到512字符，板端签名回传仍保持128字符分片。MetaMask 的交易请求可能省略 EIP-4527 的可选 sender 字段：固件此时使用固定路径 `m/44'/60'/0'/0/0` 的当前板端账户，并要求主指纹存在且匹配；协调端提供 sender 时仍要求地址一致。sender 与主指纹同时缺失的请求会被拒绝。板端输出的动态账户码和签名响应每帧停留1秒；签名响应持续显示到用户点击底部 `DONE`。

启动日志为 `[CamWallet] EVM SIGNER V3 / FLASH ACCOUNT`，地址日志为 `[Wallet] EVM address=...`。USB 串口可用 VS Code Serial Monitor，115200 波特率；不输出种子或私钥。

种子保存在 Flash 偏移 `0xff000` 的独立 4 KiB 扇区，记录为256字节，包含版本、64字节种子及 Keccak 校验。链接器单独限制固件在此偏移之前，当前 UF2 不包含该扇区。SDK 的 Flash 容量保持板型配置，不能用 pico_override_flash_size 将其缩小到 0xff000，否则写账户会触发 SDK 越界断言停机。V2.1 已修复此问题，并添加编译期范围保护。保存仅允许全空扇区，损坏记录不会被自动覆盖；启动失败停留，不进入签名。

这是明文测试网存储，校验不是加密。没有 PIN、备份、助记词或账户恢复功能。普通重启及本项目当前布局的固件更新应保留账户；全片擦除、刷其他占用该区域的固件会丢失账户。不要导出 Flash 镜像交给他人，它包含种子。未来调整分区必须迁移账户，不能直接改变偏移。

存储只在摄像头/DMA 启动前写一次，当前工程不启动第二个核，写 Flash 时关闭中断。若以后启用第二核，必须增加跨核 Flash 锁定。

## 6. EVM 多链交易

按 [电脑端指南](../companion/README.md) 准备测试币和 RPC，逐笔执行 prepare → sign → broadcast → receipt。

板端五页审核：网络/nonce、完整收付款地址、金额（代币含完整合约）、ETH gas 费用上限、最终确认。支持 Ethereum 主网(1)、Sepolia(11155111)、Base 主网(8453)、Base Sepolia(84532)。板端审核显示实际网络名及 Chain ID；代币仅解析这些网络的标准 transfer，显示原始整数单位，不信任外部币名或 decimals。CONFIRM 签署审核时的原始交易，REJECT 返回绑定请求的拒绝回执。签名二维码保持60秒后恢复扫码。

创建期间依次显示 1/4 RANDOM SEED、2/4 RANDOM BLINDING、3/4 DERIVE ACCOUNT、4/4 SAVE ACCOUNT，随后显示地址。USB 输出相同阶段及开机后的毫秒时间，不包含密钥。已有账户会跳过生成种子和写入。

Base 的费用页显示执行费用上限，并提示 L1/运营费另计。账户 Flash 布局保持不变，V3 升级不需要全片擦除。电脑端通过 main.py 的专用摄像头入口扫描本机地址。

## 7. 状态与排查

- 二维码传输、方向和预览由开发者确认通过；不再要求回显验收。
- 本版账户记录及交易签名有软件回归，仍需要烧录后检查断电重启地址一致，并完成真实 Sepolia 上链。
- `ACCOUNT DATA ERROR`：账户记录损坏/未知，程序不会新建替换；先保留设备状态，不要全片擦除。
- `CREATE FAILED`：派生或写入读回失败，停止签名。保留串口日志排查。
- `SENDER MISMATCH`：电脑请求携带了 sender，且它与当前板端账户不一致；未携带 sender 时使用当前板端账户。
- `ACCOUNT ID MISSING`：请求同时缺少 sender 与主指纹，无法安全确定签名账户。
- `EVM TRANSFER ONLY`：交易不是所支持的标准转账；approve 等不支持。
- `TOUCH ERROR`：触摸不可用，本轮不产生签名。
- `SCAN SIGN REQUEST`：扫描了普通文本二维码；请显示 evm_wallet.py 的签名请求。
- 相机初始化错误先断电检查排线；相机预览和扫码状态仍通过 USB 输出。

## 8. 开发回归

在仓库根目录执行，固件和测试统一使用 `CamWallet/build/`：

```powershell
cmake --build firmware/CamWallet/build
ctest --test-dir firmware/CamWallet/build --output-on-failure
```

也可以用 `cmake --build firmware/CamWallet/build --target check` 一次完成编译和检查。VS Code 的 `Compile Project` 编译固件和测试，`Run Tests` 编译后运行检查。`tests/` 只存放源码，不需要单独配置或生成 `tests/build/`。

账户记录测试检查同种子重载地址一致、每个字节损坏、部分写入及失败后清零；钱包测试还固定验证 Keystone `crypto-hdkey` 中的账户级公钥和链码。`keystone_ur` 检查超过128字符的单帧签名请求能够完整恢复，同时拒绝超过512字符的输入。Python 测试覆盖 C/Python 签名一致、ERC-20 审核字段、畸形调用拒绝、RPC 参数/余额和回执 Transfer 事件。专门验证二维码图像往返的测试已删除；保留协议边界、交易解析、签名、审核、账户存储与 Flash 布局检查。

上述检查已包含 Flash 布局验证：确认 UF2 不覆盖账户扇区，并确认旧的错误容量配置会被编译拒绝。
