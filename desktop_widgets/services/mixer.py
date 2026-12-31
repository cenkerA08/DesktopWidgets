"""mixer.py — The volume of every app that plays sound.

Windows Core Audio through comtypes: the sessions on the default speakers
(one per app that has played something), each with its own volume and mute.
Every call opens what it needs
and lets go of it again, so it works from any thread that has COM set up
(call it from a worker thread, not from Tk's).
"""
from __future__ import annotations

import ctypes
import os
from ctypes import HRESULT, POINTER, c_float, c_uint, c_void_p
from ctypes.wintypes import BOOL, DWORD, LPCWSTR, LPWSTR
from dataclasses import dataclass

import comtypes
from comtypes import CLSCTX_ALL, COMMETHOD, GUID, IUnknown

E_RENDER = 0
E_MULTIMEDIA = 1


class ISimpleAudioVolume(IUnknown):
    _iid_ = GUID("{87CE5498-68D6-44E5-9215-6DA47EF883D8}")
    _methods_ = [
        COMMETHOD([], HRESULT, "SetMasterVolume", (["in"], c_float), (["in"], POINTER(GUID))),
        COMMETHOD([], HRESULT, "GetMasterVolume", (["out"], POINTER(c_float))),
        COMMETHOD([], HRESULT, "SetMute", (["in"], BOOL), (["in"], POINTER(GUID))),
        COMMETHOD([], HRESULT, "GetMute", (["out"], POINTER(BOOL))),
    ]


class IAudioSessionControl(IUnknown):
    _iid_ = GUID("{F4B1A599-7266-4319-A8CA-E70ACB11E8CD}")
    _methods_ = [
        COMMETHOD([], HRESULT, "GetState", (["out"], POINTER(c_uint))),
        COMMETHOD([], HRESULT, "GetDisplayName", (["out"], POINTER(LPWSTR))),
        COMMETHOD([], HRESULT, "SetDisplayName", (["in"], LPCWSTR), (["in"], POINTER(GUID))),
        COMMETHOD([], HRESULT, "GetIconPath", (["out"], POINTER(LPWSTR))),
        COMMETHOD([], HRESULT, "SetIconPath", (["in"], LPCWSTR), (["in"], POINTER(GUID))),
        COMMETHOD([], HRESULT, "GetGroupingParam", (["out"], POINTER(GUID))),
        COMMETHOD([], HRESULT, "SetGroupingParam", (["in"], POINTER(GUID)), (["in"], POINTER(GUID))),
        COMMETHOD([], HRESULT, "RegisterAudioSessionNotification", (["in"], c_void_p)),
        COMMETHOD([], HRESULT, "UnregisterAudioSessionNotification", (["in"], c_void_p)),
    ]


class IAudioSessionControl2(IAudioSessionControl):
    _iid_ = GUID("{BFB7FF88-7239-4FC9-8FA2-07C950BE9C6D}")
    _methods_ = [
        COMMETHOD([], HRESULT, "GetSessionIdentifier", (["out"], POINTER(LPWSTR))),
        COMMETHOD([], HRESULT, "GetSessionInstanceIdentifier", (["out"], POINTER(LPWSTR))),
        COMMETHOD([], HRESULT, "GetProcessId", (["out"], POINTER(DWORD))),
        COMMETHOD([], HRESULT, "IsSystemSoundsSession"),
        COMMETHOD([], HRESULT, "SetDuckingPreference", (["in"], BOOL)),
    ]


class IAudioSessionEnumerator(IUnknown):
    _iid_ = GUID("{E2F5BB11-0570-40CA-ACDD-3AA01277DEE8}")
    _methods_ = [
        COMMETHOD([], HRESULT, "GetCount", (["out"], POINTER(ctypes.c_int))),
        COMMETHOD([], HRESULT, "GetSession", (["in"], ctypes.c_int), (["out"], POINTER(POINTER(IAudioSessionControl)))),
    ]


class IAudioSessionManager2(IUnknown):
    _iid_ = GUID("{77AA99A0-1BD6-484F-8BC7-2C654C9A9B6F}")
    _methods_ = [
        COMMETHOD([], HRESULT, "GetAudioSessionControl", (["in"], POINTER(GUID)), (["in"], DWORD),
                  (["out"], POINTER(POINTER(IAudioSessionControl)))),
        COMMETHOD([], HRESULT, "GetSimpleAudioVolume", (["in"], POINTER(GUID)), (["in"], DWORD),
                  (["out"], POINTER(POINTER(ISimpleAudioVolume)))),
        COMMETHOD([], HRESULT, "GetSessionEnumerator", (["out"], POINTER(POINTER(IAudioSessionEnumerator)))),
        COMMETHOD([], HRESULT, "RegisterSessionNotification", (["in"], c_void_p)),
        COMMETHOD([], HRESULT, "UnregisterSessionNotification", (["in"], c_void_p)),
        COMMETHOD([], HRESULT, "RegisterDuckNotification", (["in"], LPCWSTR), (["in"], c_void_p)),
        COMMETHOD([], HRESULT, "UnregisterDuckNotification", (["in"], c_void_p)),
    ]


