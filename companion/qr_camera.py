"""Shared camera and QR window for offline signing."""

from __future__ import annotations

import math
import queue
import threading
import time
from enum import Enum


MAX_PAYLOAD_BYTES = 128


class Phase(str, Enum):
    REQUEST = "REQUEST"
    RECEIVING = "RECEIVING"
    PASSED = "PASS"
    FAILED = "FAIL"
    TIMEOUT = "TIMEOUT"
    CANCELLED = "CANCELLED"
    ERROR = "ERROR"


def preview(data: bytes) -> str:
    value = repr(data[:MAX_PAYLOAD_BYTES].decode("utf-8", errors="backslashreplace"))
    return value + (" …（仅显示前128字节）" if len(data) > MAX_PAYLOAD_BYTES else "")


def make_request_image(payload: bytes):
    import qrcode

    if not isinstance(payload, bytes) or not 1 <= len(payload) <= MAX_PAYLOAD_BYTES:
        raise ValueError("二维码分片长度必须为1–128字节。")
    code = qrcode.QRCode(error_correction=qrcode.constants.ERROR_CORRECT_M, box_size=1, border=4)
    code.add_data(payload, optimize=0)
    code.make(fit=True)
    return code.make_image(fill_color="black", back_color="white").convert("RGB")


def decode_qrs(image) -> list[bytes]:
    import zxingcpp

    results = zxingcpp.read_barcodes(
        image, formats=zxingcpp.BarcodeFormat.QRCode,
        try_rotate=True, try_downscale=True, try_invert=True,
    )
    return [bytes(result.bytes) for result in results if result.valid]


class CameraWorker(threading.Thread):
    """Own the camera on this thread; Tk receives bounded, latest-frame updates."""

    def __init__(self, index: int, backend: str, *, continuous: bool = False) -> None:
        super().__init__(daemon=True)
        self.index = index
        self.backend = backend
        self.continuous = continuous
        self.stop_event = threading.Event()
        self.frames: queue.Queue = queue.Queue(maxsize=1)
        self.events: queue.SimpleQueue = queue.SimpleQueue()

    def stop(self) -> None:
        self.stop_event.set()

    def run(self) -> None:
        import cv2

        if self.stop_event.is_set():
            self.events.put(("stopped", None))
            return
        capture = None
        try:
            backends = {"auto": cv2.CAP_ANY, "dshow": cv2.CAP_DSHOW, "msmf": cv2.CAP_MSMF}
            capture = cv2.VideoCapture(self.index, backends[self.backend])
            if not capture.isOpened():
                raise RuntimeError(f"无法打开摄像头{self.index}。检查摄像头编号、占用和Windows相机权限。")
            capture.set(cv2.CAP_PROP_FRAME_WIDTH, 1280)
            capture.set(cv2.CAP_PROP_FRAME_HEIGHT, 720)
            self.events.put(("opened", None))
            bad_since = None
            next_decode = 0.0
            while not self.stop_event.is_set():
                ok, frame = capture.read()
                if not ok or frame is None or frame.size == 0:
                    bad_since = bad_since if bad_since is not None else time.monotonic()
                    if time.monotonic() - bad_since >= 3:
                        raise RuntimeError("摄像头连续3秒没有返回画面，请检查连接和占用。")
                    self.stop_event.wait(0.05)
                    continue
                bad_since = None
                try:
                    self.frames.get_nowait()
                except queue.Empty:
                    pass
                self.frames.put_nowait(frame)
                if time.monotonic() >= next_decode:
                    payloads = decode_qrs(frame)
                    next_decode = time.monotonic() + 0.1
                    if payloads:
                        if not self.stop_event.is_set():
                            self.events.put(("codes", payloads))
                        if not self.continuous:
                            break
                self.stop_event.wait(0.01)
        except Exception as error:
            if not self.stop_event.is_set():
                self.events.put(("error", str(error)))
        finally:
            if capture is not None:
                capture.release()
            self.events.put(("stopped", None))


