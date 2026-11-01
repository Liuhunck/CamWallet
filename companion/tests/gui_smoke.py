"""Hidden Tk smoke check; no physical camera, RPC, or transactions."""
import queue
import sys
from pathlib import Path
from unittest.mock import Mock, patch
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import tkinter as tk
from main import WalletApp
from address_scanner import AddressScanner
from networks import network

root = tk.Tk()
root.withdraw()
app = WalletApp(root)
root.update()
assert app.get('rpc') == network(11155111).rpc
app.values['chain'].set('Ethereum Mainnet')
assert app.get('rpc') == network(1).rpc
assert app.get('contract') == network(1).usdt
app.values['chain'].set('Base Sepolia')
assert app.get('contract') == ''
assert str(app.buttons['send']['state']) == 'disabled'
worker = Mock()
worker.events = queue.SimpleQueue()
worker.frames = queue.Queue()
worker.is_alive.return_value = False
with patch('address_scanner.CameraWorker', return_value=worker):
    app.scan_address()
    assert app.busy
    assert str(app.buttons['sign']['state']) == 'disabled'
    worker.events.put(('codes', [b'not an address']))
    app.scanner.poll()
    assert app.get('sender') == ''
    worker.events.put(('codes', [b'0x' + b'11' * 20]))
    app.scanner.poll()
    assert app.get('sender') == ''  # explicit use action
    app.scanner.accept()
    app.scanner.poll()
    assert app.get('sender') == '0x' + '11' * 20
    assert not app.busy
    worker.stop.assert_called()
root.destroy()
print('PASS: chain defaults, scan errors, address fill and camera release.')
