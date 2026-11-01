"""Animated UR signing transport window."""
from __future__ import annotations
import math
import time

from qr_camera import CameraWindow, CameraWorker, Phase, make_request_image
from ur_protocol import encoder


class URWindow(CameraWindow):
    def __init__(self, root, args):
        self.animation = None
        super().__init__(root, args)
        root.title("CamWallet 离线签名")

    def make_session(self):
        raise NotImplementedError

    def new_round(self):
        if self.worker is not None and self.worker.is_alive():
            return
        if self.animation is not None:
            self.root.after_cancel(self.animation)
            self.animation = None
        self.worker = None
        ur_type, payload, self.session = self.make_session()
        expected = self.session.expected
        self.encoder = encoder(ur_type, payload)
        self.last_frame = None
        self.actual_text.set("尚未收集回传码")
        self.expected_text.set(f"{ur_type}: {len(payload)} CBOR字节")
        print(f"REQUEST type={ur_type} cbor={payload.hex()}", flush=True)
        self.animate()

    def animate(self):
        self.animation = None
        if self.closed or self.session.phase != Phase.REQUEST:
            return
        part = self.encoder.next_part().upper().encode("ascii")
        self.request_image = make_request_image(part)
        seq = self.encoder.fountain_encoder.seq_num
        self.status.configure(text=f"第1步：扫描动态UR，第{seq}帧（基础分片{self.encoder.fountain_encoder.seq_len()}个）")
        self.redraw()
        self.animation = self.root.after(self.args.interval, self.animate)

    def start_receiving(self):
        if self.session.phase != Phase.REQUEST or (self.worker is not None and self.worker.is_alive()):
            return
        try:
            index = int(self.camera_index.get())
            if index < 0:
                raise ValueError
        except ValueError:
            self.status.configure(text="摄像头编号请填写0或更大的整数。")
            return
        self.session.begin(time.monotonic())
        self.instructions.configure(text="请求码已隐藏。把板端屏幕对准电脑摄像头，保持到完整消息校验完成。")
        self.redraw()
        self.root.update_idletasks()
        self.worker = CameraWorker(index, self.args.backend, continuous=True)
        self.worker.start()

    def poll(self):
        super().poll()
        if not self.closed and self.session.phase == Phase.RECEIVING:
            recovered, expected = self.session.part_counts()
            remaining = max(0, math.ceil(self.session.deadline - time.monotonic()))
            progress = (f"回传已恢复 {recovered}/{expected} 个分片" if expected
                        else "等待首个有效UR分片")
            self.status.configure(text=f"第2步：{progress}，还剩{remaining}秒")

    def finish(self):
        super().finish()
        self.instructions.configure(text="本轮结束。保持板端供电，等待恢复扫码后可重新签名。")
