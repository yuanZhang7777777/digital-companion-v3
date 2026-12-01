"""AI 生成标识。"""

import struct

AI_LABEL_TEXT = "AI 生成"

_METADATA_TEXT = b"AI-generated (digital companion)"


def _info_chunk() -> bytes:
    """RIFF LIST/INFO 块，ICMT 子块写入隐式标识。"""
    payload = _METADATA_TEXT + b"\x00"
    if len(payload) % 2:
        payload += b"\x00"
    icmt = b"ICMT" + struct.pack("<I", len(payload)) + payload
    body = b"INFO" + icmt
    return b"LIST" + struct.pack("<I", len(body)) + body


def add_ai_metadata(wav_bytes: bytes) -> bytes:
    """在 WAV 末尾追加元数据块标记“AI 生成”。

    非标准 WAV、流式 WAV（RIFF 长度未知）或已带标识时原样返回。
    这只是 P0 的最小实现；是否满足《标识办法》对元数据字段的要求须上线前核对。
    """
    if len(wav_bytes) < 12 or wav_bytes[:4] != b"RIFF" or wav_bytes[8:12] != b"WAVE":
        return wav_bytes
    if _METADATA_TEXT in wav_bytes:
        return wav_bytes
    if struct.unpack("<I", wav_bytes[4:8])[0] == 0xFFFFFFFF:
        return wav_bytes
    out = wav_bytes + _info_chunk()
    return out[:4] + struct.pack("<I", len(out) - 8) + out[8:]
