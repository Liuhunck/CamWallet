"""CamWallet desktop entry point: python main.py."""
from __future__ import annotations

import json
from pathlib import Path
import queue
import subprocess
import sys
import threading
import uuid
from decimal import Decimal, InvalidOperation

from evm_signing import RPC, address, prepare, broadcast, verify_raw, verify_receipt
from evm_wallet import save_new
from networks import NETWORKS, DEFAULT_CHAIN, network

HERE = Path(__file__).resolve().parent
LOCAL = HERE / "local"


def transfer_input(asset, amount, contract, chain_id=DEFAULT_CHAIN):
    if asset not in ("ETH", "USDC", "USDT"):
        raise ValueError("请选择 ETH、USDC 或 USDT。")
    chain = network(chain_id)
    token = chain.usdc if asset == "USDC" else address(contract.strip() or chain.usdt) if asset == "USDT" else None
    decimals = 6 if token else 18
    try:
        number = Decimal(amount.strip())
        if not number.is_finite() or number < 0 or number >= 2**256:
            raise ValueError("请输入有效的非负金额。")
        numerator, denominator = number.as_integer_ratio()
        units, remainder = divmod(numerator * 10**decimals, denominator)
        if remainder or units >= 2**256:
            raise ValueError(f"金额超出范围或超过 {decimals} 位小数。")
        return units, token
    except InvalidOperation:
        raise ValueError("请输入十进制金额。") from None


class Workflow:
    """One immutable prepared transaction; a send attempt always requires a receipt check next."""
    def __init__(self, local=LOCAL):
        self.local = Path(local)
        self.tx = self.artifact = self.request_path = self.signed_path = None
        self.attempted = False

    def prepare(self, url, sender, recipient, asset, amount, contract, chain_id=DEFAULT_CHAIN):
        units, token = transfer_input(asset, amount, contract, chain_id)
        tx = prepare(RPC(url.strip(), chain_id), sender.strip(), recipient.strip(), units, token, chain_id)
        path = self.local / (uuid.uuid4().hex + "-request.json")
        save_new(path, {"version": 1, "transaction": tx})
        self.tx, self.request_path = tx, path
        self.artifact = self.signed_path = None
        self.attempted = False
        return tx

    def load_signed(self, path):
        artifact = json.loads(Path(path).read_text(encoding="utf-8"))
        if artifact.get("version") != 1:
            raise ValueError("签名文件版本不支持。")
        tx_hash = verify_raw(bytes.fromhex(artifact["raw_transaction"].removeprefix("0x")), artifact["transaction"])
        if tx_hash != artifact["tx_hash"]:
            raise ValueError("签名文件哈希不匹配。")
        self.tx, self.artifact, self.signed_path = artifact["transaction"], artifact, Path(path)
        self.request_path = None
        # Imported files may have been sent before: inspect receipts before any re-send.
        self.attempted = True
        return tx_hash

    def sign(self, camera, backend):
        if self.tx is None or self.request_path is None or self.artifact is not None:
            raise ValueError("请先准备一笔新交易。")
        if camera < 0:
            raise ValueError("摄像头编号不能为负数。")
        output = self.local / (uuid.uuid4().hex + "-signed.json")
        subprocess.run([sys.executable, "-X", "utf8", str(HERE / "evm_wallet.py"), "sign",
                                 str(self.request_path), "--out", str(output), "--camera", str(camera),
                                 "--backend", backend, "--desktop"], cwd=HERE.parent)
        if not output.exists():
            raise ValueError("尚未取得签名：已取消、拒绝或读取失败，可再次点击扫码签名。")
        # The signer may be closed after a successful save; trust validation, not its exit code.
        expected = dict(self.tx)
        artifact = json.loads(output.read_text(encoding="utf-8"))
        if artifact.get("transaction") != expected:
            raise ValueError("签名文件与本轮交易不匹配。")
        tx_hash = self.load_signed(output)
        self.attempted = False
        return tx_hash

    def send(self, url):
        if self.artifact is None or self.attempted:
            raise ValueError("当前交易不可广播，请先签名或查询上链结果。")
        rpc = RPC(url.strip(), self.artifact["transaction"]["chain_id"])
        self.attempted = True  # Timeout is ambiguous: never enable blind retries.
        return broadcast(rpc, self.artifact)

    def receipt(self, url):
        if self.artifact is None:
            raise ValueError("请先签名，或打开以前保存的签名文件。")
        rpc = RPC(url.strip(), self.tx["chain_id"])
        rpc.check_chain(self.tx["chain_id"])
        receipt = rpc.call("eth_getTransactionReceipt", [self.artifact["tx_hash"]])
        if receipt is None:
            return "尚无回执，可能仍在等待打包。请稍后再次查询；不要重复发送。"
        if not verify_receipt(receipt, self.artifact):
            raise ValueError("交易执行失败，或代币转账事件与请求不匹配。")
        return "上链成功，交易结果核对通过。"


