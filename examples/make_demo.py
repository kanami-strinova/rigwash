"""Write a tiny PMX triangle with two linked bodies, two used bones and a spare leaf."""
from pathlib import Path
import struct


def pack(fmt, *args):
    return struct.pack("<" + fmt, *args)


def pmx(encoding="utf-8", width=1, version=2.0):
    def string(name):
        value = name.encode(encoding)
        return pack("i", len(value)) + value

    def ix(index):
        return pack({1: "b", 2: "h", 4: "i"}[width], index)

    def bone(name, y, parent, flags):
        return (string(name) + string("") + pack("3f", 0, y, 0) + ix(parent)
                + pack("iH3f", 0, flags, 0, 1, 0))

    def body(name, index, y, mode):
        return (string(name) + string("") + ix(index) + pack("BHB", 1, 2, 0)
                + pack("14fB", 0.4, 0, 0, 0, y, 0, 0, 0, 0, 1, 0.2, 0.3, 0.1, 0.7, mode))

    data = pack("4sf9B", b"PMX ", version, 8, int(encoding == "utf-8"), 0, 1, 1, 1, width, 1, 1)
    data += string("Rigwash") * 2 + string("") * 2 + pack("i", 3)
    for x, y, weight in ((-1, 0, 0), (1, 0, 0), (0, 2, 2)):
        data += pack("8fB", x, y, 0, 0, 0, -1, 0, 0, 0) + ix(weight) + pack("f", 1)
    data += pack("i3Bii", 3, 0, 1, 2, 0, 1)
    data += string("Blue") * 2 + pack("11fB5f", 0.1, 0.5, 1, 1, *([0] * 7), 1, *([0] * 5))
    data += pack("bbBBB", -1, -1, 0, 1, 0) + string("") + pack("i", 3)
    data += pack("i", 3) + bone("下半身", 0, -1, 0x1e) + bone("unused", 1, 0, 0)
    data += bone("頭", 2, 0, 0x1a)
    data += pack("i", 1) + string("Tilt") * 2 + pack("BBi", 4, 2, 1)
    data += ix(2) + pack("7f", 0, 0, 0, 0, 0.1, 0, 0.995)
    data += pack("i", 1) + string("Body") * 2 + pack("BiB", 0, 1, 0) + ix(2)
    data += pack("i", 2) + body("Anchor", 0, 0, 0) + body("Swing", 2, 2, 1)
    data += pack("i", 1) + string("Test") * 2 + pack("Bbb", 0, 0, 1)
    data += pack("24f", 0, 1, 0, *([0] * 9), *([-0.2] * 3), *([0.2] * 3), 0, 0, 0, 4, 5, 6)
    if version > 2:
        data += pack("i", 0)
    return data


if __name__ == "__main__":
    with Path("demo.pmx").open("xb") as out:
        out.write(pmx())
    print("Created demo.pmx")
