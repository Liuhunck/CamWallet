import json
import random
import subprocess
import unittest
from test_signing import BRIDGE
from evm_fixtures import evm_demo_request

@unittest.skipUnless(BRIDGE.exists(), "Run cmake --build firmware/CamWallet/build first")
class EVMParserTests(unittest.TestCase):
    def call(self, *args, ok=True):
        result = subprocess.run([str(BRIDGE), *args], capture_output=True, text=True, timeout=20)
        self.assertEqual(result.returncode, 0 if ok else 2, result.stdout + result.stderr)
        return result

    def test_evm_valid_fields_and_max_value(self):
        request_id = bytes(range(16))
        for chain in (1, 11155111, 137, 8453):
            fields = [chain, 7, 10**9, 2*10**9, 21000, b"\x11"*20, 2**256-1, b"", []]
            result = json.loads(self.call("evm", evm_demo_request(request_id, chain_id=chain, tx_fields=fields).hex()).stdout)
            self.assertEqual(result, dict(request_id=request_id.hex(), chain_id=chain, nonce=7,
                to="11"*20, value=str(2**256-1), gas_limit=21000, max_total_fee=str(21000*2*10**9)))

    def test_evm_rejects_unsupported_and_malformed(self):
        base = [1, 0, 10**9, 2*10**9, 21000, b"\x11"*20, 10**15, b"", []]
        variants = []
        for index, value in [(0,2), (1,2**64), (2,3*10**9), (3,2**64), (4,20999),
                             (4,2**32), (5,b""), (5,b"\x11"*21), (6,2**256),
                             (6,b"\0"), (7,b"\x12"), (8,[[b"\x11"*20,[]]])]:
            fields = base.copy(); fields[index] = value
            variants.append(evm_demo_request(chain_id=1, tx_fields=fields))
        variants.append(evm_demo_request(chain_id=1, tx_fields=base + [0,1,2]))
        variants += [evm_demo_request(data_type=t) for t in (1,2,3)]
        variants += [evm_demo_request(path=[44,True,0,True,0,True,0,False,0,False]),
                     evm_demo_request(b"short")]
        good = evm_demo_request(bytes(range(16)))
        variants += [good[:n] for n in (1,3,20,len(good)-1)]
        variants += [good + b"\0", b"\xa7" + good[1:] + b"\x03\x04",
                     b"\xb8\x06" + good[1:]]
        for data in variants:
            with self.subTest(data=data.hex()):
                self.call("evm", data.hex(), ok=False)

    def test_random_malformed_cbor_is_rejected(self):
        rng = random.Random(4527)
        for _ in range(40):
            data = b"\xa6" + rng.randbytes(rng.randrange(1, 200))
            self.call("evm", data.hex(), ok=False)
