"""Supported EIP-1559 networks. Keep device evm_chain_name in sync.

RPC: publicnode.com and docs.base.org/base-chain/quickstart/connecting-to-base
Tokens: developers.circle.com/stablecoins/usdc-contract-addresses
        tether.to/en/supported-protocols
"""
from dataclasses import dataclass

@dataclass(frozen=True)
class Network:
    name: str
    chain_id: int
    rpc: str
    explorer: str
    usdc: str
    usdt: str = ""
    l2: bool = False
    submit_rpc: str = ""

NETWORKS = (
    Network("Ethereum Sepolia", 11155111, "https://ethereum-sepolia-rpc.publicnode.com", "https://sepolia.etherscan.io",
            "0x1c7D4B196Cb0C7B01d743Fbc6116a902379C7238"),
    Network("Ethereum Mainnet", 1, "https://ethereum-rpc.publicnode.com", "https://etherscan.io",
            "0xA0b86991c6218b36c1d19D4a2e9Eb0cE3606eB48", "0xdAC17F958D2ee523a2206206994597C13D831ec7"),
    Network("Base Sepolia", 84532, "https://sepolia.base.org", "https://sepolia.basescan.org",
            "0x036CbD53842c5426634e7929541eC2318f3dCF7e", l2=True, submit_rpc="https://sepolia-sequencer.base.org"),
    Network("Base Mainnet", 8453, "https://mainnet.base.org", "https://basescan.org",
            "0x833589fCD6eDb6E08f4c7C32D4f71b54bdA02913", l2=True, submit_rpc="https://mainnet-sequencer.base.org"),
)
DEFAULT_CHAIN = 11155111

def network(chain_id):
    for item in NETWORKS:
        if item.chain_id == chain_id:
            return item
    raise ValueError(f"不支持的 chain ID：{chain_id}")
