"""Switch the LEDs of a Dino-Lite USB microscope on Windows, without DinoCapture and without the Dino-Lite SDK.

Works while another program (a browser, OpenCV, OBS...) is streaming the microscope. Python 3.8+ (64-bit), Windows
10/11, standard library only.

    python dinolite_led.py info            cameras, the Dino-Lite's chip ID and LED registers
    python dinolite_led.py status          LEDs on or off
    python dinolite_led.py on | off        switch the LEDs
    python dinolite_led.py read 0x101f     read one register of the camera chip (read-only)
    --index N                              the N-th Dino-Lite when more than one is plugged in (default 0)

How it works (details in docs/cara-kerja.md): a Dino-Lite Premier is a UVC webcam built on a Sonix camera chip. Its
LEDs hang off a GPIO pin of that chip. The chip's register-access extension unit (UVC extension unit GUID
28f03370-6311-4a2e-ba2c-6890eb334016, selector 1, 4 bytes) reads and writes chip registers; Dino-Lite's own LED
sequence is register 0x1007 = 0x25, then register 0x1006 = 0x01 (on) or 0x04 (off). Windows reaches extension units
of any UVC camera through DirectShow's IKsControl, called here through plain ctypes.

Verified on a Dino-Lite Premier, USB A168:0713 (2026-12-15). Other models are untested; AM211, AM2011 and AM2111 have
LEDs that are always on.
"""
from __future__ import annotations

import argparse
import ctypes
import re
import sys
import uuid
from dataclasses import dataclass

DINO_LITE_VENDOR = "a168"  # AnMo Electronics, maker of Dino-Lite
XU_GUID = "28f03370-6311-4a2e-ba2c-6890eb334016"  # Sonix register-access extension unit
XU_SELECTOR = 1
CHIP_ID, GPIO_DATA, GPIO_ENABLE = 0x101F, 0x1006, 0x1007
LED_ON, LED_OFF, ENABLE = 0x01, 0x04, 0x25

# ---- minimal COM through ctypes ------------------------------------------------------------------------------------


class GUID(ctypes.Structure):
    _fields_ = [("d1", ctypes.c_uint32), ("d2", ctypes.c_uint16), ("d3", ctypes.c_uint16), ("d4", ctypes.c_ubyte * 8)]

    @classmethod
    def of(cls, text: str) -> "GUID":
        return cls.from_buffer_copy(uuid.UUID(text).bytes_le)


class VARIANT(ctypes.Structure):
    _fields_ = [("vt", ctypes.c_ushort), ("r1", ctypes.c_ushort), ("r2", ctypes.c_ushort), ("r3", ctypes.c_ushort),
                ("val", ctypes.c_void_p), ("pad", ctypes.c_void_p)]


class KSP_NODE(ctypes.Structure):
    """KSPROPERTY (Set, Id, Flags) followed by the topology node id: how a UVC extension unit control is addressed."""
    _fields_ = [("Set", GUID), ("Id", ctypes.c_uint32), ("Flags", ctypes.c_uint32),
                ("NodeId", ctypes.c_uint32), ("Reserved", ctypes.c_uint32)]


CLSID_SYSTEM_DEVICE_ENUM = "62BE5D10-60EB-11d0-BD3B-00A0C911CE86"
IID_ICREATE_DEV_ENUM = "29840822-5B84-11D0-BD3B-00A0C911CE86"
CLSID_VIDEO_INPUT_CATEGORY = "860BB310-5D01-11d0-BD3B-00A0C911CE86"
IID_IPROPERTY_BAG = "55272A00-42CB-11CE-8135-00AA004BB851"
IID_IBASE_FILTER = "56A86895-0AD4-11CE-B03A-0020AF0BA770"
IID_IKS_TOPOLOGY_INFO = "720D4AC0-7533-11D0-A5D6-28DB04C10000"
IID_IKS_CONTROL = "28F54685-06FD-11D2-B27A-00A0C9223196"
KSNODETYPE_DEV_SPECIFIC = "941C7AC0-C559-11D0-8A2B-00A0C9255AC1"
KSPROPERTY_TYPE_GET, KSPROPERTY_TYPE_SET, KSPROPERTY_TYPE_TOPOLOGY = 0x1, 0x2, 0x10000000


