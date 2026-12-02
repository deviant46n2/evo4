"""Install a narrow Linux seccomp guard before execing a managed runtime.

This is not a general sandbox. It prevents the workload and its descendants from
creating a new session or process group, so the persisted process-group owner can
continue to account for and stop the complete descendant tree.
"""
import ctypes
import errno
import platform
import sys


# Linux seccomp BPF constants and audit architecture identifiers.
_BPF_LD_W_ABS = 0x20
_BPF_JMP_JEQ_K = 0x15
_BPF_RET_K = 0x06
_SECCOMP_RET_KILL_PROCESS = 0x80000000
_SECCOMP_RET_ALLOW = 0x7FFF0000
_SECCOMP_RET_ERRNO = 0x00050000
_PR_SET_NO_NEW_PRIVS = 38
_PR_SET_SECCOMP = 22
_SECCOMP_MODE_FILTER = 2
_AUDIT_ARCH_X86_64 = 0xC000003E
_AUDIT_ARCH_I386 = 0x40000003
_AUDIT_ARCH_AARCH64 = 0xC00000B7
_AUDIT_ARCH_ARM = 0x40000028
_AUDIT_ARCH_RISCV64 = 0xC00000F3


class _SockFilter(ctypes.Structure):
    _fields_ = [("code", ctypes.c_ushort), ("jt", ctypes.c_ubyte),
                ("jf", ctypes.c_ubyte), ("k", ctypes.c_uint)]


class _SockFprog(ctypes.Structure):
    _fields_ = [("length", ctypes.c_ushort),
                ("filters", ctypes.POINTER(_SockFilter))]


def _architecture_syscalls():
    machine = platform.machine().lower()
    if machine in {"x86_64", "amd64"}:
        # Include x32 and 32-bit compatibility ABIs so exec cannot change ABI
        # and silently bypass the session/process-group restrictions.
        return [
            (_AUDIT_ARCH_X86_64, (112, 109, 0x40000070, 0x4000006D)),
            (_AUDIT_ARCH_I386, (66, 57)),
        ]
    if machine in {"aarch64", "arm64"}:
        return [
            (_AUDIT_ARCH_AARCH64, (157, 154)),
            (_AUDIT_ARCH_ARM, (147, 154)),
        ]
    if machine in {"riscv64", "riscv"}:
        return [(_AUDIT_ARCH_RISCV64, (157, 154))]
    if machine in {"i386", "i486", "i586", "i686", "x86"}:
        return [(_AUDIT_ARCH_I386, (66, 57))]
    if machine.startswith("arm"):
        return [(_AUDIT_ARCH_ARM, (147, 154))]
    raise RuntimeError("managed process-group containment is unsupported on architecture " + machine)


def _build_filter():
    # seccomp_data.nr is offset 0; seccomp_data.arch is offset 4.
    instructions = [_SockFilter(_BPF_LD_W_ABS, 0, 0, 4)]
    blocks = []
    for audit_arch, syscall_numbers in _architecture_syscalls():
        jump_index = len(instructions)
        instructions.append(_SockFilter(_BPF_JMP_JEQ_K, 0, 0, audit_arch))
        block_start = len(instructions)
        instructions.append(_SockFilter(_BPF_LD_W_ABS, 0, 0, 0))
        for syscall_number in syscall_numbers:
            instructions.append(_SockFilter(_BPF_JMP_JEQ_K, 0, 1, syscall_number))
            instructions.append(_SockFilter(
                _BPF_RET_K, 0, 0, _SECCOMP_RET_ERRNO | errno.EPERM))
        instructions.append(_SockFilter(_BPF_RET_K, 0, 0, _SECCOMP_RET_ALLOW))
        blocks.append((jump_index, block_start, len(instructions) - block_start))
    instructions.append(_SockFilter(_BPF_RET_K, 0, 0, _SECCOMP_RET_KILL_PROCESS))
    for jump_index, block_start, block_length in blocks:
        instructions[jump_index].jt = block_start - jump_index - 1
        instructions[jump_index].jf = block_length
    return (_SockFilter * len(instructions))(*instructions)


def install_process_group_guard():
    filters = _build_filter()
    program = _SockFprog(len(filters), filters)
    libc = ctypes.CDLL(None, use_errno=True)
    if libc.prctl(_PR_SET_NO_NEW_PRIVS, 1, 0, 0, 0) != 0:
        error = ctypes.get_errno()
        raise OSError(error, "PR_SET_NO_NEW_PRIVS failed: " + errno.errorcode.get(error, "unknown"))
    if libc.prctl(_PR_SET_SECCOMP, _SECCOMP_MODE_FILTER,
                  ctypes.cast(ctypes.pointer(program), ctypes.c_void_p), 0, 0) != 0:
        error = ctypes.get_errno()
        raise OSError(error, "seccomp process-group filter failed: " + errno.errorcode.get(error, "unknown"))


def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    if len(args) < 2 or args[0] != "--":
        raise SystemExit("usage: runtime_containment.py -- EXECUTABLE [ARG ...]")
    command = args[1:]
    install_process_group_guard()
    import os
    os.execvpe(command[0], command, os.environ)


if __name__ == "__main__":
    try:
        main()
    except OSError as exc:
        print("Evo managed-runtime containment setup failed: " + str(exc), file=sys.stderr)
        raise SystemExit(126)
