"""EVM: prepare -> optical signing -> explicit broadcast. Use .venv Python."""
from __future__ import annotations
import argparse
import json
import os
import sys
from decimal import Decimal, InvalidOperation
from pathlib import Path

from evm_signing import SigningSession, RPC, prepare, broadcast, fields, address
from qr_camera import Phase
from ur_window import URWindow
from networks import NETWORKS, DEFAULT_CHAIN, network


def save_new(path: Path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8") as stream:
        json.dump(value, stream, ensure_ascii=False, indent=2)
        stream.write("\n")


class SigningWindow(URWindow):
    def __init__(self, root, args, tx, output):
        self.tx, self.output = tx, output
        super().__init__(root, args)
        root.title("CamWallet · " + network(tx["chain_id"]).name + " 交易签名")

    def make_session(self):
        session = SigningSession(self.tx, self.args.timeout)
        return "eth-sign-request", session.payload, session

    def new_round(self):
        super().new_round()
        self.expected_text.set(f"{network(self.tx['chain_id']).name} 签名请求；UUID={self.session.request_id.hex()}")
        self.instructions.configure(text="板端先 CREATE 创建账户。核对 FROM/TO、金额、费用后在第5页 CONFIRM 签名；看到 SIGNED 再点开始读取。REJECT 不签名。")

    def finish(self):
        super().finish()
        if self.session.phase == Phase.PASSED and self.session.raw_transaction is not None:
            artifact = {"version": 1, "transaction": self.session.tx,
                        "request_id": self.session.request_id.hex(),
                        "raw_transaction": "0x" + self.session.raw_transaction.hex(),
                        "tx_hash": self.session.tx_hash}
            try:
                save_new(self.output, artifact)
                self.instructions.configure(text=f"已保存验签通过的交易到 {self.output}。尚未广播；关闭窗口后运行 broadcast 命令。")
                if getattr(getattr(self, "args", None), "desktop", False):
                    self.instructions.configure(text="签名已验证并保存。请关闭此窗口，回到主窗口点击「广播交易」。")
            except OSError as error:
                self.session.phase = Phase.ERROR
                self.session.detail = f"签名已核验，但保存失败：{error}。请使用新的 --out 路径。"
                self.status.configure(text=self.session.detail)
        else:
            self.instructions.configure(text="未生成可广播的交易。REJECT 表示板端拒绝；FAIL/TIMEOUT 可重新读取。")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    p = commands.add_parser("prepare", help="查询所选网络参数并保存未签名请求")
    p.add_argument("--sender", required=True, help="板端新生成的完整地址")
    p.add_argument("--chain-id", type=int, choices=[n.chain_id for n in NETWORKS], default=DEFAULT_CHAIN)
    p.add_argument("--to", required=True)
    p.add_argument("--asset", choices=("ETH", "USDT", "USDC"), default="ETH")
    p.add_argument("--token-contract", help="USDT 测试合约地址；USDC 按网络使用 Circle 合约")
    amounts = p.add_mutually_exclusive_group(required=True)
    amounts.add_argument("--amount", help="所选资产的十进制数量")
    amounts.add_argument("--amount-eth", help="兼容旧 ETH 命令")
    p.add_argument("--out", type=Path, default=Path("companion/local/request.json"))
    s = commands.add_parser("sign", help="显示请求码，读取签名并独立验签；不广播")
    s.add_argument("request", type=Path)
    s.add_argument("--out", type=Path, default=Path("companion/local/signed.json"))
    s.add_argument("--camera", type=int, default=0)
    s.add_argument("--backend", choices=("auto", "dshow", "msmf"), default="auto")
    s.add_argument("--timeout", type=float, default=60)
    s.add_argument("--interval", type=int, default=400)
    s.add_argument("--desktop", action="store_true", help=argparse.SUPPRESS)
    b = commands.add_parser("broadcast", help="主动将已验签的交易广播到交易指定网络")
    b.add_argument("signed", type=Path)
    r = commands.add_parser("receipt", help="查询交易是否上链及执行结果")
    r.add_argument("tx_hash")
    r.add_argument("--chain-id", type=int, choices=[n.chain_id for n in NETWORKS], default=DEFAULT_CHAIN)
    r.add_argument("--signed", type=Path, help="核对签名交易；代币同时检查匹配的 Transfer 事件")
    args = parser.parse_args(argv)
    try:
        if args.command == "prepare":
            if args.out.exists():
                raise ValueError("输出文件已存在；请换 --out 路径，避免混用旧交易。")
            # Parse decimal text exactly, without the Decimal context rounding
            # large values or a binary floating point conversion.
            if args.amount_eth is not None and args.asset != "ETH":
                raise ValueError("代币请使用 --amount。")
            if args.token_contract and args.asset != "USDT":
                raise ValueError("仅 USDT 需要 --token-contract。")
            chain = network(args.chain_id)
            if args.asset == "USDT" and not args.token_contract and not chain.usdt:
                raise ValueError("请提供 --token-contract 指定 USDT 测试合约。")
            token = chain.usdc if args.asset == "USDC" else address(args.token_contract or chain.usdt) if args.asset == "USDT" else None
            decimals = 6 if token else 18
            amount = Decimal(args.amount if args.amount is not None else args.amount_eth)
            if not amount.is_finite() or amount < 0:
                raise ValueError("金额必须是非负有限数。")
            numerator, denominator = amount.as_integer_ratio()
            wei, remainder = divmod(numerator * 10**decimals, denominator)
            if remainder:
                raise ValueError(f"金额精度最多{decimals}位小数。")
            tx = prepare(RPC(os.environ.get("CAMWALLET_RPC_URL"), args.chain_id), args.sender, args.to, wei, token, args.chain_id)
            save_new(args.out, {"version": 1, "transaction": tx})
            print(json.dumps(tx, ensure_ascii=False, indent=2))
            print(f"已保存 {args.out}；尚未签名或广播。")
        elif args.command == "sign":
            data = json.loads(args.request.read_text(encoding="utf-8"))
            if data.get("version") != 1:
                raise ValueError("请求文件版本不支持。")
            fields(data["transaction"])
            if args.out.exists():
                raise ValueError("签名输出文件已存在；请换 --out 路径。")
            if args.camera < 0 or not 200 <= args.interval <= 2000:
                raise ValueError("相机编号需非负，发码间隔需为200–2000ms。")
            SigningSession(data["transaction"], args.timeout)
            import tkinter as tk
            root = tk.Tk()
            app = SigningWindow(root, args, data["transaction"], args.out)
            root.mainloop()
            return 0 if app.session.phase == Phase.PASSED else 1
        elif args.command == "broadcast":
            data = json.loads(args.signed.read_text(encoding="utf-8"))
            # Show the deterministic hash BEFORE submitting. If the network
            # times out, the user can query this hash before deciding to retry.
            from evm_signing import verify_raw
            known_hash = verify_raw(bytes.fromhex(data["raw_transaction"].removeprefix("0x")), data["transaction"])
            print(f"待广播交易哈希：{known_hash}", flush=True)
            chain = network(data["transaction"]["chain_id"])
            tx_hash = broadcast(RPC(os.environ.get("CAMWALLET_RPC_URL"), chain.chain_id), data)
            print(f"已提交：{tx_hash}\n{chain.explorer}/tx/{tx_hash}")
        else:
            if len(args.tx_hash) != 66 or not args.tx_hash.startswith("0x"):
                raise ValueError("交易哈希必须为0x加64位十六进制。")
            bytes.fromhex(args.tx_hash[2:])
            chain_id = args.chain_id
            if args.signed:
                chain_id = json.loads(args.signed.read_text(encoding="utf-8"))["transaction"]["chain_id"]
            rpc = RPC(os.environ.get("CAMWALLET_RPC_URL"), chain_id); rpc.check_chain()
            receipt = rpc.call("eth_getTransactionReceipt", [args.tx_hash])
            if receipt is None:
                print("尚无回执：可能等待打包或节点尚未收到。")
            else:
                print("执行成功" if int(receipt["status"], 16) == 1 else "执行失败")
                if args.signed:
                    from evm_signing import verify_receipt
                    artifact = json.loads(args.signed.read_text(encoding="utf-8"))
                    if not verify_receipt(receipt, artifact):
                        raise ValueError("交易失败、哈希不匹配，或未找到匹配的代币 Transfer 事件。")
                    print("交易结果核对通过。")
                print(json.dumps(receipt, indent=2))
    except (OSError, ValueError, KeyError, TypeError, InvalidOperation) as error:
        print(f"错误：{error}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