def com_method(obj, index: int, *argtypes):
    """Entry `index` of a COM object's vtable; a failing HRESULT raises OSError."""
    vtable = ctypes.cast(obj, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p)))[0]
    function = ctypes.WINFUNCTYPE(ctypes.HRESULT, ctypes.c_void_p, *argtypes)(vtable[index])
    return lambda *args: function(obj, *args)


def com_release(obj) -> None:
    if obj:
        vtable = ctypes.cast(obj, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p)))[0]
        ctypes.WINFUNCTYPE(ctypes.c_ulong, ctypes.c_void_p)(vtable[2])(obj)


def com_query(obj, iid: str) -> ctypes.c_void_p:
    out = ctypes.c_void_p()
    com_method(obj, 0, ctypes.POINTER(GUID), ctypes.POINTER(ctypes.c_void_p))(ctypes.byref(GUID.of(iid)), ctypes.byref(out))
    return out


def com_init() -> None:
    """Once per thread that talks to the camera."""
    try:
        ctypes.oledll.ole32.CoInitializeEx(None, 0)  # COINIT_MULTITHREADED
    except OSError:
        pass  # already initialised in another mode: still usable


# ---- cameras -------------------------------------------------------------------------------------------------------


@dataclass
class Camera:
    index: int  # DirectShow order, the same index OpenCV's CAP_DSHOW uses
    name: str
    path: str
    vid: str | None
    pid: str | None
    moniker: ctypes.c_void_p

    @property
    def is_dino_lite(self) -> bool:
        return self.vid == DINO_LITE_VENDOR


def list_cameras() -> list[Camera]:
    """All video capture devices. Release them with release_cameras()."""
    dev_enum, enum = ctypes.c_void_p(), ctypes.c_void_p()
    ctypes.oledll.ole32.CoCreateInstance(ctypes.byref(GUID.of(CLSID_SYSTEM_DEVICE_ENUM)), None, 1,
                                         ctypes.byref(GUID.of(IID_ICREATE_DEV_ENUM)), ctypes.byref(dev_enum))
    try:
        com_method(dev_enum, 3, ctypes.POINTER(GUID), ctypes.POINTER(ctypes.c_void_p), ctypes.c_uint32)(
            ctypes.byref(GUID.of(CLSID_VIDEO_INPUT_CATEGORY)), ctypes.byref(enum), 0)
    finally:
        com_release(dev_enum)
    cameras: list[Camera] = []
    try:
        while enum:
            moniker, fetched = ctypes.c_void_p(), ctypes.c_ulong()
            com_method(enum, 3, ctypes.c_ulong, ctypes.POINTER(ctypes.c_void_p), ctypes.POINTER(ctypes.c_ulong))(
                1, ctypes.byref(moniker), ctypes.byref(fetched))
            if not fetched.value:
                break
            props = _properties(moniker, ("FriendlyName", "DevicePath"))
            usb = re.search(r"vid_([0-9a-f]{4})&pid_([0-9a-f]{4})", props["DevicePath"].lower())
            cameras.append(Camera(len(cameras), props["FriendlyName"] or "?", props["DevicePath"],
                                  usb.group(1) if usb else None, usb.group(2) if usb else None, moniker))
    finally:
        com_release(enum)
    return cameras


def release_cameras(cameras: list[Camera]) -> None:
    for camera in cameras:
        com_release(camera.moniker)
        camera.moniker = None


