"""Replace the pinned distlib launcher's icon group before appending the Python payload."""
import struct


def apply_icon(executable, ico, pefile):
    image = bytearray(executable)
    pe = pefile.PE(data=executable)
    resources = {entry.id: entry.directory.entries for entry in pe.DIRECTORY_ENTRY_RESOURCE.entries}
    slots = [(entry.id, entry.directory.entries[0].data.struct) for entry in resources[3]]
    group = resources[14][0].directory.entries[0].data.struct

    def replace(resource, data):
        if len(data) > resource.Size:
            raise ValueError("Perch icon exceeds the launcher's reserved resource space")
        start = pe.get_offset_from_rva(resource.OffsetToData)
        image[start:start + resource.Size] = data.ljust(resource.Size, b"\x00")
        struct.pack_into("<I", image, resource.get_field_absolute_offset("Size"), len(data))

    count = struct.unpack_from("<H", ico, 4)[0]
    entries = []
    for i in range(count):
        pos = 6 + 16 * i
        size, offset = struct.unpack_from("<II", ico, pos + 8)
        entries.append((ico[pos:pos + 12], ico[offset:offset + size]))
    slots.sort(key=lambda slot: slot[1].Size, reverse=True)
    if len(entries) > len(slots):
        raise ValueError("Too many icon sizes for the pinned launcher")
    directory = bytearray(ico[:6])
    for (header, pixels), (icon_id, slot) in zip(sorted(entries, key=lambda e: len(e[1]), reverse=True), slots):
        replace(slot, pixels)
        directory.extend(header + struct.pack("<H", icon_id))
    replace(group, directory)
    return bytes(image)
