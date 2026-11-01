"""Read the public address displayed by the device, never a signing request."""
import queue
import time
from evm_signing import address
from qr_camera import CameraWorker


def parse_address_qr(payloads):
    if len(payloads) != 1:
        raise ValueError("请让画面中只出现板端地址二维码。")
    try:
        text = payloads[0].decode("ascii")
    except UnicodeDecodeError:
        raise ValueError("这不是 EVM 地址二维码。") from None
    if len(text) != 42 or not text.startswith("0x"):
        raise ValueError("请扫描板端地址页上的 0x 地址码。")
    return address(text)


class AddressScanner:
    def __init__(self, parent, camera, backend, on_address, on_close):
        import tkinter as tk
        from tkinter import ttk
        self.window = tk.Toplevel(parent)
        self.window.title("扫描板端地址")
        self.window.geometry("700x560")
        self.window.transient(parent)
        self.window.grab_set()
        self.on_address, self.on_close = on_address, on_close
        self.found = None
        self.closing = False
        self.deadline = time.monotonic() + 60
        self.label = ttk.Label(self.window, text="将板端地址二维码对准电脑摄像头。板端进入扫码页后，可 RESET 返回地址页。", wraplength=650, padding=12)
        self.label.pack(fill="x")
        self.preview = ttk.Label(self.window, anchor="center")
        self.preview.pack(fill="both", expand=True)
        self.value = tk.StringVar()
        ttk.Entry(self.window, textvariable=self.value, state="readonly", font=("Consolas", 11)).pack(fill="x", padx=12, pady=8)
        self.use_button = ttk.Button(self.window, text="使用这个地址", command=self.accept, state="disabled")
        self.use_button.pack(pady=8)
        ttk.Button(self.window, text="取消 / 关闭", command=self.close).pack(pady=6)
        self.window.protocol("WM_DELETE_WINDOW", self.close)
        self.worker = CameraWorker(camera, backend, continuous=True)
        self.worker.start()
        self.window.after(50, self.poll)

    def poll(self):
        if self.closing:
            if self.worker.is_alive():
                self.window.after(50, self.poll)
                return
            self.window.destroy()
            self.on_close()
            return
        while True:
            try:
                kind, value = self.worker.events.get_nowait()
            except queue.Empty:
                break
            if kind == "codes" and self.found is None:
                try:
                    self.found = parse_address_qr(value)
                except ValueError as error:
                    self.label.configure(text=str(error))
                else:
                    self.value.set(self.found)
                    self.label.configure(text="地址已识别，点击「使用这个地址」填入钱包。")
                    self.use_button.configure(state="normal")
                    self.worker.stop()
            elif kind == "error":
                self.label.configure(text=value)
        try:
            frame = self.worker.frames.get_nowait()
        except queue.Empty:
            pass
        else:
            import cv2
            from PIL import Image, ImageTk
            picture = Image.fromarray(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))
            picture.thumbnail((660, 360))
            self.photo = ImageTk.PhotoImage(picture, master=self.window)
            self.preview.configure(image=self.photo)
        if self.found is None and time.monotonic() > self.deadline:
            self.worker.stop()
            self.label.configure(text="扫描超时。关闭后可重新扫描；确认板端显示的是地址页。")
        self.window.after(50, self.poll)

    def accept(self):
        if self.found:
            self.on_address(self.found)
            self.close()

    def close(self):
        self.closing = True
        self.worker.stop()
        self.use_button.configure(state="disabled")
        self.label.configure(text="正在释放摄像头…")
