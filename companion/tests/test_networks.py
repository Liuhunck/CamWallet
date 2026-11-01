import subprocess
import unittest
from unittest.mock import patch
from address_scanner import parse_address_qr
from evm_signing import RPC, SigningSession, fields, broadcast, request
from networks import NETWORKS, network
from main import transfer_input
from test_signing import transaction, signature_payload, SEED, BRIDGE, ADDRESS
from qr_camera import Phase
from test_tokens import token_tx
from evm_fixtures import evm_demo_request


class NetworkTests(unittest.TestCase):
    @unittest.skipUnless(BRIDGE.exists(), 'Run cmake --build firmware/CamWallet/build first')
    def test_all_networks_native_token_signing_and_review(self):
        for chain in NETWORKS:
            for tx in (transaction(chain_id=chain.chain_id), token_tx(contract=chain.usdc) | {'chain_id': chain.chain_id}):
                s = SigningSession(tx)
                result = subprocess.run([str(BRIDGE), 'wallet', SEED.hex(), s.payload.hex(), 'approve'],
                                        capture_output=True, text=True, check=True)
                payload = bytes.fromhex(result.stdout.splitlines()[1])
                self.assertEqual(payload, signature_payload(s)[0])
                s.complete(payload, 'eth-signature')
                self.assertEqual(s.phase, Phase.PASSED)
                review = subprocess.run([str(BRIDGE), 'review', s.payload.hex()], capture_output=True, text=True, check=True).stdout
                self.assertIn(str(chain.chain_id), review)
                self.assertIn('MAINNET' if chain.chain_id in (1, 8453) else 'TESTNET', review)
                if chain.l2: self.assertIn('L1/OP FEES EXTRA', review)

    def test_no_cross_chain_signature_reuse(self):
        s = SigningSession(transaction())
        other = SigningSession(transaction(chain_id=8453), request_id=s.request_id)
        other.complete(signature_payload(s)[0], 'eth-signature')
        self.assertEqual(other.phase, Phase.FAILED)
        with self.assertRaises(ValueError): fields(transaction(chain_id=999999))

    def test_defaults_and_chain_bound_tokens(self):
        for chain in NETWORKS:
            rpc = RPC(chain_id=chain.chain_id)
            self.assertEqual(rpc.url, chain.rpc)
            self.assertEqual(transfer_input('USDC', '1', '', chain.chain_id), (10**6, chain.usdc))
            with patch.object(rpc, 'call', return_value=hex(chain.chain_id)):
                rpc.check_chain()
            with patch.object(rpc, 'call', return_value='0xdead'):
                with self.assertRaises(ValueError): rpc.check_chain()
        self.assertEqual(transfer_input('USDT', '1', '', 1)[1], network(1).usdt)

    def test_address_scan_accepts_only_one_valid_public_address(self):
        self.assertEqual(parse_address_qr([ADDRESS.encode()]), ADDRESS)
        self.assertEqual(parse_address_qr([ADDRESS.lower().encode()]), ADDRESS)
        for payloads in ([], [ADDRESS.encode()]*2, [b'0x1234'], [b'\xff'],
                         [b'ur:eth-signature/abc'], [('ethereum:'+ADDRESS).encode()]):
            with self.assertRaises(ValueError): parse_address_qr(payloads)
