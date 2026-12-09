// XCP DAQ timing stub -- helper executable for the native timing backend.
// Standalone diagnostics tool used by the timing stub during DAQ calibration;
// not a Python extension (built as a plain executable, like asamkeydll).

#define SYS_exit_group 231

__asm__(
    ".global _start\n"
    "_start:\n"
    "    xor %rbp, %rbp\n"
    "    and $-16, %rsp\n"
    "    mov (%rsp), %rdi\n"      /* argc */
    "    lea 8(%rsp), %rsi\n"     /* argv */
    "    call stub_main\n"
    "    mov %eax, %edi\n"
    "    mov $231, %eax\n"
    "    syscall\n"
);

int stub_main(int argc, char **argv);
