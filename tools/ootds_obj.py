#!/usr/bin/env python3
"""Export room display-list geometry from an OoT room segment to Wavefront OBJ.

This is a geometry/UV extraction tool, not a complete N64 renderer. It reads
F3DEX2 G_VTX, G_TRI1, G_TRI2 and G_DL commands from the room segment. Texture
images and materials are not exported; UVs are written in texel units
(N64 S/T fixed-point values divided by 32).
"""

from __future__ import annotations

import argparse
import struct
import sys
from pathlib import Path

SEGMENT_MASK = 0x00FFFFFF
CACHE_SIZE = 32
COMMAND_SIZE = 8
MAX_COMMANDS = 200000
MAX_DEPTH = 16


def segment(addr: int) -> int:
    return (addr >> 24) & 0x0F


def offset(addr: int) -> int:
    return addr & SEGMENT_MASK


def read_u32(data: bytes, pos: int) -> int:
    return struct.unpack_from(">I", data, pos)[0]


def locate_room(arg: str) -> Path:
    candidate = Path(arg)
    if candidate.is_file():
        return candidate
    for base in (
        Path("extracted/ntsc-1.2/baserom"),
        Path("game/oot/extracted/ntsc-1.2/baserom"),
    ):
        candidate = base / arg
        if candidate.is_file():
            return candidate
    raise FileNotFoundError(
        f"Could not find room file {arg!r}. Pass its path or run from game/oot."
    )


def find_display_lists(data: bytes) -> list[tuple[str, int]]:
    """Read SCENE_CMD_ID_ROOM_SHAPE and return its OPA/XLU display-list roots."""
    shape_addr = 0
    pos = 0
    while pos + COMMAND_SIZE <= len(data):
        command = data[pos]
        cdata = read_u32(data, pos + 4)
        if command == 0x0A:  # SCENE_CMD_ID_ROOM_SHAPE
            shape_addr = cdata
        if command == 0x14:  # SCENE_CMD_ID_END
            break
        pos += COMMAND_SIZE

    if not shape_addr or segment(shape_addr) != 3:
        raise ValueError("Room scene commands did not contain a segment-3 RoomShape.")

    shape_pos = offset(shape_addr)
    if shape_pos + 12 > len(data):
        raise ValueError("RoomShape header points outside the room file.")

    num_entries = data[shape_pos + 1]
    entries_addr = read_u32(data, shape_pos + 4)
    entries_end = read_u32(data, shape_pos + 8)
    if segment(entries_addr) != 3:
        raise ValueError("RoomShape entries are not in segment 3.")

    if segment(entries_end) == 3 and offset(entries_end) >= offset(entries_addr):
        count = (offset(entries_end) - offset(entries_addr)) // 8
    else:
        count = num_entries

    entries_pos = offset(entries_addr)
    if count < 0 or entries_pos + count * 8 > len(data):
        raise ValueError("RoomShape display-list entry table is outside the room file.")

    roots: list[tuple[str, int]] = []
    for i in range(count):
        entry_pos = entries_pos + i * 8
        opa = read_u32(data, entry_pos)
        xlu = read_u32(data, entry_pos + 4)
        if opa and segment(opa) == 3:
            roots.append((f"entry{i}.opa", opa))
        if xlu and segment(xlu) == 3:
            roots.append((f"entry{i}.xlu", xlu))
    return roots


def decode_vertex(data: bytes, addr: int) -> tuple[tuple[int, int, int], tuple[float, float]]:
    pos = offset(addr)
    if segment(addr) != 3 or pos + 16 > len(data):
        raise ValueError(f"Vertex address 0x{addr:08X} is outside the room segment.")
    x, y, z, _flag, s, t = struct.unpack_from(">hhhHhh", data, pos)
    return (x, y, z), (s / 32.0, t / 32.0)


def add_triangle(
    cache: list[tuple[tuple[int, int, int], tuple[float, float]] | None],
    indices: tuple[int, int, int],
    vertices: list[tuple[tuple[int, int, int], tuple[float, float]]],
) -> None:
    for index in indices:
        if not 0 <= index < CACHE_SIZE or cache[index] is None:
            raise ValueError(f"Triangle references unloaded vertex-cache slot {index}.")
    vertices.extend(cache[index] for index in indices if cache[index] is not None)