class CameraWindow:
    def __init__(self, root, args: argparse.Namespace) -> None:
        import tkinter as tk
        from tkinter import ttk

        self.root = root
        self.args = args
        self.worker: CameraWorker | None = None
        self.last_frame = None
        self.request_image = None
        self.photo = None
        self.closed = False
        root.title("CamWallet 离线签名")
        width = min(900, root.winfo_screenwidth() - 60)
        height = min(820, root.winfo_screenheight() - 80)
        root.geometry(f"{width}x{height}")
        root.minsize(600, 600)
        root.protocol("WM_DELETE_WINDOW", self.close)
        body = ttk.Frame(root, padding=12)
        body.pack(fill="both", expand=True)
        ttk.Label(body, text="CamWallet 离线签名", font=("Microsoft YaHei UI", 16)).pack(anchor="w")
        self.status = ttk.Label(body, wraplength=800, font=("Microsoft YaHei UI", 12))
        self.status.pack(anchor="w", pady=(10, 4))
        self.instructions = ttk.Label(body, wraplength=800)
        self.instructions.pack(anchor="w", pady=(0, 8))
        self.canvas = tk.Canvas(body, background="white", highlightthickness=1, height=460)
        self.canvas.pack(fill="both", expand=True)
        self.canvas.bind("<Configure>", lambda _event: self.redraw())
        self.expected_text = tk.StringVar()
        self.actual_text = tk.StringVar(value="尚未读取回传码")
        ttk.Label(body, text="本轮发送内容：").pack(anchor="w", pady=(8, 0))
        ttk.Entry(body, textvariable=self.expected_text, state="readonly").pack(fill="x")
        ttk.Label(body, textvariable=self.actual_text, wraplength=800).pack(anchor="w", pady=6)
        controls = ttk.Frame(body)
        controls.pack(fill="x")
        ttk.Label(controls, text="摄像头编号：").pack(side="left")
        self.camera_index = tk.StringVar(value=str(args.camera))
        self.camera_input = ttk.Spinbox(controls, from_=0, to=9, width=4, textvariable=self.camera_index)
        self.camera_input.pack(side="left", padx=(0, 8))
        self.start_button = ttk.Button(controls, text="板子已显示回传码，开始读取", command=self.start_receiving)
        self.start_button.pack(side="left", padx=4)
        self.cancel_button = ttk.Button(controls, text="取消读取", command=self.cancel)
        self.cancel_button.pack(side="left", padx=4)
        self.new_button = ttk.Button(controls, text="新一轮", command=self.new_round)
        self.new_button.pack(side="right")
        root.bind("<space>", lambda _event: self.start_receiving() if self.session.phase == Phase.REQUEST else None)
        root.bind("<Escape>", lambda _event: self.cancel() if self.session.phase == Phase.RECEIVING else self.close())
        self.new_round()
        self.root.after(50, self.poll)

    def new_round(self):
        raise NotImplementedError

    def start_receiving(self):
        raise NotImplementedError

    def cancel(self) -> None:
        if self.session.phase == Phase.RECEIVING:
            self.session.phase = Phase.CANCELLED
            self.session.detail = "已取消读取。点击“新一轮”生成新的请求码。"
            self.finish()

    def finish(self) -> None:
        if self.worker is not None:
            self.worker.stop()
        self.status.configure(text=self.session.detail)
        self.instructions.configure(text="本轮结束。保持板端供电，等待恢复扫码后可重新签名。")
        if self.session.received:
            self.actual_text.set("收到：" + " | ".join(preview(value) for value in self.session.received))
        else:
            self.actual_text.set("本轮没有读到有效二维码。")
        print(f"{self.session.phase.value} {self.session.detail}", flush=True)
        print(f"expected_hex={self.session.expected.hex()}", flush=True)
        for i, value in enumerate(self.session.received):
            print(f"received[{i}] bytes={len(value)} hex={value[:MAX_PAYLOAD_BYTES].hex()}", flush=True)

    def redraw(self) -> None:
        from PIL import Image, ImageTk

        if self.closed:
            return
        width, height = max(1, self.canvas.winfo_width()), max(1, self.canvas.winfo_height())
        self.canvas.delete("all")
        if self.session.phase == Phase.REQUEST and self.request_image is not None:
            scale = max(1, min(width - 8, height - 8) // self.request_image.width)
            image = self.request_image.resize((self.request_image.width * scale,) * 2, Image.Resampling.NEAREST)
        elif self.last_frame is not None:
            import cv2

            image = Image.fromarray(cv2.cvtColor(self.last_frame, cv2.COLOR_BGR2RGB))
            image.thumbnail((width, height), Image.Resampling.LANCZOS)
        else:
            self.photo = None
            text = "正在打开电脑摄像头…" if self.session.phase == Phase.RECEIVING else "请求二维码已隐藏"
            self.canvas.create_text(width // 2, height // 2, text=text, font=("Microsoft YaHei UI", 14))
            return
        self.photo = ImageTk.PhotoImage(image)
        self.canvas.create_image(width // 2, height // 2, image=self.photo)

    def poll(self) -> None:
        if self.closed:
            return
        if self.session.expire(time.monotonic()):
            self.finish()
        if self.worker is not None:
            while True:
                try:
                    kind, value = self.worker.events.get_nowait()
                except queue.Empty:
                    break
                if self.session.phase != Phase.RECEIVING:
                    continue
                if kind == "codes" and self.session.accept(value, time.monotonic()):
                    self.finish()
                elif kind == "error":
                    self.session.phase = Phase.ERROR
                    self.session.detail = value
                    self.finish()
            try:
                self.last_frame = self.worker.frames.get_nowait()
                self.redraw()
            except queue.Empty:
                pass
        receiving = self.session.phase == Phase.RECEIVING
        busy = self.worker is not None and self.worker.is_alive()
        self.start_button.configure(state="normal" if self.session.phase == Phase.REQUEST and not busy else "disabled")
        self.cancel_button.configure(state="normal" if receiving else "disabled")
        self.new_button.configure(state="disabled" if busy else "normal")
        self.camera_input.configure(state="disabled" if receiving else "normal")
        if receiving and self.session.deadline is not None:
            remaining = max(0, math.ceil(self.session.deadline - time.monotonic()))
            self.status.configure(text=f"第2步：等待板端回传码，还剩{remaining}秒")
        self.root.after(50, self.poll)

    def close(self) -> None:
        self.closed = True
        if self.worker is not None:
            self.worker.stop()
            self.worker.join(timeout=1)
        self.root.destroy()
