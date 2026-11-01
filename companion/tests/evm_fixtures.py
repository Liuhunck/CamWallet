"""Unsigned request fixtures for parser and signing tests."""
import uuid
from ur_protocol import cbor, cbor_head, rlp

def evm_demo_request(request_id: bytes | None = None, *, chain_id: int = 11155111,
                     tx_fields: list | None = None, data_type: int = 4,
                     path: list | None = None) -> bytes:
    """ERC-4527 fixture, no key, RPC, balance query, signature or broadcast."""
    request_id = uuid.uuid4().bytes if request_id is None else request_id
    fields = tx_fields if tx_fields is not None else [
        chain_id, 0, 1_000_000_000, 2_000_000_000, 21000,
        b"\x11" * 20, 10**15, b"", [],
    ]
    path = path if path is not None else [44, True, 60, True, 0, True, 0, False, 0, False]
    # Nested tags are written explicitly; request/signature top-level CBOR has
    # no extra tag when the type is already present in the UR envelope.
    entries = [
        cbor(1) + cbor_head(6, 37) + cbor(request_id),
        cbor(2) + cbor(b"\x02" + rlp(fields)),
        cbor(3) + cbor(data_type), cbor(4) + cbor(chain_id),
        cbor(5) + cbor_head(6, 304) + cbor({1: path}),
        cbor(7) + cbor("CamWallet demo"),
    ]
    return cbor_head(5, len(entries)) + b"".join(entries)
