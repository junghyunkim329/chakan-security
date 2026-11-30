#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <stdarg.h>
#include <string.h>
#include <sys/syscall.h>
#include <unistd.h>

/* Fail the initial atomic manifest open, allow the final failure manifest. */
int open(const char *path,int flags,...)
{
    static int failed;
    mode_t mode=0;
    if (flags&O_CREAT) { va_list args;va_start(args,flags);mode=(mode_t)va_arg(args,int);va_end(args); }
    if (!failed && strstr(path,"/manifest.json.tmp")) { failed=1;errno=ENOSPC;return -1; }
    return (int)syscall(SYS_openat,AT_FDCWD,path,flags,mode);
}
