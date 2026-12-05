# SPDX-License-Identifier: Apache-2.0
"""Observe the protected development caller's four IDL arguments at the retired call."""

from collections.abc import Iterable
from typing import Any

from vos import dialect, trace

_ADDRESS_LIMIT = 1 << 36


def observe(lines: Iterable[str], name: str, guard: int, resume: int, result: int,
            layout: dict[str, Any]) -> dict[str, dict[str, int]]:
    """Check the caller's live cursors, initialized descriptors and represented backing spans."""
    registers: dict[int, tuple[int, int]] = {}
    memory: dict[int, int] = {}
    instructions: list[tuple[int, int]] = []
    last_argument_write: dict[int, tuple[int, tuple[int, int]]] = {}
    arguments = {arg["register"]: arg for arg in layout["arguments"]}
    for group in trace.instruction_groups(trace.iter_commit(lines)):
        _, pc_text, word_text = group[0].split()
        pc, word = int(pc_text, 16), int(word_text, 16)
        if pc == guard:
            break
        instructions.append((pc, word))
        for effect in group[1:]:
            fields = effect.split()
            if fields[0] == "X":
                register = int(fields[1])
                value = int(fields[2]), int(fields[3], 16)
                if register == 2 and value != registers.get(2):
                    memory.clear()
                    last_argument_write.clear()
                registers[register] = value
                if register in arguments:
                    last_argument_write[register] = len(instructions), registers.get(2, (0, 0))
            elif fields[0] == "W":
                address, width = int(fields[1], 16), int(fields[2])
                stored = int(fields[4], 16)
                if width not in (1, 2, 4, 8) or stored.bit_length() > width * 8:
                    raise ValueError("unexpected caller store width or value")
                for offset in range(width):
                    if fields[3] == "0":
                        memory[address + offset] = (stored >> (8 * offset)) & 255
                    else:
                        memory.pop(address + offset, None)
    else:
        raise ValueError("packet caller did not reach the checked entry")

    def cursor(register: int) -> int:
        tag, bits = registers.get(register, (0, 0))
        if tag != 1:
            raise ValueError(f"packet caller lacks a tagged c{register}")
        return bits % _ADDRESS_LIMIT

    if instructions[-2:] != [(resume - 8, dialect.encode("csealentry", [14, 14], resume - 8)),
                             (resume - 4, dialect.encode("cjalr", [1, 14, 0], resume - 4))]:
        raise ValueError("packet caller did not seal and call the checked entry")
    if cursor(14) != guard or cursor(1) != resume:
        raise ValueError("packet caller entry or return cursor differs from its ELF")

    bases: dict[str, int] = {}
    end = 0
    frame = cursor(2)
    for register, argument in arguments.items():
        base = cursor(register)
        if register not in last_argument_write:
            raise ValueError(f"packet caller c{register} was not derived in this frame")
        index, stack = last_argument_write[register]
        offset = base - frame
        if stack != registers[2] or not 0 <= offset < 2048 or index < 5:
            raise ValueError("packet caller argument is outside its derivation frame")
        size = 32 if name == "truncated" and argument["role"] == "packet_descriptor" else argument["bytes"]
        permission = {"read-only": 2, "read-write": 6}[argument["rights"]]
        sequence = (("cincoffsetimm", [register, 2, offset]), ("addiw", [5, 0, size]),
                    ("csetbounds", [register, register, 5]), ("addiw", [5, 0, permission]),
                    ("candperm", [register, register, 5]))
        first = instructions[index - 5][0]
        for step, (mnemonic, operands) in enumerate(sequence):
            pc = first + 4 * step
            if instructions[index - 5 + step] != (pc, dialect.encode(mnemonic, operands, pc)):
                raise ValueError(f"packet caller c{register} derivation differs from the IDL")
        if base < end or base % layout["object_alignment"]:
            raise ValueError("packet caller IDL objects overlap or are misaligned")
        end = base + argument["bytes"]
        if end > _ADDRESS_LIMIT:
            raise ValueError("packet caller IDL object exceeds the physical address space")
        bases[argument["role"]] = base
    if bases["result"] != result:
        raise ValueError("packet caller result cursor differs from the protected report")

    def initialized(address: int, width: int) -> bytes:
        try:
            return bytes(memory[at] for at in range(address, address + width))
        except KeyError as exc:
            raise ValueError(f"packet caller byte {exc.args[0]:#x} lacks a fresh scalar value") from exc

    arena_size = next(arg["bytes"] for arg in layout["arguments"] if arg["role"] == "arena")

    def span(role: str) -> range:
        descriptor = {
            key: int.from_bytes(initialized(bases[role] + field["offset"], field["bytes"]), "little")
            for key, field in layout["descriptor_fields"].items()
        }
        start, size = descriptor["cursor"], descriptor["length"]
        if (start != descriptor["logical_base"] or not 0 < size <= arena_size - start
                or any(descriptor[key] != 1 for key in ("tag", "read_permission", "write_permission"))):
            raise ValueError(f"packet caller {role} does not represent its backing span")
        initialized(bases["arena"] + start, size)
        return range(start, start + size)

    destination = span("destination_descriptor")
    packet = span("packet_descriptor")
    overlap = max(destination.start, packet.start) < min(destination.stop, packet.stop)
    if overlap != (name == "overlap") or (len(packet) < 4) != (name != "overlap"):
        raise ValueError("packet caller fixture differs from its declared framing case")
    return {
        "object_bases": bases,
        "destination_span": {"arena_offset": destination.start, "bytes": len(destination)},
        "packet_span": {"arena_offset": packet.start, "bytes": len(packet)},
    }