class IMMDevice(IUnknown):
    _iid_ = GUID("{D666063F-1587-4E43-81F1-B948E807363F}")
    _methods_ = [
        COMMETHOD([], HRESULT, "Activate", (["in"], POINTER(GUID)), (["in"], DWORD), (["in"], c_void_p),
                  (["out"], POINTER(c_void_p))),
        COMMETHOD([], HRESULT, "OpenPropertyStore", (["in"], DWORD), (["out"], POINTER(c_void_p))),
        COMMETHOD([], HRESULT, "GetId", (["out"], POINTER(LPWSTR))),
        COMMETHOD([], HRESULT, "GetState", (["out"], POINTER(DWORD))),
    ]


class IMMDeviceEnumerator(IUnknown):
    _iid_ = GUID("{A95664D2-9614-4F35-A746-DE8DB63617E6}")
    _methods_ = [
        COMMETHOD([], HRESULT, "EnumAudioEndpoints", (["in"], DWORD), (["in"], DWORD), (["out"], POINTER(c_void_p))),
        COMMETHOD([], HRESULT, "GetDefaultAudioEndpoint", (["in"], DWORD), (["in"], DWORD),
                  (["out"], POINTER(POINTER(IMMDevice)))),
    ]


CLSID_ENUMERATOR = GUID("{BCDE0395-E52F-467C-8E3D-C4579291692E}")


@dataclass
class AppVolume:
    pid: int
    name: str                   # as people know it: "Spotify", "Discord"
    path: str                   # the program, for its icon
    volume: float               # 0..1
    muted: bool


def _device(flow: int, role: int):
    enum = comtypes.CoCreateInstance(CLSID_ENUMERATOR, IMMDeviceEnumerator, CLSCTX_ALL)
    return enum.GetDefaultAudioEndpoint(flow, role)


def _activate(device, interface):
    pointer = device.Activate(interface._iid_, CLSCTX_ALL, None)
    return ctypes.cast(pointer, POINTER(interface))


def _app_name(path: str, fallback: str) -> str:
    """The name in the program's own description ("Spotify"), else its file name."""
    try:
        import win32api
        info = win32api.GetFileVersionInfo(path, "\\VarFileInfo\\Translation")
        lang, page = info[0]
        name = win32api.GetFileVersionInfo(path, f"\\StringFileInfo\\{lang:04x}{page:04x}\\FileDescription")
        if name and name.strip():
            return name.strip()
    except Exception:
        pass
    base = os.path.splitext(os.path.basename(path or fallback))[0]
    return base[:1].upper() + base[1:] if base else fallback


_names: dict = {}


def _sessions(flow: int = None, role: int = None):
    flow = E_RENDER if flow is None else flow
    role = E_MULTIMEDIA if role is None else role
    manager = _activate(_device(flow, role), IAudioSessionManager2)
    sessions = manager.GetSessionEnumerator()
    for i in range(sessions.GetCount()):
        control = sessions.GetSession(i).QueryInterface(IAudioSessionControl2)
        yield control


def apps() -> list[AppVolume]:
    """Every app with sound on the speakers, the loudest names first, one entry per app."""
    import psutil
    out: dict = {}
    comtypes.CoInitialize()
    try:
        for control in _sessions():
            pid = control.GetProcessId()
            if not pid or control.GetState() == 2:          # 2: expired, the app is gone
                continue
            try:
                process = psutil.Process(pid)
                path, exe = process.exe(), process.name()
            except Exception:
                continue
            key = exe.lower()
            if key not in _names:
                _names[key] = _app_name(path, exe)
            volume = control.QueryInterface(ISimpleAudioVolume)
            entry = AppVolume(pid, _names[key], path, float(volume.GetMasterVolume()), bool(volume.GetMute()))
            if key not in out or control.GetState() == 1:   # the one playing now wins
                out[key] = entry
    finally:
        comtypes.CoUninitialize()
    return sorted(out.values(), key=lambda a: a.name.lower())


def _each(name: str):
    for control in _sessions():
        try:
            import psutil
            if psutil.Process(control.GetProcessId()).name().lower() == name.lower():
                yield control.QueryInterface(ISimpleAudioVolume)
        except Exception:
            continue


def set_volume(exe: str, volume: float) -> None:
    """Every session of this program (e.g. "spotify.exe") to this volume (0..1)."""
    comtypes.CoInitialize()
    try:
        for simple in _each(exe):
            simple.SetMasterVolume(max(0.0, min(1.0, float(volume))), None)
            if volume > 0 and simple.GetMute():
                simple.SetMute(False, None)
    finally:
        comtypes.CoUninitialize()


def set_mute(exe: str, mute: bool) -> None:
    comtypes.CoInitialize()
    try:
        for simple in _each(exe):
            simple.SetMute(bool(mute), None)
    finally:
        comtypes.CoUninitialize()