def execute_display_list(
    data: bytes,
    addr: int,
    cache: list[tuple[tuple[int, int, int], tuple[float, float]] | None],
    output: list[tuple[tuple[int, int, int], tuple[float, float]]],
    state: dict[str, int],
    depth: int = 0,
    active: set[int] | None = None,
) -> None:
    """Interpret the geometry commands needed for OBJ extraction."""
    if depth > MAX_DEPTH:
        raise ValueError("Display-list nesting exceeded the safety limit.")
    if segment(addr) != 3:
        return

    if active is None:
        active = set()
    start = offset(addr)
    if start in active:
        raise ValueError(f"Recursive display-list loop at segment address 0x{addr:08X}.")
    active.add(start)

    pos = start
    while pos + COMMAND_SIZE <= len(data):
        state["commands"] += 1
        if state["commands"] > MAX_COMMANDS:
            raise ValueError("Display-list command limit reached; possible bad pointer.")

        w0 = read_u32(data, pos)
        w1 = read_u32(data, pos + 4)
        opcode = w0 >> 24

        if opcode == 0xDF:  # G_ENDDL
            break

        if opcode == 0x01:  # G_VTX
            count = (w0 >> 12) & 0xFF
            first = ((w0 >> 1) & 0x7F) - count
            if count > CACHE_SIZE or first < 0 or first + count > CACHE_SIZE:
                raise ValueError(
                    f"Invalid G_VTX cache range at 0x{pos:06X}: first={first}, count={count}."
                )
            if segment(w1) != 3:
                pos += COMMAND_SIZE
                continue
            for i in range(count):
                cache[first + i] = decode_vertex(data, w1 + i * 16)

        elif opcode == 0x05:  # G_TRI1
            tri = ((w0 >> 17) & 0x7F, (w0 >> 9) & 0x7F, (w0 >> 1) & 0x7F)
            add_triangle(cache, tri, output)

        elif opcode == 0x06:  # G_TRI2
            tri_a = ((w0 >> 17) & 0x7F, (w0 >> 9) & 0x7F, (w0 >> 1) & 0x7F)
            tri_b = ((w1 >> 17) & 0x7F, (w1 >> 9) & 0x7F, (w1 >> 1) & 0x7F)
            add_triangle(cache, tri_a, output)
            add_triangle(cache, tri_b, output)

        elif opcode == 0xDE:  # G_DL
            target = w1
            if segment(target) == 3:
                push = ((w0 >> 16) & 0xFF) == 0
                execute_display_list(
                    data, target, cache, output, state, depth + 1, active
                )
                if not push:  # G_DL_NOPUSH replaces the current list.
                    active.remove(start)
                    return

        pos += COMMAND_SIZE

    active.remove(start)


def write_obj(
    path: Path,
    triangles: list[tuple[tuple[int, int, int], tuple[float, float]]],
    source_name: str,
) -> int:
    if len(triangles) % 3:
        raise ValueError("Internal error: exported vertex list is not a multiple of 3.")

    # A position with different UVs must be represented by a separate OBJ vertex.
    lookup: dict[tuple[tuple[int, int, int], tuple[float, float]], int] = {}
    ordered: list[tuple[tuple[int, int, int], tuple[float, float]]] = []
    faces: list[tuple[int, int, int]] = []

    for i in range(0, len(triangles), 3):
        face = []
        for item in triangles[i:i + 3]:
            if item not in lookup:
                lookup[item] = len(ordered) + 1
                ordered.append(item)
            face.append(lookup[item])
        faces.append((face[0], face[1], face[2]))

    with path.open("w", encoding="utf-8", newline="\n") as f:
        f.write("# Preliminary OoT room geometry export\n")
        f.write(f"# Source room: {source_name}\n")
        f.write("# UV coordinates are in texel units (N64 S/T divided by 32).\n")
        for (x, y, z), _uv in ordered:
            f.write(f"v {x} {y} {z}\n")
        for _xyz, (u, v) in ordered:
            f.write(f"vt {u:.6f} {v:.6f}\n")
        for a, b, c in faces:
            f.write(f"f {a}/{a} {b}/{b} {c}/{c}\n")
    return len(faces)


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Export OoT room display-list geometry and UVs to OBJ."
    )
    parser.add_argument("room", help="Room file path or room filename.")
    parser.add_argument(
        "-o", "--output", help="Output OBJ path (default: <room>_geometry.obj)."
    )
    args = parser.parse_args()

    try:
        room_path = locate_room(args.room)
        data = room_path.read_bytes()
        roots = find_display_lists(data)
        output: list[tuple[tuple[int, int, int], tuple[float, float]]] = []
        state = {"commands": 0}

        for label, root in roots:
            # Each RoomShape entry is a separate top-level display-list call.
            cache: list[
                tuple[tuple[int, int, int], tuple[float, float]] | None
            ] = [None] * CACHE_SIZE
            before = len(output)
            execute_display_list(data, root, cache, output, state)
            print(f"{label:16s} triangles={(len(output) - before) // 3}")

        output_path = Path(args.output) if args.output else Path(
            room_path.stem + "_geometry.obj"
        )
        triangle_count = write_obj(output_path, output, str(room_path))
        print(f"Room file: {room_path}")
        print(f"Display-list commands: {state['commands']}")
        print(f"Exported triangles: {triangle_count}")
        print(f"OBJ vertices (position/UV pairs): {len(set(output))}")
        print(f"Saved: {output_path}")
        if triangle_count == 0:
            print("WARNING: No triangles were exported; check the room pointers/format.")
        return 0
    except (OSError, ValueError, struct.error) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
