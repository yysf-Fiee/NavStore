"""Password-derived keys and AES-256-GCM for private records and device exchange."""

import ctypes
import hashlib
import os
import sys

from storage import InputError

SALT_BYTES = 16
NONCE_BYTES = 12
TAG_BYTES = 16


def derive(password, salt, length=32):
    if not isinstance(password, str) or not 12 <= len(password) <= 256:
        raise InputError("口令须为 12 至 256 个字符。")
    if len(salt) != SALT_BYTES:
        raise InputError("密钥盐长度错误。")
    return hashlib.scrypt(password.encode("utf-8"), salt=salt, n=2**15, r=8, p=1,
                          maxmem=64 * 1024**2, dklen=length)


if sys.platform == "win32":
    ULONG = ctypes.c_uint32
    POINTER = ctypes.c_void_p

    class AuthInfo(ctypes.Structure):
        _fields_ = [
            ("size", ULONG), ("version", ULONG),
            ("nonce", POINTER), ("nonce_size", ULONG),
            ("aad", POINTER), ("aad_size", ULONG),
            ("tag", POINTER), ("tag_size", ULONG),
            ("mac_context", POINTER), ("mac_size", ULONG), ("processed_aad", ULONG),
            ("processed_data", ctypes.c_uint64), ("flags", ULONG),
        ]

    bcrypt = ctypes.WinDLL("bcrypt.dll")

    def function(name, *arguments):
        method = getattr(bcrypt, "BCrypt" + name)
        method.argtypes = arguments
        method.restype = ctypes.c_int32
        return method

    open_algorithm = function("OpenAlgorithmProvider", ctypes.POINTER(POINTER), ctypes.c_wchar_p,
                              ctypes.c_wchar_p, ULONG)
    set_property = function("SetProperty", POINTER, ctypes.c_wchar_p, POINTER, ULONG, ULONG)
    get_property = function("GetProperty", POINTER, ctypes.c_wchar_p, POINTER, ULONG, ctypes.POINTER(ULONG), ULONG)
    generate_key = function("GenerateSymmetricKey", POINTER, ctypes.POINTER(POINTER), POINTER, ULONG,
                            POINTER, ULONG, ULONG)
    encrypt_cng = function("Encrypt", POINTER, POINTER, ULONG, ctypes.POINTER(AuthInfo), POINTER, ULONG,
                           POINTER, ULONG, ctypes.POINTER(ULONG), ULONG)
    decrypt_cng = function("Decrypt", *encrypt_cng.argtypes)
    destroy_key = function("DestroyKey", POINTER)
    close_algorithm = function("CloseAlgorithmProvider", POINTER, ULONG)

    def check(status):
        if status:
            raise InputError("Windows 加密提供程序操作失败。")

    def transform(key, nonce, payload, aad, tag=None):
        algorithm, handle = POINTER(), POINTER()
        check(open_algorithm(ctypes.byref(algorithm), "AES", None, 0))
        try:
            mode = ctypes.create_unicode_buffer("ChainingModeGCM")
            check(set_property(algorithm, "ChainingMode", mode, ctypes.sizeof(mode), 0))
            extent, written = ULONG(), ULONG()
            check(get_property(algorithm, "ObjectLength", ctypes.byref(extent), ctypes.sizeof(extent),
                               ctypes.byref(written), 0))
            key_state, secret = ctypes.create_string_buffer(extent.value), ctypes.create_string_buffer(key)
            check(generate_key(algorithm, ctypes.byref(handle), key_state, extent.value, secret, len(key), 0))
            iv, extra = ctypes.create_string_buffer(nonce), ctypes.create_string_buffer(aad)
            auth = ctypes.create_string_buffer(tag, TAG_BYTES) if tag is not None else ctypes.create_string_buffer(TAG_BYTES)
            settings = AuthInfo(ctypes.sizeof(AuthInfo), 1, ctypes.addressof(iv), len(nonce),
                                ctypes.addressof(extra), len(aad), ctypes.addressof(auth), TAG_BYTES)
            data = ctypes.create_string_buffer(payload)
            result = ctypes.create_string_buffer(len(payload))
            method = encrypt_cng if tag is None else decrypt_cng
            status = method(handle, data, len(payload), ctypes.byref(settings), None, 0,
                            result, len(payload), ctypes.byref(written), 0)
            if status != 0 or written.value != len(payload):
                raise InputError("口令错误或加密数据认证失败。")
            return result.raw + auth.raw if tag is None else result.raw
        finally:
            if handle:
                destroy_key(handle)
                ctypes.memset(secret, 0, ctypes.sizeof(secret))
                ctypes.memset(key_state, 0, ctypes.sizeof(key_state))
            close_algorithm(algorithm, 0)

else:
    def transform(key, nonce, payload, aad, tag=None):
        try:
            from cryptography.exceptions import InvalidTag
            from cryptography.hazmat.primitives.ciphers.aead import AESGCM
        except ImportError as exc:
            raise InputError("此平台需要安装 cryptography 才能使用加密。") from exc
        try:
            cipher = AESGCM(key)
            return cipher.encrypt(nonce, payload, aad) if tag is None else cipher.decrypt(nonce, payload + tag, aad)
        except InvalidTag as exc:
            raise InputError("口令错误或加密数据认证失败。") from exc


def seal(key, data, aad):
    nonce = os.urandom(NONCE_BYTES)
    return nonce + transform(key, nonce, data, aad)


def unseal(key, payload, aad):
    if len(payload) <= NONCE_BYTES + TAG_BYTES:
        raise InputError("加密数据不完整。")
    return transform(key, payload[:NONCE_BYTES], payload[NONCE_BYTES:-TAG_BYTES], aad, payload[-TAG_BYTES:])