def _properties(moniker, keys) -> dict:
    bag, props = ctypes.c_void_p(), {key: "" for key in keys}
    try:
        com_method(moniker, 9, ctypes.c_void_p, ctypes.c_void_p, ctypes.POINTER(GUID), ctypes.POINTER(ctypes.c_void_p))(
            None, None, ctypes.byref(GUID.of(IID_IPROPERTY_BAG)), ctypes.byref(bag))
        for key in keys:
            value = VARIANT()
            try:
                com_method(bag, 3, ctypes.c_wchar_p, ctypes.POINTER(VARIANT), ctypes.c_void_p)(key, ctypes.byref(value), None)
                if value.vt == 8:  # VT_BSTR
                    props[key] = ctypes.wstring_at(value.val)
                ctypes.oledll.oleaut32.VariantClear(ctypes.byref(value))
            except OSError:
                pass  # a virtual camera may have no device path
    except OSError:
        pass
    finally:
        com_release(bag)
    return props


# ---- the camera chip's registers -----------------------------------------------------------------------------------


class DinoLiteError(RuntimeError):
    pass


class RegisterUnit:
    """IKsControl on the camera's DirectShow filter, addressed to the topology node of the register extension unit.
    The node id is the node's position in the driver's topology (1 on a Premier), not the UVC unit id (4)."""

    def __init__(self, camera: Camera):
        self.camera, self.filter, self.control, self.node = camera, ctypes.c_void_p(), None, None
        com_method(camera.moniker, 8, ctypes.c_void_p, ctypes.c_void_p, ctypes.POINTER(GUID), ctypes.POINTER(ctypes.c_void_p))(
            None, None, ctypes.byref(GUID.of(IID_IBASE_FILTER)), ctypes.byref(self.filter))
        try:
            self.control = com_query(self.filter, IID_IKS_CONTROL)
            topology = com_query(self.filter, IID_IKS_TOPOLOGY_INFO)
            try:
                count, kind = ctypes.c_uint32(), GUID()
                com_method(topology, 8, ctypes.POINTER(ctypes.c_uint32))(ctypes.byref(count))  # get_NumNodes
                self.vendor_nodes = []
                for node in range(count.value):
                    com_method(topology, 9, ctypes.c_uint32, ctypes.POINTER(GUID))(node, ctypes.byref(kind))  # get_NodeType
                    if bytes(kind) == bytes(GUID.of(KSNODETYPE_DEV_SPECIFIC)):
                        self.vendor_nodes.append(node)
                for node in self.vendor_nodes:  # only the node that implements this unit accepts its GUID
                    try:
                        self._property(node, KSPROPERTY_TYPE_GET, bytes(4))
                        self.node = node
                        break
                    except OSError:
                        continue
            finally:
                com_release(topology)
        except OSError:
            self.close()
            raise
        if self.node is None:
            self.close()
            raise DinoLiteError(f"{camera.name}: no Sonix register unit found (its LEDs may not be switchable).")

    def _property(self, node: int, flags: int, data: bytes) -> bytes:
        prop = KSP_NODE(GUID.of(XU_GUID), XU_SELECTOR, flags | KSPROPERTY_TYPE_TOPOLOGY, node, 0)
        buffer = (ctypes.c_ubyte * len(data)).from_buffer_copy(data)
        returned = ctypes.c_uint32()
        com_method(self.control, 3, ctypes.c_void_p, ctypes.c_uint32, ctypes.c_void_p, ctypes.c_uint32,
                   ctypes.POINTER(ctypes.c_uint32))(  # IKsControl::KsProperty
            ctypes.byref(prop), ctypes.sizeof(prop), buffer, len(data), ctypes.byref(returned))
        return bytes(buffer)

    def latched(self) -> bytes:
        """What the unit holds right now (the last register accessed), without touching anything."""
        return self._property(self.node, KSPROPERTY_TYPE_GET, bytes(4))

    def read(self, address: int) -> int:
        """Register value: SET [address low, address high, 0x00, 0xFF] selects it for reading, GET returns it in byte 2."""
        self._property(self.node, KSPROPERTY_TYPE_SET, bytes([address & 0xFF, address >> 8, 0x00, 0xFF]))
        return self._property(self.node, KSPROPERTY_TYPE_GET, bytes(4))[2]

    def write(self, address: int, value: int) -> None:
        """SET [address low, address high, value, 0x00]. Only the LED registers are written by this tool."""
        self._property(self.node, KSPROPERTY_TYPE_SET, bytes([address & 0xFF, address >> 8, value, 0x00]))

    def close(self) -> None:
        com_release(self.control)
        com_release(self.filter)
        self.control = self.filter = None


