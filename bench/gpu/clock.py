"""Read the clock of the GPU and recognise times from different clocks.

macOS changes the clock of the GPU with its load. On an M4 Pro it runs between
338 and 1578 MHz, so the same kernel can take almost five times as long. The
state belongs to the device, not to a process.

The readings come from IOReport, which needs no special rights but is not a
documented interface. Without it only the times themselves can show that the
clock changed.
"""
import contextlib
import ctypes
import functools
import re
import statistics
import struct
import subprocess

# Times this far apart, with nothing between them, are two groups.
GAP = 1.25
UTF8 = 0x08000100


def frequencies():
    """Megahertz of P1, P2 and so on from the power manager's public table."""
    text = subprocess.run(["ioreg", "-r", "-n", "pmgr", "-l", "-w0"], capture_output=True, text=True).stdout
    found = re.search(r'"voltage-states9" = <([0-9a-f]+)>', text)
    data = bytes.fromhex(found[1]) if found else b""
    table = [hertz // 1000000 for hertz, _ in struct.iter_unpack("<II", data[:len(data) // 8 * 8])]
    return {f"P{number}": value for number, value in enumerate(table) if value}


class Reader:
    """The time that the GPU spent in each performance state."""

    def __init__(self):
        self.megahertz = frequencies()
        cf = self.cf = ctypes.CDLL("/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation")
        io = self.io = ctypes.CDLL("/usr/lib/libIOReport.dylib")
        pointer, number = ctypes.c_void_p, ctypes.c_int64
        for library, name, result, arguments in (
                (cf, "CFStringCreateWithCString", pointer, [pointer, ctypes.c_char_p, ctypes.c_uint32]),
                (cf, "CFStringGetCString", ctypes.c_bool, [pointer, ctypes.c_char_p, number, ctypes.c_uint32]),
                (cf, "CFDictionaryGetValue", pointer, [pointer, pointer]),
                (cf, "CFArrayGetCount", number, [pointer]),
                (cf, "CFArrayGetValueAtIndex", pointer, [pointer, number]),
                (cf, "CFRelease", None, [pointer]),
                (io, "IOReportCopyChannelsInGroup", pointer, [pointer, pointer] + [ctypes.c_uint64] * 3),
                (io, "IOReportCreateSubscription", pointer, [pointer, pointer, pointer, ctypes.c_uint64, pointer]),
                (io, "IOReportCreateSamples", pointer, [pointer] * 3),
                (io, "IOReportCreateSamplesDelta", pointer, [pointer] * 3),
                (io, "IOReportChannelGetChannelName", pointer, [pointer]),
                (io, "IOReportStateGetCount", ctypes.c_int32, [pointer]),
                (io, "IOReportStateGetNameForIndex", pointer, [pointer, ctypes.c_int32]),
                (io, "IOReportStateGetResidency", number, [pointer, ctypes.c_int32])):
            function = getattr(library, name)
            function.restype, function.argtypes = result, arguments
        self.list = self.string("IOReportChannels")
        channels = io.IOReportCopyChannelsInGroup(self.string("GPU Stats"), self.string("GPU Performance States"),
                                                  0, 0, 0)
        self.chosen = ctypes.c_void_p()
        self.subscription = channels and io.IOReportCreateSubscription(None, channels, ctypes.byref(self.chosen),
                                                                       0, None)
        if not self.subscription or not self.megahertz:
            raise OSError("no readings of the GPU clock")

    def string(self, value):
        return self.cf.CFStringCreateWithCString(None, value.encode(), UTF8)

    def text(self, string):
        buffer = ctypes.create_string_buffer(64)
        return buffer.value.decode() if self.cf.CFStringGetCString(string, buffer, 64, UTF8) else ""

    def sample(self):
        return self.io.IOReportCreateSamples(self.subscription, self.chosen, None)

    def change(self, before, after):
        """Ticks per state between two samples."""
        change = self.io.IOReportCreateSamplesDelta(before, after, None)
        channels, found = self.cf.CFDictionaryGetValue(change, self.list), {}
        for index in range(self.cf.CFArrayGetCount(channels)):
            channel = self.cf.CFArrayGetValueAtIndex(channels, index)
            if self.text(self.io.IOReportChannelGetChannelName(channel)) == "GPUPH":
                for state in range(self.io.IOReportStateGetCount(channel)):
                    name = self.text(self.io.IOReportStateGetNameForIndex(channel, state))
                    found[name] = self.io.IOReportStateGetResidency(channel, state)
        self.cf.CFRelease(change)
        return found


def described(ticks, megahertz):
    """The clock while the device worked. `steady` means that it did not
    change, apart from the moment that a reading comes late."""
    busy = {name: count for name, count in ticks.items() if name in megahertz and count > 0}
    total = sum(busy.values())
    if not total:
        return {}
    most = max(busy, key=busy.get)
    if busy[most] >= 0.95 * total:
        return {"mhz": megahertz[most], "steady": True}
    return {"mhz": round(sum(megahertz[name] * count for name, count in busy.items()) / total), "steady": False}


class Clock:
    """Readings between the repetitions of a device program. All programs on
    the Mac share the clock, so it also shows what others made of it."""

    def __init__(self):
        self.reader = None
        with contextlib.suppress(OSError, AttributeError):
            self.reader = Reader()

    def mark(self):
        return self.reader and self.reader.sample()

    def between(self, marks):
        """The clock from each mark to the next one. Release the marks."""
        if not self.reader:
            return []
        found = [described(self.reader.change(*pair), self.reader.megahertz) for pair in zip(marks, marks[1:])]
        for mark in marks:
            self.reader.cf.CFRelease(mark)
        return found


@functools.lru_cache(maxsize=None)
def shared():
    """One reader for the whole program, because opening it takes a while."""
    return Clock()


def groups(values):
    """Split times into a fast and a slow group, or return None.

    Each group needs a sixth of the values and at least two, so that a few
    disturbed times do not count as a state.
    """
    ordered = sorted(values)
    least = max(2, -(-len(ordered) // 6))
    splits = [(ordered[i] / ordered[i - 1], i) for i in range(least, len(ordered) - least + 1)]
    gap, place = max(splits, default=(0, 0))
    return (ordered[:place], ordered[place:]) if gap >= GAP else None


def changed(clocks):
    """Did more than a quarter of the repetitions run at a clock that is over
    15% from the middle one? Neighbouring states lie closer together."""
    middle = statistics.median(clocks)
    return sum(abs(value / middle - 1) > 0.15 for value in clocks) > len(clocks) / 4
