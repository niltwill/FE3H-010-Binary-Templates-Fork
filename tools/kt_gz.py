import os
import struct
import zlib
from typing import BinaryIO

KT_GZ_BLOCK_SIZE = 0x10000
KT_GZ_HEADER_STRUCT = struct.Struct("<iII")
KT_GZ_EXTENSION = ".gz"


def align_0x80(offset):
    return (offset + 0x7F) & ~0x7F


def compress_kt_gz(in_stream: BinaryIO, out_stream: BinaryIO, total_size, level=-1):
    base_offset = out_stream.tell()
    block_count = (total_size - 1) // KT_GZ_BLOCK_SIZE + 1
    current_offset = align_0x80(KT_GZ_HEADER_STRUCT.size + block_count * 4)
    block_sizes = bytearray()

    def write_block(in_block_size):
        raw_data = in_stream.read(in_block_size)
        compressed_block_data = zlib.compress(raw_data, level)
        out_stream.seek(base_offset + current_offset)

        # The game (BinGz_DecompressKtGz 0x71004A4200) treats any block whose table entry is
        # >= the block's length as stored raw, without the 4-byte size prefix. So a block that
        # zlib can't shrink by more than 4 bytes must be stored raw, or it gets memcpy'd as-is.
        if len(compressed_block_data) + 4 >= len(raw_data):
            out_stream.write(raw_data)
            block_size = len(raw_data)
        else:
            out_stream.write(struct.pack("<I", len(compressed_block_data)))
            out_stream.write(compressed_block_data)
            block_size = len(compressed_block_data) + 4  # include the 4-byte size prefix
        block_sizes.extend(struct.pack("<I", block_size))
        return align_0x80(current_offset + block_size)

    for _ in range(block_count - 1):
        current_offset = write_block(KT_GZ_BLOCK_SIZE)

    # last block and pad 0
    current_offset = write_block(total_size - KT_GZ_BLOCK_SIZE * (block_count - 1))
    out_stream.write(b'\x00' * (current_offset - (out_stream.tell() - base_offset)))

    # write header
    out_stream.seek(base_offset)
    out_stream.write(KT_GZ_HEADER_STRUCT.pack(KT_GZ_BLOCK_SIZE, block_count, total_size))
    out_stream.write(block_sizes)

    out_stream.seek(base_offset + current_offset)
    return current_offset


def decompress_kt_gz(in_stream: BinaryIO, out_stream: BinaryIO):
    base_offset = in_stream.tell()

    # read header
    block_size, block_count, total_size = KT_GZ_HEADER_STRUCT.unpack(in_stream.read(KT_GZ_HEADER_STRUCT.size))
    if block_size == -1:  # block has no size header
        raise NotImplementedError  # doesn't exist in Three Houses
    block_sizes = [struct.unpack('<I', in_stream.read(4))[0] for _ in range(block_count)]
    current_offset = align_0x80(KT_GZ_HEADER_STRUCT.size + block_count * 4)

    # Same rule as the game (BinGz_DecompressKtGz 0x71004A4200), for every block:
    # table entry >= block length -> stored raw (no size prefix), else u32 csize + zlib.
    for i, cur_block_size in enumerate(block_sizes):
        expected = min(block_size, total_size - i * block_size)
        in_stream.seek(base_offset + current_offset)
        if cur_block_size >= expected:
            out_stream.write(in_stream.read(expected))
        else:
            cur_block_data_size = struct.unpack('<I', in_stream.read(4))[0]
            out_stream.write(zlib.decompress(in_stream.read(cur_block_data_size)))
        current_offset = align_0x80(current_offset + cur_block_size)

    return current_offset


def compress_kt_gz_file(in_path, out_path, level=-1):
    with open(in_path, 'rb') as in_file, open(out_path, 'wb') as out_file:
        compress_kt_gz(in_file, out_file, os.path.getsize(in_path), level)



def decompress_kt_gz_file(in_path, out_path):
    with open(in_path, 'rb') as in_file, open(out_path, 'wb') as out_file:
        decompress_kt_gz(in_file, out_file)


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="KT-style GZip Compressor/Decompressor")
    parser.add_argument("mode", choices=["compress", "decompress"], help="Mode to run: compress or decompress")
    parser.add_argument("input", help="Input file path")
    parser.add_argument("-o", "--output", help="Output file path (optional)")
    parser.add_argument("-l", "--level", type=int, default=9, help="Compression level (0-9, default: 9)")

    args = parser.parse_args()

    # Infer output path if not given
    if not args.output:
        if args.mode == "compress":
            args.output = args.input + KT_GZ_EXTENSION
        else:  # decompress
            if args.input.lower().endswith(KT_GZ_EXTENSION):
                args.output = args.input[:-len(KT_GZ_EXTENSION)]
            else:
                args.output = args.input + ".decompressed"

    if args.mode == "compress":
        compress_kt_gz_file(args.input, args.output, level=args.level)
        print(f"Compressed: {args.input} → {args.output}")
    elif args.mode == "decompress":
        decompress_kt_gz_file(args.input, args.output)
        print(f"Decompressed: {args.input} → {args.output}")