class DinoLite:
    """with DinoLite() as scope: scope.set_led(True)"""

    def __init__(self, index: int = 0):
        com_init()
        self.cameras = list_cameras()
        scopes = [camera for camera in self.cameras if camera.is_dino_lite]
        if len(scopes) <= index:
            release_cameras(self.cameras)
            raise DinoLiteError("No Dino-Lite found among the cameras (USB vendor A168)." if not scopes
                                else f"Only {len(scopes)} Dino-Lite(s) plugged in.")
        self.camera = scopes[index]
        try:
            self.unit = RegisterUnit(self.camera)
        except Exception:
            release_cameras(self.cameras)
            raise

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    def close(self) -> None:
        self.unit.close()
        release_cameras(self.cameras)

    def led(self) -> bool:
        return self.unit.read(GPIO_DATA) == LED_ON

    def set_led(self, on: bool) -> bool:
        self.unit.write(GPIO_ENABLE, ENABLE)
        self.unit.write(GPIO_DATA, LED_ON if on else LED_OFF)
        return self.led()


# ---- command line --------------------------------------------------------------------------------------------------


def _info() -> None:
    com_init()
    cameras = list_cameras()
    try:
        print("Video cameras (DirectShow / OpenCV CAP_DSHOW index):")
        for camera in cameras:
            usb = f"USB {camera.vid}:{camera.pid}" if camera.vid else "no USB id (virtual camera?)"
            print(f"  [{camera.index}] {camera.name}  ({usb}){'  <- Dino-Lite' if camera.is_dino_lite else ''}")
    finally:
        release_cameras(cameras)
    try:
        with DinoLite() as scope:
            unit = scope.unit
            print(f"\n{scope.camera.name}: register unit at KS node {unit.node} (vendor nodes {unit.vendor_nodes})")
            print(f"  unit holds now      : {unit.latched().hex(' ')}  (last register accessed by anyone: DinoCapture, the firmware, this tool)")
            print(f"  chip ID     0x{CHIP_ID:04X} = 0x{unit.read(CHIP_ID):02X}")
            data, enable = unit.read(GPIO_DATA), unit.read(GPIO_ENABLE)
            state = {LED_ON: "LEDs on", LED_OFF: "LEDs off"}.get(data, "unknown value")
            print(f"  GPIO data   0x{GPIO_DATA:04X} = 0x{data:02X}  ({state})")
            print(f"  GPIO enable 0x{GPIO_ENABLE:04X} = 0x{enable:02X}  (Dino-Lite writes 0x{ENABLE:02X})")
    except DinoLiteError as exc:
        print(f"\n{exc}")


def main(argv=None) -> int:
    if sys.platform != "win32":
        print("Windows only (DirectShow). On Linux see docs/cara-kerja.md (uvcdynctrl).")
        return 2
    parser = argparse.ArgumentParser(description="Switch Dino-Lite LEDs on Windows without the SDK.")
    parser.add_argument("action", choices=["info", "status", "on", "off", "read"])
    parser.add_argument("address", nargs="?", help="register for 'read', e.g. 0x101f")
    parser.add_argument("--index", type=int, default=0, help="which Dino-Lite when several are plugged in")
    args = parser.parse_args(argv)
    if args.action == "info":
        _info()
        return 0
    try:
        with DinoLite(args.index) as scope:
            if args.action == "read":
                if not args.address:
                    parser.error("read needs a register address, e.g. 0x101f")
                address = int(args.address, 0)
                print(f"0x{address:04X} = 0x{scope.unit.read(address):02X}")
            elif args.action == "status":
                print(f"{scope.camera.name}: LEDs {'on' if scope.led() else 'off'}")
            else:
                print(f"{scope.camera.name}: LEDs {'on' if scope.set_led(args.action == 'on') else 'off'}")
    except (DinoLiteError, OSError) as exc:
        print(f"Error: {exc}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
