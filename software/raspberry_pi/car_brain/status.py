"""STAT 状态帧解析（协议 V0.4 / V0.5 兼容）。"""

FIELDS = ("speed", "throttle", "gear", "voltage", "temp", "current", "brake", "fault")


def parse_stat(params: str) -> dict | None:
    """解析 STAT 参数；字段不足或非法时返回 None，调用方保持旧状态。"""
    parts = params.split(",")
    if len(parts) < 6:
        return None
    try:
        values = {
            "speed": float(parts[0]),
            "throttle": int(float(parts[1])),
            "gear": int(float(parts[2])),
            "voltage": float(parts[3]),
            "temp": float(parts[4]),
            "current": float(parts[5]),
            "brake": int(float(parts[6])) if len(parts) >= 7 else 0,
            "fault": int(float(parts[7])) if len(parts) >= 8 else 0,
        }
    except (ValueError, IndexError):
        return None
    return values
