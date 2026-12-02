"""Prove that KVM can really run guest code on this host (stdlib only, Linux only).

vrnetlab images (PA-VM, Nexus 9000v, Catalyst 8000v) are QEMU/KVM virtual machines
inside containers. Under WSL2 that is *nested* virtualization. ``/dev/kvm`` existing
is not proof it works, so this creates a real KVM virtual machine, loads 16 bytes
of x86 real-mode code into it and runs it. The guest adds 2 + 2 and writes the
result to an I/O port, then halts. If we read back ``"4"`` the hypervisor works.

Runs standalone, without the rest of the package, so ``netlab doctor`` can call it
inside WSL with a bare ``python3``:

    python3 shared/lab/netlab/netlab/kvmcheck.py
"""

from __future__ import annotations

import ctypes
import mmap
import os
import struct
import sys

# ioctl numbers from <linux/kvm.h> (x86_64)
KVM_GET_API_VERSION = 0xAE00
KVM_CREATE_VM = 0xAE01
KVM_GET_VCPU_MMAP_SIZE = 0xAE04
KVM_CREATE_VCPU = 0xAE41
KVM_SET_USER_MEMORY_REGION = 0x4020AE46
KVM_RUN = 0xAE80
KVM_SET_REGS = 0x4090AE82
KVM_GET_SREGS = 0x8138AE83
KVM_SET_SREGS = 0x4138AE84

KVM_EXIT_IO = 2
KVM_EXIT_HLT = 5
KVM_EXIT_IO_OUT = 1

GUEST_ADDR = 0x1000
SERIAL_PORT = 0x3F8
# mov dx,0x3f8 ; add al,bl ; add al,'0' ; out dx,al ; mov al,'\n' ; out dx,al ; hlt
GUEST_CODE = bytes([0xBA, 0xF8, 0x03, 0x00, 0xD8, 0x04, 0x30, 0xEE, 0xB0, 0x0A, 0xEE, 0xF4])

SREGS_SIZE = 312
REGS_SIZE = 144


def run_guest(dev: str = "/dev/kvm", max_exits: int = 100) -> str:
    """Run the tiny guest and return what it printed. Raises OSError/RuntimeError on failure."""
    if sys.platform != "linux":  # also tells mypy the Linux-only APIs below are fine
        raise RuntimeError("KVM check runs on Linux only")
    import fcntl  # Linux only; imported here so the module imports on Windows too

    kvm = os.open(dev, os.O_RDWR | os.O_CLOEXEC)
    try:
        api = fcntl.ioctl(kvm, KVM_GET_API_VERSION, 0)
        if api != 12:
            raise RuntimeError(f"unexpected KVM API version {api}")
        vm = fcntl.ioctl(kvm, KVM_CREATE_VM, 0)

        mem = mmap.mmap(-1, 0x1000, mmap.MAP_SHARED | mmap.MAP_ANONYMOUS)
        mem.write(GUEST_CODE)
        host_addr = ctypes.addressof(ctypes.c_char.from_buffer(mem))
        region = struct.pack("=IIQQQ", 0, 0, GUEST_ADDR, 0x1000, host_addr)
        fcntl.ioctl(vm, KVM_SET_USER_MEMORY_REGION, region)

        vcpu = fcntl.ioctl(vm, KVM_CREATE_VCPU, 0)
        run_size = fcntl.ioctl(kvm, KVM_GET_VCPU_MMAP_SIZE, 0)
        run = mmap.mmap(vcpu, run_size, mmap.MAP_SHARED, mmap.PROT_READ | mmap.PROT_WRITE)

        # Real mode, code segment at 0: cs.base (offset 0) and cs.selector (offset 12)
        sregs = bytearray(SREGS_SIZE)
        fcntl.ioctl(vcpu, KVM_GET_SREGS, sregs, True)
        struct.pack_into("=Q", sregs, 0, 0)
        struct.pack_into("=H", sregs, 12, 0)
        fcntl.ioctl(vcpu, KVM_SET_SREGS, bytes(sregs))

        regs = bytearray(REGS_SIZE)
        struct.pack_into("=Q", regs, 0, 2)  # rax
        struct.pack_into("=Q", regs, 8, 2)  # rbx
        struct.pack_into("=Q", regs, 16 * 8, GUEST_ADDR)  # rip
        struct.pack_into("=Q", regs, 17 * 8, 0x2)  # rflags (bit 1 is always set)
        fcntl.ioctl(vcpu, KVM_SET_REGS, bytes(regs))

        out: list[str] = []
        for _ in range(max_exits):
            fcntl.ioctl(vcpu, KVM_RUN, 0)
            (reason,) = struct.unpack_from("=I", run, 8)
            if reason == KVM_EXIT_HLT:
                return "".join(out)
            if reason == KVM_EXIT_IO:
                direction, size, port, count, offset = struct.unpack_from("=BBHIQ", run, 32)
                if direction == KVM_EXIT_IO_OUT and size == 1 and port == SERIAL_PORT:
                    out.append(run[offset : offset + count].decode("ascii", "replace"))
                    continue
            raise RuntimeError(f"unexpected KVM exit reason {reason}")
        raise RuntimeError("guest did not halt")
    finally:
        os.close(kvm)


def main() -> int:
    if not sys.platform.startswith("linux"):
        print("FAIL: run this inside WSL2/Linux, not Windows")
        return 1
    try:
        printed = run_guest()
    except PermissionError:
        print("FAIL: no permission on /dev/kvm (add your user to the 'kvm' group, or run as root)")
        return 1
    except (OSError, RuntimeError) as exc:
        print(f"FAIL: {exc}")
        return 1
    if printed.strip() != "4":
        print(f"FAIL: guest printed {printed!r}, expected '4'")
        return 1
    print("OK: KVM ran a guest VM (2 + 2 = 4). Nested virtualization works.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
