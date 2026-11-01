import json
import subprocess
import unittest
from unittest.mock import Mock
from test_signing import transaction, signature_payload, SEED, BRIDGE, ADDRESS
from evm_signing import SigningSession, fields, prepare, USDC, verify_receipt
from eth_utils import keccak
from evm_fixtures import evm_demo_request
from qr_camera import Phase

RECIPIENT = '12' * 20
def token_tx(amount=1234567, contract=USDC):
    return transaction(to=contract, value=0, gas=70000,
        data='0xa9059cbb' + '0' * 24 + RECIPIENT + amount.to_bytes(32, 'big').hex())

class TokenTests(unittest.TestCase):
    def test_receipt_requires_exact_transfer_event(self):
        s = SigningSession(token_tx())
        s.complete(signature_payload(s)[0], 'eth-signature')
        artifact = {'transaction': s.tx, 'raw_transaction': s.raw_transaction.hex()}
        receipt = {'transactionHash': s.tx_hash, 'status': '0x1', 'logs': []}
        self.assertFalse(verify_receipt(receipt, artifact))
        log = {'address': USDC, 'topics': ['0x' + keccak(text='Transfer(address,address,uint256)').hex(),
               '0x' + ADDRESS[2:].lower().zfill(64), '0x' + RECIPIENT.zfill(64)],
               'data': '0x' + (1234567).to_bytes(32, 'big').hex()}
        receipt['logs'] = [log]
        self.assertTrue(verify_receipt(receipt, artifact))
        for change in ({'address': '0x' + '56' * 20}, {'data': '0x' + '00' * 32}, {'removed': True}):
            receipt['logs'] = [log | change]
            self.assertFalse(verify_receipt(receipt, artifact))

    @unittest.skipUnless(BRIDGE.exists(), 'Run cmake --build firmware/CamWallet/build first')
    def test_c_signs_exact_transfer_and_reviews_recipient_amount_contract(self):
        for contract in (USDC, '0x' + '34' * 20):
            for amount in (0, 1234567, 2**256 - 1):
                s = SigningSession(token_tx(amount, contract))
                result = subprocess.run([str(BRIDGE), 'wallet', SEED.hex(), s.payload.hex(), 'approve'],
                                        capture_output=True, text=True, check=True)
                payload = bytes.fromhex(result.stdout.splitlines()[1])
                self.assertEqual(payload, signature_payload(s)[0])
                s.complete(payload, 'eth-signature')
                self.assertEqual(s.phase, Phase.PASSED)
                parsed = subprocess.run([str(BRIDGE), 'evm', s.payload.hex()], capture_output=True, text=True, check=True)
                self.assertEqual(json.loads(parsed.stdout)['to'], RECIPIENT)
                self.assertEqual(json.loads(parsed.stdout)['value'], str(amount))
                review = subprocess.run([str(BRIDGE), 'review', s.payload.hex()], capture_output=True, text=True, check=True)
                compact = ''.join(review.stdout.splitlines())
                for expected in (RECIPIENT, contract[2:].lower(), str(amount), 'TOKEN BASE UNITS:'):
                    self.assertIn(expected, compact)

    @unittest.skipUnless(BRIDGE.exists(), 'Run cmake --build firmware/CamWallet/build first')
    def test_c_rejects_other_calls_padding_trailing_bytes_value_access_list(self):
        good = fields(token_tx())
        bad_data = [good[7][:-1], good[7] + b'\0', bytes.fromhex('095ea7b3') + good[7][4:],
                    good[7][:4] + b'\1' + good[7][5:]]
        variants = [good[:7] + [data, []] for data in bad_data]
        variants += [good[:6] + [1] + good[7:], good[:8] + [[[]]]]
        for variant in variants:
            payload = evm_demo_request(tx_fields=variant)
            result = subprocess.run([str(BRIDGE), 'evm', payload.hex()], capture_output=True)
            self.assertNotEqual(result.returncode, 0)
        for data in bad_data:
            with self.assertRaises(ValueError): fields(token_tx() | {'data': '0x' + data.hex()})

    def test_prepare_token_checks_decimals_balance_simulation_and_gas(self):
        rpc = Mock()
        answers = {'eth_getCode': '0x1234', 'eth_getTransactionCount': '0x1',
                   'eth_maxPriorityFeePerGas': '0x1', 'eth_getBlockByNumber': {'baseFeePerGas': '0xa'},
                   'eth_estimateGas': hex(50000), 'eth_getBalance': hex(10**18)}
        decimals, balance, success = 6, 2000000, 1
        def call(method, params):
            if method == 'eth_call':
                data = params[0]['data']
                n = decimals if data == '0x313ce567' else balance if data.startswith('0x70a08231') else success
                return '0x' + n.to_bytes(32, 'big').hex()
            return answers[method]
        rpc.call.side_effect = call
        tx = prepare(rpc, ADDRESS, '0x' + RECIPIENT, 1234567, USDC)
        self.assertEqual(tx['gas'], 60000)
        self.assertEqual(tx['data'], token_tx()['data'])
        self.assertEqual(tx['value'], 0)
        for decimals, balance, success in ((18, 2000000, 1), (6, 1, 1), (6, 2000000, 0)):
            with self.assertRaises(ValueError): prepare(rpc, ADDRESS, '0x' + RECIPIENT, 1234567, USDC)

if __name__ == '__main__': unittest.main()
