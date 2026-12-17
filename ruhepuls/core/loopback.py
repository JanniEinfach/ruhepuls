"""Who is at the other end of a local connection?

A PC can have several users signed in at the same time, and 127.0.0.1 belongs to all of them.
Without this check another user could open the window of your running program. Windows knows
which process owns a connection and which user owns the process.
"""

from __future__ import annotations

import ctypes
import os
import socket
from collections.abc import Iterator
from ctypes import wintypes
from functools import cache

AF_INET = 2
OWNER_PID_ALL = 5
LISTENING = 2
TOO_SMALL = 122
QUERY_LIMITED_INFORMATION = 0x1000
TOKEN_QUERY = 0x8
TOKEN_USER = 1

_kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
_advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)
_iphlpapi = ctypes.WinDLL("iphlpapi", use_last_error=True)
_kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
_kernel32.OpenProcess.restype = wintypes.HANDLE
_kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
_kernel32.LocalFree.argtypes = [ctypes.c_void_p]
_advapi32.OpenProcessToken.argtypes = [wintypes.HANDLE, wintypes.DWORD, ctypes.POINTER(wintypes.HANDLE)]
_advapi32.GetTokenInformation.argtypes = [
    wintypes.HANDLE,
    ctypes.c_int,
    ctypes.c_void_p,
    wintypes.DWORD,
    ctypes.POINTER(wintypes.DWORD),
]
_advapi32.ConvertSidToStringSidW.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p)]


class _Row(ctypes.Structure):
    _fields_ = [
        (name, wintypes.DWORD)
        for name in ("state", "local_address", "local_port", "remote_address", "remote_port", "process")
    ]


def _connections() -> Iterator[tuple[int, int, int, int]]:
    """(state, own port, port at the other end, process) of every IPv4 connection of this PC."""
    size = wintypes.DWORD(0)
    table = ctypes.create_string_buffer(0)
    while (
        code := _iphlpapi.GetExtendedTcpTable(table, ctypes.byref(size), False, AF_INET, OWNER_PID_ALL, 0)
    ) == TOO_SMALL:
        table = ctypes.create_string_buffer(size.value)
    if code:
        raise ctypes.WinError(code)
    count = wintypes.DWORD.from_buffer(table).value
    for row in (_Row * count).from_buffer(table, ctypes.sizeof(wintypes.DWORD)):
        yield row.state, socket.ntohs(row.local_port & 0xFFFF), socket.ntohs(row.remote_port & 0xFFFF), row.process


def user_of(process: int) -> str | None:
    """Security identifier of the user a process belongs to. None if Windows does not tell."""
    handle = _kernel32.OpenProcess(QUERY_LIMITED_INFORMATION, False, process)
    if not handle:
        return None
    token = wintypes.HANDLE()
    try:
        if not _advapi32.OpenProcessToken(handle, TOKEN_QUERY, ctypes.byref(token)):
            return None
        data, used = ctypes.create_string_buffer(256), wintypes.DWORD()
        if not _advapi32.GetTokenInformation(token, TOKEN_USER, data, len(data), ctypes.byref(used)):
            return None
        identifier, text = ctypes.c_void_p.from_buffer(data), ctypes.c_void_p()
        if not _advapi32.ConvertSidToStringSidW(identifier, ctypes.byref(text)):
            return None
        try:
            return ctypes.wstring_at(text.value or 0)
        finally:
            _kernel32.LocalFree(text)
    finally:
        if token:
            _kernel32.CloseHandle(token)
        _kernel32.CloseHandle(handle)


@cache
def _me() -> str | None:
    return user_of(os.getpid())


def _mine(process: int | None) -> bool:
    return process is not None and _me() is not None and user_of(process) == _me()


def caller_is_me(port: int, server_port: int) -> bool:
    """Does the program that has just connected from `port` run under my account?"""
    rows = _connections()
    return _mine(next((row[3] for row in rows if row[1] == port and row[2] == server_port), None))


def listener_is_me(port: int) -> bool:
    """Is it a program of mine that waits for connections on this port?"""
    return _mine(next((row[3] for row in _connections() if row[0] == LISTENING and row[1] == port), None))
