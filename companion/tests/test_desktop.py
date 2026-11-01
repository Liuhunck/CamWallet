import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from main import Workflow, transfer_input
from test_signing import transaction, signature_payload
from evm_signing import SigningSession, USDC


def artifact():
    session = SigningSession(transaction())
    session.complete(signature_payload(session)[0], "eth-signature")
    return {"version": 1, "transaction": session.tx, "raw_transaction": session.raw_transaction.hex(),
            "tx_hash": session.tx_hash}


class DesktopTests(unittest.TestCase):
    def test_exact_amount_and_asset_selection(self):
        self.assertEqual(transfer_input("USDC", "1.234567", "ignored"), (1234567, USDC))
        self.assertEqual(transfer_input("ETH", "0.000000000000000001", ""), (1, None))
        for asset, amount, contract in [("USDT", "1", ""), ("USDC", "0.0000001", ""),
                                         ("ETH", "NaN", ""), ("ETH", "-1", "")]:
            with self.assertRaises(ValueError): transfer_input(asset, amount, contract)

    def test_prepare_and_sign_save_verify_without_broadcast(self):
        with tempfile.TemporaryDirectory() as temp:
            flow = Workflow(temp)
            signed = artifact()
            with patch("main.prepare", return_value=signed["transaction"]), patch("main.RPC"), patch("main.broadcast") as send:
                flow.prepare("https://rpc.example", "sender", "to", "ETH", "1", "")
                self.assertTrue(flow.request_path.exists())
                def signer(argv, **kwargs):
                    Path(argv[argv.index("--out") + 1]).write_text(json.dumps(signed))
                with patch("main.subprocess.run", side_effect=signer):
                    self.assertEqual(flow.sign(0, "auto"), signed["tx_hash"])
                self.assertFalse(flow.attempted)
                send.assert_not_called()

    def test_timeout_prevents_duplicate_submission_and_keeps_hash(self):
        flow = Workflow()
        flow.artifact = artifact()
        with patch("main.RPC"), patch("main.broadcast", side_effect=ValueError("timeout")) as send:
            with self.assertRaisesRegex(ValueError, "timeout"): flow.send("https://rpc.example")
            with self.assertRaises(ValueError): flow.send("https://rpc.example")
            send.assert_called_once()
            self.assertIsNotNone(flow.artifact["tx_hash"])

    def test_reopen_verifies_file_and_only_allows_receipt(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "signed.json"
            signed = artifact()
            path.write_text(json.dumps(signed))
            flow = Workflow(temp)
            self.assertEqual(flow.load_signed(path), signed["tx_hash"])
            with self.assertRaises(ValueError): flow.send("https://rpc.example")
            with patch("main.RPC") as rpc:
                rpc.return_value.call.return_value = None
                self.assertIn("尚无回执", flow.receipt("https://rpc.example"))
                self.assertEqual(rpc.return_value.call.call_args.args[0], "eth_getTransactionReceipt")
            signed["transaction"]["value"] += 1
            path.write_text(json.dumps(signed))
            with self.assertRaises(ValueError): flow.load_signed(path)