class WalletApp:
    def __init__(self, root):
        import tkinter as tk
        from tkinter import ttk
        self.root, self.flow = root, Workflow()
        self.events = queue.Queue()
        self.busy = False
        root.title("CamWallet · EVM 钱包")
        root.geometry("900x800")
        root.minsize(720, 640)
        body = ttk.Frame(root, padding=22)
        body.pack(fill="both", expand=True)
        body.columnconfigure(1, weight=1)
        ttk.Label(body, text="CamWallet", font=("Microsoft YaHei UI", 22, "bold")).grid(row=0, column=0, columnspan=2, sticky="w")
        ttk.Label(body, text="EVM 离线签名  ·  私钥保存在板端", padding=(0, 4, 0, 14)).grid(row=1, column=0, columnspan=2, sticky="w")
        self.values = {}
        self.inputs = []
        specs = [("chain", "网络", network(DEFAULT_CHAIN).name),
                 ("rpc", "RPC（已内置，可修改）", network(DEFAULT_CHAIN).rpc),
                 ("sender", "板端钱包地址", ""), ("to", "收款地址", ""),
                 ("asset", "转账资产", "ETH"), ("amount", "转账数量", "0.000001"),
                 ("contract", "USDT 合约", ""), ("camera", "电脑摄像头编号", "0"),
                 ("backend", "摄像头后端", "auto")]
        for row, (key, label, default) in enumerate(specs, 2):
            ttk.Label(body, text=label).grid(row=row, column=0, sticky="w", pady=6, padx=(0, 16))
            var = self.values[key] = tk.StringVar(value=default)
            choices = tuple(n.name for n in NETWORKS) if key == "chain" else ("ETH", "USDC", "USDT") if key == "asset" else ("auto", "dshow", "msmf") if key == "backend" else None
            widget = ttk.Combobox(body, textvariable=var, values=choices, state="readonly") if choices else ttk.Entry(body, textvariable=var)
            widget.grid(row=row, column=1, sticky="ew", pady=6)
            self.inputs.append((key, widget, "readonly" if choices else "normal"))
        self.values["asset"].trace_add("write", lambda *_: self.refresh())
        self.values["chain"].trace_add("write", lambda *_: self.chain_changed())
        ttk.Label(body, text="USDC 合约随网络切换；Ethereum 主网预填 USDT，其余网络需指定 USDT 合约。", wraplength=760).grid(row=11, column=0, columnspan=2, sticky="w", pady=8)
        actions = ttk.Frame(body)
        actions.grid(row=12, column=0, columnspan=2, sticky="ew", pady=8)
        self.buttons = {}
        for key, title, callback in [("prepare", "1  准备交易", self.prepare), ("sign", "2  扫码签名", self.sign),
                                     ("send", "3  广播交易", self.send), ("receipt", "4  查询结果", self.receipt)]:
            button = ttk.Button(actions, text=title, command=callback)
            button.pack(side="left", padx=(0, 8))
            self.buttons[key] = button
        secondary = ttk.Frame(body)
        secondary.grid(row=13, column=0, columnspan=2, sticky="w", pady=4)
        for key, title, callback in [("scan", "摄像头扫描板端地址", self.scan_address), ("reset", "新交易", self.reset), ("open", "打开已签名交易", self.open_signed)]:
            button = ttk.Button(secondary, text=title, command=callback)
            button.pack(side="left", padx=(0, 8))
            self.buttons[key] = button
        self.status = tk.StringVar(value="选择网络，扫描板端地址，再填写收款人和数量。RPC 已自动配置。")
        ttk.Label(body, textvariable=self.status, wraplength=780).grid(row=14, column=0, columnspan=2, sticky="w", pady=10)
        self.output = tk.Text(body, height=10, wrap="word", font=("Microsoft YaHei UI", 10), state="disabled")
        self.output.grid(row=15, column=0, columnspan=2, sticky="nsew")
        body.rowconfigure(15, weight=1)
        self.refresh()
        root.after(100, self.poll)

    def get(self, key):
        return self.values[key].get().strip()

    def chain(self):
        return next(n for n in NETWORKS if n.name == self.get("chain"))

    def chain_changed(self):
        self.values["rpc"].set(self.chain().rpc)
        self.values["contract"].set(self.chain().usdt)
        self.refresh()

    def scan_address(self):
        from address_scanner import AddressScanner
        try:
            camera = int(self.get("camera"))
            if camera < 0: raise ValueError()
        except ValueError:
            self.status.set("摄像头编号请输入非负整数。")
            return
        self.busy = True
        self.refresh()
        def found(value):
            self.values["sender"].set(value)
            self.status.set("已填入板端地址。同一个 EVM 地址可用于这些网络。")
        def closed():
            self.busy = False
            self.refresh()
        try:
            self.scanner = AddressScanner(self.root, camera, self.get("backend"), found, closed)
        except Exception as error:
            closed()
            self.status.set(str(error))

    def refresh(self):
        if not hasattr(self, "buttons"):
            return
        for key, widget, state in self.inputs:
            locked = self.busy or (self.flow.tx is not None and key not in ("rpc", "camera", "backend"))
            if key == "contract" and self.get("asset") != "USDT":
                locked = True
            widget.configure(state="disabled" if locked else state)
        allowed = dict(prepare=self.flow.tx is None,
                       sign=self.flow.request_path is not None and self.flow.artifact is None,
                       send=self.flow.artifact is not None and not self.flow.attempted,
                       receipt=self.flow.artifact is not None, reset=True, open=True, scan=self.flow.tx is None)
        for key, button in self.buttons.items():
            button.configure(state="normal" if allowed[key] and not self.busy else "disabled")

    def log(self, message):
        self.output.configure(state="normal")
        self.output.insert("end", message + "\n\n")
        self.output.see("end")
        self.output.configure(state="disabled")

    def run(self, title, action, done):
        if self.busy:
            return
        self.busy = True
        self.status.set(title)
        self.refresh()
        def worker():
            try:
                self.events.put((done, action(), None))
            except Exception as error:
                self.events.put((done, None, str(error)))
        threading.Thread(target=worker, daemon=True).start()

    def poll(self):
        try:
            done, result, error = self.events.get_nowait()
        except queue.Empty:
            pass
        else:
            self.busy = False
            if error:
                self.status.set(error)
                self.log(error)
            else:
                done(result)
            self.refresh()
        self.root.after(100, self.poll)

    def prepare(self):
        args = tuple(self.get(k) for k in ("rpc", "sender", "to", "asset", "amount", "contract"))
        chain = self.chain()
        def done(tx):
            self.status.set("交易已准备，核对下方内容后点击「扫码签名」。修改内容请点「新交易」。")
            self.log(f"{chain.name} · {args[3]} {args[4]}\n从：{tx['sender']}\n到：{args[2]}\n"
                     + (f"代币合约：{tx['to']}\n" if tx.get('data') else "")
                     + f"执行费用上限：{Decimal(tx['gas'] * tx['max_fee']) / Decimal(10**18):f} ETH\n"
                     + ("Base 的 L1 数据费及运营费另计，请保留额外 ETH。\n" if chain.l2 else "")
                     + "请求已自动保存。")
        self.run("正在查询网络、余额和手续费…", lambda: self.flow.prepare(*args, chain.chain_id), done)

    def sign(self):
        try:
            camera = int(self.get("camera"))
        except ValueError:
            self.status.set("摄像头编号请输入非负整数。")
            return
        backend = self.get("backend")
        def done(tx_hash):
            self.status.set("签名验证通过。点击「广播交易」提交到所选网络。")
            self.log(f"交易哈希：{tx_hash}\n签名文件：{self.flow.signed_path}")
        self.run("请在签名窗口完成扫码。签名成功后关闭该窗口，返回这里继续。",
                 lambda: self.flow.sign(camera, backend), done)

    def send(self):
        url = self.get("rpc")
        self.log("即将提交：" + self.flow.artifact["tx_hash"] + "\n若提交超时，请查询结果，不要重复发送。")
        def done(tx_hash):
            self.status.set("交易已提交，请点击「查询结果」。")
            self.log(network(self.flow.tx["chain_id"]).explorer + "/tx/" + tx_hash)
        self.run("正在广播交易…", lambda: self.flow.send(url), done)

    def receipt(self):
        url = self.get("rpc")
        def done(message):
            self.status.set(message)
            self.log(message)
        self.run("正在查询链上结果…", lambda: self.flow.receipt(url), done)

    def reset(self):
        self.flow = Workflow()
        self.status.set("可以填写下一笔交易；此前文件仍保存在 companion/local。")
        self.refresh()

    def open_signed(self):
        from tkinter import filedialog
        path = filedialog.askopenfilename(title="打开签名文件以查询结果", initialdir=LOCAL,
                                          filetypes=[("签名交易", "*-signed.json"), ("JSON", "*.json")])
        if path:
            def done(tx_hash):
                self.values["chain"].set(network(self.flow.tx["chain_id"]).name)
                self.status.set("签名已核验，可以查询链上结果。新转账请点「新交易」。")
                self.log("已打开交易：" + tx_hash)
            self.run("正在核验签名文件…", lambda: self.flow.load_signed(path), done)


def main():
    import tkinter as tk
    root = tk.Tk()
    WalletApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
