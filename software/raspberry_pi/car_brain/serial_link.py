"""串口通信层。

负责协议的物理传输：发送帧、按行接收并解析帧。
底层的 read/write 来自 pyserial 串口对象（也可注入内存模拟对象用于测试）。
"""

import threading

from .protocol.frame import decode, encode


class SerialLink:
    # 协议单帧最大 128 字节；这里留足余量，只防无换行垃圾把内存撑爆
    MAX_BUFFER = 4096

    def __init__(self, serial_obj):
        """serial_obj：pyserial 串口对象，或实现了 read(size)/write(bytes) 的模拟对象。"""
        self.ser = serial_obj
        self._buf = b""
        self.send_errors = 0
        self._send_lock = threading.Lock()   # 心跳线程与事件循环可能并发写（#28.2）

    def send(self, cmd: str, params: str | None = None) -> None:
        """发送一帧（自动封装 + 校验）。

        写失败只计数、不抛：心跳线程不能因为一次写失败就死掉（#28.1），
        断线状态由状态泵的读异常与 /healthz 的 stale 标记反映。
        """
        frame = encode(cmd, params)
        with self._send_lock:
            try:
                self.ser.write(frame)
            except Exception:
                self.send_errors += 1

    def receive(self) -> tuple[str, str] | None:
        """读取并解析一帧。

        内部按 '\\n' 切行，处理粘包/断包；校验失败或帧不完整返回 None。
        """
        while True:
            if b"\n" in self._buf:
                line, self._buf = self._buf.split(b"\n", 1)
                line += b"\n"
                return decode(line)  # 无效帧也返回 None，但已消费掉
            chunk = self.ser.read(256)
            if not chunk:
                return None  # 当前无更多数据（读超时）
            self._buf += chunk
            if len(self._buf) > self.MAX_BUFFER:
                # 长期收不到换行说明线路有垃圾数据：清空重新找帧头
                self._buf = b""
